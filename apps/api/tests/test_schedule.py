"""Harmonogram: metóda kritickej cesty (presné dátumy), závislosti bez cyklov, posun, základný plán, plnenie, roly a izolácia."""
from datetime import date
from decimal import Decimal as D
from uuid import uuid4

import psycopg
import pytest

from app.schedule_calc import Act, Dep, compute

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

d = date.fromisoformat


def test_critical_path_exact_dates():
    a, b, c, x = uuid4(), uuid4(), uuid4(), uuid4()
    acts = [Act(a, d("2027-03-01"), 5), Act(b, d("2027-03-01"), 3), Act(c, d("2027-03-01"), 8), Act(x, d("2027-03-01"), 2)]
    deps = [Dep(a, b, 0), Dep(b, x, 2), Dep(c, x, 0)]
    res, start, finish = compute(acts, deps)
    assert (start, finish) == (d("2027-03-01"), d("2027-03-12"))
    # B môže začať až po A (6. 3.), D až po B + 2 dni posun (11. 3.).
    assert (res[b].early_start, res[b].early_finish, res[b].conflict) == (d("2027-03-06"), d("2027-03-08"), True)
    assert (res[x].early_start, res[x].early_finish) == (d("2027-03-11"), d("2027-03-12"))
    assert [res[i].total_float for i in (a, b, c, x)] == [0, 0, 2, 0]
    assert [res[i].critical for i in (a, b, c, x)] == [True, True, False, True]
    assert (res[c].late_start, res[c].late_finish) == (d("2027-03-03"), d("2027-03-10"))
    assert res[a].conflict is False and res[c].conflict is False
    # Záporný posun = prekrytie; cyklus výpočet odmietne.
    res2, _, _ = compute(acts[:2], [Dep(a, b, -2)])
    assert res2[b].early_start == d("2027-03-04")
    with pytest.raises(ValueError):
        compute(acts[:2], [Dep(a, b, 0), Dep(b, a, 0)])
    assert compute([], []) == ({}, None, None)


async def act(client, actor, project_id, name, start, end, expect=201, **extra):
    r = await client.post(f"{API}/projects/{project_id}/schedule/activities", headers=actor.headers,
                          json={"name": name, "start_date": start, "end_date": end, **extra})
    assert r.status_code == expect, r.text
    return r.json()


def find(schedule, name):
    return next(a for a in schedule["activities"] if a["name"] == name)


async def dep(client, actor, project_id, pred, succ, lag=0, expect=201):
    r = await client.post(f"{API}/projects/{project_id}/schedule/dependencies", headers=actor.headers,
                          json={"predecessor_id": pred, "successor_id": succ, "lag_days": lag})
    assert r.status_code == expect, r.text
    return r.json()


async def patch(client, actor, schedule, name, expect=200, **changes):
    a = find(schedule, name)
    r = await client.patch(f"{API}/schedule-activities/{a['id']}", headers=actor.headers, json={**changes, "version": a["version"]})
    assert r.status_code == expect, r.text
    return r.json() if expect == 200 else schedule


async def get(client, actor, project_id, expect=200):
    r = await client.get(f"{API}/projects/{project_id}/schedule", headers=actor.headers)
    assert r.status_code == expect, r.text
    return r.json()


@pytest.mark.asyncio
async def test_schedule_flow_roles_and_isolation(client):
    owner = Actor(unique_email("sc-owner"))
    org = await register(client, owner, 8300001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "H-001")
    other_p = await new_project(client, owner, oid, "H-002")
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])

    r = await client.post(f"{API}/projects/{p['id']}/schedule/phases", headers=site.headers, json={"name": "Hrubá stavba"})
    assert r.status_code == 201
    phase = r.json()
    await act(client, site, p["id"], "Výkopy", "2027-03-01", "2027-03-05", phase_id=phase["id"], code="01", planned_hours="80")
    await act(client, site, p["id"], "Základy", "2027-03-01", "2027-03-03", phase_id=phase["id"], code="02")
    await act(client, site, p["id"], "Prípojky", "2027-03-01", "2027-03-08", code="03")
    s = await act(client, site, p["id"], "Hrubá stavba hotová", "2027-03-01", "2027-03-01", is_milestone=True,
                  responsible_id=str(foreman.id))
    await act(client, site, p["id"], "Zlé", "2027-03-05", "2027-03-01", expect=422)
    await act(client, site, p["id"], "Míľnik", "2027-03-01", "2027-03-02", is_milestone=True, expect=422)
    ids = {a["name"]: a["id"] for a in s["activities"]}
    await dep(client, site, p["id"], ids["Výkopy"], ids["Základy"])
    await dep(client, site, p["id"], ids["Základy"], ids["Hrubá stavba hotová"], lag=2)
    s = await dep(client, site, p["id"], ids["Prípojky"], ids["Hrubá stavba hotová"])
    # Cyklus, duplicita, samoslučka a činnosť z inej stavby sú odmietnuté.
    await dep(client, site, p["id"], ids["Hrubá stavba hotová"], ids["Výkopy"], expect=422)
    await dep(client, site, p["id"], ids["Výkopy"], ids["Základy"], expect=409)
    await dep(client, site, p["id"], ids["Výkopy"], ids["Výkopy"], expect=422)
    foreign = await act(client, owner, other_p["id"], "Iná", "2027-03-01", "2027-03-02")
    await dep(client, owner, p["id"], ids["Výkopy"], foreign["activities"][0]["id"], expect=422)

    assert (s["project_start"], s["project_finish"]) == ("2027-03-01", "2027-03-11")
    assert s["conflicts"] == 2
    assert [x for x in s["critical_path"]] == [ids["Výkopy"], ids["Základy"], ids["Hrubá stavba hotová"]]
    assert find(s, "Prípojky")["total_float"] == 2 and find(s, "Základy")["early_start"] == "2027-03-06"

    # Posun termínov vyrieši konflikty a zachová trvanie.
    r = await client.post(f"{API}/projects/{p['id']}/schedule/reschedule", headers=site.headers)
    s = r.json()
    assert s["conflicts"] == 0
    assert (find(s, "Základy")["start_date"], find(s, "Základy")["end_date"]) == ("2027-03-06", "2027-03-08")
    assert find(s, "Hrubá stavba hotová")["start_date"] == "2027-03-11"

    # Základný plán a oneskorenie po zmene termínu.
    s = (await client.post(f"{API}/projects/{p['id']}/schedule/baseline", headers=site.headers)).json()
    assert find(s, "Výkopy")["baseline_end"] == "2027-03-05" and find(s, "Výkopy")["delay_days"] == 0
    s = await patch(client, site, s, "Výkopy", end_date="2027-03-07")
    assert find(s, "Výkopy")["delay_days"] == 2 and s["conflicts"] == 2  # Základy aj míľnik

    # Plnenie: vážený priemer podľa trvania; 100 % presunie činnosť na kontrolu.
    s = await patch(client, site, s, "Výkopy", progress_pct="50")     # 7 dní × 50 %
    s = await patch(client, site, s, "Prípojky", status="done")      # 8 dní × 100 %
    assert find(s, "Prípojky")["progress_pct"] == "100.00" and find(s, "Prípojky")["actual_end"] == str(date.today())
    # (7×50 + 3×0 + 8×100 + 1×0) / 19 = 60,526… -> 60,53
    assert D(s["progress_pct"]) == D("60.53")
    s = await patch(client, site, s, "Základy", progress_pct="100")
    assert find(s, "Základy")["status"] == "review"

    # Zodpovedná osoba (majster) mení iba plnenie a stav svojej činnosti; schváliť nesmie.
    fs = await get(client, foreman, p["id"])
    assert find(fs, "Hrubá stavba hotová")["can_edit"] and not find(fs, "Výkopy")["can_edit"]
    fs = await patch(client, foreman, fs, "Hrubá stavba hotová", status="in_progress")
    assert find(fs, "Hrubá stavba hotová")["actual_start"] is not None
    await patch(client, foreman, fs, "Hrubá stavba hotová", start_date="2027-04-01", expect=403)
    await patch(client, foreman, fs, "Výkopy", progress_pct="60", expect=403)
    fs = await patch(client, foreman, fs, "Hrubá stavba hotová", status="done")
    await patch(client, foreman, fs, "Hrubá stavba hotová", status="approved", expect=403)
    await act(client, foreman, p["id"], "Cudzia", "2027-03-01", "2027-03-01", expect=403)
    # Schváliť môže vedenie, a iba dokončenú činnosť.
    s = await get(client, site, p["id"])
    s = await patch(client, site, s, "Hrubá stavba hotová", status="approved")
    await patch(client, site, s, "Výkopy", status="approved", expect=422)

    # Úloha priradená k činnosti; činnosť z inej stavby nie.
    r = await client.post(f"{API}/projects/{p['id']}/tasks", headers=site.headers,
                          json={"title": "Objednať betón", "activity_id": ids["Základy"]})
    assert r.status_code == 201 and r.json()["activity_id"] == ids["Základy"]
    r = await client.post(f"{API}/projects/{p['id']}/tasks", headers=site.headers,
                          json={"title": "Zlá väzba", "activity_id": foreign["activities"][0]["id"]})
    assert r.status_code == 422
    assert find(await get(client, site, p["id"]), "Základy")["open_tasks"] == 1

    # Zamestnanec vidí harmonogram pridelenej stavby, nič nemení; nepridelený stavbyvedúci a cudzia firma nevidia.
    ws = await get(client, worker, p["id"])
    assert len(ws["activities"]) == 4 and ws["can_manage"] is False
    await patch(client, worker, ws, "Výkopy", progress_pct="1", expect=403)
    await get(client, site, other_p["id"], expect=404)
    stranger = Actor(unique_email("sc-str"))
    await register(client, stranger, 8300002)
    await get(client, stranger, p["id"], expect=404)
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{stranger.id}"}}',))
        assert conn.execute("SELECT count(*) FROM schedule.activities").fetchone()[0] == 0
        cur = conn.execute("UPDATE schedule.activities SET progress_pct = 1 WHERE id = %s", (ids["Výkopy"],))
        assert cur.rowcount == 0

    # Etapu s činnosťami nemožno zmazať; zmazanie činnosti zmaže aj jej závislosti.
    assert (await client.delete(f"{API}/schedule-phases/{phase['id']}", headers=site.headers)).status_code == 409
    s = (await client.delete(f"{API}/schedule-activities/{ids['Prípojky']}", headers=site.headers)).json()
    assert len(s["dependencies"]) == 2
