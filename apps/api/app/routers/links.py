"""Prepojenia medzi časťami aplikácie: zmenový list do harmonogramu a faktúry, import bankového výpisu, neprítomnosti a odber kalendára."""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import APIRouter, Depends, File, HTTPException, Path, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from psycopg import AsyncConnection
from pydantic import BaseModel, Field

from ..bank_statement import Movement, StatementError, parse_camt053
from ..deps import anon_db, user_db
from ..protocol_pdf import build_schedule_ics
from ..schemas import StrictModel
from ..schemas_finance import Money
from .changes import _change
from .workforce import _has, _org_member

router = APIRouter(tags=["Prepojenia"])
MAX_STATEMENT = 4 * 1024 * 1024


# ------------------------------------------------------------ zmenový list -> harmonogram a faktúra
class LinkedActivity(BaseModel):
    id: UUID
    name: str
    start_date: date
    end_date: date


class LinkedInvoice(BaseModel):
    id: UUID
    number: str | None
    status: str


class ChangeLinks(BaseModel):
    activity: LinkedActivity | None
    invoice: LinkedInvoice | None
    can_schedule: bool
    can_invoice: bool


class ScheduleIn(StrictModel):
    start_date: date
    end_date: date


class InvoiceIn(StrictModel):
    vat_rate: Literal[0, 5, 19, 23] = 23


async def _change_links(conn: AsyncConnection, co_id: UUID) -> tuple:
    c = await _change(conn, co_id)
    may = await (
        await conn.execute(
            "SELECT core.has_project_permission(%s, 'schedule.manage') AS s, core.has_project_permission(%s, 'invoice.write') AS i",
            [c.project_id, c.project_id],
        )
    ).fetchone()
    act = await (
        await conn.execute(
            "SELECT id, name, start_date, end_date FROM schedule.activities WHERE project_id = %s AND code = %s"
            " ORDER BY created_at LIMIT 1",
            [c.project_id, c.code],
        )
    ).fetchone()
    inv = await (
        await conn.execute(
            "SELECT i.id, i.number, i.status::text AS status FROM finance.invoices i WHERE i.project_id = %s AND i.direction = 'issued'"
            " AND i.status <> 'cancelled' AND EXISTS (SELECT 1 FROM finance.invoice_lines l WHERE l.invoice_id = i.id"
            " AND starts_with(l.description, %s)) ORDER BY i.created_at LIMIT 1",
            [c.project_id, f"{c.code}: "],
        )
    ).fetchone()
    approved = c.status == "approved"
    return c, ChangeLinks(
        activity=act and LinkedActivity(**act),
        invoice=inv and LinkedInvoice(**inv),
        can_schedule=approved and may["s"] and act is None,
        can_invoice=approved and may["i"] and inv is None and bool(c.lines),
    )


@router.get("/change-orders/{co_id}/links", response_model=ChangeLinks, summary="Kam sa schválený zmenový list premietol")
async def change_links(co_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ChangeLinks:
    return (await _change_links(conn, co_id))[1]


async def _linkable(conn: AsyncConnection, co_id: UUID, permission: str):
    # Zámok bráni tomu, aby dvojklik vytvoril dva záznamy.
    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('change-links:' || %s::text, 0))", [str(co_id)])
    c, links = await _change_links(conn, co_id)
    if c.status != "approved":
        raise HTTPException(409, "Zmenový list ešte nie je schválený.")
    if not (await (await conn.execute("SELECT core.has_project_permission(%s, %s) AS ok", [c.project_id, permission])).fetchone())["ok"]:
        raise HTTPException(403, "Na tento krok nemáte na stavbe oprávnenie.")
    org = (await (await conn.execute("SELECT organization_id FROM projects.projects WHERE id = %s", [c.project_id])).fetchone())[
        "organization_id"
    ]
    return c, links, org


@router.post(
    "/change-orders/{co_id}/schedule", response_model=ChangeLinks, status_code=201, summary="Pridať schválenú zmenu do harmonogramu"
)
async def change_to_schedule(co_id: UUID, body: ScheduleIn, conn: AsyncConnection = Depends(user_db)) -> ChangeLinks:
    if body.end_date < body.start_date:
        raise HTTPException(422, "Koniec činnosti nemôže byť pred začiatkom.")
    c, links, org = await _linkable(conn, co_id, "schedule.manage")
    if links.activity:
        raise HTTPException(409, "Zmenový list už v harmonograme je.")
    await conn.execute(
        "INSERT INTO schedule.activities (id, organization_id, project_id, code, name, description, start_date, end_date)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        [uuid4(), org, c.project_id, c.code, c.title, c.description, body.start_date, body.end_date],
    )
    return (await _change_links(conn, co_id))[1]


@router.post(
    "/change-orders/{co_id}/invoice", response_model=ChangeLinks, status_code=201, summary="Návrh vydanej faktúry zo schválenej zmeny"
)
async def change_to_invoice(co_id: UUID, body: InvoiceIn, conn: AsyncConnection = Depends(user_db)) -> ChangeLinks:
    c, links, org = await _linkable(conn, co_id, "invoice.write")
    if links.invoice:
        raise HTTPException(409, "Zmenový list už je vo vydanej faktúre.")
    if not c.lines:
        raise HTTPException(409, "Zmenový list nemá položky na fakturáciu.")
    # Odberateľ a režim DPH sa preberú z poslednej vydanej faktúry stavby, inak zo stavby.
    last = await (
        await conn.execute(
            "SELECT partner_name, partner_ico, partner_dic, partner_ic_dph, partner_address, vat_mode FROM finance.invoices"
            " WHERE project_id = %s AND direction = 'issued' AND status <> 'cancelled' ORDER BY created_at DESC LIMIT 1",
            [c.project_id],
        )
    ).fetchone()
    proj = await (
        await conn.execute(
            "SELECT coalesce(client_name, investor_name) AS client, currency FROM projects.projects WHERE id = %s", [c.project_id]
        )
    ).fetchone()
    name = last["partner_name"] if last else proj["client"]
    if not name or len(name.strip()) < 2:
        raise HTTPException(422, "Na stavbe chýba objednávateľ. Doplňte ho v údajoch stavby.")
    last = last or {}
    invoice_id, today = uuid4(), date.today()
    await conn.execute(
        "INSERT INTO finance.invoices (id, organization_id, project_id, direction, partner_name, partner_ico, partner_dic, partner_ic_dph,"
        " partner_address, issue_date, tax_point_date, due_date, currency, vat_mode, note)"
        " VALUES (%s, %s, %s, 'issued', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [
            invoice_id,
            org,
            c.project_id,
            name,
            last.get("partner_ico"),
            last.get("partner_dic"),
            last.get("partner_ic_dph"),
            last.get("partner_address"),
            today,
            today,
            today + timedelta(days=14),
            proj["currency"],
            last.get("vat_mode", "standard"),
            f"Zmenový list {c.code}: {c.title}",
        ],
    )
    for i, ln in enumerate(c.lines, 1):
        await conn.execute(
            "INSERT INTO finance.invoice_lines (organization_id, invoice_id, position, description, quantity, unit, unit_price, vat_rate,"
            " budget_code, cost_type) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'other')",
            [
                org,
                invoice_id,
                i * 10,
                f"{c.code}: {ln.description}"[:500],
                ln.quantity,
                ln.unit,
                ln.unit_price,
                body.vat_rate,
                ln.budget_code,
            ],
        )
    return (await _change_links(conn, co_id))[1]


# ------------------------------------------------------------ bankový výpis -> úhrady
MatchState = Literal["ready", "partial", "choose", "over", "paid", "imported", "none"]


class Candidate(BaseModel):
    invoice_id: UUID
    number: str | None
    partner_name: str
    project_name: str | None
    remaining: Decimal


class StatementRow(BaseModel):
    ref: str
    booked_on: date
    incoming: bool
    amount: Decimal
    currency: str
    vs: str | None
    partner: str | None
    text: str
    state: MatchState
    candidates: list[Candidate]


class Statement(BaseModel):
    ibans: list[str]
    own_account: bool | None  # None = firma nemá vyplnený IBAN
    rows: list[StatementRow]


class PaymentRow(StrictModel):
    ref: str = Field(pattern=r"^[0-9a-f]{64}$")
    invoice_id: UUID
    paid_on: date
    amount: Money
    note: str | None = Field(None, max_length=500)


class PaymentsIn(StrictModel):
    rows: list[PaymentRow] = Field(min_length=1, max_length=1000)


class RowError(BaseModel):
    ref: str
    message: str


class ImportResult(BaseModel):
    saved: int
    errors: list[RowError]


def _digits(v: str | None) -> str:
    return re.sub(r"\D", "", v or "").lstrip("0")


def _words(v: str | None) -> set[str]:
    skip = {"s", "r", "o", "a", "spol", "sro", "as"}
    return {w for w in re.findall(r"\w+", (v or "").lower()) if w not in skip and len(w) > 2}


def match(m: Movement, invoices: list[dict], imported: set[str]) -> tuple[MatchState, list[dict]]:
    """Spáruje pohyb s faktúrou. Istá zhoda je iba podľa variabilného symbolu, suma a názov slúžia len ako návrh."""
    if m.ref in imported:
        return "imported", []
    same = [i for i in invoices if (i["direction"] == "issued") == m.incoming and i["currency"].strip() == m.currency]
    if m.vs:
        hits = [i for i in same if m.vs in (_digits(i["variable_symbol"]), _digits(i["number"]))]
        opened = [i for i in hits if i["remaining"] > 0]
        if len(opened) == 1:
            left = opened[0]["remaining"]
            return ("ready" if m.amount == left else "partial" if m.amount < left else "over"), opened
        if opened:
            return "choose", opened
        if hits:
            return "paid", []
    names = _words(m.partner)
    guess = [i for i in same if i["remaining"] == m.amount or (i["remaining"] > m.amount and names & _words(i["partner_name"]))]
    guess.sort(key=lambda i: (not names & _words(i["partner_name"]), i["remaining"] != m.amount, i["due_date"]))
    return ("choose", guess[:10]) if guess else ("none", [])


async def _payer(conn: AsyncConnection, org_id: UUID) -> None:
    await _org_member(conn, org_id)
    if not (await _has(conn, org_id, "invoice.pay") and await _has(conn, org_id, "invoice.read.all")):
        raise HTTPException(403, "Bankový výpis môže načítať iba používateľ s oprávnením na úhrady všetkých faktúr.")


@router.post(
    "/organizations/{org_id}/bank-statement", response_model=Statement, summary="Načítať bankový výpis a navrhnúť úhrady (nič neuloží)"
)
async def read_statement(org_id: UUID, file: UploadFile = File(...), conn: AsyncConnection = Depends(user_db)) -> Statement:
    await _payer(conn, org_id)
    data = await file.read(MAX_STATEMENT + 1)
    if len(data) > MAX_STATEMENT:
        raise HTTPException(413, "Výpis je väčší ako 4 MB. Stiahnite ho za kratšie obdobie.")
    try:
        ibans, moves = await run_in_threadpool(parse_camt053, data)
    except StatementError as exc:
        raise HTTPException(422, str(exc)) from exc
    if len(moves) > 5000:
        raise HTTPException(422, "Výpis má viac ako 5 000 pohybov. Stiahnite ho za kratšie obdobie.")
    own = (await (await conn.execute("SELECT bank_iban FROM core.organizations WHERE id = %s", [org_id])).fetchone())["bank_iban"]
    done = await (
        await conn.execute(
            "SELECT bank_ref FROM finance.payments WHERE organization_id = %s AND bank_ref = ANY(%s)", [org_id, [m.ref for m in moves]]
        )
    ).fetchall()
    invoices = await (
        await conn.execute(
            "SELECT i.id AS invoice_id, i.number, i.partner_name, p.name AS project_name, i.direction::text AS direction, i.currency,"
            " i.due_date, i.variable_symbol, i.total_gross - i.paid_amount AS remaining FROM finance.invoices i"
            " LEFT JOIN projects.projects p ON p.id = i.project_id WHERE i.organization_id = %s AND i.status = 'approved'",
            [org_id],
        )
    ).fetchall()
    imported = {r["bank_ref"] for r in done}
    rows = []
    for m in moves:
        state, found = match(m, invoices, imported)
        rows.append(
            StatementRow(
                ref=m.ref,
                booked_on=m.booked_on,
                incoming=m.incoming,
                amount=m.amount,
                currency=m.currency,
                vs=m.vs,
                partner=m.partner,
                text=m.text,
                state=state,
                candidates=[Candidate(**i) for i in found],
            )
        )
    return Statement(ibans=ibans, own_account=own in ibans if own else None, rows=rows)


@router.post("/organizations/{org_id}/bank-statement/payments", response_model=ImportResult, summary="Zapísať potvrdené úhrady z výpisu")
async def save_payments(org_id: UUID, body: PaymentsIn, conn: AsyncConnection = Depends(user_db)) -> ImportResult:
    await _payer(conn, org_id)
    saved, errors = 0, []
    for r in body.rows:
        try:
            async with conn.transaction():  # chyba jedného riadku nezruší ostatné
                ok = await (
                    await conn.execute(
                        "INSERT INTO finance.payments (organization_id, invoice_id, paid_on, amount, method, note, bank_ref)"
                        " SELECT i.organization_id, i.id, %s, %s, 'bank', %s, %s FROM finance.invoices i"
                        " WHERE i.id = %s AND i.organization_id = %s"
                        " RETURNING id",
                        [r.paid_on, r.amount, r.note, r.ref, r.invoice_id, org_id],
                    )
                ).fetchone()
                if ok is None:
                    raise HTTPException(404, "Faktúra neexistuje.")
            saved += 1
        except HTTPException as exc:
            errors.append(RowError(ref=r.ref, message=exc.detail))
        except psycopg.errors.UniqueViolation:
            errors.append(RowError(ref=r.ref, message="Tento pohyb už je zapísaný."))
        except psycopg.Error as exc:
            if not (exc.sqlstate or "").startswith("P04"):
                raise
            errors.append(RowError(ref=r.ref, message=exc.diag.message_primary or "Úhradu sa nepodarilo zapísať."))
    return ImportResult(saved=saved, errors=errors)


# ------------------------------------------------------------ neprítomnosti v harmonograme
class Absence(BaseModel):
    activity_id: UUID
    date_from: date
    date_to: date


@router.get(
    "/projects/{project_id}/schedule/absences", response_model=list[Absence], summary="Kedy zodpovední počas svojich činností chýbajú"
)
async def absences(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Absence]:
    return [Absence(**r) for r in await (await conn.execute("SELECT * FROM schedule.absences(%s)", [project_id])).fetchall()]


# ------------------------------------------------------------ odber kalendára
class CalendarLink(BaseModel):
    active: bool
    last_accessed_at: datetime | None = None
    token: str | None = None  # iba hneď po vytvorení, v databáze je len odtlačok


@router.get("/projects/{project_id}/schedule/calendar-link", response_model=CalendarLink, summary="Môj odkaz na odber harmonogramu")
async def calendar_link(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> CalendarLink:
    r = await (
        await conn.execute(
            "SELECT last_accessed_at FROM schedule.calendar_links WHERE project_id = %s AND user_id = auth.uid()", [project_id]
        )
    ).fetchone()
    return CalendarLink(active=r is not None, last_accessed_at=r and r["last_accessed_at"])


@router.post(
    "/projects/{project_id}/schedule/calendar-link",
    response_model=CalendarLink,
    status_code=201,
    summary="Vytvoriť odkaz na odber (starý prestane platiť)",
)
async def create_calendar_link(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> CalendarLink:
    r = await (await conn.execute("SELECT schedule.create_calendar_link(%s) AS t", [project_id])).fetchone()
    return CalendarLink(active=True, token=r["t"])


@router.delete("/projects/{project_id}/schedule/calendar-link", status_code=204, summary="Zrušiť odber")
async def delete_calendar_link(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("DELETE FROM schedule.calendar_links WHERE project_id = %s AND user_id = auth.uid()", [project_id])
    return Response(status_code=204)


class FeedActivity(BaseModel):
    id: UUID
    version: int
    name: str
    start_date: date
    end_date: date
    is_milestone: bool
    team: str | None
    description: str | None
    responsible_name: str | None


class Feed(BaseModel):
    project: str
    activities: list[FeedActivity]


@router.get("/public/calendars/{token}", summary="Harmonogram na odber v kalendári", response_class=Response)
async def calendar_feed(token: str = Path(..., pattern=r"^[0-9a-f]{64}$"), conn: AsyncConnection = Depends(anon_db)) -> Response:
    r = await (await conn.execute("SELECT schedule.calendar_feed(%s) AS f", [token])).fetchone()
    feed = Feed(**r["f"])
    return Response(
        build_schedule_ics(feed, feed.project), media_type="text/calendar; charset=utf-8", headers={"Cache-Control": "no-store"}
    )
