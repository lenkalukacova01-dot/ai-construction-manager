"""Skeny personálnych dokladov (moto S3) a e-mailové upozornenia: kto dostane aký e-mail, nastavenia používateľa,
pripomenutia končiacich dokladov bez opakovania, odosielanie s opakovaním a zabezpečenie plánovanej úlohy."""
from datetime import date, timedelta

import psycopg
import pytest

from app import mailer
from app.config import get_settings
from app.routers.notifications import run_notifications

from .conftest import TEST_DSN, Actor, ico, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_documents import PDF, key_from_url
from .test_workforce import add_employee

pytestmark = pytest.mark.asyncio
TODAY = date.today()


async def hr_doc(client, actor, emp_id, title="Lekárska prehliadka", valid_until=None, expect=201):
    r = await client.post(f"{API}/employees/{emp_id}/documents", headers=actor.headers, json={
        "doc_type": "medical_exam", "title": title, **({"valid_until": str(valid_until)} if valid_until else {})})
    assert r.status_code == expect, r.text
    return r.json()


async def start(client, actor, doc_id, size=len(PDF), mime="application/pdf", name="sken.pdf", expect=201):
    r = await client.post(f"{API}/employee-documents/{doc_id}/files", headers=actor.headers,
                          json={"file_name": name, "mime_type": mime, "size_bytes": size})
    assert r.status_code == expect, r.text
    return r.json()


def outbox(org_id, kind=None):
    with psycopg.connect(TEST_DSN) as c:
        rows = c.execute("SELECT user_id::text, kind, subject, body, status FROM core.email_outbox WHERE organization_id = %s"
                         + (" AND kind = %s" if kind else "") + " ORDER BY created_at",
                         [org_id, kind] if kind else [org_id]).fetchall()
    return rows


def queue_expiry(day: date) -> int:
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE service_role")
        n = c.execute("SELECT workforce.queue_expiry_emails(%s)", [day]).fetchone()[0]
        c.commit()
    return n


# ------------------------------------------------------------ skeny
async def test_hr_document_scans(client, s3):
    owner = Actor(unique_email("sc-owner"))
    org = await register(client, owner, 8600001)
    oid = org["id"]
    p = await new_project(client, owner, oid, "SC-1")
    hr = await invite_and_join(client, owner, oid, "hr")
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    emp = await add_employee(client, owner, oid, "Peter", "Murár", worker)
    doc = await hr_doc(client, hr, emp["id"])
    assert doc["files"] == []

    await start(client, hr, doc["id"], mime="application/msword", name="zmluva.doc", expect=422)   # iba PDF / obrázok
    await start(client, hr, doc["id"], size=30 * 1024 * 1024, expect=422)                         # nad 25 MB
    await start(client, site, doc["id"], expect=404)                                               # doklad nevidí
    await start(client, worker, doc["id"], expect=403)                                             # vidí, ale nespravuje

    t = await start(client, hr, doc["id"])
    assert f"/org/{oid}/hr/{emp['id']}/{doc['id']}/" in t["upload_url"]
    r = await client.post(f"{API}/employee-document-files/{t['file_id']}/complete", headers=hr.headers)
    assert r.status_code == 409                                                                    # ešte nenahraté
    s3.put_object(Bucket="acm-test", Key=key_from_url(t["upload_url"]), Body=PDF, ContentType="application/pdf")
    r = await client.post(f"{API}/employee-document-files/{t['file_id']}/complete", headers=owner.headers)
    assert r.status_code == 403                                                                    # dokončí iba autor
    r = await client.post(f"{API}/employee-document-files/{t['file_id']}/complete", headers=hr.headers)
    assert r.status_code == 200 and [f["file_name"] for f in r.json()["files"]] == ["sken.pdf"]
    fid = r.json()["files"][0]

    # Nesúhlasná veľkosť: súbor sa označí ako neúspešný a v doklade sa neobjaví.
    bad = await start(client, hr, doc["id"], size=len(PDF) + 10, name="foto.jpg", mime="image/jpeg")
    s3.put_object(Bucket="acm-test", Key=key_from_url(bad["upload_url"]), Body=PDF, ContentType="image/jpeg")
    r = await client.post(f"{API}/employee-document-files/{bad['file_id']}/complete", headers=hr.headers)
    assert r.status_code == 422
    docs = (await client.get(f"{API}/employees/{emp['id']}/documents", headers=worker.headers)).json()["items"]
    assert len(docs[0]["files"]) == 1                                                              # zamestnanec vidí svoj sken

    r = await client.get(f"{API}/employee-document-files/{fid['id']}/download", headers=worker.headers)
    assert r.status_code == 200 and "X-Amz-Signature" in r.json()["url"]
    assert (await client.get(f"{API}/employee-document-files/{fid['id']}/download", headers=site.headers)).status_code == 404
    with psycopg.connect(TEST_DSN) as c:
        views = c.execute("SELECT actor_user_id FROM core.audit_logs WHERE table_name = 'employee_document_files'"
                          " AND record_id = %s AND action = 'VIEW'", [fid["id"]]).fetchall()
        assert [str(v[0]) for v in views] == [str(worker.id)]
        # Stav súboru nemožno zmeniť priamo, iba cez dokončenie nahrávania.
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{hr.id}"}}',))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE workforce.employee_document_files SET status = 'ready' WHERE id = %s", [bad["file_id"]])

    rival = Actor(unique_email("sc-rival"))
    await register(client, rival, 8600002)
    assert (await client.get(f"{API}/employee-document-files/{fid['id']}/download", headers=rival.headers)).status_code == 404

    r = await client.post(f"{API}/employee-document-files/{fid['id']}/archive", headers=worker.headers, json={"version": fid["version"]})
    assert r.status_code in (403, 404)
    r = await client.post(f"{API}/employee-document-files/{fid['id']}/archive", headers=hr.headers, json={"version": fid["version"]})
    assert r.status_code == 200 and r.json()["files"] == []
    assert (await client.get(f"{API}/employee-document-files/{fid['id']}/download", headers=hr.headers)).status_code == 409


# ------------------------------------------------------------ upozornenia
async def test_email_recipients_prefs_and_expiry(client):
    owner = Actor(unique_email("nt-owner"))
    org = await register(client, owner, 8600003)
    oid = org["id"]
    p = await new_project(client, owner, oid, "NT-1")
    q = await new_project(client, owner, oid, "NT-2")
    hr = await invite_and_join(client, owner, oid, "hr")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    site = await invite_and_join(client, owner, oid, "site_manager", [p["id"]])
    other = await invite_and_join(client, owner, oid, "site_manager", [q["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p["id"]])
    emp = await add_employee(client, owner, oid, "Jana", "Tesárová", worker)
    ids = {str(a.id): n for n, a in {"owner": owner, "hr": hr, "pm": pm, "site": site, "other": other, "worker": worker}.items()}
    who = lambda rows: sorted(ids[r[0]] for r in rows)  # noqa: E731

    # Žiadosť o dovolenku: e-mail dostanú schvaľovatelia (nie žiadateľ, nie stavbyvedúci inej stavby); dôvod sa neposiela.
    monday = TODAY + timedelta(days=(7 - TODAY.weekday()) % 7 + 14)
    r = await client.post(f"{API}/organizations/{oid}/leave-requests", headers=worker.headers, json={
        "leave_type": "vacation", "date_from": str(monday), "date_to": str(monday + timedelta(days=1)), "note": "operácia kolena"})
    assert r.status_code == 201, r.text
    leave = r.json()
    rows = outbox(oid, "leave_request")
    assert who(rows) == ["hr", "owner", "pm", "site"]
    assert all("kolena" not in r[3] for r in rows) and "Jana Tesárová" in rows[0][2] and "2 prac. dní" in rows[0][3]

    # Stavbyvedúci si vypne upozornenia o neprítomnostiach.
    r = await client.put(f"{API}/organizations/{oid}/notification-prefs", headers=site.headers,
                         json={"email_leave": False, "email_hr_expiry": True, "email_purchase": True})
    assert r.status_code == 200 and r.json()["email_leave"] is False
    assert (await client.get(f"{API}/organizations/{oid}/notification-prefs", headers=pm.headers)).json()["email_leave"] is True
    r = await client.post(f"{API}/organizations/{oid}/leave-requests", headers=worker.headers, json={
        "leave_type": "doctor", "date_from": str(monday + timedelta(days=7)), "date_to": str(monday + timedelta(days=7))})
    assert r.status_code == 201
    assert who(outbox(oid, "leave_request")) == ["hr", "hr", "owner", "owner", "pm", "pm", "site"]

    r = await client.post(f"{API}/leave-requests/{leave['id']}/decide", headers=hr.headers, json={"approve": True})
    assert r.status_code == 200
    rows = outbox(oid, "leave_decision")
    assert who(rows) == ["worker"] and rows[0][2].startswith("Schválené: Dovolenka")

    # Objednávka: schvaľovatelia pri odoslaní, autor pri rozhodnutí.
    r = await client.post(f"{API}/organizations/{oid}/suppliers", headers=owner.headers, json={"name": "Stavmat", "ico": ico(8600301)})
    sup = r.json()
    r = await client.post(f"{API}/projects/{p['id']}/purchase-orders", headers=site.headers, json={
        "supplier_id": sup["id"], "title": "Cement", "lines": [{"description": "Cement", "quantity": "10", "unit_price": "5"}]})
    po = r.json()
    r = await client.post(f"{API}/purchase-orders/{po['id']}/submit", headers=site.headers, json={"version": po["version"]})
    assert r.status_code == 200
    rows = outbox(oid, "purchase_request")
    assert who(rows) == ["owner", "pm"] and "50,00 EUR" in rows[0][3]
    r = await client.post(f"{API}/purchase-orders/{po['id']}/decide", headers=pm.headers,
                          json={"approve": True, "version": r.json()["version"]})
    assert r.status_code == 200
    rows = outbox(oid, "purchase_decision")
    assert who(rows) == ["site"] and f"OBJ-{TODAY.year}-0001" in rows[0][2]

    # Končiace doklady: správcovia dokladov a samotný zamestnanec; každá hranica iba raz.
    await hr_doc(client, hr, emp["id"], "Školenie BOZP", TODAY + timedelta(days=5))
    await hr_doc(client, hr, emp["id"], "Odborný preukaz", TODAY + timedelta(days=200))
    assert queue_expiry(TODAY) >= 3
    rows = outbox(oid, "hr_expiry")
    assert who(rows) == ["hr", "owner", "worker"]
    assert "Školenie BOZP" in rows[0][3] and "o 5 dní" in rows[0][3] and "Odborný preukaz" not in rows[0][3]
    queue_expiry(TODAY)
    queue_expiry(TODAY + timedelta(days=2))                                 # stále tá istá hranica (7 dní)
    assert len(outbox(oid, "hr_expiry")) == 3
    queue_expiry(TODAY + timedelta(days=5))                                 # deň skončenia = nová hranica
    rows = outbox(oid, "hr_expiry")
    assert len(rows) == 6 and "platnosť končí dnes" in rows[-1][3]

    # Bežný používateľ nevidí frontu ani nemôže spustiť zaradenie.
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT count(*) FROM core.email_outbox")
        c.rollback()
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT workforce.queue_expiry_emails()")


async def test_sending_retries_and_cron_security(client, monkeypatch):
    owner = Actor(unique_email("nt-send"))
    org = await register(client, owner, 8600004)
    oid = org["id"]
    hr = await invite_and_join(client, owner, oid, "hr")
    emp = await add_employee(client, owner, oid, "Ján", "Kováč")
    await hr_doc(client, hr, emp["id"], "Preukaz žeriavnika", TODAY + timedelta(days=1))

    s = get_settings()
    r = await client.get(f"{API}/internal/notifications/run")
    assert r.status_code == 503                                             # bez ACM_CRON_SECRET nefunguje
    monkeypatch.setattr(s, "cron_secret", "cron-test-secret-123")
    assert (await client.get(f"{API}/internal/notifications/run", headers={"Authorization": "Bearer zle"})).status_code == 401
    r = await client.get(f"{API}/internal/notifications/run", headers={"Authorization": "Bearer cron-test-secret-123"})
    assert r.status_code == 503 and "SMTP" in r.json()["detail"]            # bez SMTP: e-maily čakajú, nič sa neodošle

    monkeypatch.setattr(s, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(s, "smtp_from", "Stavby <noreply@example.test>")
    sent = []

    def fail(messages):
        raise OSError("connection refused")

    monkeypatch.setattr(mailer, "_send_batch", fail)
    res = await run_notifications()
    assert res.failed >= 2 and res.sent == 0
    with psycopg.connect(TEST_DSN) as c:
        st = c.execute("SELECT status, attempts, last_error, next_attempt_at > now() FROM core.email_outbox WHERE organization_id = %s",
                       [oid]).fetchall()
    assert all(x[0] == "pending" and x[1] == 1 and "connection refused" in x[2] and x[3] for x in st)

    with psycopg.connect(TEST_DSN) as c:                                    # odklad uplynul
        c.execute("UPDATE core.email_outbox SET next_attempt_at = now() WHERE organization_id = %s", [oid])
    monkeypatch.setattr(mailer, "_send_batch", lambda messages: sent.extend(messages) or [None] * len(messages))
    r = await client.get(f"{API}/internal/notifications/run", headers={"Authorization": "Bearer cron-test-secret-123"})
    assert r.status_code == 200 and r.json()["sent"] >= 2
    mine = [m for m in sent if "Preukaz žeriavnika" in m.get_content()]
    assert len(mine) == 2 and all(m["From"] == "Stavby <noreply@example.test>" for m in mine)
    assert "http://localhost:3000/employees" in mine[0].get_content()
    with psycopg.connect(TEST_DSN) as c:
        assert {x[0] for x in c.execute("SELECT status FROM core.email_outbox WHERE organization_id = %s", [oid]).fetchall()} == {"sent"}
    sent.clear()
    r = await client.get(f"{API}/internal/notifications/run", headers={"Authorization": "Bearer cron-test-secret-123"})
    assert r.status_code == 200 and not [m for m in sent if "Preukaz žeriavnika" in m.get_content()]   # nič dvakrát
