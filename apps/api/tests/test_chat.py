"""Etapa 21: chat – konverzácie 1:1 a skupiny iba v rámci firmy, správy, prečítanie a neprečítané, úprava a zmazanie,
prílohy s overením, výkres so značkami podľa oprávnení príjemcu, e-mailové upozornenia (raz za hodinu, stlmenie, nastavenia)."""
import io

import psycopg
import pytest
from PIL import Image

from . import pdf_samples as ps
from .conftest import TEST_DSN, Actor, unique_email
from .test_core_flows import API, invite_and_join, new_project, register
from .test_documents import PDF, key_from_url
from .test_markups import drawing

pytestmark = pytest.mark.asyncio


async def post(client, actor, path, body=None, expect=200):
    r = await client.post(f"{API}{path}", headers=actor.headers, json=body)
    assert r.status_code == expect, r.text
    return r.json() if r.content else None


async def get(client, actor, path, expect=200):
    r = await client.get(f"{API}{path}", headers=actor.headers)
    assert r.status_code == expect, r.text
    return r.json()


def chat_mails(oid):
    with psycopg.connect(TEST_DSN) as c:
        return c.execute("SELECT user_id::text, subject, body, link_path FROM core.email_outbox WHERE organization_id = %s"
                         " AND kind = 'chat_message' ORDER BY created_at", [oid]).fetchall()


async def test_conversations_messages_and_reads(client):
    owner = Actor(unique_email("ch-owner"), "Mária Majiteľová")
    org = await register(client, owner, 8900401)
    oid = org["id"]
    pm = await invite_and_join(client, owner, oid, "project_manager")
    foreman = await invite_and_join(client, owner, oid, "foreman")
    outsider = Actor(unique_email("ch-out"))
    other = await register(client, outsider, 8900402, "Iná firma s.r.o.")

    cols = await get(client, foreman, f"/organizations/{oid}/chat/colleagues")
    assert {c["user_id"] for c in cols} == {str(owner.id), str(pm.id)} and all("email" not in c for c in cols)
    await get(client, outsider, f"/organizations/{oid}/chat/colleagues", 404)

    # 1:1 – opakované otvorenie vráti tú istú konverzáciu; s človekom z inej firmy nie
    d = await post(client, foreman, f"/organizations/{oid}/chat/direct", {"user_id": str(pm.id)})
    d2 = await post(client, pm, f"/organizations/{oid}/chat/direct", {"user_id": str(foreman.id)})
    assert d["id"] == d2["id"] and d["kind"] == "direct" and len(d["members"]) == 2
    await post(client, foreman, f"/organizations/{oid}/chat/direct", {"user_id": str(outsider.id)}, 422)
    await post(client, foreman, f"/organizations/{oid}/chat/direct", {"user_id": str(foreman.id)}, 422)
    await post(client, outsider, f"/organizations/{other['id']}/chat/direct", {"user_id": str(pm.id)}, 422)

    # správy, neprečítané, prečítanie (videné)
    m1 = await post(client, foreman, f"/chat/conversations/{d['id']}/messages", {"body": "  Ahoj, betonáž zajtra o 7:00?  "}, 201)
    assert m1["body"] == "Ahoj, betonáž zajtra o 7:00?" and m1["mine"] is True and m1["sender_name"]
    await post(client, foreman, f"/chat/conversations/{d['id']}/messages", {"body": "A čerpadlo je objednané."}, 201)
    await post(client, foreman, f"/chat/conversations/{d['id']}/messages", {"body": "   "}, 422)
    await post(client, outsider, f"/chat/conversations/{d['id']}/messages", {"body": "cudzí"}, 404)
    await post(client, owner, f"/chat/conversations/{d['id']}/messages", {"body": "majiteľ nie je členom"}, 404)
    await get(client, owner, f"/chat/conversations/{d['id']}/messages", 404)
    assert (await get(client, pm, f"/organizations/{oid}/chat/unread")) == {"messages": 2, "conversations": 1}
    lst = await get(client, pm, f"/organizations/{oid}/chat/conversations")
    assert lst[0]["unread"] == 2 and lst[0]["last_message"] == "A čerpadlo je objednané."
    assert (await get(client, foreman, f"/organizations/{oid}/chat/unread"))["messages"] == 0      # vlastné správy sa nerátajú
    msgs = await get(client, pm, f"/chat/conversations/{d['id']}/messages")
    assert [m["body"] for m in msgs] == ["Ahoj, betonáž zajtra o 7:00?", "A čerpadlo je objednané."] and not msgs[0]["mine"]
    await post(client, pm, f"/chat/conversations/{d['id']}/read", expect=204)
    assert (await get(client, pm, f"/organizations/{oid}/chat/unread"))["messages"] == 0
    det = await get(client, foreman, f"/chat/conversations/{d['id']}")
    pm_read = next(x for x in det["members"] if x["user_id"] == str(pm.id))["last_read_at"]
    assert pm_read >= msgs[-1]["created_at"]                                   # odosielateľ vidí „videné“
    newer = await get(client, pm, f"/chat/conversations/{d['id']}/messages?after={msgs[-1]['created_at'].replace('+', '%2B')}")
    assert newer == []

    # úprava a zmazanie iba vlastnej správy
    r = await client.patch(f"{API}/chat/messages/{m1['id']}", headers=pm.headers, json={"body": "hack"})
    assert r.status_code == 403
    r = await client.patch(f"{API}/chat/messages/{m1['id']}", headers=foreman.headers, json={"body": "Betonáž zajtra o 7:30?"})
    assert r.status_code == 200 and r.json()["edited_at"] and r.json()["body"] == "Betonáž zajtra o 7:30?"
    assert (await client.delete(f"{API}/chat/messages/{m1['id']}", headers=pm.headers)).status_code == 403
    r = await client.delete(f"{API}/chat/messages/{m1['id']}", headers=foreman.headers)
    assert r.status_code == 200 and r.json()["deleted_at"] and r.json()["body"] is None

    # skupina k stavbe; členovia iba z firmy; správca pridáva ľudí; odchod a odovzdanie správy
    p = await new_project(client, owner, oid, "CH-1")
    await post(client, owner, f"/organizations/{oid}/chat/groups", {"title": "Bez ľudí", "user_ids": [str(outsider.id)]}, 422)
    await post(client, foreman, f"/organizations/{oid}/chat/groups",
               {"title": "Stavba", "user_ids": [str(pm.id)], "project_id": p["id"]}, 422)          # stavbu nevidí
    g = await post(client, owner, f"/organizations/{oid}/chat/groups",
                   {"title": "Tím CH-1", "user_ids": [str(pm.id), str(outsider.id)], "project_id": p["id"]}, 201)
    assert g["kind"] == "group" and g["title"] == "Tím CH-1" and g["project_number"] == "CH-1" and g["is_admin"] is True
    assert {x["user_id"] for x in g["members"]} == {str(owner.id), str(pm.id)}
    await post(client, pm, f"/chat/conversations/{g['id']}/members", {"user_ids": [str(foreman.id)]}, 403)
    g = await post(client, owner, f"/chat/conversations/{g['id']}/members", {"user_ids": [str(foreman.id)]})
    assert g["member_count"] == 3
    await post(client, foreman, f"/chat/conversations/{d['id']}/members", {"user_ids": [str(owner.id)]}, 422)   # do 1:1 nie
    await post(client, owner, f"/chat/conversations/{g['id']}/leave", expect=204)
    await get(client, owner, f"/chat/conversations/{g['id']}", 404)
    g = await get(client, pm, f"/chat/conversations/{g['id']}")
    assert g["is_admin"] is True and g["member_count"] == 2                      # správa prešla na najstaršieho člena
    sys_msgs = [m["body"] for m in await get(client, pm, f"/chat/conversations/{g['id']}/messages") if m["kind"] == "system"]
    assert sys_msgs == ["vytvoril(a) skupinu", "pridal(a) do skupiny 1 kolegov", "opustil(a) skupinu"]

    # priamy zápis do tabuliek chatu nie je povolený
    with psycopg.connect(TEST_DSN) as c:
        c.execute("SET ROLE authenticated")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE chat.members SET left_at = NULL")


async def test_attachments_markups_and_emails(client, s3):
    owner = Actor(unique_email("cha-owner"))
    org = await register(client, owner, 8900411)
    oid = org["id"]
    p = await new_project(client, owner, oid, "CHA-1")
    pm = await invite_and_join(client, owner, oid, "project_manager", [p["id"]])
    worker = await invite_and_join(client, owner, oid, "foreman")                    # nie je pridelený na stavbu
    g = await post(client, pm, f"/organizations/{oid}/chat/groups", {"title": "Porada", "user_ids": [str(owner.id), str(worker.id)]}, 201)
    cid = g["id"]

    # príloha: rozpracovanú vidí iba odosielateľ, neplatný obsah sa zahodí, platná sa zverejní
    t = await post(client, pm, f"/chat/conversations/{cid}/attachments",
                   {"file_name": "../zlé/meno.pdf", "mime_type": "application/pdf", "size_bytes": len(PDF), "body": "Zápis"}, 201)
    assert f"/chat/{cid}/{t['message_id']}/" in key_from_url(t["upload_url"])
    assert [m for m in await get(client, owner, f"/chat/conversations/{cid}/messages") if m["kind"] == "text"] == []
    assert (await get(client, pm, f"/chat/conversations/{cid}/messages"))[-1]["pending"] is True
    s3.put_object(Bucket="acm-test", Key=key_from_url(t["upload_url"]), Body=PDF, ContentType="application/pdf")
    m = await post(client, pm, f"/chat/messages/{t['message_id']}/attachment/complete")
    assert m["attachment_url"] and m["attachment_name"] == ".._zlé_meno.pdf" and m["body"] == "Zápis" and not m["pending"]
    await post(client, pm, f"/chat/messages/{t['message_id']}/attachment/complete", expect=409)
    buf = io.BytesIO()
    Image.new("RGB", (20, 20)).save(buf, format="PNG")
    t2 = await post(client, owner, f"/chat/conversations/{cid}/attachments",
                    {"file_name": "foto.png", "mime_type": "image/png", "size_bytes": len(buf.getvalue())}, 201)
    s3.put_object(Bucket="acm-test", Key=key_from_url(t2["upload_url"]), Body=b"GIF89a" + b"0" * (len(buf.getvalue()) - 6))
    await post(client, owner, f"/chat/messages/{t2['message_id']}/attachment/complete", expect=422)
    await post(client, owner, f"/chat/messages/{t2['message_id']}/attachment/complete", expect=404)          # zahodená
    await post(client, owner, f"/chat/conversations/{cid}/attachments",
               {"file_name": "x.exe", "mime_type": "application/x-msdownload", "size_bytes": 10}, 422)

    # výkres so značkami: poslať smie iba ten, kto ho vidí; príjemca bez prístupu dostane iba informáciu
    doc_id, vid = await drawing(client, s3, pm, p["id"], ps.make_pdf([["Pôdorys"]]))
    await post(client, worker, f"/chat/conversations/{cid}/messages", {"markup_version_id": vid, "markup_page": 1}, 422)
    await post(client, pm, f"/chat/conversations/{cid}/messages", {"body": "Pozrite mrak", "markup_version_id": vid, "markup_page": 1}, 201)
    mine = (await get(client, owner, f"/chat/conversations/{cid}/messages"))[-1]["markup"]
    assert mine["accessible"] is True and mine["document_id"] == doc_id and mine["title"] == "Pôdorysy" and mine["page"] == 1
    theirs = (await get(client, worker, f"/chat/conversations/{cid}/messages"))[-1]["markup"]
    assert theirs == {"version_id": vid, "page": 1, "project_id": None, "document_id": None, "title": None, "version_no": None,
                      "accessible": False}

    # e-maily: najviac jeden za hodinu na konverzáciu a príjemcu; stlmenie a vypnutie v nastaveniach platia
    mails = chat_mails(oid)
    to = {x[0] for x in mails}
    assert to == {str(owner.id), str(worker.id)} and len(mails) == 2                 # 3 správy od PM → 1 e-mail každému
    assert all(x[3] == f"/chat/{cid}" and "Porada" in x[1] for x in mails)
    with psycopg.connect(TEST_DSN) as c:
        c.execute("DELETE FROM core.email_outbox WHERE organization_id = %s AND kind = 'chat_message'", [oid])
    await post(client, worker, f"/chat/conversations/{cid}/mute", {"muted": True}, 204)
    r = await client.put(f"{API}/organizations/{oid}/notification-prefs", headers=owner.headers, json={"email_chat": False})
    assert r.status_code == 200 and r.json()["email_chat"] is False
    await post(client, pm, f"/chat/conversations/{cid}/messages", {"body": "Ďalšia správa"}, 201)
    assert chat_mails(oid) == []
    d = await post(client, owner, f"/organizations/{oid}/chat/direct", {"user_id": str(pm.id)})
    await post(client, owner, f"/chat/conversations/{d['id']}/messages", {"body": "Súkromne: zavolaj mi"}, 201)
    mails = chat_mails(oid)
    assert len(mails) == 1 and mails[0][0] == str(pm.id) and "zavolaj mi" in mails[0][2] and "súkromnej správe" in mails[0][2]

    # ochrana pred zahltením
    with psycopg.connect(TEST_DSN) as c:
        c.execute("INSERT INTO chat.messages (conversation_id, organization_id, sender_id, body)"
                  " SELECT %s, %s, %s, 'spam ' || g FROM generate_series(1, 30) g", [d["id"], oid, str(owner.id)])
    await post(client, owner, f"/chat/conversations/{d['id']}/messages", {"body": "ešte jedna"}, 429)
