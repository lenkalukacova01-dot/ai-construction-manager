"""Etapa 25: povinné 2FA vo firme vynútené v DB (aal2), prihlásené zariadenia, lehoty uchovávania a export mojich údajov."""
import json
import uuid

import psycopg
import pytest

from .conftest import TEST_DSN, Actor, token_for, unique_email
from .test_core_flows import API, invite_and_join, new_project, register

pytestmark = pytest.mark.asyncio


def hdr(actor: Actor, **claims) -> dict:
    return {"Authorization": f"Bearer {token_for(actor.id, actor.email, **claims)}"}


async def test_required_mfa_is_enforced_by_database(client):
    owner = Actor(unique_email("mfa-owner"), "Správca Firmy")
    org = await register(client, owner, 8900801)
    oid = org["id"]
    p = await new_project(client, owner, oid, "MFA-1")
    foreman = await invite_and_join(client, owner, oid, "foreman", [p["id"]])
    sec = f"{API}/organizations/{oid}/security"

    s = (await client.get(sec, headers=owner.headers)).json()
    assert s["mfa_required_for_all"] is False and s["can_manage"] is True and s["i_have_aal2"] is False
    assert {m["has_mfa"] for m in s["members"]} == {False}
    # Bez vlastného 2FA správca povinné 2FA nezapne (aby sa nezamkol).
    r = await client.patch(sec, headers=owner.headers, json={"mfa_required_for_all": True})
    assert r.status_code == 403 and "2FA" in r.json()["detail"]
    # Majster nastavenia nemení.
    assert (await client.patch(sec, headers=hdr(foreman, aal="aal2"), json={"audit_retention_months": 36})).status_code == 403

    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        c.execute("INSERT INTO auth.mfa_factors (user_id) VALUES (%s)", [owner.id])
    owner2 = hdr(owner, aal="aal2")
    r = await client.patch(sec, headers=owner2, json={"mfa_required_for_all": True, "audit_retention_months": 36})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["mfa_required_for_all"] is True and s["audit_retention_months"] == 36
    assert {m["email"]: m["has_mfa"] for m in s["members"]}[owner.email] is True
    assert (await client.patch(sec, headers=owner2, json={"audit_retention_months": 12})).status_code == 422   # menej ako 24 mesiacov

    # Bez overenia druhým faktorom nevidí nikto nič – ani správca, ani majster; /me povie, že treba 2FA.
    for actor in (owner, foreman):
        assert (await client.get(f"{API}/projects/{p['id']}", headers=actor.headers)).status_code in (403, 404)
        me = (await client.get(f"{API}/me", headers=actor.headers)).json()
        m = next(x for x in me["memberships"] if x["organization_id"] == oid)
        assert m["mfa_blocked"] is True and m["permissions"] == [] and m["organization_name"] == org["name"]
    r = await client.get(f"{API}/organizations/{oid}/members", headers=foreman.headers)
    assert r.status_code in (403, 404) or r.json() == []
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", [json.dumps({"sub": str(foreman.id), "aal": "aal1"})])
        assert c.execute("SELECT count(*) FROM projects.projects WHERE id = %s", [p["id"]]).fetchone()[0] == 0
        c.execute("SELECT set_config('request.jwt.claims', %s, false)", [json.dumps({"sub": str(foreman.id), "aal": "aal2"})])
        assert c.execute("SELECT count(*) FROM projects.projects WHERE id = %s", [p["id"]]).fetchone()[0] == 1

    # S 2FA všetko funguje.
    assert (await client.get(f"{API}/projects/{p['id']}", headers=hdr(foreman, aal="aal2"))).status_code == 200
    me = (await client.get(f"{API}/me", headers=hdr(foreman, aal="aal2"))).json()
    assert me["memberships"][0]["mfa_blocked"] is False and me["memberships"][0]["permissions"]

    # Vypnutie aj zapnutie sa zapíše medzi bezpečnostné udalosti.
    assert (await client.patch(sec, headers=owner2, json={"mfa_required_for_all": False})).status_code == 200
    with psycopg.connect(TEST_DSN) as c:
        ev = [r[0] for r in c.execute("SELECT event_type FROM core.security_events WHERE organization_id = %s ORDER BY id", [oid])]
    assert ev[-2:] == ["mfa_required_on", "mfa_required_off"]
    assert (await client.get(f"{API}/projects/{p['id']}", headers=foreman.headers)).status_code == 200


async def test_personal_mfa_requires_aal2_everywhere(client):
    """Kto si sám zapol 2FA, toho samotné heslo (aal1) nepustí k údajom ani vo firme, ktorá 2FA nevyžaduje."""
    user = Actor(unique_email("own-mfa"))
    org = await register(client, user, 8900804)
    p = await new_project(client, user, org["id"], "OWN-1")
    assert (await client.get(f"{API}/projects/{p['id']}", headers=user.headers)).status_code == 200
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        c.execute("INSERT INTO auth.mfa_factors (user_id) VALUES (%s)", [user.id])
        c.execute("INSERT INTO auth.mfa_factors (user_id, status) VALUES (%s, 'unverified')", [user.id])
    assert (await client.get(f"{API}/projects/{p['id']}", headers=user.headers)).status_code in (403, 404)
    me = (await client.get(f"{API}/me", headers=user.headers)).json()
    assert me["memberships"][0]["mfa_blocked"] is True
    assert (await client.get(f"{API}/projects/{p['id']}", headers=hdr(user, aal="aal2"))).status_code == 200
    assert (await client.get(f"{API}/me", headers=hdr(user, aal="aal2"))).json()["memberships"][0]["mfa_blocked"] is False


async def test_sessions_list_and_revoke(client):
    user = Actor(unique_email("ses-user"))
    other = Actor(unique_email("ses-other"))
    await register(client, user, 8900802)
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        cur_id, old_id = uuid.uuid4(), uuid.uuid4()
        foreign = uuid.uuid4()
        c.execute("INSERT INTO auth.sessions (id, user_id, user_agent, ip, aal, updated_at) VALUES"
                  " (%s, %s, 'Mozilla/5.0 (iPhone)', '10.0.0.1', 'aal1', now()),"
                  " (%s, %s, 'Mozilla/5.0 (Windows)', '10.0.0.2', 'aal1', now() - interval '3 days'),"
                  " (%s, %s, 'iný používateľ', NULL, 'aal1', now())",
                  [cur_id, user.id, old_id, user.id, foreign, other.id])
    h = hdr(user, session_id=str(cur_id))
    s = (await client.get(f"{API}/me/sessions", headers=h)).json()
    assert [x["id"] for x in s] == [str(cur_id), str(old_id)] and s[0]["is_current"] is True and s[1]["is_current"] is False
    assert s[0]["ip"] == "10.0.0.1" and "iPhone" in s[0]["user_agent"]
    assert (await client.delete(f"{API}/me/sessions/{cur_id}", headers=h)).status_code == 422       # aktuálne zariadenie nie
    assert (await client.delete(f"{API}/me/sessions/{foreign}", headers=h)).status_code == 404      # cudzie zariadenie nie
    assert (await client.delete(f"{API}/me/sessions/{old_id}", headers=h)).status_code == 204
    assert [x["id"] for x in (await client.get(f"{API}/me/sessions", headers=h)).json()] == [str(cur_id)]
    with psycopg.connect(TEST_DSN) as c:
        assert c.execute("SELECT count(*) FROM auth.sessions WHERE id = %s", [foreign]).fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM core.security_events WHERE user_id = %s AND event_type = 'session_revoked'",
                         [user.id]).fetchone()[0] == 1


async def test_data_export_and_retention(client):
    owner = Actor(unique_email("gd-owner"), "Mária Exportová")
    org = await register(client, owner, 8900803)
    oid = org["id"]
    r = await client.get(f"{API}/me/data-export", headers=owner.headers)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    d = r.json()
    assert d["account"]["email"] == owner.email and d["account"]["full_name"] == "Mária Exportová"
    assert d["memberships"][0]["organization"] == org["name"]
    assert {"time_entries", "leave_requests", "chat_messages_sent", "ai_conversations", "notifications", "note"} <= d.keys()
    assert any(a["table"] == "core.organizations" for a in d["my_changes_in_audit"])
    with psycopg.connect(TEST_DSN) as c:
        assert c.execute("SELECT count(*) FROM core.security_events WHERE user_id = %s AND event_type = 'personal_data_export'",
                         [owner.id]).fetchone()[0] == 1

    # Lehoty uchovávania
    with psycopg.connect(TEST_DSN, autocommit=True) as c:
        c.execute("UPDATE core.organization_settings SET audit_retention_months = 24, ai_history_months = 1"
                  " WHERE organization_id = %s", [oid])
        ins = ("INSERT INTO core.audit_logs (organization_id, table_schema, table_name, action, created_at)"
               " VALUES (%s, 'core', 'x', 'INSERT', now() - %s::interval) RETURNING id")
        old_audit = c.execute(ins, [oid, "30 months"]).fetchone()[0]
        mid_audit = c.execute(ins, [oid, "20 months"]).fetchone()[0]
        c.execute("INSERT INTO core.email_outbox (organization_id, user_id, kind, subject, body, dedup_key, status, created_at) VALUES"
                  " (%s, %s, 'hr_expiry', 's', 'b', %s, 'sent', now() - interval '100 days'),"
                  " (%s, %s, 'hr_expiry', 's', 'b', %s, 'pending', now() - interval '100 days')",
                  [oid, owner.id, f"gd-old-{oid}", oid, owner.id, f"gd-pending-{oid}"])
        c.execute("SET session_replication_role = replica")   # bez triggera, ktorý nastaví dátum na teraz
        c.execute("INSERT INTO ai.conversations (organization_id, user_id, agent, title, created_at, updated_at)"
                  " VALUES (%s, %s, 'assistant', 'Stará otázka', now() - interval '3 months',"
                  " now() - interval '3 months')", [oid, owner.id])
        c.execute("SET session_replication_role = origin")
        # Audit nejde zmazať ani s nastavením údržby, ak je mladší ako 24 mesiacov; a bez neho vôbec.
        with pytest.raises(psycopg.Error, match="Auditné"):
            c.execute("DELETE FROM core.audit_logs WHERE id = %s", [old_audit])
        res = c.execute("SELECT core.run_retention()").fetchone()[0]
        assert res["audit_logs"] == 1 and res["emails"] == 1 and res["ai_conversations"] == 1
        assert c.execute("SELECT count(*) FROM core.audit_logs WHERE id = ANY(%s)", [[old_audit, mid_audit]]).fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM core.email_outbox WHERE dedup_key = %s", [f"gd-pending-{oid}"]).fetchone()[0] == 1
        c.execute("BEGIN")
        c.execute("SELECT set_config('app.retention', 'on', true)")
        with pytest.raises(psycopg.Error, match="Auditné"):
            c.execute("DELETE FROM core.audit_logs WHERE id = %s", [mid_audit])
        c.execute("ROLLBACK")
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT core.run_retention()")
