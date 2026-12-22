# ruff: noqa: E501
"""Vozový park proti skutočnej databáze: GPS príjem, jazdy, palivo, servis, náklady stavby, oprávnenia, GDPR."""
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import psycopg

from app.db import service_transaction
from app.gps import normalize, parse_csv

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

D = Decimal
H = {"Content-Type": "application/json"}


async def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json() if r.content else None


async def vehicle(client, a, org, code="V-1", **x):
    body = {"code": code, "name": f"Vozidlo {code}", "category": "van", "tank_liters": "80", "avg_consumption_km": "10", "odometer_km": "1000", **x}
    return await ok(await client.post(f"{API}/organizations/{org}/fleet/vehicles", json=body, headers=a.headers), 201)


async def enable(client, a, org, **x):
    s = await ok(await client.get(f"{API}/organizations/{org}/fleet/settings", headers=a.headers))
    body = {"version": s["version"], "tracking_enabled": True, "purpose": "Evidencia jázd a ochrana majetku firmy", "legal_basis": "oprávnený záujem",
            "workers_informed_on": "2026-01-02", "work_days": [1, 2, 3, 4, 5, 6, 7], "work_from": "00:00", "work_to": "23:59:59", **x}
    return await client.patch(f"{API}/organizations/{org}/fleet/settings", json=body, headers=a.headers)


async def device(client, a, org, vid, ext):
    d = await ok(await client.post(f"{API}/organizations/{org}/fleet/devices", json={"external_id": ext, "vehicle_id": vid, "fuel_source": "can"}, headers=a.headers), 201)
    t = await ok(await client.post(f"{API}/fleet/devices/{d['id']}/token", headers=a.headers))
    return d, t["token"]


async def send(client, token, payload):
    return await client.post(f"{API}/gps/ingest", json=payload, headers={"Authorization": f"Bearer {token}"})


def drive(start: datetime, minutes: int, lat=48.15, lng=17.10, kmh=60.0, odo=1000.0, fuel=None, step=30, stop_after=True):
    """Priama jazda na sever: 1 km = 1/111.195 stupňa šírky."""
    pts, km = [], 0.0
    n = minutes * 60 // step
    for i in range(n + 1):
        km = kmh * i * step / 3600
        pts.append({"recorded_at": (start + timedelta(seconds=i * step)).isoformat(), "lat": lat + km / 111.195, "lng": lng, "speed_kmh": kmh if 0 < i < n or not stop_after else 0,
                    "ignition": True, "odometer_km": round(odo + km, 3), **({"fuel_liters": round(fuel - km * 0.1, 2)} if fuel else {})})
    return pts, km


def noon(days_ago=1):
    return (datetime.now(UTC) - timedelta(days=days_ago)).replace(hour=9, minute=0, second=0, microsecond=0)


async def setup(client, seed, prefix):
    o = Actor(unique_email(prefix), "Majiteľ")
    org = (await register(client, o, seed))["id"]
    p = (await new_project(client, o, org, f"F-{seed}"))["id"]
    return o, org, p


async def employee(client, a, org, user=None, first="Ján", last="Vodič"):
    r = await client.post(f"{API}/organizations/{org}/employees", headers=a.headers,
                          json={"first_name": first, "last_name": last, **({"user_id": str(user.id)} if user else {})})
    return (await ok(r, 201))["id"]


async def test_gps_to_trip_costs_and_project(client):
    o, org, p = await setup(client, 8300001, "fleet-main")
    v = await vehicle(client, o, org)
    d, token = await device(client, o, org, v["id"], "350000000000011")
    await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/assign", json={"project_id": p}, headers=o.headers))
    # Kým firma nepotvrdí účel a informovanie pracovníkov, poloha sa neuloží.
    pts, km = drive(noon(), 30, fuel=60)
    r = await ok(await send(client, token, pts[:3]))
    assert r["suppressed"] == 3 and r["accepted"] == 0
    bad = await client.patch(f"{API}/organizations/{org}/fleet/settings", json={"version": 1, "tracking_enabled": True}, headers=o.headers)
    assert bad.status_code == 422
    await ok(await enable(client, o, org))
    # Pridelenie vzniklo teraz; jazda je včera, preto posunieme platnosť pridelenia (test histórie).
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        c.execute("UPDATE fleet.assignments SET valid_from = now() - interval '10 days' WHERE vehicle_id = %s", [v["id"]])
    r = await ok(await send(client, token, pts))
    assert r["accepted"] == len(pts), r
    # Opakované prijatie tých istých údajov nič nepridá.
    assert (await ok(await send(client, token, pts)))["duplicates"] == len(pts)
    end = noon() + timedelta(minutes=30)
    # Hodinová prestávka a druhá jazda.
    pts2, km2 = drive(end + timedelta(hours=1), 10, lat=48.15 + km / 111.195, odo=1000 + km, fuel=57)
    assert (await ok(await send(client, token, {"device_id": "350000000000011", "positions": pts2})))["accepted"] == len(pts2)
    trips = await ok(await client.get(f"{API}/organizations/{org}/fleet/trips", headers=o.headers))
    assert len(trips) == 2
    first = trips[1]
    assert abs(D(first["gps_km"]) - D(str(km))) < D("0.3") and D(first["odometer_km"]) == D("30.0")
    assert first["duration_seconds"] == 1800 and first["project_id"] == p and D(first["max_speed_kmh"]) == 60 and not first["km_mismatch"]
    # Trasa jazdy a audit prístupu.
    det = await ok(await client.get(f"{API}/fleet/trips/{first['id']}", headers=o.headers))
    assert len(det["route"]) == len(pts)
    with psycopg.connect(TEST_DSN) as c:
        assert c.execute("SELECT count(*) FROM core.audit_logs WHERE table_name = 'trip_route' AND actor_user_id = %s", [o.id]).fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM core.audit_logs WHERE table_schema = 'fleet' AND new_values::text LIKE '%%token_hash%%'").fetchone()[0] == 0
    # Oneskorené body doplnené zo zariadenia nerozbijú jazdy.
    late, _ = drive(noon() + timedelta(seconds=15), 29, lat=48.15 + 0.25 / 111.195, odo=1000.25, stop_after=False)
    assert (await ok(await send(client, token, late)))["accepted"] == len(late)
    trips = await ok(await client.get(f"{API}/organizations/{org}/fleet/trips", headers=o.headers))
    assert len(trips) == 2 and trips[1]["id"] == first["id"]
    rep = await ok(await client.get(f"{API}/organizations/{org}/fleet/km-report?group=day", headers=o.headers))
    assert rep[0]["trips"] == 2 and abs(D(rep[0]["km"]) - 40) < 1
    assert "V-1" in (await client.get(f"{API}/organizations/{org}/fleet/km-report.csv", headers=o.headers)).text
    # Tankovanie → náklad vozidla → náklad stavby.
    fuel = {"fueled_at": (noon() + timedelta(hours=3)).isoformat(), "liters": "50", "price_per_liter": "1.20", "odometer_km": "1040", "station": "OMV", "document_number": "B1"}
    f1 = await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/fuel", json=fuel, headers=o.headers), 201)
    costs = (await ok(await client.get(f"{API}/projects/{p}/costs", headers=o.headers)))["items"]
    assert len(costs) == 1 and D(costs[0]["amount"]) == 60 and costs[0]["source"] == "fleet" and costs[0]["cost_type"] == "equipment"
    # Náklad z vozového parku sa nedá zmeniť v nákladoch stavby.
    r = await client.patch(f"{API}/costs/{costs[0]['id']}", json={"version": costs[0]["version"], "amount": "1"}, headers=o.headers)
    assert r.status_code in (404, 405, 409)
    eco = await ok(await client.get(f"{API}/organizations/{org}/fleet/economics", headers=o.headers))
    row = eco["vehicles"][0]
    assert D(row["total"]) == 60 and D(row["cost_per_km"]) == D("1.50") and row["days_used"] in (0, 1)
    ind = await ok(await client.get(f"{API}/projects/{p}/indicators", headers=o.headers))
    assert D(ind["actual_cost"]) == 60, ind
    # Zrušenie nákladu archivuje aj náklad stavby.
    lst = await ok(await client.get(f"{API}/organizations/{org}/fleet/fuel", headers=o.headers))
    assert lst[0]["id"] == f1["id"]
    await ok(await client.post(f"{API}/fleet/costs/{lst[0]['cost_id']}/cancel", json={"reason": "Omyl v doklade"}, headers=o.headers))
    assert (await ok(await client.get(f"{API}/projects/{p}/costs", headers=o.headers)))["items"] == []


async def test_gps_validation_auth_and_formats(client):
    o, org, _ = await setup(client, 8300002, "fleet-gps")
    v = await vehicle(client, o, org)
    await ok(await enable(client, o, org))
    d, token = await device(client, o, org, v["id"], "860000000000022")
    now = datetime.now(UTC) - timedelta(minutes=2)
    good = {"recorded_at": now.isoformat(), "lat": 48.1, "lng": 17.1, "speed_kmh": 10}
    r = await ok(await send(client, token, [good, {**good, "lat": 95}, {**good, "lat": 0, "lng": 0}, {**good, "recorded_at": (now + timedelta(days=1)).isoformat()},
                                            {**good, "recorded_at": "včera"}, {**good, "speed_kmh": 900}, {**good, "lat": "nan"},
                                            {**good, "recorded_at": (now + timedelta(seconds=30)).isoformat(), "lat": 50.1}]))
    assert (r["accepted"], r["rejected"]) == (1, 7)
    reasons = {x["reason"] for x in (await ok(await client.get(f"{API}/organizations/{org}/fleet/devices", headers=o.headers)))["rejections"]}
    assert {"neplatné súradnice", "čas je v budúcnosti", "nereálny skok polohy", "neplatná rýchlosť"} <= reasons
    assert (await send(client, "gps_" + "0" * 64, [good])).status_code == 401
    assert (await client.post(f"{API}/gps/ingest", json=[good])).status_code == 401
    assert (await send(client, token, [{**good, "device_id": "ine-zariadenie"}])).status_code == 403
    assert (await client.post(f"{API}/gps/ingest", content=b"{nie json", headers={"Authorization": f"Bearer {token}"})).status_code == 422
    assert (await send(client, token, [good] * 1001)).status_code == 422
    # Nový token zneplatní starý.
    t2 = (await ok(await client.post(f"{API}/fleet/devices/{d['id']}/token", headers=o.headers)))["token"]
    assert (await send(client, token, [good])).status_code == 401
    assert (await ok(await send(client, t2, [good])))["duplicates"] == 1
    # Brána (Traccar) posiela za viac zariadení; neznáme zariadenie sa odmietne.
    g = await ok(await client.post(f"{API}/organizations/{org}/fleet/gateways", json={"name": "Traccar", "kind": "traccar"}, headers=o.headers), 201)
    msg = {"device": {"uniqueId": "860000000000022"}, "position": {"fixTime": (now + timedelta(minutes=1)).isoformat(), "latitude": 48.101, "longitude": 17.1, "speed": 10,
           "course": 90, "valid": True, "attributes": {"ignition": True, "motion": True, "totalDistance": 1234500, "hours": 3600000}}}
    assert (await ok(await send(client, g["token"], msg)))["accepted"] == 1
    assert (await ok(await send(client, g["token"], {"device_id": "neznamy", "positions": [good]})))["unknown_devices"] == ["neznamy"]
    live = await ok(await client.get(f"{API}/organizations/{org}/fleet/live", headers=o.headers))
    assert live[0]["state"] == "moving" and abs(live[0]["speed_kmh"] - 18.52) < 0.01
    assert D((await ok(await client.get(f"{API}/fleet/vehicles/{v['id']}", headers=o.headers)))["odometer_km"]) == D("1234.5")
    # CSV import.
    csv = "Dátum a čas;Šírka;Dĺžka;Rýchlosť\n" + "\n".join(f"{(noon(3) + timedelta(minutes=i)):%d.%m.%Y %H:%M:%S};{str(48.2 + i / 111).replace('.', ',')};17,1;60" for i in range(6))
    r = await client.post(f"{API}/fleet/devices/{d['id']}/import", files={"file": ("trasa.csv", csv.encode("cp1250"), "text/csv")}, headers=o.headers)
    assert (await ok(r))["accepted"] == 6
    r = await client.post(f"{API}/fleet/devices/{d['id']}/import", files={"file": ("x.csv", b"a;b\n1;2", "text/csv")}, headers=o.headers)
    assert r.status_code == 422
    # Cudzia firma nevidí zariadenia ani polohy.
    x, xorg, _ = await setup(client, 8300003, "fleet-foreign")
    assert (await client.get(f"{API}/organizations/{org}/fleet/live", headers=x.headers)).status_code == 403
    assert (await client.get(f"{API}/fleet/vehicles/{v['id']}", headers=x.headers)).status_code == 404
    assert (await client.post(f"{API}/fleet/devices/{d['id']}/token", headers=x.headers)).status_code == 404
    r = await client.post(f"{API}/organizations/{xorg}/fleet/devices", json={"external_id": "abc123", "vehicle_id": v["id"]}, headers=x.headers)
    assert r.status_code == 422
    # Tabuľka polôh nie je čitateľná priamo ani pre vlastníka.
    with psycopg.connect(TEST_DSN) as c:
        assert not c.execute("SELECT has_table_privilege('authenticated', 'fleet.gps_positions', 'SELECT') OR has_table_privilege('anon', 'fleet.vehicles', 'SELECT')"
                             " OR has_column_privilege('authenticated', 'fleet.devices', 'token_hash', 'SELECT')"
                             " OR has_column_privilege('authenticated', 'fleet.vehicles', 'purchase_price', 'SELECT')").fetchone()[0]


async def test_work_hours_privacy_and_retention(client):
    o, org, _ = await setup(client, 8300004, "fleet-gdpr")
    v = await vehicle(client, o, org)
    _, token = await device(client, o, org, v["id"], "860000000000033")
    today = datetime.now(UTC).isoweekday()
    await ok(await enable(client, o, org, work_days=[today % 7 + 1]))
    r = await ok(await send(client, token, [{"recorded_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(), "lat": 48.1, "lng": 17.1}]))
    # Mimo prevádzkového času sa poloha neuloží a mapa to povie.
    if datetime.now(UTC).hour < 21:   # okolo polnoci sa miestny deň líši
        assert r["suppressed"] == 1
        live = await ok(await client.get(f"{API}/organizations/{org}/fleet/live", headers=o.headers))
        assert live[0]["paused"] and live[0]["lat"] is None
    # Osobné auto nemôže mať sledovanie mimo prevádzkového času.
    r = await client.post(f"{API}/organizations/{org}/fleet/vehicles", json={"code": "A1", "name": "Auto", "category": "car", "track_outside_hours": True}, headers=o.headers)
    assert r.status_code == 422
    s = await ok(await client.get(f"{API}/organizations/{org}/fleet/settings", headers=o.headers))
    await ok(await enable(client, o, org, retention_days=30, trip_location_days=30))
    s2 = await ok(await client.get(f"{API}/organizations/{org}/fleet/settings", headers=o.headers))
    assert s2["notice_version"] == s["notice_version"] + 1
    pts, _ = drive(noon(20), 20)
    assert (await ok(await send(client, token, pts)))["accepted"] == len(pts)
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        c.execute("UPDATE fleet.gps_positions SET recorded_at = recorded_at - interval '40 days' WHERE vehicle_id = %s", [v["id"]])
        c.execute("UPDATE fleet.trips SET started_at = started_at - interval '40 days', ended_at = ended_at - interval '40 days' WHERE vehicle_id = %s", [v["id"]])
    async with service_transaction() as conn:
        res = (await (await conn.execute("SELECT fleet.run_daily() AS r")).fetchone())["r"]
    assert res["positions_deleted"] >= len(pts) and res["trips_anonymized"] >= 1
    with psycopg.connect(TEST_DSN) as c:
        km, lat = c.execute("SELECT distance_km, start_lat FROM fleet.trips WHERE vehicle_id = %s", [v["id"]]).fetchone()
        assert km > 19 and lat is None


async def test_roles_driver_and_site_manager(client):
    o, org, p = await setup(client, 8300005, "fleet-roles")
    p2 = (await new_project(client, o, org, "F-DRUHA"))["id"]
    drv = await invite_and_join(client, o, org, "employee", [p])
    sm = await invite_and_join(client, o, org, "site_manager", [p])
    mgr = await invite_and_join(client, o, org, "fleet_manager", [])
    e = await employee(client, o, org, drv)
    v = await vehicle(client, mgr, org, purchase_price="25000")
    v2 = await vehicle(client, mgr, org, "V-2")
    assert (await client.post(f"{API}/organizations/{org}/fleet/vehicles", json={"code": "X", "name": "Xx", "category": "car"}, headers=sm.headers)).status_code == 403
    await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/assign", json={"project_id": p, "driver_employee_id": e}, headers=mgr.headers))
    await ok(await client.post(f"{API}/fleet/vehicles/{v2['id']}/assign", json={"project_id": p2}, headers=o.headers))
    codes = {}
    for who, a in (("drv", drv), ("sm", sm), ("mgr", mgr)):
        codes[who] = [x["code"] for x in await ok(await client.get(f"{API}/organizations/{org}/fleet/vehicles", headers=a.headers))]
    assert codes == {"drv": ["V-1"], "sm": ["V-1"], "mgr": ["V-1", "V-2"]}
    assert (await ok(await client.get(f"{API}/fleet/vehicles/{v['id']}", headers=sm.headers)))["purchase_price"] is None
    assert D((await ok(await client.get(f"{API}/fleet/vehicles/{v['id']}", headers=mgr.headers)))["purchase_price"]) == 25000
    assert (await client.get(f"{API}/fleet/vehicles/{v2['id']}", headers=sm.headers)).status_code == 404
    # Pravidlá GPS mení iba vedenie, nie správca vozového parku.
    assert (await enable(client, mgr, org)).status_code == 403
    assert (await client.get(f"{API}/organizations/{org}/fleet/economics", headers=sm.headers)).status_code == 403
    # Vodič: vlastná jazda, tankovanie, porucha; cudzie vozidlo nie.
    start = datetime.now(UTC) - timedelta(hours=3)
    trip = {"started_at": start.isoformat(), "ended_at": (start + timedelta(hours=1)).isoformat(), "odometer_start": "1000", "odometer_end": "1050", "reported_km": "70", "purpose": "Dovoz materiálu"}
    t = await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/trips", json=trip, headers=drv.headers), 201)
    assert t["project_id"] == p and t["km_mismatch"] and t["driver_employee_id"] == e
    assert (await client.post(f"{API}/fleet/vehicles/{v['id']}/trips", json=trip, headers=drv.headers)).status_code == 409   # prekrývanie
    assert (await client.post(f"{API}/fleet/vehicles/{v2['id']}/trips", json=trip, headers=drv.headers)).status_code == 404
    # Oprava potrebuje dôvod a zostane v histórii; kilometre opravuje iba správca.
    r = await client.patch(f"{API}/fleet/trips/{t['id']}", json={"version": t["version"], "reported_km": "50"}, headers=drv.headers)
    assert r.status_code == 422
    t = await ok(await client.patch(f"{API}/fleet/trips/{t['id']}", json={"version": t["version"], "reported_km": "50", "reason": "Preklep"}, headers=drv.headers))
    assert not t["km_mismatch"]
    assert (await client.patch(f"{API}/fleet/trips/{t['id']}", json={"version": t["version"], "corrected_km": "40", "reason": "x y z"}, headers=drv.headers)).status_code == 403
    t = await ok(await client.patch(f"{API}/fleet/trips/{t['id']}", json={"version": t["version"], "corrected_km": "49", "reason": "Podľa mapy"}, headers=mgr.headers))
    assert D(t["distance_km"]) == 49
    det = await ok(await client.get(f"{API}/fleet/trips/{t['id']}", headers=sm.headers))
    assert [c["reason"] for c in det["corrections"]] == ["Preklep", "Podľa mapy"]
    f = {"fueled_at": start.isoformat(), "liters": "20", "total_net": "30", "client_id": str(uuid.uuid4())}
    a = await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/fuel", json=f, headers=drv.headers), 201)
    b = await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/fuel", json=f, headers=drv.headers), 201)
    assert a["id"] == b["id"]      # opakované odoslanie
    assert len(await ok(await client.get(f"{API}/organizations/{org}/fleet/fuel?own=true", headers=drv.headers))) == 1
    assert len(await ok(await client.get(f"{API}/organizations/{org}/fleet/costs", headers=drv.headers))) == 0
    assert len(await ok(await client.get(f"{API}/organizations/{org}/fleet/costs", headers=sm.headers))) == 1
    fault = await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/faults", json={"title": "Nesvieti svetlo", "severity": "critical"}, headers=drv.headers), 201)
    inbox = await ok(await client.get(f"{API}/organizations/{org}/inbox", headers=mgr.headers))
    assert any("Porucha" in i["title"] for i in (inbox["items"] if isinstance(inbox, dict) else inbox))
    assert (await client.patch(f"{API}/fleet/faults/{fault['id']}", json={"version": 1, "status": "resolved"}, headers=drv.headers)).status_code == 403
    # Upozornenia neuvádzajú meno vodiča.
    alerts = await ok(await client.get(f"{API}/organizations/{org}/fleet/alerts", headers=mgr.headers))
    assert alerts and all("Vodič" not in x["message"] and "Ján" not in x["message"] for x in alerts)
    assert (await client.get(f"{API}/organizations/{org}/fleet/alerts", headers=drv.headers)).status_code == 403
    assert (await client.post(f"{API}/fleet/alerts/{alerts[0]['id']}/resolve", json={"reason": "Preverené"}, headers=mgr.headers)).status_code == 204
    # Export osobných údajov obsahuje jazdy.
    assert len((await ok(await client.get(f"{API}/me/data-export", headers=drv.headers)))["fleet"]["trips"]) == 1
    assert (await client.post(f"{API}/organizations/{org}/fleet/notice-ack", headers=drv.headers)).status_code == 204
    assert (await ok(await client.get(f"{API}/organizations/{org}/fleet/settings", headers=drv.headers)))["acknowledged"]


async def test_fuel_sensor_and_consumption(client):
    o, org, _ = await setup(client, 8300006, "fleet-fuel")
    v = await vehicle(client, o, org)
    _, token = await device(client, o, org, v["id"], "860000000000044")
    await ok(await enable(client, o, org))
    base = noon(5)

    def pt(minutes, fuel, odo):
        return {"recorded_at": (base + timedelta(minutes=minutes)).isoformat(), "lat": 48.1, "lng": 17.1, "fuel_liters": fuel, "odometer_km": odo, "ignition": False}
    await ok(await send(client, token, [pt(0, 20, 1000), pt(10, 45, 1000), pt(15, 70, 1000), pt(60, 70, 1000), pt(70, 40, 1000), pt(80, 39.5, 1000)]))
    lvl = await ok(await client.get(f"{API}/fleet/vehicles/{v['id']}/fuel-level", headers=o.headers))
    kinds = {e["kind"]: D(e["liters"]) for e in lvl["events"]}
    assert kinds == {"rise": 50, "drop": 30} and len(lvl["readings"]) == 6

    async def fuel(minutes, liters, odo, **x):
        return await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/fuel", headers=o.headers, json={
            "fueled_at": (base + timedelta(minutes=minutes)).isoformat(), "liters": liters, "price_per_liter": "1", "odometer_km": odo, **x}), 201)
    r = await fuel(12, "70", "1000")           # doklad 70 l, senzor 50 l
    assert [a["kind"] for a in r["alerts"]] == ["refuel_mismatch"] and "50" in r["alerts"][0]["message"]
    await fuel(24 * 60, "20", "1200", full_tank=False)
    r = await fuel(2 * 24 * 60, "40", "1400")  # 60 l / 400 km = 15 l/100 km pri bežnej 10
    assert [a["kind"] for a in r["alerts"]] == ["high_consumption"]
    lst = await ok(await client.get(f"{API}/organizations/{org}/fleet/fuel?vehicle_id={v['id']}", headers=o.headers))
    assert D(lst[0]["liters_100km"]) == 15
    r = await fuel(3 * 24 * 60, "95", "1900")
    assert "refuel_unusual" in [a["kind"] for a in r["alerts"]]   # viac ako nádrž
    bad = await client.post(f"{API}/fleet/vehicles/{v['id']}/fuel", headers=o.headers, json={
        "fueled_at": (base + timedelta(days=4)).isoformat(), "liters": "10", "price_per_liter": "1", "odometer_km": "1500"})
    assert bad.status_code == 422 and "nižší" in bad.json()["detail"]
    alerts = {a["kind"] for a in await ok(await client.get(f"{API}/organizations/{org}/fleet/alerts", headers=o.headers))}
    assert {"fuel_drop", "refuel_mismatch", "high_consumption", "refuel_unusual"} <= alerts


async def test_maintenance_allocation_and_offline(client):
    o, org, p = await setup(client, 8300007, "fleet-service")
    p2 = (await new_project(client, o, org, "F-DVA"))["id"]
    v = await vehicle(client, o, org, category="excavator", odometer_km="0", engine_hours="480", avg_consumption_hour="12")
    m = await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/maintenance", headers=o.headers,
                                   json={"kind": "oil", "title": "Výmena oleja", "due_hours": "500", "interval_hours": 500, "interval_months": 12}), 201)
    assert m["due_state"] == "soon"
    done = await ok(await client.post(f"{API}/fleet/maintenance/{m['id']}/complete", headers=o.headers, json={
        "version": m["version"], "done_date": date.today().isoformat(), "done_hours": "495", "cost_net": "300", "supplier_name": "Servis s.r.o."}))
    assert done["status"] == "done" and done["next_id"]
    plan = await ok(await client.get(f"{API}/organizations/{org}/fleet/maintenance?status=planned", headers=o.headers))
    assert D(plan[0]["due_hours"]) == 995
    assert (await client.patch(f"{API}/fleet/maintenance/{m['id']}", json={"version": done["version"], "title": "Iné"}, headers=o.headers)).status_code == 409
    # Motohodiny na dvoch stavbách v pomere 2 : 1 → návrh rozdelenia.
    for prj, h in ((p, "20"), (p2, "10")):
        await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/work-logs", headers=o.headers, json={"project_id": prj, "work_date": date.today().isoformat(), "hours": h}), 201)
    cost = (await ok(await client.get(f"{API}/organizations/{org}/fleet/costs?unallocated=true", headers=o.headers)))[0]
    prop = await ok(await client.get(f"{API}/fleet/costs/{cost['id']}/allocation-proposal?basis=hours", headers=o.headers))
    assert [D(i["amount"]) for i in prop["items"]] == [200, 100] or [D(i["amount"]) for i in prop["items"]] == [100, 200]
    items = [{"project_id": i["project_id"], "amount": i["amount"]} for i in prop["items"]]
    c2 = await ok(await client.put(f"{API}/fleet/costs/{cost['id']}/allocations", json={"version": cost["version"], "items": items}, headers=o.headers))
    assert (await client.put(f"{API}/fleet/costs/{cost['id']}/allocations", json={"version": cost["version"], "items": items}, headers=o.headers)).status_code == 409
    assert D((await ok(await client.get(f"{API}/projects/{p}/costs", headers=o.headers)))["items"][0]["amount"]) == 200
    over = [{"project_id": p, "amount": "300.01"}]
    assert (await client.put(f"{API}/fleet/costs/{cost['id']}/allocations", json={"version": c2["version"], "items": over}, headers=o.headers)).status_code == 422
    # Prerozdelenie nahradí pôvodné náklady stavieb.
    await ok(await client.put(f"{API}/fleet/costs/{cost['id']}/allocations", json={"version": c2["version"], "items": [{"project_id": p2, "amount": "300"}]}, headers=o.headers))
    assert (await ok(await client.get(f"{API}/projects/{p}/costs", headers=o.headers)))["items"] == []
    # Doklad, ktorý je už v prijatej faktúre, sa do nákladov stavby nezapíše druhýkrát.
    await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/costs", headers=o.headers, json={"kind": "insurance", "cost_date": date.today().isoformat(), "amount": "120",
             "description": "Poistenie", "project_id": p, "on_invoice": True}), 201)
    assert (await ok(await client.get(f"{API}/projects/{p}/costs", headers=o.headers)))["items"] == []
    eco = (await ok(await client.get(f"{API}/organizations/{org}/fleet/economics", headers=o.headers)))["vehicles"][0]
    assert D(eco["total"]) == 420 and D(eco["cost_per_hour"]) == 14
    dash = await ok(await client.get(f"{API}/organizations/{org}/fleet/dashboard", headers=o.headers))
    assert dash["vehicle_count"] == 1 and dash["states"]["offline"] == 1 and D(dash["costs"]["total"]) == 420
    # Výpadok GPS a pripomienka servisu z plánovanej úlohy; druhý beh nič nezdvojí.
    d, token = await device(client, o, org, v["id"], "860000000000055")
    await ok(await enable(client, o, org))
    await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/maintenance", headers=o.headers, json={"kind": "stk", "title": "STK", "due_date": (date.today() + timedelta(days=5)).isoformat()}), 201)
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        c.execute("UPDATE fleet.devices SET last_seen_at = now() - interval '2 days' WHERE id = %s", [d["id"]])
    for _ in range(2):
        async with service_transaction() as conn:
            await conn.execute("SELECT fleet.run_daily()")
    alerts = await ok(await client.get(f"{API}/organizations/{org}/fleet/alerts", headers=o.headers))
    assert [a["kind"] for a in alerts] == ["device_offline"]
    with psycopg.connect(TEST_DSN) as c:
        assert c.execute("SELECT count(*) FROM core.inbox WHERE user_id = %s AND kind = 'fleet_maintenance'", [o.id]).fetchone()[0] == 1


async def test_vehicle_files(client, s3):
    o, org, _ = await setup(client, 8300008, "fleet-files")
    v = await vehicle(client, o, org)
    t = await ok(await client.post(f"{API}/fleet/vehicles/{v['id']}/files", headers=o.headers,
                                   json={"kind": "photo", "file_name": "auto.jpg", "mime_type": "image/jpeg", "size_bytes": 4}), 201)
    assert (await client.post(f"{API}/fleet/files/{t['file_id']}/complete", headers=o.headers)).status_code == 409
    with psycopg.connect(TEST_DSN) as c:
        key = c.execute("SELECT storage_key FROM fleet.files WHERE id = %s", [t["file_id"]]).fetchone()[0]
    s3.put_object(Bucket="acm-test", Key=key, Body=b"abcd")
    await ok(await client.post(f"{API}/fleet/files/{t['file_id']}/complete", headers=o.headers))
    assert (await ok(await client.get(f"{API}/fleet/vehicles/{v['id']}", headers=o.headers)))["files"][0]["id"] == t["file_id"]
    assert "http" in (await ok(await client.get(f"{API}/fleet/files/{t['file_id']}/download", headers=o.headers)))["url"]


def test_normalize_formats():
    p = normalize({"imei": "123456", "timestamp": 1735689600, "lat": "48,1", "lon": 17.1, "speed": 5})[0]
    assert p["device_id"] == "123456" and p["recorded_at"] == "2025-01-01T00:00:00+00:00" and p["lat"] == "48.1" and p["speed_kmh"] == "5"
    # Čas v CSV bez zóny je v pásme firmy (zimný čas +1 h).
    pts = parse_csv(b"time,lat,lon\n2026-01-15 10:00:00,48.1,17.1\n", "Europe/Bratislava")
    assert pts[0]["recorded_at"] == "2026-01-15T09:00:00+00:00"
