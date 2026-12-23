"""HR: personálna karta, personálne doklady s platnosťou, neprítomnosti, nároky na dovolenku a sviatky.

Kto čo vidí a smie meniť, rozhoduje databáza (RLS, stĺpcové práva, strážne spúšťače
a funkcie SECURITY DEFINER). API overuje vstupy, dopočíta prehľady a preloží chyby."""
import csv
import io
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection

from .. import storage
from ..config import get_settings as app_settings
from ..deps import user_db
from ..schemas_hr import (
    AbsenceRow,
    AbsenceSummary,
    Balance,
    BalanceIn,
    Card,
    CardIn,
    CardView,
    DocumentIn,
    DocumentsView,
    DocumentUpdate,
    DownloadLink,
    EmployeeDocument,
    FileArchiveIn,
    FileUploadStart,
    FileUploadTicket,
    Holiday,
    HolidayIn,
    HrSettings,
    HrSettingsIn,
    LeaveAnswer,
    LeaveDecision,
    LeaveIn,
    LeaveQuestion,
    LeaveRequest,
    LeaveStatus,
    LeaveUpdate,
    VersionIn,
)
from ..sqlutil import versioned_update
from .workforce import _cell, _has, _num, _org_member

router = APIRouter(tags=["HR a neprítomnosti"])

MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"

CARD_SELECT = """
SELECT c.id, c.employee_id, c.department, c.supervisor_id,
       CASE WHEN s.id IS NULL THEN NULL ELSE s.last_name || ' ' || s.first_name END AS supervisor_name,
       c.hire_date, c.termination_date, c.employment_status, c.contract_type, c.work_fraction, c.weekly_hours,
       c.work_schedule, c.qualification, c.phone, c.email, c.emergency_contact, c.note, c.version
FROM workforce.employee_cards c LEFT JOIN workforce.employees s ON s.id = c.supervisor_id
"""
CARD_FIELDS = ("department", "supervisor_id", "hire_date", "termination_date", "employment_status", "contract_type",
               "work_fraction", "weekly_hours", "work_schedule", "qualification", "phone", "email", "emergency_contact", "note")

DOC_SELECT = """
SELECT d.id, d.employee_id, e.last_name || ' ' || e.first_name AS employee_name, d.doc_type, d.title, d.doc_number,
       d.issuer, d.issued_on, d.valid_until, d.note, d.record_status = 'archived' AS archived, d.version,
       CASE WHEN d.valid_until IS NULL THEN NULL
            WHEN d.valid_until < current_date THEN 'expired'
            WHEN d.valid_until <= current_date + workforce.warning_days(d.organization_id) THEN 'expiring'
            ELSE 'valid' END AS expiry,
       d.valid_until - current_date AS days_left,
       coalesce((SELECT jsonb_agg(jsonb_build_object('id', f.id, 'file_name', f.file_name, 'mime_type', f.mime_type,
                                                     'size_bytes', f.size_bytes, 'uploaded_at', f.uploaded_at, 'version', f.version)
                                  ORDER BY f.created_at)
                 FROM workforce.employee_document_files f
                 WHERE f.document_id = d.id AND f.status = 'ready' AND f.record_status = 'active'), '[]'::jsonb) AS files
FROM workforce.employee_documents d LEFT JOIN workforce.employees e ON e.id = d.employee_id
"""
DOC_UPDATABLE = {"doc_type", "title", "doc_number", "issuer", "issued_on", "valid_until", "note", "record_status"}

LEAVE_SELECT = """
SELECT r.id, r.organization_id, r.employee_id, coalesce(e.last_name || ' ' || e.first_name, '—') AS employee_name,
       r.leave_type, r.date_from, r.date_to, r.half_day, r.days, workforce.leave_note(r.id) AS note, r.status,
       core.colleague_name(r.organization_id, r.decided_by) AS decided_by_name, r.decided_at, r.rejection_reason,
       r.question, workforce.leave_answer(r.id) AS answer,
       r.created_at, r.version, workforce.is_own_employee(r.employee_id) AS own,
       (r.status = 'pending' AND (workforce.is_own_employee(r.employee_id)
                                  OR core.has_permission(r.organization_id, 'leave.approve.all'))) AS can_edit,
       ((r.status = 'pending' AND (workforce.is_own_employee(r.employee_id) OR workforce.can_approve_leave(r.employee_id)))
        OR (r.status = 'approved' AND workforce.can_approve_leave(r.employee_id))) AS can_cancel,
       (r.status = 'pending' AND workforce.can_approve_leave(r.employee_id)) AS can_decide
FROM workforce.leave_requests r LEFT JOIN workforce.employees e ON e.id = r.employee_id
"""
LEAVE_UPDATABLE = {"leave_type", "date_from", "date_to", "half_day", "note"}


# ------------------------------------------------------------ pomocné
async def _employee_org(conn: AsyncConnection, employee_id: UUID) -> UUID:
    row = await (await conn.execute("SELECT organization_id FROM workforce.employees WHERE id = %s", [employee_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Zamestnanec neexistuje alebo k nemu nemáte prístup.")
    return row["organization_id"]


async def _is_own(conn: AsyncConnection, employee_id: UUID) -> bool:
    row = await (await conn.execute("SELECT workforce.is_own_employee(%s) AS ok", [employee_id])).fetchone()
    return bool(row["ok"])


async def _card(conn: AsyncConnection, employee_id: UUID) -> Card | None:
    row = await (await conn.execute(CARD_SELECT + " WHERE c.employee_id = %s", [employee_id])).fetchone()
    return Card(**row) if row else None


async def _doc(conn: AsyncConnection, doc_id: UUID) -> EmployeeDocument:
    row = await (await conn.execute(DOC_SELECT + " WHERE d.id = %s", [doc_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Doklad neexistuje alebo k nemu nemáte prístup.")
    return EmployeeDocument(**row)


async def _enrich(conn: AsyncConnection, items: list[LeaveRequest], org_ids: dict[UUID, UUID]) -> list[LeaveRequest]:
    """Doplní konflikty kapacít a zostatok dovolenky k otvoreným žiadostiam."""
    for it in items:
        if it.status not in (LeaveStatus.pending, LeaveStatus.approved):
            continue
        names = [r["employee_name"] for r in await (await conn.execute(
            "SELECT employee_name FROM workforce.leave_overlaps(%s) ORDER BY 1", [it.id])).fetchall()]
        it.overlap_names, it.team_overlap = names, len(names)
        hours = await (await conn.execute(
            "SELECT coalesce(sum(hours), 0) AS h FROM workforce.time_entries WHERE employee_id = %s AND work_date BETWEEN %s AND %s",
            [it.employee_id, it.date_from, it.date_to])).fetchone()
        it.recorded_hours = hours["h"]
        if it.leave_type == "vacation":
            bal = await _balance(conn, it.employee_id, org_ids[it.id], it.date_from.year)
            if bal.remaining_days is not None:
                it.balance_after = bal.remaining_days - (it.days if it.status == LeaveStatus.pending else 0)
    return items


async def _leave(conn: AsyncConnection, leave_id: UUID) -> LeaveRequest:
    row = await (await conn.execute(LEAVE_SELECT + " WHERE r.id = %s", [leave_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Žiadosť neexistuje alebo k nej nemáte prístup.")
    org = row.pop("organization_id")
    return (await _enrich(conn, [LeaveRequest(**row)], {row["id"]: org}))[0]


async def _balance(conn: AsyncConnection, employee_id: UUID, org_id: UUID, year: int) -> Balance:
    row = await (await conn.execute(
        "SELECT entitlement_days, carried_over_days FROM workforce.leave_balances WHERE employee_id = %s AND year = %s",
        [employee_id, year])).fetchone()
    used = await (await conn.execute(
        "SELECT workforce.vacation_days(%s, %s, 'approved') AS u, workforce.vacation_days(%s, %s, 'pending') AS p",
        [employee_id, year, employee_id, year])).fetchone()
    used_days, pending_days = used["u"] or Decimal("0"), used["p"] or Decimal("0")
    entitlement = row["entitlement_days"] if row else None
    carried = row["carried_over_days"] if row else Decimal("0")
    return Balance(employee_id=employee_id, year=year, entitlement_days=entitlement, carried_over_days=carried,
                   used_days=used_days, pending_days=pending_days,
                   remaining_days=None if entitlement is None else entitlement + carried - used_days,
                   can_manage=await _has(conn, org_id, "leave.balances.manage"))


# ------------------------------------------------------------ personálna karta
@router.get("/employees/{employee_id}/card", response_model=CardView, summary="Personálna karta zamestnanca")
async def get_card(employee_id: UUID, conn: AsyncConnection = Depends(user_db)) -> CardView:
    org = await _employee_org(conn, employee_id)
    if not (await _has(conn, org, "hr.cards.read") or await _is_own(conn, employee_id)):
        raise HTTPException(403, "Personálnu kartu vidí iba HR a samotný zamestnanec.")
    return CardView(card=await _card(conn, employee_id), can_manage=await _has(conn, org, "hr.cards.manage"))


@router.put("/employees/{employee_id}/card", response_model=CardView, summary="Uložiť personálnu kartu")
async def put_card(employee_id: UUID, body: CardIn, conn: AsyncConnection = Depends(user_db)) -> CardView:
    org = await _employee_org(conn, employee_id)
    if not await _has(conn, org, "hr.cards.manage"):
        raise HTTPException(403, "Na správu personálnych kariet nemáte oprávnenie.")
    if body.supervisor_id == employee_id:
        raise HTTPException(422, "Zamestnanec nemôže byť sám sebe nadriadeným.")
    values = body.model_dump(include=set(CARD_FIELDS))
    values["employment_status"] = body.employment_status.value
    existing = await _card(conn, employee_id)
    if existing is None:
        cols = ["id", "organization_id", "employee_id", *CARD_FIELDS]
        await conn.execute(
            f"INSERT INTO workforce.employee_cards ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
            [uuid4(), org, employee_id, *[values[c] for c in CARD_FIELDS]])
    else:
        if body.version is None:
            raise HTTPException(422, "Chýba verzia karty. Načítajte ju znova.")
        await versioned_update(conn, ("workforce", "employee_cards"), existing.id, body.version, values, set(CARD_FIELDS))
    return CardView(card=await _card(conn, employee_id), can_manage=True)


# ------------------------------------------------------------ personálne doklady
@router.get("/employees/{employee_id}/documents", response_model=DocumentsView, summary="Personálne doklady zamestnanca")
async def list_documents(employee_id: UUID, include_archived: bool = False,
                         conn: AsyncConnection = Depends(user_db)) -> DocumentsView:
    org = await _employee_org(conn, employee_id)
    if not (await _has(conn, org, "hr.documents.read") or await _is_own(conn, employee_id)):
        raise HTTPException(403, "Personálne doklady vidí iba HR a samotný zamestnanec.")
    where = " WHERE d.employee_id = %s" + ("" if include_archived else " AND d.record_status = 'active'")
    rows = await (await conn.execute(DOC_SELECT + where + " ORDER BY d.record_status, d.valid_until NULLS LAST, d.title",
                                     [employee_id])).fetchall()
    warn = await (await conn.execute("SELECT workforce.warning_days(%s) AS w", [org])).fetchone()
    return DocumentsView(items=[EmployeeDocument(**r) for r in rows], can_manage=await _has(conn, org, "hr.documents.manage"),
                         warning_days=warn["w"])


@router.post("/employees/{employee_id}/documents", response_model=EmployeeDocument, status_code=201,
             summary="Pridať personálny doklad")
async def create_document(employee_id: UUID, body: DocumentIn, conn: AsyncConnection = Depends(user_db)) -> EmployeeDocument:
    org = await _employee_org(conn, employee_id)
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO workforce.employee_documents (id, organization_id, employee_id, doc_type, title, doc_number, issuer,"
        " issued_on, valid_until, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, org, employee_id, body.doc_type.value, body.title.strip(), body.doc_number, body.issuer, body.issued_on,
         body.valid_until, body.note])
    return await _doc(conn, new_id)


@router.patch("/employee-documents/{doc_id}", response_model=EmployeeDocument, summary="Upraviť alebo archivovať doklad")
async def update_document(doc_id: UUID, body: DocumentUpdate, conn: AsyncConnection = Depends(user_db)) -> EmployeeDocument:
    current = await _doc(conn, doc_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version", "archived"})
    if "doc_type" in changes:
        if changes["doc_type"] is None:
            raise HTTPException(422, "Typ dokladu je povinný.")
        changes["doc_type"] = changes["doc_type"].value
    if "title" in changes and changes["title"] is None:
        raise HTTPException(422, "Názov dokladu je povinný.")
    if body.archived is not None:
        changes["record_status"] = "archived" if body.archived else "active"
    issued = changes.get("issued_on", current.issued_on)
    valid = changes.get("valid_until", current.valid_until)
    if issued and valid and valid < issued:
        raise HTTPException(422, "Platnosť nemôže skončiť pred dátumom vydania.")
    await versioned_update(conn, ("workforce", "employee_documents"), doc_id, body.version, changes, DOC_UPDATABLE)
    return await _doc(conn, doc_id)


# ------------------------------------------------------------ skeny dokladov
async def _file(conn: AsyncConnection, file_id: UUID) -> dict:
    row = await (await conn.execute(
        "SELECT id, organization_id, document_id, storage_key, file_name, mime_type, size_bytes, status, record_status, version"
        " FROM workforce.employee_document_files WHERE id = %s", [file_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Súbor neexistuje alebo k nemu nemáte prístup.")
    return row


@router.post("/employee-documents/{doc_id}/files", response_model=FileUploadTicket, status_code=201,
             summary="Začať nahrávanie skenu dokladu")
async def start_file_upload(doc_id: UUID, body: FileUploadStart, conn: AsyncConnection = Depends(user_db)) -> FileUploadTicket:
    storage.ensure_configured()
    s = app_settings()
    if body.size_bytes > s.hr_file_max_bytes:
        raise HTTPException(422, f"Sken je väčší ako povolených {s.hr_file_max_bytes // (1024 * 1024)} MB.")
    row = await (await conn.execute("SELECT * FROM workforce.begin_hr_upload(%s, %s, %s, %s)",
                                    [doc_id, body.file_name, body.mime_type, body.size_bytes])).fetchone()
    ticket = storage.presign_upload(row["storage_key"], body.mime_type, body.size_bytes)
    return FileUploadTicket(file_id=row["file_id"], upload_url=ticket["url"], method=ticket["method"], headers=ticket["headers"],
                            expires_in=s.s3_url_ttl_seconds)


@router.post("/employee-document-files/{file_id}/complete", response_model=EmployeeDocument,
             summary="Dokončiť nahrávanie skenu (overí súbor v úložisku)")
async def complete_file_upload(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> EmployeeDocument:
    storage.ensure_configured()
    f = await _file(conn, file_id)
    if f["status"] != "pending":
        raise HTTPException(409, "Nahrávanie tohto súboru už bolo ukončené.")
    obj = storage.stat_object(f["storage_key"])
    if obj is None:
        raise HTTPException(409, "Súbor sa v úložisku zatiaľ nenachádza. Nahrajte ho a skúste to znova.")
    ok = obj["size"] == f["size_bytes"]
    await conn.execute("SELECT workforce.finish_hr_upload(%s, %s)", [file_id, ok])
    if not ok:
        # Neúspech sa zapíše (commit), používateľ dostane chybu a nahrá súbor znova.
        return JSONResponse(status_code=422, content={"detail": "Nahratý súbor nezodpovedá ohlásenej veľkosti. Nahrajte ho znova."})
    return await _doc(conn, f["document_id"])


@router.get("/employee-document-files/{file_id}/download", response_model=DownloadLink,
            summary="Krátkodobý odkaz na sken (zapíše sa do auditu)")
async def download_file(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> DownloadLink:
    storage.ensure_configured()
    f = await _file(conn, file_id)
    if f["status"] != "ready" or f["record_status"] != "active":
        raise HTTPException(409, "Súbor nie je dostupný.")
    await conn.execute("SELECT workforce.log_hr_download(%s)", [file_id])
    return DownloadLink(url=storage.presign_download(f["storage_key"], f["file_name"], f["mime_type"]),
                        expires_in=app_settings().s3_url_ttl_seconds)


@router.post("/employee-document-files/{file_id}/archive", response_model=EmployeeDocument, summary="Odstrániť sken z dokladu")
async def archive_file(file_id: UUID, body: FileArchiveIn, conn: AsyncConnection = Depends(user_db)) -> EmployeeDocument:
    f = await _file(conn, file_id)
    await versioned_update(conn, ("workforce", "employee_document_files"), file_id, body.version, {"record_status": "archived"},
                           {"record_status"})
    return await _doc(conn, f["document_id"])


@router.get("/organizations/{org_id}/hr/expiring", response_model=list[EmployeeDocument],
            summary="Doklady s končiacou alebo skončenou platnosťou")
async def expiring_documents(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[EmployeeDocument]:
    await _org_member(conn, org_id)
    if not await _has(conn, org_id, "hr.documents.read"):
        raise HTTPException(403, "Prehľad dokladov vidí iba HR.")
    rows = await (await conn.execute(
        DOC_SELECT + " WHERE d.organization_id = %s AND d.record_status = 'active' AND e.is_active"
        " AND d.valid_until <= current_date + workforce.warning_days(d.organization_id) ORDER BY d.valid_until, employee_name",
        [org_id])).fetchall()
    return [EmployeeDocument(**r) for r in rows]


# ------------------------------------------------------------ nastavenia a sviatky
@router.get("/organizations/{org_id}/hr/settings", response_model=HrSettings, summary="Nastavenia HR")
async def get_settings(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> HrSettings:
    await _org_member(conn, org_id)
    row = await (await conn.execute("SELECT workforce.warning_days(%s) AS w", [org_id])).fetchone()
    return HrSettings(expiry_warning_days=row["w"], can_manage=await _has(conn, org_id, "hr.settings.manage"))


@router.put("/organizations/{org_id}/hr/settings", response_model=HrSettings, summary="Zmeniť nastavenia HR")
async def put_settings(org_id: UUID, body: HrSettingsIn, conn: AsyncConnection = Depends(user_db)) -> HrSettings:
    await _org_member(conn, org_id)
    if not await _has(conn, org_id, "hr.settings.manage"):
        raise HTTPException(403, "Na zmenu nastavení HR nemáte oprávnenie.")
    await conn.execute(
        "INSERT INTO workforce.hr_settings (organization_id, expiry_warning_days) VALUES (%s, %s)"
        " ON CONFLICT (organization_id) DO UPDATE SET expiry_warning_days = EXCLUDED.expiry_warning_days",
        [org_id, body.expiry_warning_days])
    return HrSettings(expiry_warning_days=body.expiry_warning_days, can_manage=True)


@router.get("/organizations/{org_id}/holidays", response_model=list[Holiday], summary="Firemný kalendár sviatkov")
async def list_holidays(org_id: UUID, year: int = Query(..., ge=2000, le=2100),
                        conn: AsyncConnection = Depends(user_db)) -> list[Holiday]:
    await _org_member(conn, org_id)
    rows = await (await conn.execute(
        "SELECT id, day, name FROM workforce.holidays WHERE organization_id = %s AND extract(year FROM day) = %s ORDER BY day",
        [org_id, year])).fetchall()
    return [Holiday(**r) for r in rows]


@router.post("/organizations/{org_id}/holidays", response_model=Holiday, status_code=201, summary="Pridať sviatok")
async def add_holiday(org_id: UUID, body: HolidayIn, conn: AsyncConnection = Depends(user_db)) -> Holiday:
    await _org_member(conn, org_id)
    row = await (await conn.execute(
        "INSERT INTO workforce.holidays (organization_id, day, name) VALUES (%s, %s, %s) RETURNING id, day, name",
        [org_id, body.day, body.name.strip()])).fetchone()
    return Holiday(**row)


@router.delete("/holidays/{holiday_id}", status_code=204, summary="Zmazať sviatok")
async def delete_holiday(holiday_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    cur = await conn.execute("DELETE FROM workforce.holidays WHERE id = %s", [holiday_id])
    if cur.rowcount == 0:
        raise HTTPException(404, "Sviatok neexistuje alebo naň nemáte oprávnenie.")
    return Response(status_code=204)


def _easter(year: int) -> date:
    """Veľkonočná nedeľa (gregoriánsky kalendár, anonymný algoritmus)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month = (h + m - 7 * n + 114) // 31
    day = (h + m - 7 * n + 114) % 31 + 1
    return date(year, month, day)


def slovak_days_off(year: int) -> list[tuple[date, str]]:
    """Návrh dní pracovného pokoja v SR podľa stavu legislatívy k decembru 2026.

    Od roku 2025 nie sú dňom pracovného pokoja 1. 9. a 17. 11.; v roku 2026 dočasne ani 8. 5. a 15. 9.
    Ide iba o návrh: firma ho po vložení skontroluje a pri zmene zákona upraví."""
    easter = _easter(year)
    days = [
        (date(year, 1, 1), "Deň vzniku Slovenskej republiky"), (date(year, 1, 6), "Zjavenie Pána (Traja králi)"),
        (easter - timedelta(days=2), "Veľký piatok"), (easter + timedelta(days=1), "Veľkonočný pondelok"),
        (date(year, 5, 1), "Sviatok práce"), (date(year, 5, 8), "Deň víťazstva nad fašizmom"),
        (date(year, 7, 5), "Sviatok svätého Cyrila a Metoda"), (date(year, 8, 29), "Výročie SNP"),
        (date(year, 9, 15), "Sedembolestná Panna Mária"), (date(year, 11, 1), "Sviatok všetkých svätých"),
        (date(year, 12, 24), "Štedrý deň"), (date(year, 12, 25), "Prvý sviatok vianočný"),
        (date(year, 12, 26), "Druhý sviatok vianočný"),
    ]
    if year == 2026:
        days = [(d, n) for d, n in days if (d.month, d.day) not in ((5, 8), (9, 15))]
    return days


@router.post("/organizations/{org_id}/holidays/suggest", response_model=list[Holiday],
             summary="Doplniť návrh štátnych sviatkov SR pre rok (existujúce dni ostanú)")
async def suggest_holidays(org_id: UUID, year: int = Query(..., ge=2026, le=2100),
                           conn: AsyncConnection = Depends(user_db)) -> list[Holiday]:
    await _org_member(conn, org_id)
    if not await _has(conn, org_id, "hr.settings.manage"):
        raise HTTPException(403, "Na úpravu kalendára sviatkov nemáte oprávnenie.")
    for d, name in slovak_days_off(year):
        await conn.execute("INSERT INTO workforce.holidays (organization_id, day, name) VALUES (%s, %s, %s)"
                           " ON CONFLICT (organization_id, day) DO NOTHING", [org_id, d, name])
    return await list_holidays(org_id, year, conn)


# ------------------------------------------------------------ nárok na dovolenku
@router.get("/employees/{employee_id}/leave-balance", response_model=Balance, summary="Nárok a čerpanie dovolenky")
async def get_balance(employee_id: UUID, year: int = Query(..., ge=2000, le=2100),
                      conn: AsyncConnection = Depends(user_db)) -> Balance:
    org = await _employee_org(conn, employee_id)
    if not (await _is_own(conn, employee_id) or await _has(conn, org, "leave.read.all")
            or await _has(conn, org, "leave.balances.manage")):
        raise HTTPException(403, "Nárok na dovolenku vidí iba HR a samotný zamestnanec.")
    return await _balance(conn, employee_id, org, year)


@router.put("/employees/{employee_id}/leave-balance", response_model=Balance, summary="Nastaviť nárok na dovolenku")
async def put_balance(employee_id: UUID, body: BalanceIn, conn: AsyncConnection = Depends(user_db)) -> Balance:
    org = await _employee_org(conn, employee_id)
    if not await _has(conn, org, "leave.balances.manage"):
        raise HTTPException(403, "Na nastavenie nároku na dovolenku nemáte oprávnenie.")
    await conn.execute(
        "INSERT INTO workforce.leave_balances (organization_id, employee_id, year, entitlement_days, carried_over_days)"
        " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (employee_id, year) DO UPDATE"
        " SET entitlement_days = EXCLUDED.entitlement_days, carried_over_days = EXCLUDED.carried_over_days",
        [org, employee_id, body.year, body.entitlement_days, body.carried_over_days])
    return await _balance(conn, employee_id, org, body.year)


# ------------------------------------------------------------ žiadosti o neprítomnosť
@router.get("/organizations/{org_id}/leave-requests", response_model=list[LeaveRequest], summary="Žiadosti o neprítomnosť")
async def list_leave(org_id: UUID, scope: str = Query("all", pattern="^(mine|approve|all)$"),
                     status: LeaveStatus | None = None, month: str | None = Query(None, pattern=MONTH),
                     employee_id: UUID | None = None, conn: AsyncConnection = Depends(user_db)) -> list[LeaveRequest]:
    await _org_member(conn, org_id)
    where, params = ["r.organization_id = %s"], [org_id]
    if scope == "mine":
        where.append("r.employee_id = workforce.my_employee_id(%s)")
        params.append(org_id)
    elif scope == "approve":
        where.append("r.status = 'pending' AND workforce.can_approve_leave(r.employee_id)")
    if status:
        where.append("r.status = %s")
        params.append(status.value)
    if employee_id:
        where.append("r.employee_id = %s")
        params.append(employee_id)
    if month:
        first = date(int(month[:4]), int(month[5:]), 1)
        last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        where.append("r.date_from <= %s AND r.date_to >= %s")
        params += [last, first]
    rows = await (await conn.execute(
        LEAVE_SELECT + " WHERE " + " AND ".join(where) + " ORDER BY r.date_from DESC, employee_name LIMIT 500", params)).fetchall()
    orgs = {r["id"]: r.pop("organization_id") for r in rows}
    return await _enrich(conn, [LeaveRequest(**r) for r in rows], orgs)


@router.post("/organizations/{org_id}/leave-requests", response_model=LeaveRequest, status_code=201,
             summary="Podať žiadosť o neprítomnosť")
async def create_leave(org_id: UUID, body: LeaveIn, conn: AsyncConnection = Depends(user_db)) -> LeaveRequest:
    await _org_member(conn, org_id)
    employee_id = body.employee_id
    if employee_id is None:
        row = await (await conn.execute("SELECT workforce.my_employee_id(%s) AS id", [org_id])).fetchone()
        if row["id"] is None:
            raise HTTPException(422, "K vášmu účtu nie je priradený záznam zamestnanca. Požiadajte HR o jeho prepojenie.")
        employee_id = row["id"]
    elif not await _is_own(conn, employee_id) and not await _has(conn, org_id, "leave.approve.all"):
        raise HTTPException(403, "Žiadosť za iného zamestnanca môže zadať iba HR.")
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO workforce.leave_requests (id, organization_id, employee_id, leave_type, date_from, date_to, half_day, note)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, org_id, employee_id, body.leave_type.value, body.date_from, body.date_to, body.half_day,
         (body.note or "").strip() or None])
    return await _leave(conn, new_id)


@router.patch("/leave-requests/{leave_id}", response_model=LeaveRequest, summary="Upraviť čakajúcu žiadosť")
async def update_leave(leave_id: UUID, body: LeaveUpdate, conn: AsyncConnection = Depends(user_db)) -> LeaveRequest:
    current = await _leave(conn, leave_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("leave_type", "date_from", "date_to", "half_day"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Typ a termín neprítomnosti sú povinné.")
    if "leave_type" in changes:
        changes["leave_type"] = changes["leave_type"].value
    d_from, d_to = changes.get("date_from", current.date_from), changes.get("date_to", current.date_to)
    half = changes.get("half_day", current.half_day)
    if d_to < d_from or d_to.year != d_from.year or (half and d_to != d_from):
        raise HTTPException(422, "Termín neprítomnosti je neplatný (koniec pred začiatkom, prelom rokov alebo poldeň na viac dní).")
    await versioned_update(conn, ("workforce", "leave_requests"), leave_id, body.version, changes, LEAVE_UPDATABLE)
    return await _leave(conn, leave_id)


@router.post("/leave-requests/{leave_id}/cancel", response_model=LeaveRequest, summary="Zrušiť žiadosť")
async def cancel_leave(leave_id: UUID, body: VersionIn, conn: AsyncConnection = Depends(user_db)) -> LeaveRequest:
    current = await _leave(conn, leave_id)
    if not current.can_cancel:
        raise HTTPException(409 if current.status in (LeaveStatus.rejected, LeaveStatus.cancelled) else 403,
                            "Túto žiadosť nemôžete zrušiť.")
    await versioned_update(conn, ("workforce", "leave_requests"), leave_id, body.version, {"status": "cancelled"}, {"status"})
    return await _leave(conn, leave_id)


@router.post("/leave-requests/{leave_id}/decide", response_model=LeaveRequest, summary="Schváliť alebo zamietnuť žiadosť")
async def decide_leave(leave_id: UUID, body: LeaveDecision, conn: AsyncConnection = Depends(user_db)) -> LeaveRequest:
    await conn.execute("SELECT workforce.decide_leave(%s, %s, %s)", [leave_id, body.approve, body.reason])
    return await _leave(conn, leave_id)


@router.post("/leave-requests/{leave_id}/question", response_model=LeaveRequest, summary="Vyžiadať doplnenie žiadosti")
async def ask_leave(leave_id: UUID, body: LeaveQuestion, conn: AsyncConnection = Depends(user_db)) -> LeaveRequest:
    await conn.execute("SELECT workforce.ask_leave(%s, %s)", [leave_id, body.question])
    return await _leave(conn, leave_id)


@router.post("/leave-requests/{leave_id}/answer", response_model=LeaveRequest, summary="Doplniť vlastnú žiadosť")
async def answer_leave(leave_id: UUID, body: LeaveAnswer, conn: AsyncConnection = Depends(user_db)) -> LeaveRequest:
    await conn.execute("SELECT workforce.answer_leave(%s, %s)", [leave_id, body.answer])
    return await _leave(conn, leave_id)


# ------------------------------------------------------------ podklady pre mzdy
TYPES = ("vacation", "doctor", "unpaid", "paid_leave", "sick", "obstacle", "other")


async def _absences(conn: AsyncConnection, org_id: UUID, month: str) -> AbsenceSummary:
    first = date(int(month[:4]), int(month[5:]), 1)
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    rows = await (await conn.execute(
        """SELECT e.id AS employee_id, e.personal_number, e.last_name, e.first_name, r.leave_type,
                  sum(workforce.working_days(r.organization_id, greatest(r.date_from, %(f)s), least(r.date_to, %(l)s))
                      * CASE WHEN r.half_day THEN 0.5 ELSE 1 END) AS d
           FROM workforce.leave_requests r JOIN workforce.employees e ON e.id = r.employee_id
           WHERE r.organization_id = %(o)s AND r.status = 'approved' AND r.date_from <= %(l)s AND r.date_to >= %(f)s
           GROUP BY 1, 2, 3, 4, 5""", {"o": org_id, "f": first, "l": last})).fetchall()
    by: dict[UUID, dict] = {}
    for r in rows:
        it = by.setdefault(r["employee_id"], {"employee_id": r["employee_id"], "personal_number": r["personal_number"],
                                              "last_name": r["last_name"], "first_name": r["first_name"],
                                              **{t: Decimal("0.0") for t in TYPES}})
        it[r["leave_type"]] += Decimal(r["d"]).quantize(Decimal("0.1"))
    out = [AbsenceRow(**v, total=sum((v[t] for t in TYPES), Decimal("0.0"))) for v in by.values()]
    out.sort(key=lambda x: (x.last_name, x.first_name))
    return AbsenceSummary(month=month, rows=out)


@router.get("/organizations/{org_id}/leave/summary", response_model=AbsenceSummary,
            summary="Schválené neprítomnosti za mesiac (pracovné dni) pre mzdy")
async def absence_summary(org_id: UUID, month: str = Query(..., pattern=MONTH),
                          conn: AsyncConnection = Depends(user_db)) -> AbsenceSummary:
    await _org_member(conn, org_id)
    return await _absences(conn, org_id, month)


@router.get("/organizations/{org_id}/leave/summary.csv", summary="Export neprítomností za mesiac do CSV")
async def absence_summary_csv(org_id: UUID, month: str = Query(..., pattern=MONTH),
                              conn: AsyncConnection = Depends(user_db)) -> Response:
    await _org_member(conn, org_id)
    s = await _absences(conn, org_id, month)
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(["osobne_cislo", "priezvisko", "meno", "dovolenka", "lekar", "neplatene_volno", "platene_volno", "pn",
                "prekazky", "ine", "spolu_dni"])
    for r in s.rows:
        w.writerow([_cell(r.personal_number), _cell(r.last_name), _cell(r.first_name)]
                   + [_num(getattr(r, t)) for t in TYPES] + [_num(r.total)])
    return Response(("\ufeff" + out.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="nepritomnosti-{month}.csv"'})
