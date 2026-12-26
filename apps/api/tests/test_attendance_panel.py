"""Etapa 39: dochádzkový panel. Overuje párovanie a izoláciu tabletu, PIN a zámok, príchod/odchod/prestávky/presun, režim bez signálu
bez duplicít, výpočet hodín a ich schválenie, opravy so stopou, fotografie s lehotou, preloženia, žiadosti a report."""

import base64
import io
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from uuid import uuid4

import psycopg
import pytest

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_workforce import add_employee, set_rate

pytestmark = pytest.mark.asyncio


def sql(q, *params, fetch=True):
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        cur = c.execute(q, params)
        return cur.fetchall() if fetch and cur.description else None


async def call(client, actor, method, path, expect=200, **kw):
    r = await client.request(method, API + path, headers=actor.headers, **kw)
    assert r.status_code == expect, r.text
    return r.json() if r.content and r.headers["content-type"].startswith("application/json") else r


class Tablet:
    def __init__(self, client, token):
        self.client, self.headers = client, {"Authorization": f"Bearer {token}"}

    async def post(self, path, body, expect=200):
        r = await self.client.post(f"{API}/panel/{path}", headers=self.headers, json=body)
        assert r.status_code == expect, r.text
        return r.json() if r.content else None

    async def event(self, emp, kind, pin, expect="ok", **extra):
        r = await self.post("events", {"id": str(uuid4()), "employee_id": emp, "kind": kind, "pin": pin, **extra})
        assert r["status"] == expect, r
        return r

    async def offline(self, emp, kind, pin, at, public_key, expect="stored", event_id=None, **extra):
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        eid = event_id or str(uuid4())
        enc = serialization.load_pem_public_key(public_key.encode()).encrypt(
            json.dumps({"event_id": eid, "pin": pin}).encode(), padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None)
        )
        r = await self.post(
            "events",
            {
                "id": eid,
                "employee_id": emp,
                "kind": kind,
                "offline": True,
                "occurred_at": at.isoformat(),
                "sent_at": datetime.now(UTC).isoformat(),
                "pin_enc": base64.b64encode(enc).decode(),
                **extra,
            },
        )
        assert r["status"] == expect, r
        return eid


async def pair(client, actor, oid, pid, name="Tablet brána"):
    d = await call(client, actor, "POST", f"/organizations/{oid}/attendance/panel/devices", 201, json={"project_id": pid, "name": name})
    r = await client.post(f"{API}/panel/pair", json={"code": d["code"].lower()})
    assert r.status_code == 200, r.text
    return d["device_id"], Tablet(client, r.json()["token"]), d["code"]


async def pin_for(client, actor, emp):
    return (await call(client, actor, "POST", f"/employees/{emp}/attendance-pin"))["pin"]


async def setup(client, seed):
    owner = Actor(unique_email("pan-owner"), "Mária Majiteľ")
    org = await register(client, owner, seed)
    oid = org["id"]
    a = await new_project(client, owner, oid, "P-A", status="in_progress")
    b = await new_project(client, owner, oid, "P-B", status="in_progress")
    w = await add_employee(client, owner, oid, "Peter", "Murár", personal_number="M-1")
    await set_rate(client, owner, w["id"], "10.00")
    return owner, oid, a["id"], b["id"], w["id"]


async def shifts(client, actor, oid, **params):
    return await call(client, actor, "GET", f"/organizations/{oid}/attendance/panel/shifts", params=params)


def back(days, h, m=0):
    """Čas v minulosti podľa slovenských hodín."""
    from zoneinfo import ZoneInfo

    d = datetime.now(ZoneInfo("Europe/Bratislava")).date() - timedelta(days=days)
    return datetime(d.year, d.month, d.day, h, m, tzinfo=ZoneInfo("Europe/Bratislava"))


# ------------------------------------------------------------ tablet a PIN
async def test_pairing_isolation_and_pin_lock(client):
    owner, oid, a, b, w = await setup(client, 9100001)
    dev, tab, code = await pair(client, owner, oid, a)
    assert (await client.post(f"{API}/panel/pair", json={"code": code})).status_code == 404  # kód platí raz
    # Token tabletu neotvorí nič iné a bez neho panel neodpovie.
    for path in ("/me", f"/organizations/{oid}/projects", f"/organizations/{oid}/employees"):
        assert (await client.get(API + path, headers=tab.headers)).status_code == 401
    assert (await client.post(f"{API}/panel/state", json={})).status_code == 401
    assert (await client.post(f"{API}/panel/state", json={}, headers=owner.headers)).status_code == 401
    st = await tab.post("state", {"pending": 3})
    assert st["project"]["id"] == a and [e["last_name"] for e in st["employees"]] == ["Murár"] and st["employees"][0]["has_pin"] is False
    assert "private" not in json.dumps(st).lower() and "hourly" not in json.dumps(st)
    assert (await call(client, owner, "GET", f"/organizations/{oid}/attendance/panel/devices"))[0]["pending_events"] == 3

    await tab.event(w, "in", "9999", "no_pin")
    pin = await pin_for(client, owner, w)
    wrong = "9182" if pin != "9182" else "8291"
    for _ in range(4):
        await tab.event(w, "in", wrong, "wrong_pin")
    await tab.event(w, "in", wrong, "locked")
    await tab.event(w, "in", pin, "locked")  # počas zámku neprejde ani správny
    sql("UPDATE attendance.pins SET locked_until = now() - interval '1 minute' WHERE employee_id = %s", w)
    await tab.event(w, "in", pin)
    assert sql("SELECT failed_count FROM attendance.pins WHERE employee_id = %s", w)[0][0] == 0
    # Zmena PIN na tablete: jednoduchý neprejde, starý prestane platiť.
    await tab.post("actions", {"action": "pin", "employee_id": w, "pin": pin, "new_pin": "1234"}, 422)
    await tab.post("actions", {"action": "pin", "employee_id": w, "pin": pin, "new_pin": "739104"})
    await tab.event(w, "break_start", pin, "wrong_pin")
    await tab.event(w, "break_start", "739104")
    # Pracovník inej firmy na tablete neexistuje.
    other, oid2, _, _, w2 = await setup(client, 9100002)
    await tab.post("my", {"employee_id": w2, "pin": "1111"}, 404)
    assert (await call(client, other, "GET", f"/organizations/{oid2}/attendance/panel/devices")) == []
    await call(client, other, "PATCH", f"/attendance/panel/devices/{dev}", 404, json={"revoke": True})
    # Tajomstvá nevidí ani vlastník cez databázu.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        for t in ("device_secrets", "pins", "photos", "settings"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(f"SELECT * FROM attendance.{t}")
            c.rollback()
            c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT attendance.panel_state('x', 0)")
    # Presun na inú stavbu a okamžité odpojenie.
    await call(client, owner, "PATCH", f"/attendance/panel/devices/{dev}", 204, json={"project_id": b})
    assert (await tab.post("state", {}))["project"]["id"] == b
    await call(client, owner, "PATCH", f"/attendance/panel/devices/{dev}", 204, json={"revoke": True})
    await tab.post("state", {}, 401)
    await tab.post("events", {"id": str(uuid4()), "employee_id": w, "kind": "out", "pin": "739104"}, 401)


async def test_roles(client):
    owner, oid, a, b, w = await setup(client, 9100003)
    site = await invite_and_join(client, owner, oid, "site_manager", [a])
    foreman = await invite_and_join(client, owner, oid, "foreman", [a])
    worker = await invite_and_join(client, owner, oid, "employee", [a])
    me = await add_employee(client, owner, oid, "Jano", "Robotník", worker)
    dev = f"/organizations/{oid}/attendance/panel/devices"
    await call(client, site, "POST", dev, 201, json={"project_id": a, "name": "Tablet A"})
    await call(client, site, "POST", dev, 403, json={"project_id": b, "name": "Tablet B"})
    await call(client, foreman, "POST", dev, 403, json={"project_id": a, "name": "Tablet C"})
    await call(client, site, "POST", f"/employees/{me['id']}/attendance-pin")
    await call(client, site, "POST", f"/employees/{w}/attendance-pin", 403)  # nie je z jeho stavby
    await call(client, worker, "POST", f"/employees/{me['id']}/attendance-pin", 403)
    await call(client, site, "PUT", f"/organizations/{oid}/attendance/panel/settings", 403, json={"photo_enabled": False})
    _, tab, _ = await pair(client, owner, oid, b)
    await tab.event(w, "in", await pin_for(client, owner, w))
    assert len(await shifts(client, owner, oid)) == 1
    for who in (site, foreman, worker):
        assert await shifts(client, who, oid) == []  # smena je na stavbe B
    sid = (await shifts(client, owner, oid))[0]["id"]
    await call(client, foreman, "GET", f"/attendance/panel/shifts/{sid}", 404)


# ------------------------------------------------------------ živý tok
async def test_live_flow_refusals_and_idempotency(client):
    owner, oid, a, b, w = await setup(client, 9100004)
    _, ta, _ = await pair(client, owner, oid, a)
    _, tb, _ = await pair(client, owner, oid, b, "Tablet B")
    pin = await pin_for(client, owner, w)
    assert (await ta.event(w, "out", pin, "refused"))["code"] == "confirm_out"
    assert (await ta.event(w, "break_start", pin, "refused"))["code"] == "not_in"
    eid = str(uuid4())
    body = {"id": eid, "employee_id": w, "kind": "in", "pin": pin}
    first, again = await ta.post("events", body), await ta.post("events", body)  # stratená odpoveď a opakovanie
    assert first == again and first["status"] == "ok"
    assert (await ta.event(w, "in", pin, "refused"))["code"] == "already_in"
    assert (await tb.event(w, "in", pin, "refused"))["other_project"] is True
    await ta.event(w, "break_start", pin)
    assert (await ta.event(w, "break_start", pin, "refused"))["code"] == "on_break"
    assert (await ta.post("state", {}))["employees"][0]["state"] == "break"
    await ta.event(w, "break_end", pin)
    assert (await ta.event(w, "transfer", pin, "refused", to_project_id=a))["code"] == "same_project"
    await tb.event(w, "transfer", pin, to_project_id=b)
    ov = await call(client, owner, "GET", f"/organizations/{oid}/attendance/panel/today")
    assert [x["project_id"] for x in ov["present"]] == [b]
    await tb.event(w, "out", pin)
    s = (await shifts(client, owner, oid))[0]
    assert s["status"] == "closed" and s["id"] == eid
    assert sql("SELECT count(*) FROM attendance.events WHERE employee_id = %s", w)[0][0] == 5


# ------------------------------------------------------------ bez signálu, hodiny a schválenie
async def test_offline_hours_approval_and_corrections(client):
    owner, oid, a, b, w = await setup(client, 9100005)
    site = await invite_and_join(client, owner, oid, "site_manager", [a, b])
    _, tab, _ = await pair(client, owner, oid, a)
    pin = await pin_for(client, owner, w)
    pub = (await tab.post("state", {}))["public_key"]
    await call(
        client,
        owner,
        "PUT",
        f"/organizations/{oid}/attendance/panel/settings",
        json={
            "photo_enabled": False,
            "overtime_after_hours": "8",
            "auto_break_minutes": 30,
            "auto_break_after_hours": "6",
            "rounding_minutes": 15,
        },
    )
    day = 1
    while back(day, 12).isoweekday() > 5:
        day += 1
    # Záznamy prídu v zlom poradí a jeden dvakrát.
    await tab.offline(w, "out", pin, back(day, 17, 4), pub)
    start = await tab.offline(w, "in", pin, back(day, 6, 56), pub)
    await tab.offline(w, "in", pin, back(day, 6, 56), pub, event_id=start)
    await tab.offline(w, "transfer", pin, back(day, 13), pub, to_project_id=b)
    s = (await shifts(client, owner, oid))[0]
    # 7:00–17:00 = 10 h, automatická prestávka 30 min z najdlhšieho úseku (A 6 h → 5,5 h), nadčas nad 8 h na B.
    assert (s["status"], s["minutes"], s["break_minutes"]) == ("closed", 570, 30)
    q = "SELECT project_id::text, work_type::text, hours, status::text FROM workforce.time_entries WHERE employee_id = %s"
    q += " ORDER BY 2 DESC, 3 DESC"
    assert sql(q, w) == [
        (a, "regular", D("5.50"), "submitted"),
        (b, "regular", D("2.50"), "submitted"),
        (b, "overtime", D("1.50"), "submitted"),
    ]

    # Vypočítané hodiny sa nedajú prepísať ručne, doplniť poznámku áno.
    tid, ver = [
        (str(r[0]), r[1]) for r in sql("SELECT id, version FROM workforce.time_entries WHERE employee_id = %s AND project_id = %s", w, a)
    ][0]
    await call(client, site, "PATCH", f"/time-entries/{tid}", 409, json={"hours": "9", "version": ver})
    await call(client, site, "DELETE", f"/time-entries/{tid}", 409)
    await call(client, site, "PATCH", f"/time-entries/{tid}", json={"note": "murovanie", "version": ver})
    assert sql("SELECT status::text FROM workforce.time_entries WHERE id = %s", tid)[0][0] == "submitted"

    detail = await call(client, site, "GET", f"/attendance/panel/shifts/{start}")
    out = next(e for e in detail["events"] if e["kind"] == "out")
    fix = "/attendance/panel/corrections"
    move = {"action": "move", "event_id": out["id"], "occurred_at": back(day, 15).isoformat(), "reason": "odišiel skôr"}
    await call(client, site, "POST", fix, 422, json={**move, "reason": "x"})
    ids = [str(r[0]) for r in sql("SELECT id FROM workforce.time_entries WHERE employee_id = %s", w)]
    await call(client, site, "POST", "/time-entries/decide", json={"ids": ids, "approve": True})
    await call(client, site, "POST", fix, 409, json=move)  # schválené hodiny najprv vrátiť
    for i in ids:
        await call(client, site, "POST", f"/time-entries/{i}/reopen", 200)
    await call(client, site, "POST", fix, 201, json=move)
    assert sql(q, w) == [(a, "regular", D("5.50"), "submitted"), (b, "regular", D("2.00"), "submitted")]
    detail = await call(client, site, "GET", f"/attendance/panel/shifts/{start}")
    assert detail["corrected"] and [e["status"] for e in detail["events"] if e["kind"] == "out"] == ["valid", "void"]
    assert detail["corrections"][0]["reason"] == "odišiel skôr" and detail["corrections"][0]["author_name"]
    # Pôvodná udalosť sa nedá prepísať ani zmazať ani priamo v databáze.
    for stmt in ("UPDATE attendance.events SET occurred_at = now() WHERE id = %s", "DELETE FROM attendance.events WHERE id = %s"):
        with pytest.raises(psycopg.Error):
            sql(stmt, out["id"], fetch=False)

    # Zneplatnenie príchodu: ostane odchod bez príchodu a hodiny zmiznú; doplnenie ich vráti.
    await call(client, site, "POST", fix, 201, json={"action": "void", "event_id": start, "reason": "omyl"})
    assert {x["issue"] for x in await shifts(client, owner, oid)} == {"missing_in"} and sql(q, w) == []
    await call(
        client,
        site,
        "POST",
        fix,
        201,
        json={
            "action": "add",
            "employee_id": w,
            "project_id": a,
            "kind": "in",
            "occurred_at": back(day, 7).isoformat(),
            "reason": "doplnený príchod",
        },
    )
    assert sum(r[2] for r in sql(q, w)) == D("7.50")

    # Uzavretý mesiac opravu nepustí.
    sql(
        "INSERT INTO workforce.closed_periods (organization_id, month) VALUES (%s, date_trunc('month', %s::date))",
        oid,
        back(day, 7).date(),
        fetch=False,
    )
    await call(
        client, site, "POST", fix, 409, json={"action": "void", "event_id": (await shifts(client, owner, oid))[0]["id"], "reason": "omyl"}
    )


async def test_offline_wrong_pin_unknown_employee_and_missing_departure(client):
    owner, oid, a, b, w = await setup(client, 9100006)
    _, tab, _ = await pair(client, owner, oid, a)
    pin = await pin_for(client, owner, w)
    pub = (await tab.post("state", {}))["public_key"]
    bad = await tab.offline(w, "in", "9182" if pin != "9182" else "8291", back(2, 7), pub)
    assert await shifts(client, owner, oid) == []  # nepotvrdený záznam sa nepočíta
    rev = await call(client, owner, "GET", f"/organizations/{oid}/attendance/panel/review")
    assert [(r["id"], r["pin_status"], r["review_reason"]) for r in rev] == [(bad, "wrong", "pin")]
    await call(
        client, owner, "POST", "/attendance/panel/corrections", 201, json={"action": "confirm", "event_id": bad, "reason": "bol na stavbe"}
    )
    # Chýba odchod: nový príchod prejde, stará smena ostane na doplnenie.
    assert (await shifts(client, owner, oid))[0]["issue"] == "missing_out"
    assert (await tab.event(w, "in", pin))["missing_out"] == back(2, 7).date().isoformat()
    # Neznámy pracovník: záznam sa nestratí, uvidí ho vedúci.
    lost = await tab.offline(str(uuid4()), "in", "1111", back(1, 7), pub)
    issues = await call(client, owner, "GET", f"/organizations/{oid}/attendance/panel/sync-issues")
    assert [i["id"] for i in issues] == [lost]
    assert "1111" not in str(sql("SELECT payload FROM attendance.sync_issues"))
    await call(client, owner, "POST", f"/attendance/panel/sync-issues/{lost}/resolve", 204)
    # Hodiny tabletu idú o deň napred: rozdiel sa odčíta, budúcnosť nevznikne.
    fast = datetime.now(UTC) + timedelta(days=1)
    r = await tab.post(
        "events",
        {
            "id": str(uuid4()),
            "employee_id": w,
            "kind": "break_start",
            "offline": True,
            "occurred_at": (fast - timedelta(minutes=1)).isoformat(),
            "sent_at": fast.isoformat(),
        },
    )
    at = sql("SELECT occurred_at FROM attendance.events WHERE id = %s", r["event_id"])[0][0]
    assert timedelta(0) < datetime.now(UTC) - at < timedelta(minutes=3)


# ------------------------------------------------------------ fotografie
def jpeg(size=(640, 480)):
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, (90, 120, 160)).save(out, "JPEG", exif=b"Exif\x00\x00MM\x00*\x00\x00\x00\x08\x00\x00\x00\x00\x00\x00")
    return base64.b64encode(out.getvalue()).decode()


async def test_photos_policy_access_log_and_retention(client, s3):
    from app.routers.panel import delete_expired_photos

    owner, oid, a, _, w = await setup(client, 9100007)
    site = await invite_and_join(client, owner, oid, "site_manager", [a])
    foreman = await invite_and_join(client, owner, oid, "foreman", [a])
    _, tab, _ = await pair(client, owner, oid, a)
    pin = await pin_for(client, owner, w)
    conf = f"/organizations/{oid}/attendance/panel/settings"
    on = {
        "photo_enabled": True,
        "photo_retention_days": 30,
        "photo_purpose": "Overenie sporných príchodov",
        "photo_legal_basis": "Oprávnený záujem, test proporcionality",
    }
    await call(client, owner, "PUT", conf, 422, json={**on, "photo_purpose": None, "photo_confirm": True})
    await call(client, owner, "PUT", conf, 422, json=on)
    assert (await tab.event(w, "in", pin, photo="expected"))["photo"] is False  # vypnuté = nič sa neukladá
    await tab.event(w, "out", pin)
    saved = await call(client, owner, "PUT", conf, json={**on, "photo_confirm": True})
    assert saved["photo_confirmed_by_name"] == "Mária Majiteľ"
    ev = await tab.event(w, "in", pin, photo="expected")
    assert ev["photo"] is True
    await tab.post("photos", {"event_id": ev["event_id"], "image": base64.b64encode(b"<svg/>" * 50).decode()}, 422)
    await tab.post("photos", {"event_id": ev["event_id"], "image": jpeg()}, 204)
    size = len(s3.get_object(Bucket="acm-test", Key=f"org/{oid}/attendance/{ev['event_id']}")["Body"].read())
    await tab.post("photos", {"event_id": ev["event_id"], "image": jpeg((1000, 900))}, 204)  # nahradiť sa už nedá
    img = await call(client, site, "GET", f"/attendance/panel/photos/{ev['event_id']}")
    assert img.headers["content-type"] == "image/jpeg" and len(img.content) == size and b"Exif" not in img.content
    await call(client, foreman, "GET", f"/attendance/panel/photos/{ev['event_id']}", 404)
    assert len(await call(client, owner, "GET", f"/attendance/panel/photos/{ev['event_id']}/views")) == 1
    miss = await tab.event(w, "out", pin)  # kamera nefunguje, odchod sa zapíše
    assert sql("SELECT photo_status FROM attendance.events WHERE id = %s", miss["event_id"])[0][0] == "missing"
    sql("UPDATE attendance.photos SET delete_after = now() - interval '1 day' WHERE event_id = %s", ev["event_id"], fetch=False)
    await call(client, site, "GET", f"/attendance/panel/photos/{ev['event_id']}", 410)
    assert await delete_expired_photos() == 1
    assert "Contents" not in s3.list_objects_v2(Bucket="acm-test", Prefix=f"org/{oid}/attendance/")


# ------------------------------------------------------------ žiadosti, preloženie, report
async def test_leave_transfer_and_report(client):
    owner, oid, a, b, w = await setup(client, 9100008)
    site_b = await invite_and_join(client, owner, oid, "site_manager", [b])
    w2 = (await add_employee(client, owner, oid, "Jana", "Tesárová"))["id"]
    _, tab, _ = await pair(client, owner, oid, a)
    pin, pin2 = await pin_for(client, owner, w), await pin_for(client, owner, w2)
    year = date.today().year + 1
    mon = date(year, 3, 1)
    while mon.isoweekday() != 1:
        mon += timedelta(days=1)
    leave = {
        "action": "leave",
        "employee_id": w,
        "pin": pin,
        "id": str(uuid4()),
        "leave_type": "vacation",
        "date_from": str(mon),
        "date_to": str(mon + timedelta(days=6)),
        "note": "rodina",
    }
    assert (await tab.post("actions", {**leave, "pin": "0000" if pin != "0000" else "0001"}))["status"] == "wrong_pin"
    await tab.post("actions", leave)
    await tab.post("actions", leave)  # opakovanie nezdvojí
    await tab.post("actions", {**leave, "id": str(uuid4())}, 409)  # prekrytie
    await tab.post("actions", {**leave, "id": str(uuid4()), "date_to": str(date(year + 1, 1, 5))}, 422)
    mine = await tab.post("my", {"employee_id": w, "pin": pin})
    assert [(x["days"], x["status"]) for x in mine["leaves"]] == [(5, "pending")]
    other = await tab.post("my", {"employee_id": w2, "pin": pin2})
    assert other["leaves"] == [] and "Murár" not in json.dumps(other)
    # Doplnenie: žiadosť ostáva čakať, cudzia sa zodpovedať nedá.
    await call(client, owner, "POST", f"/leave-requests/{leave['id']}/question", json={"question": "Stihneš dokončiť strop?"})
    ans = {"action": "leave_answer", "id": leave["id"], "answer": "Áno, do piatku."}
    await tab.post("actions", {**ans, "employee_id": w2, "pin": pin2}, 404)
    await tab.post("actions", {**ans, "employee_id": w, "pin": pin})
    r = await call(client, owner, "GET", f"/organizations/{oid}/leave-requests", params={"scope": "approve"})
    assert (r[0]["question"], r[0]["answer"], r[0]["status"]) == ("Stihneš dokončiť strop?", "Áno, do piatku.", "pending")
    await call(client, owner, "POST", f"/leave-requests/{leave['id']}/decide", json={"approve": False, "reason": "termín stropu"})
    assert (await tab.post("my", {"employee_id": w, "pin": pin}))["leaves"][0]["rejection_reason"] == "termín stropu"
    await tab.post("actions", {"action": "leave_cancel", "id": leave["id"], "employee_id": w, "pin": pin}, 409)

    # Preloženie: rozhoduje cieľová stavba, dočasné sa samo vráti.
    today = date.today()
    base = f"/organizations/{oid}/attendance/panel"
    await call(
        client,
        owner,
        "POST",
        f"{base}/transfers",
        201,
        json={"employee_id": w, "to_project_id": a, "starts_on": str(today - timedelta(days=30))},
    )
    t = {
        "action": "transfer",
        "employee_id": w,
        "pin": pin,
        "id": str(uuid4()),
        "to_project_id": b,
        "starts_on": str(today),
        "ends_on": str(today + timedelta(days=4)),
    }
    await tab.post("actions", t)
    lst = await call(client, site_b, "GET", f"{base}/transfers")
    assert [(x["id"], x["can_decide"], x["from_tablet"]) for x in lst if x["status"] == "pending"] == [(t["id"], True, True)]
    await call(client, site_b, "POST", f"/attendance/panel/transfers/{t['id']}/decide", 422, json={"approve": False})
    await call(client, site_b, "POST", f"/attendance/panel/transfers/{t['id']}/decide", 204, json={"approve": True})
    rows = sql(
        "SELECT project_id::text, valid_from - current_date, valid_to - current_date FROM attendance.assignments"
        " WHERE employee_id = %s ORDER BY valid_from",
        w,
    )
    assert rows == [(a, -30, -1), (b, 0, 4), (a, 5, None)]

    await tab.event(w, "in", pin)
    await tab.event(w, "out", pin)
    for fmt, magic in (("pdf", b"%PDF"), ("xlsx", b"PK")):
        r = await call(client, owner, "GET", f"{base}/report", params={"month": today.strftime("%Y-%m"), "format": fmt})
        assert r.content.startswith(magic)
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames[:3] == ["Súhrn pracovníkov", "Hodiny podľa stavieb", "Smeny"]
    assert wb["Smeny"]["A4"].value == "Murár Peter"


async def test_daily_job_flags_forgotten_departure(client):
    from app.db import service_transaction

    owner, oid, a, _, w = await setup(client, 9100009)
    _, tab, _ = await pair(client, owner, oid, a)
    pin = await pin_for(client, owner, w)
    pub = (await tab.post("state", {}))["public_key"]
    await tab.offline(w, "in", pin, datetime.now(UTC) - timedelta(hours=15, minutes=59), pub)
    sid = (await shifts(client, owner, oid))[0]["id"]
    # Posun nastavenia simuluje uplynutie času.
    sql("UPDATE attendance.settings SET max_shift_hours = 10 WHERE organization_id = %s", oid, fetch=False)
    for _ in range(2):
        async with service_transaction() as conn:
            await conn.execute("SELECT attendance.run_daily()")
    assert (await shifts(client, owner, oid, attention=True))[0]["issue"] == "missing_out"
    assert sql("SELECT count(*) FROM core.inbox WHERE dedup_key LIKE %s", f"attendance_issue:{sid}%")[0][0] == 1


# ------------------------------------------------------------ zobrazenie PIN kódu
async def test_only_owner_reveals_pin(client):
    owner, oid, a, _, w = await setup(client, 9100010)
    hr = await invite_and_join(client, owner, oid, "hr")
    site = await invite_and_join(client, owner, oid, "site_manager", [a])
    stranger, *_ = await setup(client, 9100011)
    url = f"/employees/{w}/attendance-pin/reveal"
    await call(client, owner, "POST", url, 404)  # ešte nemá PIN
    pin = await pin_for(client, hr, w)
    assert (await call(client, owner, "POST", url))["pin"] == pin
    for who in (hr, site, stranger):
        await call(client, who, "POST", url, 403)
    rows = f"/organizations/{oid}/attendance/panel/pins"
    assert {r["can_reveal"] for r in await call(client, owner, "GET", rows)} == {True}
    assert {r["can_reveal"] for r in await call(client, hr, "GET", rows)} == {False}

    # vlastník vidí aj PIN, ktorý si pracovník zmenil na tablete; tablet ním overuje ďalej
    _, tab, _ = await pair(client, owner, oid, a)
    await tab.post("actions", {"action": "pin", "employee_id": w, "pin": pin, "new_pin": "739104"})
    assert (await call(client, owner, "POST", url))["pin"] == "739104"
    await tab.event(w, "in", "739104")

    # v databáze nie je čitateľný a audit PIN neobsahuje
    enc = sql("SELECT pin_enc FROM attendance.pins WHERE employee_id = %s", w)[0][0]
    assert b"739104" not in bytes(enc)
    log = sql(
        "SELECT actor_user_id, new_values::text FROM core.audit_logs WHERE table_name = 'pins' AND record_id = %s AND action = 'VIEW'", w
    )
    assert [r[0] for r in log] == [owner.id] * 2 and not any(pin in r[1] or "739104" in r[1] for r in log)

    # zablokovaný PIN odblokuje vydanie nového; PIN spred tejto zmeny sa zobraziť nedá
    for _ in range(5):
        await tab.post("my", {"employee_id": w, "pin": "5820"})
    new = await pin_for(client, owner, w)
    assert (await tab.post("my", {"employee_id": w, "pin": new}))["status"] == "ok"
    sql("UPDATE attendance.pins SET pin_enc = NULL WHERE employee_id = %s", w, fetch=False)
    await call(client, owner, "POST", url, 409)


# ------------------------------------------------------------ zoznam a mazanie fotografií
async def test_photo_list_and_manual_delete(client, s3, monkeypatch):
    from app import storage

    owner, oid, a, b, w = await setup(client, 9100012)
    hr = await invite_and_join(client, owner, oid, "hr")
    site = await invite_and_join(client, owner, oid, "site_manager", [a])
    foreman = await invite_and_join(client, owner, oid, "foreman", [a])
    stranger, other, *_ = await setup(client, 9100013)
    conf = f"/organizations/{oid}/attendance/panel/settings"
    assert (await call(client, owner, "GET", conf))["photo_retention_days"] == 90
    on = {
        "photo_enabled": True,
        "photo_purpose": "Overenie sporných príchodov",
        "photo_legal_basis": "Oprávnený záujem firmy",
        "photo_confirm": True,
    }
    assert (await call(client, owner, "PUT", conf, json=on))["photo_retention_days"] == 90
    pin = await pin_for(client, owner, w)
    _, ta, _ = await pair(client, owner, oid, a)
    _, tb, _ = await pair(client, owner, oid, b, "Tablet B")
    ids = []
    for tab in (ta, tb):
        for kind in ("in", "out"):
            ev = await tab.event(w, kind, pin, photo="expected", force=True)
            await tab.post("photos", {"event_id": ev["event_id"], "image": jpeg()}, 204)
            ids.append(ev["event_id"])

    url = f"/organizations/{oid}/attendance/panel/photos"
    full = await call(client, owner, "GET", url)
    assert full["total"] == 4 and {r["event_id"] for r in full["items"]} == set(ids) and full["can_delete"] and full["retention_days"] == 90
    assert full["total_bytes"] == sum(r["size_bytes"] for r in full["items"])
    age = "round(extract(epoch FROM delete_after - stored_at) / 86400)"
    kept = sql(f"SELECT DISTINCT {age} FROM attendance.photos WHERE organization_id = %s", oid)
    assert [int(r[0]) for r in kept] == [90]
    part = await call(client, site, "GET", url)  # iba svoja stavba a bez mazania
    assert {r["event_id"] for r in part["items"]} == set(ids[:2]) and part["can_delete"] is False
    assert (await call(client, foreman, "GET", url))["total"] == 0
    await call(client, stranger, "GET", url, 404)
    page = await call(client, owner, "GET", url, params={"limit": 1, "offset": 1, "project_id": b})
    assert page["total"] == 2 and len(page["items"]) == 1
    assert (await call(client, owner, "GET", url, params={"date_to": "2020-01-01"}))["total"] == 0

    rm = f"{url}/delete"
    await call(client, site, "POST", rm, 403, json={"event_ids": ids[:1]})
    await call(client, stranger, "POST", rm, 404, json={"event_ids": ids[:1]})
    gone = await call(client, stranger, "POST", f"/organizations/{other}/attendance/panel/photos/delete", json={"event_ids": ids})
    assert gone == {"deleted": 0, "failed": 0}  # fotky inej firmy sa nedotkne
    await call(client, owner, "POST", rm, 422, json={"event_ids": []})

    # úložisko pri jednej fotke zlyhá: tá ostane v zozname, ostatné sa zmažú
    real = storage.delete_object
    monkeypatch.setattr(storage, "delete_object", lambda k: False if k.endswith(ids[1]) else real(k))
    assert await call(client, hr, "POST", rm, json={"event_ids": ids[:3]}) == {"deleted": 2, "failed": 1}
    monkeypatch.undo()
    assert {r["event_id"] for r in (await call(client, owner, "GET", url))["items"]} == {ids[1], ids[3]}
    files = {o["Key"].rsplit("/", 1)[1] for o in s3.list_objects_v2(Bucket="acm-test", Prefix=f"org/{oid}/attendance/")["Contents"]}
    assert files == {ids[1], ids[3]}
    await call(client, owner, "GET", f"/attendance/panel/photos/{ids[0]}", 410)
    assert await call(client, owner, "POST", rm, json={"event_ids": ids}) == {"deleted": 2, "failed": 0}

    # dochádzka ostáva, zmazanie je v audite aj s tým, kto ho urobil
    left = sql("SELECT count(*), min(status), min(photo_status) FROM attendance.events WHERE employee_id = %s", w)
    assert left == [(4, "valid", "deleted")]
    log = sql(
        "SELECT actor_user_id, count(*) FROM core.audit_logs WHERE table_name = 'photos' AND table_schema = 'attendance'"
        " AND action = 'DELETE' AND organization_id = %s GROUP BY 1",
        oid,
    )
    assert dict(log) == {hr.id: 2, owner.id: 2}


# ------------------------------------------------------------ zoznam, export a posielanie PIN kódov
async def test_pin_list_export_and_sharing(client):
    from urllib.parse import unquote

    from openpyxl import load_workbook

    owner, oid, a, _, w = await setup(client, 9100014)
    hr = await invite_and_join(client, owner, oid, "hr")
    site = await invite_and_join(client, owner, oid, "site_manager", [a])
    stranger, *_ = await setup(client, 9100015)
    second = (await add_employee(client, owner, oid, "Žofia", "Ťažká"))["id"]
    base = f"/organizations/{oid}/attendance/panel/pins"
    first = await pin_for(client, owner, w)
    assert await call(client, hr, "POST", f"{base}/issue-missing") == {"issued": 1}  # doterajší PIN ostáva
    assert await call(client, owner, "POST", f"{base}/issue-missing") == {"issued": 0}
    codes = {r["employee_id"]: r["pin"] for r in await call(client, owner, "POST", f"{base}/reveal")}
    assert codes[w] == first and len(codes[second]) == 4

    share = f"/employees/{second}/attendance-pin/share"
    sms = {"channel": "sms", "to": "0905 123 456"}
    for who, code in ((hr, 403), (site, 403), (stranger, 404)):
        await call(client, who, "POST", f"{base}/reveal", code)
        await call(client, who, "POST", f"{base}/export", code)
        await call(client, who, "POST", share, 403, json=sms)
    await call(client, owner, "POST", share, 422, json={**sms, "to": "12 34 5"})
    await call(client, owner, "POST", share, 422, json={"channel": "email", "to": "bez-zavinaca"})

    out = await call(client, owner, "POST", share, json=sms)
    assert out["to"] == "+421905123456" and codes[second] in out["text"] and out["qr"].startswith("data:image/svg+xml")
    assert out["text"].isascii() and len(out["text"]) <= 160 and unquote(out["link"]) == f"sms:+421905123456?&body={out['text']}"
    row = {r["employee_id"]: r for r in await call(client, owner, "GET", base)}[second]
    assert (row["phone"], row["shared_via"]) == ("+421905123456", "sms")  # nový kontakt je v karte zamestnanca
    assert {r["phone"] for r in await call(client, hr, "GET", base)} == {None}
    mail = await call(client, owner, "POST", share, json={"channel": "email", "to": "zofia@example.test"})
    assert mail["link"].startswith("mailto:zofia@example.test?subject=") and codes[second] in unquote(mail["link"]) and mail["qr"] is None
    row = {r["employee_id"]: r for r in await call(client, owner, "GET", base)}[second]
    assert (row["phone"], row["email"], row["shared_via"]) == ("+421905123456", "zofia@example.test", "email")
    await pin_for(client, hr, second)  # nový PIN zruší značku o poslaní
    assert {r["employee_id"]: r for r in await call(client, owner, "GET", base)}[second]["shared_at"] is None

    r = await call(client, owner, "POST", f"{base}/export", params={"format": "xlsx"})
    cells = [[c.value for c in line] for line in load_workbook(io.BytesIO(r.content)).active.iter_rows(min_row=4)]
    assert [first] == [c[2] for c in cells if c[2] == first] and len(cells) == 2
    r = await call(client, owner, "POST", f"{base}/export")
    assert r.content.startswith(b"%PDF") and "no-store" in r.headers["cache-control"]
    log = sql("SELECT action, new_values::text FROM core.audit_logs WHERE table_name = 'pins' AND organization_id = %s", oid)
    assert sum(x[0] == "EXPORT" for x in log) == 4 and not any(p in x[1] for x in log for p in codes.values())


async def test_phone_formats():
    from fastapi import HTTPException

    from app.pin_share import phone_e164

    for v in ("0905 123 456", "+421 905 123 456", "00421905123456", "905123456", "0905/123-456"):
        assert phone_e164(v) == "+421905123456"
    assert phone_e164("+420 601 123 456") == "+420601123456"
    for v in ("123", "+0905123456", "+42190512345678901"):
        with pytest.raises(HTTPException):
            phone_e164(v)


async def test_panel_logo(client):
    """Tablet dostane logo svojej firmy; obrázok iba raz, kým sa logo nezmení. Bez spárovania nič."""
    from .test_org_logo import image, put_logo

    owner, oid, a, _, _ = await setup(client, 9100090)
    _, tab, _ = await pair(client, owner, oid, a)
    assert await tab.post("logo", {}) == {"version": None}
    assert (await put_logo(client, owner, oid, image("PNG", (60, 30)))).status_code == 200
    first = await tab.post("logo", {})
    assert first["version"] and base64.b64decode(first["image"]) and first["animation"]
    assert (await tab.post("logo", {"known": first["version"]}))["image"] is None
    r = await client.post(f"{API}/panel/logo", headers={"Authorization": "Bearer nespravny"}, json={})
    assert r.status_code in (401, 403)
