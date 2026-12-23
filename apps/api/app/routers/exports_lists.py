"""Zoznamy v Exceli, protokoly v PDF, harmonogram do kalendára a záloha údajov firmy."""

import csv
import io
import json
import zipfile
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from psycopg import AsyncConnection, sql

from ..attendance_report import _safe
from ..deps import user_db
from ..diary_pdf import TZ
from ..protocol_pdf import build_change_pdf, build_inspection_pdf, build_schedule_ics, build_schedule_pdf
from ..schemas_procurement import PoStatus
from ..xlsx import Sheet, workbook
from .changes import _change
from .diary import TASK_SELECT
from .exports import MAX_ROWS, MAX_ZIP, _file, _log, _org_name
from .fleet import list_costs, list_fuel, list_maintenance, list_vehicles
from .procurement import list_orders, list_suppliers
from .quality import ISSUE_ORDER, ISSUE_SELECT, _inspection
from .schedule import _schedule
from .stock import list_materials, stock_levels
from .stock_ops import get_inventory
from .workforce import _has, _org_member, list_employees

router = APIRouter(tags=["Exporty"])
What = Literal["employees", "suppliers", "orders", "tasks", "issues", "stock", "fleet"]

PO = {
    "draft": "návrh",
    "submitted": "čaká na schválenie",
    "approved": "schválená",
    "partially_received": "čiastočne dodaná",
    "received": "dodaná",
    "closed": "uzavretá",
    "cancelled": "stornovaná",
}
TASK = {"open": "nová", "in_progress": "rieši sa", "done": "hotová", "cancelled": "zrušená"}
PRIORITY = {"low": "nízka", "normal": "bežná", "high": "vysoká", "urgent": "urgentná"}
ISSUE = {"open": "otvorený", "resolved": "čaká na overenie", "verified": "overený", "cancelled": "zrušený"}
SEVERITY = {"low": "nízka", "medium": "stredná", "high": "vysoká", "critical": "kritická"}
EMPLOYMENT = {"employee": "zamestnanec", "contractor": "živnostník", "agency": "agentúrny"}
SUPPLIER = {"supplier": "dodávateľ", "subcontractor": "subdodávateľ", "both": "dodávateľ aj subdodávateľ"}
ITEM = {"consumable": "spotrebný materiál", "tool": "náradie", "small_asset": "drobný inventár", "packaging": "vratný obal"}
FUEL = {
    "diesel": "nafta",
    "petrol": "benzín",
    "lpg": "LPG",
    "cng": "CNG",
    "electric": "elektrina",
    "hybrid": "hybrid",
    "none": "bez pohonu",
}
OWNERSHIP = {"own": "vlastné", "leasing": "leasing", "rental": "prenájom"}
TECH = {"ok": "v poriadku", "needs_service": "potrebuje servis", "broken": "porucha", "out_of_service": "mimo prevádzky"}
MAINT = {"planned": "naplánované", "done": "hotové", "cancelled": "zrušené"}
LINE = {
    "match": "sedí",
    "shortage": "manko",
    "surplus": "prebytok",
    "not_found": "nenájdené",
    "unchecked": "neskontrolované",
    "counted": "spočítané",
}


def _t(labels: dict, v) -> str | None:
    v = getattr(v, "value", v)
    return labels.get(v, v)


def _yes(v: bool) -> str:
    return "áno" if v else "nie"


def _day(v: datetime | None) -> date | None:
    return v.astimezone(TZ).date() if v else None


def _site(number: str | None, name: str | None) -> str | None:
    return " ".join(filter(None, [number, name])) or None


async def _rows(conn: AsyncConnection, query: str, params: list) -> list[dict]:
    return await (await conn.execute(query, params)).fetchall()


# ------------------------------------------------------------ zoznamy; každý použije rovnaké oprávnenia ako obrazovka
async def _employees(conn: AsyncConnection, org: UUID, project: UUID | None, status: str | None) -> list[Sheet]:
    rows = await list_employees(org, True, conn)
    cards = {c["employee_id"]: c for c in await _rows(
        conn, "SELECT employee_id, department, hire_date, termination_date, phone, email FROM workforce.employee_cards"
              " WHERE organization_id = %s", [org])}
    rates = await _has(conn, org, "employees.rates.read")
    head = ["Os. číslo", "Priezvisko", "Meno", "Pozícia", "Druh", "Oddelenie", "Telefón", "E-mail", "Nástup", "Ukončenie", "Aktívny"]
    out = []
    for e in rows:
        c = cards.get(e.id, {})
        out.append([e.personal_number, e.last_name, e.first_name, e.position, _t(EMPLOYMENT, e.employment_type), c.get("department"),
                    c.get("phone"), c.get("email"), c.get("hire_date"), c.get("termination_date"), _yes(e.is_active),
                    *([e.hourly_cost] if rates else [])])
    return [("Zamestnanci", "zamestnanci", head + (["Hodinový náklad"] if rates else []), out)]


async def _suppliers(conn: AsyncConnection, org: UUID, project: UUID | None, status: str | None) -> list[Sheet]:
    rows = await list_suppliers(org, None, None, True, conn)
    head = ["Názov", "Druh", "IČO", "DIČ", "IČ DPH", "Adresa", "Kontakt", "E-mail", "Telefón", "IBAN", "Činnosť", "Hodnotenie",
            "Objednávky", "Aktívny", "Poznámka"]
    return [("Dodávatelia", "dodávatelia", head, [
        [s.name, _t(SUPPLIER, s.kind), s.ico, s.dic, s.ic_dph, s.address, s.contact_person, s.email, s.phone, s.iban, s.trades, s.rating,
         s.orders, _yes(s.is_active), s.note] for s in rows])]


async def _orders(conn: AsyncConnection, org: UUID, project: UUID | None, status: str | None) -> list[Sheet]:
    if status and status not in PO:
        raise HTTPException(422, "Neznámy stav objednávky.")
    rows = [o for o in await list_orders(org, PoStatus(status) if status else None, "all", None, conn) if project in (None, o.project_id)]
    ids = [o.id for o in rows]
    lines = await _rows(
        conn, "SELECT l.order_id, l.description, l.unit, l.quantity, l.received_qty, l.unit_price, l.vat_rate, l.net_amount, l.budget_code"
              " FROM procurement.purchase_order_lines l WHERE l.order_id = ANY(%s) ORDER BY l.position", [ids])
    by = {}
    for ln in lines:
        by.setdefault(ln["order_id"], []).append(ln)
    return [
        ("Objednávky", "objednávky",
         ["Číslo", "Predmet", "Dodávateľ", "Stavba", "Stav", "Termín dodania", "Bez DPH", "DPH", "Spolu", "Mena", "Objednal", "Schválil",
          "Schválená"],
         [[o.number, o.title, o.supplier_name, _site(o.project_number, o.project_name), _t(PO, o.status), o.delivery_date, o.total_net,
           o.total_vat, o.total_gross, o.currency, o.submitted_by_name, o.approved_by_name, _day(o.approved_at)] for o in rows]),
        ("Položky", "položky objednávok",
         ["Objednávka", "Dodávateľ", "Popis", "Množstvo", "MJ", "Dodané", "Zostáva dodať", "Cena za MJ", "DPH %", "Bez DPH", "Mena",
          "Kód rozpočtu"],
         [[o.number or o.title, o.supplier_name, x["description"], x["quantity"], x["unit"], x["received_qty"],
           max(x["quantity"] - x["received_qty"], Decimal(0)), x["unit_price"], x["vat_rate"], x["net_amount"], o.currency,
           x["budget_code"]]
          for o in rows for x in by.get(o.id, [])]),
    ]


async def _tasks(conn: AsyncConnection, org: UUID, project: UUID | None, status: str | None) -> list[Sheet]:
    rows = await _rows(conn, TASK_SELECT + " WHERE t.organization_id = %s AND (%s::uuid IS NULL OR t.project_id = %s)"
                       " ORDER BY t.status IN ('done', 'cancelled'), t.due_date NULLS LAST, t.created_at LIMIT %s",
                       [org, project, project, MAX_ROWS])
    return [("Úlohy", "úlohy", ["Stavba", "Úloha", "Popis", "Rieši", "Termín", "Priorita", "Stav", "Po termíne", "Dokončená"], [
        [_site(t["project_number"], t["project_name"]), t["title"], t["description"], t["assignee_name"], t["due_date"],
         _t(PRIORITY, t["priority"]), _t(TASK, t["status"]), _yes(t["overdue"]), _day(t["completed_at"])] for t in rows])]


async def _issues(conn: AsyncConnection, org: UUID, project: UUID | None, status: str | None) -> list[Sheet]:
    rows = await _rows(conn, ISSUE_SELECT + " WHERE q.organization_id = %s AND (%s::uuid IS NULL OR q.project_id = %s)" + ISSUE_ORDER
                       + " LIMIT %s", [org, project, project, MAX_ROWS])
    head = ["Stavba", "Druh", "Nedostatok", "Popis", "Miesto", "Závažnosť", "Zodpovedá", "Subdodávateľ", "Termín", "Stav", "Po termíne",
            "Nápravné opatrenie", "Odstránenie", "Zapísaný", "Overený"]
    return [("Nedostatky", "nedostatky", head, [
        [_site(q["project_number"], q["project_name"]), "BOZP" if q["category"] == "safety" else "kvalita", q["title"], q["description"],
         q["location"], _t(SEVERITY, q["severity"]), q["responsible_name"], q["responsible_supplier_name"], q["due_date"],
         _t(ISSUE, q["status"]), _yes(q["overdue"]), q["corrective_action"], q["resolution_note"], _day(q["created_at"]),
         _day(q["verified_at"])] for q in rows])]


async def _stock(conn: AsyncConnection, org: UUID, project: UUID | None, status: str | None) -> list[Sheet]:
    items = await list_materials(org, conn, None, False, False, None, None, None, None)
    levels = await stock_levels(org, None, None, False, conn)
    return [
        ("Položky", "skladové položky",
         ["Kód", "Názov", "Druh", "Kategória", "Výrobca", "Katalógové č.", "Výrobné č.", "Dodávateľ", "MJ", "Zásoba", "Minimum",
          "Pod minimom", "Hodnota"],
         [[m.code, m.name, _t(ITEM, m.item_type), m.category, m.manufacturer, m.catalog_number, m.serial_number, m.supplier_name, m.unit,
           m.total_quantity, m.min_quantity, _yes(m.below_minimum), m.total_value] for m in items]),
        ("Po skladoch", "zásoby po skladoch", ["Sklad", "Kód", "Názov", "Množstvo", "MJ", "Priemerná cena", "Hodnota"],
         [[s.warehouse_code, s.material_code, s.material_name, s.quantity, s.unit, s.average_cost, s.value] for s in levels]),
    ]


async def _fleet(conn: AsyncConnection, org: UUID, project: UUID | None, status: str | None) -> list[Sheet]:
    vehicles = await list_vehicles(org, conn, None, None, None, True, False)
    fuel = await list_fuel(org, conn, None, None, None, False, MAX_ROWS)
    costs = await list_costs(org, conn, None, None, None, False, MAX_ROWS)
    service = await list_maintenance(org, conn, None, None)
    return [
        ("Vozidlá", "vozidlá a stroje",
         ["Kód", "Názov", "EČV", "Výrobca", "Model", "Rok", "VIN", "Palivo", "Km", "Motohodiny", "Vlastníctvo", "Stav", "Vodič", "Stavba",
          "Aktívne"],
         [[v["code"], v["name"], v["plate"], v["manufacturer"], v["model"], v["year"], v["vin"], _t(FUEL, v["fuel_type"]), v["odometer_km"],
           v["engine_hours"], _t(OWNERSHIP, v["ownership"]), _t(TECH, v["tech_state"]), v["driver_name"],
           _site(v["project_number"], v["project_name"]), _yes(v["is_active"])] for v in vehicles]),
        ("Tankovania", "tankovania za posledný rok",
         ["Dátum", "Vozidlo", "Vodič", "Čerpacia stanica", "Palivo", "Litre", "Bez DPH", "Mena", "Km", "Motohodiny", "l/100 km", "Doklad",
          "Stavba", "Zrušené"],
         [[_day(f["fueled_at"]), f["vehicle_code"], f["driver_name"], f["station"], _t(FUEL, f["fuel_type"]), f["liters"], f["total_net"],
           f["currency"], f["odometer_km"], f["engine_hours"], f["liters_100km"], f["document_number"], f["project_number"],
           _yes(f["status"] == "cancelled")] for f in fuel]),
        ("Náklady", "náklady vozidiel za posledný rok",
         ["Dátum", "Vozidlo", "Suma bez DPH", "Mena", "Dodávateľ", "Doklad", "Popis", "Stavby", "Zrušený"],
         [[c["cost_date"], c["vehicle_code"], c["amount"], c["currency"], c["supplier_name"], c["document_number"], c["description"],
           ", ".join(a["project_number"] or "" for a in c["allocations"]), _yes(c["status"] == "cancelled")] for c in costs]),
        ("Servis", "servis a kontroly",
         ["Vozidlo", "Úkon", "Stav", "Termín", "Termín km", "Termín mth", "Vykonané", "Dodávateľ", "Bez DPH", "Poznámka"],
         [[m["vehicle_code"], m["title"], _t(MAINT, m["status"]), m["due_date"], m["due_km"], m["due_hours"], m["done_date"],
           m["supplier_name"], m["cost_net"], m["note"]] for m in service]),
    ]


LISTS = {
    "employees": (_employees, "zamestnanci", ("employees.read",)),
    "suppliers": (_suppliers, "dodavatelia", ()),
    "orders": (_orders, "objednavky", ()),
    "tasks": (_tasks, "ulohy", ()),
    "issues": (_issues, "nedostatky", ()),
    "stock": (_stock, "sklad", ("stock.read",)),
    "fleet": (_fleet, "vozovy-park", ()),
}


@router.get("/organizations/{org_id}/lists/{what}.xlsx", summary="Zoznam v Exceli", response_class=Response)
async def list_xlsx(
    org_id: UUID,
    what: What,
    project_id: UUID | None = None,
    status: str | None = Query(None, max_length=30),
    conn: AsyncConnection = Depends(user_db),
) -> Response:
    await _org_member(conn, org_id)
    load, name, perms = LISTS[what]
    for p in perms:
        if not await _has(conn, org_id, p):
            raise HTTPException(403, "Na tento zoznam nemáte oprávnenie.")
    org = await _org_name(conn, org_id)
    sheets = [(n, f"{org}: {title}" + (f" (prvých {MAX_ROWS})" if len(rows) == MAX_ROWS else ""), head, rows)
              for n, title, head, rows in await load(conn, org_id, project_id, status)]
    await _log(conn, org_id, f"list_{what}", {"rows": len(sheets[0][3])})
    return _file(await run_in_threadpool(workbook, sheets), f"{name}-{date.today()}.xlsx")


@router.get("/stock/inventories/{inv_id}/export", summary="Inventúrny súpis v Exceli", response_class=Response)
async def inventory_xlsx(inv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    inv = await get_inventory(inv_id, conn)
    org = await _org_name(conn, inv["organization_id"])
    sheet: Sheet = (
        "Inventúrny súpis",
        f"{org}: inventúra {inv['name']}, sklad {inv['warehouse_code']} {inv['warehouse_name']}, "
        f"{inv['starts_on']:%d.%m.%Y} – {inv['deadline']:%d.%m.%Y}",
        ["Kód", "Názov", "Kategória", "Pozícia", "MJ", "Evidované", "Napočítané", "Rozdiel", f"Rozdiel ({inv['currency']})", "Stav",
         "Počítal", "Dňa"],
        [[x["code"], x["name"], x["category"], x["location_code"], x["unit"], x["expected"], x["counted"], x["diff"], x["diff_value"],
          _t(LINE, x["state"]), x["counted_by_name"], _day(x["counted_at"])] for x in inv["lines"]],
    )
    await _log(conn, inv["organization_id"], "inventory", {"inventory": str(inv_id)})
    return _file(await run_in_threadpool(workbook, [sheet]), f"inventura-{inv['starts_on']}.xlsx")


# ------------------------------------------------------------ PDF a kalendár
async def _head(conn: AsyncConnection, project_id: UUID) -> dict:
    row = await (await conn.execute(
        "SELECT o.name AS org, p.project_number, p.project_number || ' ' || p.name AS project, p.client_name, l.image AS logo"
        " FROM projects.projects p JOIN core.organizations o ON o.id = p.organization_id"
        " LEFT JOIN core.organization_logos l ON l.organization_id = o.id WHERE p.id = %s", [project_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    return {**row, "logo": bytes(row["logo"]) if row["logo"] else None}


@router.get("/inspections/{inspection_id}/pdf", summary="Protokol kontroly v PDF", response_class=Response)
async def inspection_pdf(inspection_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    i = await _inspection(conn, inspection_id)
    h = await _head(conn, i.project_id)
    body = await run_in_threadpool(build_inspection_pdf, i, h["org"], h["project"], h["logo"])
    return _file(body, f"protokol-{i.inspection_date}.pdf", "application/pdf")


@router.get("/change-orders/{co_id}/pdf", summary="Zmenový list v PDF pre investora", response_class=Response)
async def change_pdf(co_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    c = await _change(conn, co_id)
    h = await _head(conn, c.project_id)
    consent = await (await conn.execute("SELECT * FROM outbound.change_consent(%s)", [co_id])).fetchone()
    body = await run_in_threadpool(build_change_pdf, c, h["org"], h["project"], h["client_name"], h["logo"], consent)
    return _file(body, f"zmenovy-list-{c.code}.pdf", "application/pdf")


@router.get("/projects/{project_id}/schedule/export", summary="Harmonogram v PDF alebo do kalendára", response_class=Response)
async def schedule_export(
    project_id: UUID, format: Literal["pdf", "ics"] = "pdf", conn: AsyncConnection = Depends(user_db)
) -> Response:
    s = await _schedule(conn, project_id)
    if not s.activities:
        raise HTTPException(422, "Harmonogram zatiaľ nemá žiadne činnosti.")
    h = await _head(conn, project_id)
    if format == "ics":
        return _file(build_schedule_ics(s, h["project"]), f"harmonogram-{project_id}.ics", "text/calendar; charset=utf-8")
    body = await run_in_threadpool(build_schedule_pdf, s, h["org"], h["project"], h["logo"])
    return _file(body, f"harmonogram-{date.today()}.pdf", "application/pdf")


# ------------------------------------------------------------ záloha
# Bez súkromných správ, konverzácií s AI, technických záznamov, polohy vozidiel a sledovania prístupov.
BACKUP_SCHEMAS = ["projects", "budgets", "controlling", "finance", "procurement", "changes", "workflow", "schedule", "tasks", "diary",
                  "quality", "stock", "fleet", "workforce", "attendance", "documents", "passport", "outbound"]
BACKUP_SKIP = {"documents.text_chunks", "documents.text_index", "fleet.gps_rejections", "fleet.fuel_readings", "fleet.fuel_events",
               "fleet.daily_stats", "fleet.gateways", "fleet.devices", "fleet.notice_acks", "attendance.photo_views",
               "attendance.sync_issues", "attendance.devices", "stock.qr_codes", "passport.codes",
               "schedule.calendar_links"}
BACKUP_COLUMNS = """
SELECT c.table_schema || '.' || c.table_name AS t, array_agg(c.column_name::text ORDER BY c.ordinal_position) AS cols
FROM information_schema.columns c JOIN information_schema.tables b USING (table_schema, table_name)
WHERE c.table_schema = ANY(%s) AND b.table_type = 'BASE TABLE' AND c.data_type NOT IN ('bytea', 'tsvector')
  AND c.column_name !~ '(token|secret|hash|public_key|dedup_key|storage_key|photo_key)'
  AND has_column_privilege(format('%%I.%%I', c.table_schema, c.table_name)::regclass, c.column_name, 'SELECT')
GROUP BY 1 HAVING bool_or(c.column_name = 'organization_id') ORDER BY 1"""


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict | list):
        return json.dumps(v, ensure_ascii=False, default=str)
    return _safe(v) if isinstance(v, str) else str(v)


def _csv(cols: list[str], rows: list[dict]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(cols)
    w.writerows([_cell(r[c]) for c in cols] for r in rows)
    return ("\ufeff" + out.getvalue()).encode()


@router.get("/organizations/{org_id}/backup", summary="Záloha údajov firmy (ZIP, iba vlastník)", response_class=Response)
async def backup(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _org_member(conn, org_id)
    if not (await (await conn.execute("SELECT attendance.is_owner(%s) AS ok", [org_id])).fetchone())["ok"]:
        raise HTTPException(403, "Zálohu údajov môže stiahnuť iba vlastník firmy.")
    org = await _org_name(conn, org_id)
    files: list[tuple[str, bytes]] = []
    counts = []
    people = await _rows(conn, "SELECT DISTINCT ur.user_id AS id, core.colleague_name(%s, ur.user_id) AS name FROM core.user_roles ur"
                               " WHERE ur.organization_id = %s ORDER BY 2", [org_id, org_id])
    files.append(("pouzivatelia.csv", _csv(["id", "name"], people)))
    for t in await _rows(conn, BACKUP_COLUMNS, [BACKUP_SCHEMAS]):
        if t["t"] in BACKUP_SKIP:
            continue
        rows = await (await conn.execute(
            sql.SQL("SELECT {} FROM {} WHERE organization_id = %s").format(
                sql.SQL(", ").join(map(sql.Identifier, t["cols"])), sql.Identifier(*t["t"].split("."))), [org_id])).fetchall()
        if rows:
            files.append((f"{t['t']}.csv", await run_in_threadpool(_csv, t["cols"], rows)))
            counts.append(f"{t['t']}: {len(rows)}")
    notes = [
        f"{org}: záloha údajov z {datetime.now(TZ):%d.%m.%Y %H:%M}", "",
        "Každý súbor CSV je jedna tabuľka (oddeľovač ; a kódovanie UTF-8). Otvoríte ho v Exceli. Čas je v UTC.",
        "Riadky spájajú stĺpce id, project_id, employee_id a podobne. Mená používateľov sú v pouzivatelia.csv.",
        "Text, ktorý by Excel vykonal ako vzorec (začína znakom = + - @), má na začiatku apostrof.", "",
        "V zálohe NIE SÚ: nahrané súbory a fotky, PIN kódy, heslá, hodinové sadzby, správy z chatu, konverzácie s AI,",
        "záznam auditu a podrobný záznam GPS polohy vozidiel.",
        "Záloha slúži na vlastný archív. Aplikácia z nej údaje automaticky neobnoví.",
        "Obsahuje osobné údaje. Uložte ju na bezpečné miesto.", "", "Počet záznamov:", *counts,
    ]
    files.append(("citaj.txt", ("\ufeff" + "\r\n".join(notes)).encode()))

    def pack() -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, body in files:
                z.writestr(name, body)
        return out.getvalue()

    body = await run_in_threadpool(pack)
    if len(body) > MAX_ZIP:
        raise HTTPException(413, "Záloha je väčšia, než server dovolí stiahnuť naraz. Napíšte správcovi aplikácie.")
    await _log(conn, org_id, "backup", {"tables": len(counts)})
    return _file(body, f"zaloha-{date.today()}.zip", "application/zip")
