"""Ukážkové (vymyslené) údaje pre lokálny vývoj, testy obrazoviek a testovaciu databázu Preview. Nikdy nie pre ostrú databázu.

Použitie (čistá lokálna databáza s migráciami a náhradou auth.users, pozri supabase/tests):
  ACM_DATABASE_URL=… ACM_SUPABASE_JWT_SECRET=… uv run python scripts/seed_demo.py
"""
import asyncio
import os
import sys
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

import jwt
import psycopg
from httpx import ASGITransport, AsyncClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
API = "/api/v1"
TODAY = date.today()
OWNER = ("11111111-1111-4111-8111-111111111111", "demo@example.sk", "Lenka Ukážková")
WORKER = ("22222222-2222-4222-8222-222222222222", "robotnik@example.sk", "Peter Murár")


def day(offset: int) -> str:
    return str(TODAY + timedelta(days=offset))


def headers(user: tuple[str, str, str]) -> dict:
    now = int(time.time())
    token = jwt.encode({"sub": user[0], "email": user[1], "aud": "authenticated", "role": "authenticated", "iat": now,
                        "exp": now + 3600, **({"iss": iss} if (iss := os.environ.get("ACM_JWT_ISSUER")) else {})},
                       os.environ["ACM_SUPABASE_JWT_SECRET"], algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


async def main() -> None:
    if "localhost" not in os.environ["ACM_DATABASE_URL"] and "127.0.0.1" not in os.environ["ACM_DATABASE_URL"]:
        raise SystemExit("Ukážkové údaje sa smú vytvoriť iba v lokálnej databáze.")
    with psycopg.connect(os.environ["ACM_DATABASE_URL"], autocommit=True) as conn:
        for uid, email, name in (OWNER, WORKER):
            conn.execute("INSERT INTO auth.users (id, email, email_confirmed_at, raw_user_meta_data) VALUES (%s, %s, now(), %s)",
                         (uuid.UUID(uid), email, psycopg.types.json.Jsonb({"full_name": name})))

    from app.db import close_pool
    from app.main import create_app

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://seed") as client:
        async def call(method: str, path: str, body: dict | None = None, user=OWNER):
            r = await client.request(method, API + path, headers=headers(user), json=body)
            if r.status_code >= 400:
                raise SystemExit(f"{method} {path}: {r.status_code} {r.text}")
            return r.json() if r.content else None

        org = await call("POST", "/organizations", {
            "name": "Ukážkové stavby s.r.o.", "ico": "10000003", "dic": "2020123456", "ic_dph": "SK2020123456", "street": "Vzorová 12",
            "city": "Košice", "postal_code": "040 01", "email": "info@example.sk", "bank_iban": "SK31 1200 0000 1987 4263 7541"})
        oid = org["id"]

        projects = []
        for number, name, client_name, address, value, start, end, status in [
            ("2026-01", "Bytový dom Záhrady", "Záhrady Development a.s.", "Jarná 8, Košice", "1840000", -210, 160, "in_progress"),
            ("2026-02", "Rodinný dom Čermeľ", "Manželia Ďurčoví", "Čermeľská 41, Košice", "268000", -120, 45, "in_progress"),
            ("2026-03", "Zateplenie školy Ľubotice", "Obec Ľubotice", "Školská 2, Ľubotice", "412500", -300, -5, "handover"),
            ("2026-04", "Výrobná hala Šaca", "Šťastný Metal s.r.o.", "Železiarenská 15, Košice-Šaca", "2350000", 30, 420, "contracted"),
            ("2027-01", "Rekonštrukcia polikliniky", "Mesto Prešov", "Hlavná 100, Prešov", "985000", 90, 400, "offer")]:
            p = await call("POST", f"/organizations/{oid}/projects", {
                "project_number": number, "name": name, "client_name": client_name, "site_address": address,
                "contract_value": value, "start_date": day(start), "end_date": day(end)})
            projects.append(await call("PATCH", f"/projects/{p['id']}", {"status": status, "version": p["version"]}))
        p1, p2, p3 = projects[0]["id"], projects[1]["id"], projects[2]["id"]

        # Rozpočet a harmonogram stavieb v realizácii.
        for pid, scale in ((p1, 6), (p2, 1)):
            b = await call("POST", f"/projects/{pid}/budgets", {"name": "Rozpočet stavby"})
            for code, name, unit, qty, cost, price, kind in [
                ("01", "Zemné práce", "m3", 420, "28", "39", "subcontract"), ("02", "Základy a betonáže", "m3", 180, "145", "198", "material"),
                ("03", "Murivo", "m2", 640, "52", "71", "labor"), ("04", "Strecha", "m2", 310, "88", "121", "material"),
                ("05", "Elektroinštalácia", "kpl", 1, "21000", "28500", "subcontract")]:
                await call("POST", f"/budgets/{b['id']}/items", {"code": code, "name": name, "unit": unit, "quantity": str(qty * scale),
                                                                "unit_cost": cost, "unit_price": price, "cost_type": kind})
            b = await call("GET", f"/budgets/{b['id']}")
            await call("POST", f"/budgets/{b['id']}/approve", {"version": b["version"]})
            phase = await call("POST", f"/projects/{pid}/schedule/phases", {"name": "Hrubá stavba"})
            for name, start, end, pct, status in [
                ("Zemné práce", -110, -90, "100", "done"), ("Základy", -89, -60, "100", "done"), ("Murivo 1. až 3. NP", -58, 10, "65", "in_progress"),
                ("Strecha", 11, 32, "0", "new"), ("Elektroinštalácia", 20, 42, "0", "new")]:
                s = await call("POST", f"/projects/{pid}/schedule/activities", {"name": name, "start_date": day(start), "end_date": day(end),
                                                                              "phase_id": phase["id"]})
                a = next(x for x in s["activities"] if x["name"] == name)
                if pct != "0":
                    await call("PATCH", f"/schedule-activities/{a['id']}", {"progress_pct": pct, "status": status, "version": a["version"]})

        # Faktúry za posledné mesiace; staršie uhradené, dve po splatnosti, jedna čaká na schválenie.
        n = 0
        for months in range(5, -1, -1):
            for pid, direction, partner, amount in [
                (p1, "issued", "Záhrady Development a.s.", 98000 + months * 7500), (p2, "issued", "Manželia Ďurčoví", 24000 + months * 1800),
                (p1, "received", "Betón Východ s.r.o.", 41000 + months * 4200), (p2, "received", "Stavebniny Ťahanovce a.s.", 13500 + months * 900),
                (p3, "received", "Fasády Šariš s.r.o.", 17200 - months * 600)]:
                n += 1
                issued = -30 * months - 12
                inv = await call("POST", f"/projects/{pid}/invoices", {
                    "direction": direction, "partner_name": partner, "issue_date": day(issued), "due_date": day(issued + (8 if n in (26, 28) else 21)),
                    **({"number": f"DF-{1000 + n}"} if direction == "received" else {})})
                await call("POST", f"/invoices/{inv['id']}/lines", {"description": "Stavebné práce podľa súpisu", "quantity": "1",
                                                                   "unit_price": str(amount), "vat_rate": "23"})
                if n == 30:
                    continue
                inv = await call("GET", f"/invoices/{inv['id']}")
                inv = await call("POST", f"/invoices/{inv['id']}/approve", {"version": inv["version"]})
                if months:
                    await call("POST", f"/invoices/{inv['id']}/payments", {"paid_on": day(min(issued + 18, 0)), "amount": inv["total_gross"]})

        for title, due, priority, pid in [("Objednať výťah", 1, "high", p1), ("Skontrolovať zábradlie na 2. NP", 0, "urgent", p1),
                                          ("Poslať vzorku fasády investorovi", 4, "normal", p2), ("Doplniť revíznu správu", -2, "high", p3)]:
            await call("POST", f"/projects/{pid}/tasks", {"title": title, "due_date": day(due), "priority": priority, "assignee_id": OWNER[0]})
        for offset, text in [(-3, "Murovanie obvodového muriva 2. NP, osadenie prekladov."), (-2, "Betonáž vencov, dodávka tehál."),
                             (-1, "Murovanie priečok, príprava debnenia schodiska.")]:
            await call("POST", f"/projects/{p1}/diary", {"entry_date": day(offset), "work_description": text, "workers_count": 9})

        people = []
        for first, last, rate in [("Peter", "Murár", "14.5"), ("Štefan", "Ďurica", "13.2"), ("Ľuboš", "Žilka", "15.8"), ("Mária", "Kráľová", "17")]:
            e = await call("POST", f"/organizations/{oid}/employees", {"first_name": first, "last_name": last})
            await call("PUT", f"/employees/{e['id']}/hourly-cost", {"hourly_cost": rate})
            people.append(e["id"])
        ids = [(await call("POST", f"/projects/{p1}/time-entries", {"employee_id": e, "work_date": day(-1), "hours": "8"}))["id"] for e in people]
        await call("POST", "/time-entries/submit", {"ids": ids})

        wh = await call("POST", f"/organizations/{oid}/warehouses", {"code": "HL", "name": "Hlavný sklad"})
        for code, name, unit, qty, price, low in [("CEM", "Cement 25 kg", "ks", "38", "4.90", "60"), ("TEH", "Tehla brúsená 30", "ks", "2400", "2.35", "500"),
                                                  ("ROX", "Výstuž Ø 12 mm", "kg", "820", "1.12", "1000")]:
            m = await call("POST", f"/organizations/{oid}/materials", {"code": code, "name": name, "unit": unit, "min_quantity": low})
            await call("POST", f"/warehouses/{wh['id']}/receipts", {"material_id": m["id"], "quantity": qty, "unit_price": price, "movement_date": day(-6)})

        # Druhý účet s rolou robotníka: iné menu a menej oprávnení.
        role = next(r["id"] for r in await call("GET", f"/organizations/{oid}/roles") if r["code"] == "employee")
        invite = await call("POST", f"/organizations/{oid}/invitations", {"email": WORKER[1], "role_id": role, "project_ids": [p1]})
        await call("POST", "/invitations/accept", {"token": invite["accept_url"].rsplit("/", 1)[1]}, WORKER)
    await close_pool()
    print("Ukážkové údaje sú pripravené:", oid)


if __name__ == "__main__":
    asyncio.run(main())
