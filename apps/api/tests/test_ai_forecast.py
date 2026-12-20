"""AI predikcia oneskorenia a prekročenia nákladov: presné hodnoty modelu (ručne prepočítané) a celý tok cez API s oprávneniami.
K tomu cenové podklady podľa kódu z nahraného rozpočtu."""
from datetime import date, timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest

from app.routers.ai_forecast import forecast_cost, forecast_schedule

from .conftest import Actor, unique_email
from .test_budget_controlling import add_cost, approve, make_budget
from .test_core_flows import API, invite_and_join, new_project, register
from .test_procurement import L, act, order, supplier
from .test_schedule import act as activity
from .test_schedule import dep, find, patch

T = date(2026, 12, 20)


def A(name, start, end, progress=0, status="in_progress", actual_start=None, **extra):  # noqa: N802
    return {"id": uuid4(), "code": None, "name": name, "start_date": start, "end_date": end, "progress_pct": D(progress),
            "status": status, "budget_code": None, "baseline_end": None, "actual_start": actual_start, "actual_end": None, **extra}


def test_schedule_model_exact():
    a = A("Hrubá stavba", date(2026, 12, 1), date(2026, 12, 20), 50, actual_start=date(2026, 12, 1))   # 2,5 %/deň → +20 dní
    b = A("Strecha", date(2026, 12, 21), date(2026, 12, 30), 0, "new")                                  # čaká na hrubú stavbu
    c = A("Prípojky", date(2026, 12, 10), date(2026, 12, 19), 0, "new")                                 # mala začať pred 10 dňami
    f = forecast_schedule([a, b, c], [{"predecessor_id": a["id"], "successor_id": b["id"], "lag_days": 0}], T, date(2026, 12, 31))
    assert f.planned_finish == date(2026, 12, 30) and f.projected_finish == date(2027, 1, 19)
    assert f.delay_days == 20 and f.delay_vs_contract_days == 19 and f.risk == "high"
    assert f.spi == D("0.33") and f.confidence == "high"                         # 1000 / 3000; postup známy pri 20 z 30 dní
    slips = {d.name: (d.slip_days, d.reason) for d in f.drivers}
    assert slips["Hrubá stavba"] == (20, "postup 50 % namiesto plánovaných 100 %")
    assert slips["Strecha"][0] == 20 and slips["Prípojky"] == (10, "nezačatá, mala začať pred 10 dňami")
    assert f.drivers[0].critical is True

    on_time = forecast_schedule([A("Výkop", date(2026, 12, 11), date(2026, 12, 30), 50, actual_start=date(2026, 12, 11))], [], T, None)
    assert on_time.delay_days == 0 and on_time.risk == "low" and on_time.drivers == []
    assert forecast_schedule([], [], T, None).available is False


def test_cost_model_exact():
    ind = {"approved_budget_id": uuid4(), "currency": "EUR", "planned_cost": D("10000"), "actual_cost": D("6500"),
           "unbudgeted_cost": D("500"),
           "contract_value": D("11000"), "items": [
               {"code": "01", "name": "Zemné práce", "in_budget": True, "planned_cost": "4000", "actual_cost": "3000"},
               {"code": "02", "name": "Betón", "in_budget": True, "planned_cost": "6000", "actual_cost": "3000"},
               {"code": "99", "name": None, "in_budget": False, "planned_cost": "0", "actual_cost": "500"}]}
    f = forecast_cost(ind, {"02": D("4000")}, {"01": D("50")}, D("100"))
    d = {x.code: x for x in f.drivers}
    assert d["01"].method == "progress" and d["01"].forecast_cost == D("6000.00") and d["01"].overrun == D("2000.00")   # 3000 ÷ 50 %
    assert d["02"].method == "commitments" and d["02"].forecast_cost == D("7000.00")                                  # 3000 + 4000
    assert f.forecast_cost == D("13600.00") and f.overrun == D("3600.00") and f.overrun_pct == D("36.0")
    assert f.forecast_margin == D("-2600.00") and f.risk == "high" and f.cpi == D("0.67")
    assert f.progress_coverage_pct == D("40.0") and f.confidence == "medium"
    assert forecast_cost({"approved_budget_id": None, "currency": "EUR", "actual_cost": D(0)}, {}, {}, D(0)).available is False


@pytest.mark.asyncio
async def test_forecast_api_permissions_and_code_price_hints(client):
    owner = Actor(unique_email("fc-owner"))
    org = await register(client, owner, 8900201)
    oid = org["id"]
    today = date.today()
    p = await new_project(client, owner, oid, "FC-1", contract_value="20000", end_date=str(today + timedelta(days=15)))
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    sub = await invite_and_join(client, owner, oid, "subcontractor", [p["id"]])
    outsider = Actor(unique_email("fc-out"))
    await register(client, outsider, 8900202, "Iná s.r.o.")

    s = await activity(client, owner, p["id"], "Základy", str(today - timedelta(days=9)), str(today), budget_code="271")
    s = await activity(client, owner, p["id"], "Murivo", str(today + timedelta(days=1)), str(today + timedelta(days=10)), budget_code="311")
    s = await dep(client, owner, p["id"], find(s, "Základy")["id"], find(s, "Murivo")["id"])
    s = await patch(client, owner, s, "Základy", progress_pct="50", actual_start=str(today - timedelta(days=9)))
    b = await make_budget(client, owner, p["id"])
    for code, name, cost in (("271", "Základové pásy z betónu C25/30", "800"), ("311", "Murivo z tvárnic hr. 300 mm", "500")):
        r = await client.post(f"{API}/budgets/{b['id']}/items", headers=owner.headers, json={
            "code": code, "name": name, "unit": "m3", "quantity": "10", "unit_cost": cost, "unit_price": "0", "cost_type": "material"})
        assert r.status_code == 201, r.text
    await approve(client, owner, b["id"])
    await add_cost(client, owner, p["id"], "6000", "material", code="271")

    r = await client.get(f"{API}/projects/{p['id']}/ai-forecast", headers=owner.headers)
    assert r.status_code == 200, r.text
    f = r.json()
    # Základy: 50 % za 10 dní → ešte 10 dní; Murivo sa posunie o 10 dní
    assert f["schedule"]["delay_days"] == 10 and f["schedule"]["projected_finish"] == str(today + timedelta(days=20))
    assert f["schedule"]["delay_vs_contract_days"] == 5 and f["schedule"]["risk"] == "medium"
    # 271: 6000 ÷ 50 % = 12000 (plán 8000); 311: plán 5000 → prognóza 17000
    assert f["cost"]["forecast_cost"] == "17000.00" and f["cost"]["overrun"] == "4000.00" and f["cost"]["forecast_margin"] == "3000.00"
    assert f["cost"]["drivers"][0]["code"] == "271" and f["cost"]["drivers"][0]["method"] == "progress"
    assert len(f["method"]) == 2 and "nie záväzný" in f["note"]

    # stavbyvedúci vidí predikciu; subdodávateľ nanajvýš termín (bez ekonomiky); cudzia firma nič
    assert (await client.get(f"{API}/projects/{p['id']}/ai-forecast", headers=site.headers)).status_code == 200
    r = await client.get(f"{API}/projects/{p['id']}/ai-forecast", headers=sub.headers)   # harmonogram áno, ekonomiku nie
    if r.status_code == 200:
        assert r.json()["cost"]["available"] is False and r.json()["cost"]["forecast_cost"] is None
    else:
        assert r.status_code in (403, 404)
    assert (await client.get(f"{API}/projects/{p['id']}/ai-forecast", headers=outsider.headers)).status_code == 404

    # cenové podklady podľa kódu z nahraného rozpočtu: iná stavba, iný názov, rovnaký kód → zhoda
    p2 = await new_project(client, owner, oid, "FC-2")
    sup = await supplier(client, owner, oid, name="Betonáreň s.r.o.")
    po = await order(client, site, p["id"], sup["id"], [L("Betón do pásov", "10", "95", unit="m3", budget_code="271"),
                                                      L("Základové pásy z betónu C25/30", "1", "300", unit="m3")])
    await act(client, site, po["id"], "submit")
    await act(client, owner, po["id"], "decide", approve=True)
    b2 = await make_budget(client, owner, p2["id"])
    r = await client.post(f"{API}/budgets/{b2['id']}/items", headers=owner.headers, json={
        "code": "271", "name": "Základové pásy z betónu C25/30", "unit": "m³", "quantity": "5", "unit_cost": "100", "unit_price": "0",
        "cost_type": "material"})
    assert r.status_code == 201, r.text
    h = (await client.get(f"{API}/budgets/{b2['id']}/ai-price-hints", headers=owner.headers)).json()["items"][0]
    assert h["matched_by"] == "code" and {s["match"] for s in h["sources"]} == {"code"}
    # kód má prednosť pred podobným názvom (300 € s rovnakým názvom sa nepoužije); 800 z rozpočtu FC-1, 95 z objednávky
    assert sorted(s["unit_price"] for s in h["sources"]) == ["800.0000", "95.0000"] and h["median"] == "447.50"
