"""Kritické procesy MVP 1: registrácia firmy, pozvánky, roly, izolácia dát, projekty, audit."""
import psycopg
import pytest

from .conftest import TEST_DSN, Actor, ico, token_for, unique_email

API = "/api/v1"
pytestmark = pytest.mark.asyncio


async def register(client, actor: Actor, seed: int, name: str = "Stavby s.r.o.") -> dict:
    r = await client.post(f"{API}/organizations", headers=actor.headers, json={
        "name": name, "ico": ico(seed), "dic": "2020123456", "ic_dph": "SK2020123456",
        "street": "Hlavná 1", "city": "Košice", "postal_code": "040 01", "email": "info@stavby.sk",
        "bank_iban": "SK31 1200 0000 1987 4263 7541",
    })
    assert r.status_code == 201, r.text
    return r.json()


async def role_id(client, actor: Actor, org_id: str, code: str) -> str:
    r = await client.get(f"{API}/organizations/{org_id}/roles", headers=actor.headers)
    assert r.status_code == 200, r.text
    return next(x["id"] for x in r.json() if x["code"] == code)


async def invite_and_join(client, owner: Actor, org_id: str, role: str, project_ids=()) -> Actor:
    member = Actor(unique_email(role), f"Test {role}")
    r = await client.post(f"{API}/organizations/{org_id}/invitations", headers=owner.headers, json={
        "email": member.email, "role_id": await role_id(client, owner, org_id, role), "project_ids": list(project_ids)})
    assert r.status_code == 201, r.text
    token = r.json()["accept_url"].rsplit("/", 1)[1]
    r = await client.post(f"{API}/invitations/accept", headers=member.headers, json={"token": token})
    assert r.status_code == 200, r.text
    return member


async def new_project(client, actor: Actor, org_id: str, number: str, **extra) -> dict:
    r = await client.post(f"{API}/organizations/{org_id}/projects", headers=actor.headers,
                          json={"project_number": number, "name": f"Stavba {number}", **extra})
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------ 1. registrácia
async def test_registration_makes_first_user_owner(client):
    owner = Actor(unique_email("owner"), "Ján Vlastník")
    org = await register(client, owner, 1000001)
    assert org["bank_iban"] == "SK3112000000198742637541"
    me = (await client.get(f"{API}/me", headers=owner.headers)).json()
    m = next(x for x in me["memberships"] if x["organization_id"] == org["id"])
    assert m["roles"] == ["owner"]
    assert "org.settings.manage" in m["permissions"] and "audit.read" in m["permissions"]


async def test_registration_validation(client):
    owner = Actor(unique_email("val"))
    bad_ico = ico(1000002)[:7] + str((int(ico(1000002)[7]) + 1) % 10)
    r = await client.post(f"{API}/organizations", headers=owner.headers, json={"name": "Firma", "ico": bad_ico})
    assert r.status_code == 422
    assert any("IČO" in e["message"] for e in r.json()["errors"])
    r = await client.post(f"{API}/organizations", headers=owner.headers,
                          json={"name": "Firma", "ico": ico(1000003), "bank_iban": "SK0000000000000000000000"})
    assert r.status_code == 422


async def test_duplicate_ico_rejected(client):
    a, b = Actor(unique_email("dup-a")), Actor(unique_email("dup-b"))
    await register(client, a, 1000004)
    r = await client.post(f"{API}/organizations", headers=b.headers, json={"name": "Kópia", "ico": ico(1000004)})
    assert r.status_code == 409


# ------------------------------------------------------------ 2. prihlásenie
async def test_requests_without_valid_token_are_rejected(client):
    assert (await client.get(f"{API}/me")).status_code == 401
    assert (await client.get(f"{API}/me", headers={"Authorization": "Bearer nonsense"})).status_code == 401
    import time
    import uuid

    expired = token_for(uuid.uuid4(), "x@example.sk", exp=int(time.time()) - 3600)
    assert (await client.get(f"{API}/me", headers={"Authorization": f"Bearer {expired}"})).status_code == 401


# ------------------------------------------------------------ 3. pozvánky
async def test_invitation_flow_and_wrong_email(client):
    owner = Actor(unique_email("inv-owner"))
    org = await register(client, owner, 1000005)
    worker = await invite_and_join(client, owner, org["id"], "employee")
    me = (await client.get(f"{API}/me", headers=worker.headers)).json()
    assert me["memberships"][0]["roles"] == ["employee"]

    intended = unique_email("intended")
    r = await client.post(f"{API}/organizations/{org['id']}/invitations", headers=owner.headers, json={
        "email": intended, "role_id": await role_id(client, owner, org["id"], "foreman")})
    token = r.json()["accept_url"].rsplit("/", 1)[1]
    stranger = Actor(unique_email("stranger"))
    r = await client.post(f"{API}/invitations/accept", headers=stranger.headers, json={"token": token})
    assert r.status_code == 403
    # Token je jednorazový: po prijatí ho už nemožno použiť znova.
    rightful = Actor(intended)
    assert (await client.post(f"{API}/invitations/accept", headers=rightful.headers, json={"token": token})).status_code == 200
    assert (await client.post(f"{API}/invitations/accept", headers=rightful.headers, json={"token": token})).status_code == 404


async def test_only_owner_can_invite_owner_and_employee_cannot_invite(client):
    owner = Actor(unique_email("o"))
    org = await register(client, owner, 1000006)
    hr = await invite_and_join(client, owner, org["id"], "hr")
    worker = await invite_and_join(client, owner, org["id"], "employee")
    owner_role = await role_id(client, owner, org["id"], "owner")
    r = await client.post(f"{API}/organizations/{org['id']}/invitations", headers=hr.headers,
                          json={"email": unique_email("x"), "role_id": owner_role})
    assert r.status_code == 403
    r = await client.post(f"{API}/organizations/{org['id']}/invitations", headers=worker.headers,
                          json={"email": unique_email("y"), "role_id": owner_role})
    assert r.status_code == 403


# ------------------------------------------------------------ 5. izolácia medzi organizáciami
async def test_organizations_are_isolated(client):
    a, b = Actor(unique_email("iso-a")), Actor(unique_email("iso-b"))
    org_a = await register(client, a, 1000007, "Firma A")
    org_b = await register(client, b, 1000008, "Firma B")
    proj_a = await new_project(client, a, org_a["id"], "A-001")

    assert (await client.get(f"{API}/organizations/{org_a['id']}", headers=b.headers)).status_code == 404
    assert (await client.get(f"{API}/projects/{proj_a['id']}", headers=b.headers)).status_code == 404
    r = await client.get(f"{API}/organizations/{org_a['id']}/projects", headers=b.headers)
    assert r.status_code == 200 and r.json()["items"] == []
    assert (await client.get(f"{API}/organizations/{org_a['id']}/members", headers=b.headers)).json() == []
    assert (await client.get(f"{API}/organizations/{org_a['id']}/audit-logs", headers=b.headers)).status_code == 403
    r = await client.patch(f"{API}/organizations/{org_a['id']}", headers=b.headers, json={"name": "Hack", "version": 1})
    assert r.status_code == 404
    # Vytvoriť projekt do cudzej firmy nesmie ani vlastník inej firmy.
    r = await client.post(f"{API}/organizations/{org_a['id']}/projects", headers=b.headers,
                          json={"project_number": "X-1", "name": "Cudzí"})
    assert r.status_code == 403
    # Priamy dotaz v databáze pod identitou B nevidí nič z A.
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{b.id}"}}',))
        for table in ("core.organizations", "projects.projects", "core.user_roles", "core.audit_logs"):
            col = "id" if table == "core.organizations" else "organization_id"
            n = conn.execute(f"SELECT count(*) FROM {table} WHERE {col} = %s", (org_a["id"],)).fetchone()[0]
            assert n == 0, table
    assert org_b["id"] != org_a["id"]


# ------------------------------------------------------------ 4. a 6. roly a prístup k stavbám
async def test_role_matrix_for_projects(client):
    owner = Actor(unique_email("rm-owner"))
    org = await register(client, owner, 1000009)
    oid = org["id"]
    p1 = await new_project(client, owner, oid, "P-001", contract_value="1250000.50")
    p2 = await new_project(client, owner, oid, "P-002")

    site = await invite_and_join(client, owner, oid, "site_manager", [p1["id"]])
    worker = await invite_and_join(client, owner, oid, "employee", [p1["id"]])
    accountant = await invite_and_join(client, owner, oid, "accountant")
    pm = await invite_and_join(client, owner, oid, "project_manager")

    # Stavbyvedúci vidí iba pridelenú stavbu.
    items = (await client.get(f"{API}/organizations/{oid}/projects", headers=site.headers)).json()["items"]
    assert [p["id"] for p in items] == [p1["id"]]
    assert (await client.get(f"{API}/projects/{p2['id']}", headers=site.headers)).status_code == 404
    # Môže upraviť stavbu, ale nie zmluvnú cenu.
    r = await client.patch(f"{API}/projects/{p1['id']}", headers=site.headers,
                           json={"status": "in_progress", "version": p1["version"]})
    assert r.status_code == 200 and r.json()["status"] == "in_progress"
    r = await client.patch(f"{API}/projects/{p1['id']}", headers=site.headers,
                           json={"contract_value": "1.00", "version": r.json()["version"]})
    assert r.status_code == 403

    # Zamestnanec vidí pridelenú stavbu, nemôže ju meniť ani vytvárať projekty a nevidí kolegov.
    r = await client.get(f"{API}/projects/{p1['id']}", headers=worker.headers)
    assert r.status_code == 200 and r.json()["contract_value"] is None  # zamestnanec nevidí zmluvnú cenu
    r = await client.get(f"{API}/projects/{p1['id']}", headers=site.headers)
    assert r.json()["contract_value"] == "1250000.50"
    r = await client.patch(f"{API}/projects/{p1['id']}", headers=worker.headers, json={"name": "Iná stavba", "version": 2})
    assert r.status_code == 403
    r = await client.post(f"{API}/organizations/{oid}/projects", headers=worker.headers,
                          json={"project_number": "Z-1", "name": "Zakázaný"})
    assert r.status_code == 403
    assert (await client.get(f"{API}/organizations/{oid}/members", headers=worker.headers)).json() == []

    # Účtovník vidí všetky projekty, ale nemení ich.
    items = (await client.get(f"{API}/organizations/{oid}/projects", headers=accountant.headers)).json()["items"]
    assert {p["id"] for p in items} == {p1["id"], p2["id"]}

    # Projektový manažér vytvorí projekt (bez zmluvnej ceny) a automaticky ho vidí.
    r = await client.post(f"{API}/organizations/{oid}/projects", headers=pm.headers,
                          json={"project_number": "PM-1", "name": "Stavba PM", "contract_value": "100"})
    assert r.status_code == 403
    own = await new_project(client, pm, oid, "PM-1")
    assert (await client.get(f"{API}/projects/{own['id']}", headers=pm.headers)).status_code == 200
    assert (await client.get(f"{API}/projects/{p2['id']}", headers=pm.headers)).status_code == 404


async def test_suspended_user_loses_access_immediately(client):
    owner = Actor(unique_email("sus-owner"))
    org = await register(client, owner, 1000010)
    p = await new_project(client, owner, org["id"], "S-1")
    worker = await invite_and_join(client, owner, org["id"], "employee", [p["id"]])
    members = (await client.get(f"{API}/organizations/{org['id']}/members", headers=owner.headers)).json()
    m = next(x for x in members if x["user_id"] == str(worker.id))
    r = await client.patch(f"{API}/organizations/{org['id']}/members/{m['membership_id']}", headers=owner.headers,
                           json={"status": "suspended", "version": m["version"]})
    assert r.status_code == 422  # dôvod je povinný
    r = await client.patch(f"{API}/organizations/{org['id']}/members/{m['membership_id']}", headers=owner.headers,
                           json={"status": "suspended", "status_reason": "Ukončený pracovný pomer", "version": m["version"]})
    assert r.status_code == 200, r.text
    assert (await client.get(f"{API}/projects/{p['id']}", headers=worker.headers)).status_code == 404
    assert (await client.get(f"{API}/me", headers=worker.headers)).json()["memberships"] == []


async def test_last_owner_cannot_be_removed(client):
    owner = Actor(unique_email("last"))
    org = await register(client, owner, 1000011)
    m = (await client.get(f"{API}/organizations/{org['id']}/members", headers=owner.headers)).json()[0]
    r = await client.patch(f"{API}/organizations/{org['id']}/members/{m['membership_id']}", headers=owner.headers,
                           json={"status": "removed", "status_reason": "Test", "version": m["version"]})
    assert r.status_code == 409


async def test_concurrent_edit_conflict(client):
    owner = Actor(unique_email("conc"))
    org = await register(client, owner, 1000012)
    r1 = await client.patch(f"{API}/organizations/{org['id']}", headers=owner.headers,
                            json={"city": "Prešov", "version": org["version"]})
    assert r1.status_code == 200
    r2 = await client.patch(f"{API}/organizations/{org['id']}", headers=owner.headers,
                            json={"city": "Žilina", "version": org["version"]})
    assert r2.status_code == 409


async def test_project_date_validation(client):
    owner = Actor(unique_email("dates"))
    org = await register(client, owner, 1000013)
    r = await client.post(f"{API}/organizations/{org['id']}/projects", headers=owner.headers, json={
        "project_number": "D-1", "name": "Dátumy", "start_date": "2027-05-01", "end_date": "2027-04-01"})
    assert r.status_code == 422
    await new_project(client, owner, org["id"], "D-2")
    r = await client.post(f"{API}/organizations/{org['id']}/projects", headers=owner.headers,
                          json={"project_number": "D-2", "name": "Duplicita"})
    assert r.status_code == 409


# ------------------------------------------------------------ audit
async def test_audit_records_changes_and_is_immutable(client):
    owner = Actor(unique_email("audit"))
    org = await register(client, owner, 1000014)
    await client.patch(f"{API}/organizations/{org['id']}", headers=owner.headers,
                       json={"city": "Nitra", "version": org["version"]})
    r = await client.get(f"{API}/organizations/{org['id']}/audit-logs", headers=owner.headers,
                         params={"table": "organizations"})
    assert r.status_code == 200
    upd = next(e for e in r.json()["items"] if e["action"] == "UPDATE")
    assert upd["old_values"] == {"city": "Košice"} and upd["new_values"] == {"city": "Nitra"}
    assert upd["actor_user_id"] == str(owner.id)

    # Bežný používateľ nemôže audit meniť; ani vlastník databázy ho nemôže prepísať.
    with psycopg.connect(TEST_DSN) as conn:
        conn.execute("SET ROLE authenticated")
        conn.execute("SELECT set_config('request.jwt.claims', %s, false)", (f'{{"sub": "{owner.id}"}}',))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM core.audit_logs WHERE organization_id = %s", (org["id"],))
    with psycopg.connect(TEST_DSN) as conn, pytest.raises(psycopg.Error, match="Auditné"):
        conn.execute("UPDATE core.audit_logs SET action = 'DELETE' WHERE organization_id = %s", (org["id"],))
