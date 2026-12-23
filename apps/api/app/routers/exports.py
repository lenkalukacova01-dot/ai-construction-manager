"""Exporty pre účtovníčku a vedenie: faktúry a cash flow v Exceli a mesačný balík (ZIP) s podkladmi."""

import io
import zipfile
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from ..deps import user_db
from ..invoice_pdf import _n
from ..mrp_xml import build as build_mrp
from ..mrp_xml import doc_number
from ..schemas_finance import Direction, InvoiceStatus
from ..xlsx import MIME, Sheet, workbook
from .finance import _detail, cash_flow, list_invoices, render_invoice
from .workforce import _has, _org_member

router = APIRouter(tags=["Exporty"])
MONTH = r"^20\d{2}-(0[1-9]|1[0-2])$"
MAX_ZIP = 4_000_000  # hosting (Vercel) neprepustí väčšiu odpoveď ako 4,5 MB
MAX_ROWS = 1000
STATUS = {"draft": "návrh", "approved": "schválená", "cancelled": "stornovaná"}
VAT = {"standard": "tuzemsko", "reverse_charge": "prenesenie daňovej povinnosti", "exempt": "oslobodené"}
METHOD = {"bank": "banka", "cash": "hotovosť", "card": "karta", "offset": "zápočet"}
INVOICE_HEAD = [
    "Číslo",
    "Partner",
    "IČO",
    "DIČ",
    "IČ DPH",
    "Vystavená",
    "Dodanie",
    "Splatnosť",
    "VS",
    "Režim DPH",
    "Bez DPH",
    "DPH",
    "Spolu",
    "Mena",
    "Uhradené",
    "Zostáva",
    "Stav",
    "Stavba",
]


def _invoice_row(i) -> list:
    return [
        i.number,
        i.partner_name,
        i.partner_ico,
        i.partner_dic,
        i.partner_ic_dph,
        i.issue_date,
        i.tax_point_date,
        i.due_date,
        i.variable_symbol,
        VAT.get(i.vat_mode.value, i.vat_mode.value),
        i.total_net,
        i.total_vat,
        i.total_gross,
        i.currency,
        i.paid_amount,
        i.remaining if i.status == InvoiceStatus.approved else Decimal(0),
        STATUS.get(i.status.value, i.status.value),
        " ".join(filter(None, [i.project_number, i.project_name])),
    ]


def _file(body: bytes, name: str, mime: str = MIME) -> Response:
    return Response(body, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def _org_name(conn: AsyncConnection, org_id: UUID) -> str:
    return (await (await conn.execute("SELECT name FROM core.organizations WHERE id = %s", [org_id])).fetchone())["name"]


async def _log(conn: AsyncConnection, org_id: UUID, what: str, details: dict) -> None:
    await conn.execute("SELECT outbound.log_export(%s, %s, %s)", [org_id, what, Jsonb(details)])


@router.get("/organizations/{org_id}/invoices.xlsx", summary="Faktúry v Exceli (rovnaké filtre ako zoznam)", response_class=Response)
async def invoices_xlsx(
    org_id: UUID,
    conn: AsyncConnection = Depends(user_db),
    project_id: UUID | None = None,
    direction: Direction | None = None,
    status: InvoiceStatus | None = None,
    unpaid: bool = False,
    overdue: bool = False,
    q: str | None = Query(None, max_length=100),
) -> Response:
    await _org_member(conn, org_id)
    rows = await list_invoices(org_id, conn, project_id, direction, status, unpaid, overdue, q, MAX_ROWS, 0)
    title = f"{await _org_name(conn, org_id)}: faktúry"
    if len(rows) == MAX_ROWS:
        title += f" (prvých {MAX_ROWS}, zvyšok zúžte filtrom)"
    sheets: list[Sheet] = [
        (name, f"{title}, {name.lower()}", INVOICE_HEAD, [_invoice_row(r) for r in rows if r.direction == d])
        for d, name in ((Direction.issued, "Vydané"), (Direction.received, "Prijaté"))
        if direction in (None, d)
    ]
    await _log(conn, org_id, "invoices", {"rows": len(rows)})
    return _file(await run_in_threadpool(workbook, sheets), f"faktury-{date.today()}.xlsx")


@router.get("/organizations/{org_id}/cash-flow.xlsx", summary="Cash flow v Exceli", response_class=Response)
async def cash_flow_xlsx(
    org_id: UUID, date_from: date, date_to: date, project_id: UUID | None = None, conn: AsyncConnection = Depends(user_db)
) -> Response:
    await _org_member(conn, org_id)
    cf = await cash_flow(org_id, date_from, date_to, project_id, conn)
    rows, running = [], {}
    for r in sorted(cf.rows, key=lambda x: (x.currency, x.month)):
        diff = r.income_actual + r.income_expected - r.expense_actual - r.expense_expected
        running[r.currency] = running.get(r.currency, Decimal(0)) + diff
        rows.append(
            [
                r.month.strftime("%m/%Y"),
                r.currency,
                r.income_actual,
                r.expense_actual,
                r.income_expected,
                r.expense_expected,
                diff,
                running[r.currency],
            ]
        )
    sheet: Sheet = (
        "Cash flow",
        f"{await _org_name(conn, org_id)}: cash flow",
        ["Mesiac", "Mena", "Príjmy skutočné", "Výdavky skutočné", "Príjmy očakávané", "Výdavky očakávané", "Rozdiel", "Kumulovane"],
        rows,
    )
    await _log(conn, org_id, "cash_flow", {"from": str(date_from), "to": str(date_to)})
    return _file(await run_in_threadpool(workbook, [sheet]), f"cash-flow-{date_from:%Y-%m}-{date_to:%Y-%m}.xlsx")


@router.get("/organizations/{org_id}/accountant-package", summary="Mesačný balík pre účtovníčku (ZIP)", response_class=Response)
async def accountant_package(
    org_id: UUID, month: str = Query(..., pattern=MONTH), pdf: bool = True, conn: AsyncConnection = Depends(user_db)
) -> Response:
    await _org_member(conn, org_id)
    if not await _has(conn, org_id, "invoice.read.all"):
        raise HTTPException(403, "Balík môže stiahnuť iba používateľ, ktorý vidí všetky faktúry firmy.")
    start = date.fromisoformat(month + "-01")
    end = date(start.year + start.month // 12, start.month % 12 + 1, 1)
    org, label = await _org_name(conn, org_id), f"{start:%m/%Y}"

    # Do mesiaca patrí faktúra podľa dátumu dodania (DUZP). Návrhy sa vynechajú, stornované ostanú označené.
    ids = [
        r["id"]
        for r in await (
            await conn.execute(
                "SELECT id FROM finance.invoices WHERE organization_id = %s AND status <> 'draft' AND tax_point_date >= %s AND"
                " tax_point_date < %s"
                " ORDER BY direction, number",
                [org_id, start, end],
            )
        ).fetchall()
    ]
    invoices = [await _detail(conn, i) for i in ids]
    drafts = (
        await (
            await conn.execute(
                "SELECT count(*) AS n FROM finance.invoices WHERE organization_id = %s AND status = 'draft' AND tax_point_date >="
                " %s AND tax_point_date < %s",
                [org_id, start, end],
            )
        ).fetchone()
    )["n"]
    payments = await (
        await conn.execute(
            "SELECT p.paid_on, i.direction::text AS direction, i.number, i.partner_name, i.variable_symbol, p.amount,"
            " i.currency::text AS currency,"
            " p.method::text AS method, p.note FROM finance.payments p JOIN finance.invoices i ON i.id = p.invoice_id"
            " WHERE p.organization_id = %s AND p.paid_on >= %s AND p.paid_on < %s ORDER BY p.paid_on, p.created_at",
            [org_id, start, end],
        )
    ).fetchall()
    sheets: list[Sheet] = [
        (name, f"{org}: {name.lower()} {label}", INVOICE_HEAD, [_invoice_row(i) for i in invoices if i.direction == d])
        for d, name in ((Direction.issued, "Vydané faktúry"), (Direction.received, "Prijaté faktúry"))
    ]
    vat: dict[tuple, list[Decimal]] = {}
    for i in invoices:
        if i.status == InvoiceStatus.approved:
            for v in i.vat_summary:
                acc = vat.setdefault((i.direction.value, i.vat_mode.value, v.vat_rate, i.currency), [Decimal(0), Decimal(0)])
                acc[0] += v.net
                acc[1] += v.vat
    side = {"issued": "vydaná", "received": "prijatá"}
    sheets.append(
        (
            "Rekapitulácia DPH",
            f"{org}: rekapitulácia DPH {label}",
            ["Smer", "Režim", "Sadzba %", "Základ", "DPH", "Mena"],
            [[side[d], VAT.get(m, m), rate, net, tax, cur] for (d, m, rate, cur), (net, tax) in sorted(vat.items())],
        )
    )
    sheets.append(
        (
            "Úhrady",
            f"{org}: úhrady {label}",
            ["Dátum", "Faktúra", "Číslo", "Partner", "VS", "Suma", "Mena", "Spôsob", "Poznámka"],
            [
                [
                    p["paid_on"],
                    side[p["direction"]],
                    p["number"],
                    p["partner_name"],
                    p["variable_symbol"],
                    p["amount"],
                    p["currency"],
                    METHOD.get(p["method"], p["method"]),
                    p["note"],
                ]
                for p in payments
            ],
        )
    )
    files: list[tuple[str, bytes]] = [(f"faktury-{month}.xlsx", await run_in_threadpool(workbook, sheets))]
    notes = [
        f"{org}: podklady pre účtovníctvo za {label}",
        "",
        f"Faktúry: {len(invoices)} podľa dátumu dodania v mesiaci (vrátane stornovaných, označené v stĺpci Stav).",
        f"Úhrady: {len(payments)} podľa dátumu úhrady.",
    ]
    if drafts:
        notes.append(f"POZOR: {drafts} faktúr s dodaním v tomto mesiaci je ešte rozpracovaných a v balíku nie sú.")

    people: list[Sheet] = []
    if await _has(conn, org_id, "attendance.read.all"):
        hours = await (await conn.execute("SELECT * FROM workforce.monthly_summary(%s, %s)", [org_id, start])).fetchall()
        people.append(
            (
                "Hodiny",
                f"{org}: schválené hodiny {label}",
                ["Os. číslo", "Priezvisko", "Meno", "Bežné", "Nadčas", "Noc", "Víkend", "Sviatok", "Cesta", "Spolu", "Neschválené"],
                [
                    [
                        h["personal_number"],
                        h["last_name"],
                        h["first_name"],
                        h["regular"],
                        h["overtime"],
                        h["night"],
                        h["weekend"],
                        h["holiday"],
                        h["travel"],
                        h["total_hours"],
                        h["pending_hours"],
                    ]
                    for h in hours
                ],
            )
        )
        pending = sum((h["pending_hours"] for h in hours), Decimal(0))
        if pending:
            notes.append(f"POZOR: {_n(pending, 2, 0)} hodín ešte nie je schválených.")
    if await _has(conn, org_id, "leave.read.all"):
        leave = await (
            await conn.execute(
                "SELECT e.personal_number, e.last_name, e.first_name, workforce.leave_label(r.leave_type) AS kind, r.date_from,"
                " r.date_to, r.days, CASE WHEN r.date_from >= %s AND r.date_to < %s THEN r.days ELSE"
                " workforce.working_days(r.organization_id, greatest(r.date_from, %s), least(r.date_to, %s)) END AS month_days"
                " FROM workforce.leave_requests r JOIN workforce.employees e ON e.id = r.employee_id WHERE r.organization_id = %s"
                " AND r.status = 'approved'"
                " AND r.date_from < %s AND r.date_to >= %s ORDER BY e.last_name, e.first_name, r.date_from",
                [start, end, start, end - timedelta(days=1), org_id, end, start],
            )
        ).fetchall()
        people.append(
            (
                "Neprítomnosti",
                f"{org}: schválené neprítomnosti {label}",
                ["Os. číslo", "Priezvisko", "Meno", "Druh", "Od", "Do", "Prac. dni v mesiaci", "Prac. dni (celá žiadosť)"],
                [
                    [x[k] for k in ("personal_number", "last_name", "first_name", "kind", "date_from", "date_to", "month_days", "days")]
                    for x in leave
                ],
            )
        )
    if people:
        files.append((f"dochadzka-{month}.xlsx", await run_in_threadpool(workbook, people)))
    else:
        notes.append("Dochádzka v balíku nie je, lebo ju váš účet nevidí.")
    if pdf:
        for i in invoices:
            if i.direction == Direction.issued:
                name, body = await render_invoice(conn, i)
                files.append((f"vydane-faktury/{name}", body))
    valid = [i for i in invoices if i.status == InvoiceStatus.approved]
    for d, name in ((Direction.issued, "mrp-vydane"), (Direction.received, "mrp-prijate")):
        if some := [i for i in valid if i.direction == d and (d == Direction.received or len(doc_number(i.number)) <= 10)]:
            files.append((f"mrp/{name}-{month}.xml", await run_in_threadpool(build_mrp, some, d)))
    if valid:
        notes += [
            "",
            "Import do MRP-K/S: súbory XML v priečinku mrp. Prvý import skúste na kópii účtovníctva.",
            "Kódy DPH, predkontácie a interné čísla prijatých faktúr doplní MRP alebo účtovníčka.",
        ]
    if long := [i.number for i in valid if i.direction == Direction.issued and len(doc_number(i.number)) > 10]:
        notes.append(f"V súbore pre MRP chýbajú faktúry s číslom nad 10 znakov: {', '.join(long)}.")
    notes += ["", "Prijaté faktúry sú v tabuľke. Ich originály (PDF alebo sken) pošlite samostatne, aplikácia ich k faktúre neukladá."]
    files.append(("citaj.txt", ("\ufeff" + "\r\n".join(notes)).encode()))

    def pack() -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, body in files:
                z.writestr(name, body)
        return out.getvalue()

    body = await run_in_threadpool(pack)
    if len(body) > MAX_ZIP:
        raise HTTPException(413, "Balík je príliš veľký. Stiahnite ho bez PDF faktúr.")
    await _log(conn, org_id, "accountant_package", {"month": month, "invoices": len(invoices)})
    return _file(body, f"uctovnictvo-{month}.zip", "application/zip")
