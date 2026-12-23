"""Etapa 45: včasné upozornenia (dodávky, nedostatky, výkres, harmonogram, rozpočet, čakajúce schválenia) a ranný súhrn."""

from datetime import timedelta

import psycopg

from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_outbound import TODAY, db, inbox
from .test_procurement import L, act, order, supplier
from .test_quality import issue
from .test_schedule import act as activity


def alerts(day=TODAY):
    db("SELECT outbound.run_alerts(%s)", [day], role="service_role")


async def setup(client, tag, ico):
    owner = Actor(unique_email(f"al-{tag}"))
    oid = (await register(client, owner, ico))["id"]
    pid = (await new_project(client, owner, oid, f"AL-{tag}"))["id"]
    pm = await invite_and_join(client, owner, oid, "project_manager", [pid])
    worker = await invite_and_join(client, owner, oid, "employee", [pid])
    return owner, oid, pid, pm, worker


async def test_late_delivery_and_waiting_approval(client):
    owner, oid, pid, pm, worker = await setup(client, "ord", 9420001)
    s = await supplier(client, owner, oid)
    po = await order(client, pm, pid, s["id"], [L("Tehly", "10", "2")], delivery_date=str(TODAY + timedelta(days=3)))
    await act(client, pm, po["id"], "submit")

    alerts(TODAY + timedelta(days=1))
    assert inbox(owner, "approval_waiting") == []
    alerts(TODAY + timedelta(days=3))
    alerts(TODAY + timedelta(days=3))
    assert inbox(owner, "approval_waiting") == ["Viac ako 2 dni čaká na schválenie: 1"]
    assert inbox(worker, "approval_waiting") == [] and inbox(pm, "approval_waiting") == []  # vlastnú objednávku neschvaľuje

    await act(client, owner, po["id"], "decide", approve=True)
    alerts(TODAY + timedelta(days=3))
    assert inbox(pm, "order_late") == []
    for d in (4, 5, 10):
        alerts(TODAY + timedelta(days=d))
    assert len(inbox(pm, "order_late")) == 1 and inbox(pm, "order_late")[0].startswith("Mešká dodávka: ")
    alerts(TODAY + timedelta(days=11))
    assert len(inbox(pm, "order_late")) == 2  # po týždni znova
    assert inbox(worker, "order_late") == []


async def test_quality_schedule_budget_drawing(client):
    owner, oid, pid, pm, worker = await setup(client, "prj", 9420002)
    i = await issue(client, owner, pid, responsible_user_id=str(pm.id), due_date=str(TODAY))
    alerts(TODAY)
    assert inbox(pm, "quality_overdue") == []
    alerts(TODAY + timedelta(days=1))
    assert len(inbox(pm, "quality_overdue")) == 1 and len(inbox(owner, "quality_overdue")) == 1 and inbox(worker, "quality_overdue") == []
    r = await client.post(f"{API}/issues/{i['id']}/resolve", headers=pm.headers, json={"version": i["version"], "note": "Hotovo"})
    assert r.status_code == 200, r.text
    assert inbox(owner, "quality_resolved") == ["Na overenie: Chýbajúce krytie výstuže"] and inbox(pm, "quality_resolved") == []

    db("UPDATE projects.projects SET status = 'in_progress' WHERE id = %s", [pid])
    for n in range(7):
        await activity(client, owner, pid, f"Činnosť {n}", str(TODAY), str(TODAY))
    mine = await activity(client, owner, pid, "Moja", str(TODAY), str(TODAY), responsible_id=str(worker.id))
    alerts(TODAY + timedelta(days=1))
    assert inbox(owner, "schedule_late")[0].endswith("(8)") and inbox(worker, "schedule_late")[0].endswith("(1)"), mine
    body = db("SELECT body FROM core.inbox WHERE user_id = %s AND kind = 'schedule_late'", [owner.id])[0][0]
    assert body.count("mala skončiť") == 5 and "a ďalšie: 3" in body

    b = db(
        "INSERT INTO budgets.budgets (organization_id, project_id, version_no, name) VALUES (%s, %s, 1, 'R') RETURNING id", [oid, pid]
    )[0][0]
    db(
        "INSERT INTO budgets.budget_items (organization_id, project_id, budget_id, code, name, unit, quantity, unit_cost)"
        " VALUES (%s, %s, %s, 'A', 'Práca', 'ks', 1, 1000)",
        [oid, pid, b],
    )
    with psycopg.connect(TEST_DSN) as c:
        c.execute("ALTER TABLE budgets.budgets DISABLE TRIGGER USER")
        c.execute("UPDATE budgets.budgets SET status = 'approved', approved_at = now() WHERE id = %s", [b])
        c.execute("ALTER TABLE budgets.budgets ENABLE TRIGGER USER")

    def cost(amount):
        db(
            "INSERT INTO controlling.cost_entries (organization_id, project_id, entry_date, cost_type, amount, description)"
            " VALUES (%s, %s, %s, 'material', %s, 'x')",
            [oid, pid, TODAY, amount],
        )

    cost(799)
    alerts()
    assert inbox(owner, "budget_alert") == []
    cost(1)
    alerts()
    alerts()
    assert len(inbox(owner, "budget_alert")) == 1 and "(80 %)" in inbox(owner, "budget_alert")[0]
    cost(300)
    alerts()
    assert "vyčerpaný" in inbox(owner, "budget_alert")[1] and inbox(worker, "budget_alert") == []

    d = db(
        "INSERT INTO documents.documents (organization_id, project_id, title, category) VALUES (%s, %s, 'Pôdorys 1. NP', 'drawing') RETURNING id",  # noqa: E501
        [oid, pid],
    )[0][0]
    for v in (1, 2):
        with psycopg.connect(TEST_DSN) as c:
            c.execute("SELECT set_config('app.document_finalize', 'on', true)")
            c.execute("UPDATE documents.documents SET current_version_no = %s WHERE id = %s", [v, d])
    assert inbox(pm, "drawing_version") == ["Nová verzia výkresu: Pôdorys 1. NP"]  # prvá verzia neupozorňuje


async def test_digest(client):
    owner, oid, _, pm, worker = await setup(client, "dig", 9420003)
    url = f"{API}/organizations/{oid}/notification-prefs"
    prefs = (await client.get(url, headers=pm.headers)).json()
    assert prefs["daily_digest"] is True
    assert (await client.put(url, headers=pm.headers, json={**prefs, "daily_digest": False})).json()["daily_digest"] is False

    with psycopg.connect(TEST_DSN) as c:
        for who, n in ((owner, 3), (pm, 2), (worker, 1)):
            for k in range(n):
                c.execute(
                    "SELECT core.enqueue_email(%s, %s, 'task_due', %s, 'Stavba X.', '/approvals', %s)",
                    [oid, who.id, f"Úloha {k}", f"dg-{who.id}-{k}"],
                )
        assert c.execute("SELECT outbound.make_digest()").fetchone()[0] == 1

    def mails(who):
        return db(
            "SELECT kind, status, body FROM core.email_outbox WHERE user_id = %s AND (kind = 'daily_digest' OR kind = 'task_due') ORDER BY kind",  # noqa: E501
            [who.id],
        )

    m = mails(owner)
    assert [x[:2] for x in m] == [("daily_digest", "pending")] + [("task_due", "skipped")] * 3
    assert m[0][2].count("• Úloha") == 3
    assert [x[1] for x in mails(pm)] == ["pending"] * 2 and [x[1] for x in mails(worker)] == ["pending"]
    assert len(inbox(owner, "task_due")) == 3 and inbox(owner, "daily_digest") == []
