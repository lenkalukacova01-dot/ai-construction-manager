"""Posielanie von: adresár kontaktov, tlačidlo Poslať (SMS, e-mail, WhatsApp, odkaz) a záznam o odoslaní.

SMS a WhatsApp odosiela človek zo svojho telefónu, aplikácia správu iba predvyplní. E-mail odíde z firemnej schránky,
ak je nastavená; inak sa otvorí v poštovom programe používateľa. Kto čo smie poslať, rozhoduje databáza (outbound._target)."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from psycopg import AsyncConnection
from pydantic import BaseModel, EmailStr, Field, model_validator

from .. import mailer, project_report
from ..config import get_settings
from ..deps import user_db
from ..invoice_pdf import _n
from ..pin_share import _ascii, phone_e164
from ..protocol_pdf import build_change_pdf, build_issue_pdf, build_timesheet_pdf
from ..schemas import StrictModel
from ..schemas_finance import InvoiceDetail
from ..schemas_procurement import OrderDetail
from ..sqlutil import versioned_update
from .changes import _change
from .diary import _photo_loader
from .exports_lists import _head
from .finance import _detail, render_invoice
from .procurement import _order, render_order
from .quality import _issue
from .reports import collect
from .workforce import _org_member

router = APIRouter(tags=["Kontakty a posielanie"])
DOCUMENT_DAYS = 60
PHONE = r"^[+0-9 ()/-]{5,30}$"
PERIOD = r"^20\d{2}-(0[1-9]|1[0-2])$"
Kind = Literal["client", "investor", "supervisor", "designer", "safety", "authority", "accountant", "other"]


# ------------------------------------------------------------ adresár
class ContactIn(StrictModel):
    project_id: UUID | None = None
    kind: Kind = "client"
    name: str = Field(min_length=2, max_length=200)
    company: str | None = Field(None, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(None, pattern=PHONE)
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _reachable(self):
        if not self.email and not self.phone:
            raise ValueError("Zadajte e-mail alebo telefón.")
        return self


class ContactUpdate(ContactIn):
    version: int


class Contact(BaseModel):
    id: UUID
    project_id: UUID | None
    kind: str
    name: str
    company: str | None
    email: str | None
    phone: str | None
    note: str | None
    version: int


class Contacts(BaseModel):
    items: list[Contact]
    can_manage: bool


CONTACT_COLS = "id, project_id, kind, name, company, email, phone, note, version"
CONTACT_FIELDS = ("kind", "name", "company", "email", "phone", "note")


@router.get("/organizations/{org_id}/contacts", response_model=Contacts, summary="Adresár: kontakty firmy alebo stavby")
async def list_contacts(org_id: UUID, project_id: UUID | None = None, conn: AsyncConnection = Depends(user_db)) -> Contacts:
    await _org_member(conn, org_id)
    rows = await (
        await conn.execute(
            f"SELECT {CONTACT_COLS} FROM outbound.contacts WHERE organization_id = %s AND project_id IS NOT DISTINCT FROM %s"
            f" ORDER BY kind, name",
            [org_id, project_id],
        )
    ).fetchall()
    ok = await (await conn.execute("SELECT outbound.can_manage_contacts(%s, %s) AS ok", [org_id, project_id])).fetchone()
    return Contacts(items=[Contact(**r) for r in rows], can_manage=bool(ok["ok"]))


@router.post("/organizations/{org_id}/contacts", response_model=Contact, status_code=201, summary="Pridať kontakt")
async def create_contact(org_id: UUID, body: ContactIn, conn: AsyncConnection = Depends(user_db)) -> Contact:
    await _org_member(conn, org_id)
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO outbound.contacts (id, organization_id, project_id, kind, name, company, email, phone, note)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, org_id, body.project_id, *(getattr(body, f) for f in CONTACT_FIELDS)],
    )
    return await _contact(conn, new_id)


async def _contact(conn: AsyncConnection, contact_id: UUID) -> Contact:
    row = await (await conn.execute(f"SELECT {CONTACT_COLS} FROM outbound.contacts WHERE id = %s", [contact_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Kontakt neexistuje alebo k nemu nemáte prístup.")
    return Contact(**row)


@router.put("/contacts/{contact_id}", response_model=Contact, summary="Upraviť kontakt")
async def update_contact(contact_id: UUID, body: ContactUpdate, conn: AsyncConnection = Depends(user_db)) -> Contact:
    await versioned_update(
        conn, ("outbound", "contacts"), contact_id, body.version, {f: getattr(body, f) for f in CONTACT_FIELDS}, set(CONTACT_FIELDS)
    )
    return await _contact(conn, contact_id)


@router.delete("/contacts/{contact_id}", status_code=204, summary="Zmazať kontakt")
async def delete_contact(contact_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _contact(conn, contact_id)
    if (await conn.execute("DELETE FROM outbound.contacts WHERE id = %s", [contact_id])).rowcount != 1:
        raise HTTPException(403, "Tento kontakt nemáte oprávnenie zmazať.")
    return Response(status_code=204)


# ------------------------------------------------------------ posielanie
class SubjectType(StrEnum):
    invoice = "invoice"
    purchase_order = "purchase_order"
    invitation = "invitation"
    diary_share = "diary_share"
    change_order = "change_order"
    quality_issue = "quality_issue"
    project_report = "project_report"
    timesheet = "timesheet"
    transfer = "transfer"
    portal_link = "portal_link"


class Recipient(BaseModel):
    name: str
    email: str | None
    phone: str | None


class Sent(BaseModel):
    id: UUID
    channel: str
    recipient: str | None
    recipient_name: str | None
    sent_by: str | None
    created_at: datetime
    email_status: str | None
    opened: int
    response: str | None
    response_date: date | None
    response_name: str | None
    response_note: str | None
    responded_at: datetime | None
    signed: bool


class SendOptions(BaseModel):
    recipients: list[Recipient]
    subject: str
    message: str
    short_message: str  # pre SMS: bez diakritiky, krátka
    company_mail: bool  # e-mail odíde z firemnej schránky; inak sa otvorí vlastný poštový program
    can_save_contact: bool
    has_pdf: bool  # k e-mailu z firemnej pošty sa priloží PDF
    has_link: bool  # oznámenie o preložení je iba text
    history: list[Sent]


class SendIn(StrictModel):
    channel: Literal["email", "sms", "whatsapp", "link"]
    to: str | None = Field(None, max_length=254)
    name: str | None = Field(None, max_length=200)
    subject: str | None = Field(None, max_length=200)
    message: str = Field(min_length=2, max_length=5000)
    token: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")  # pozvánka a denník: token pozná iba ten, kto odkaz práve vytvoril
    save_contact: bool = False
    period: str | None = Field(None, pattern=PERIOD)  # mesiac výkazu hodín RRRR-MM


class SendResult(BaseModel):
    status: Literal["queued", "open"]  # queued = odosiela aplikácia, open = používateľ otvorí `link` a odošle sám
    to: str | None
    text: str
    link: str | None
    url: str
    qr: str | None = None


def _day(v: date) -> str:
    return v.strftime("%d.%m.%Y")


async def _me(conn: AsyncConnection, org_id: UUID) -> tuple[str, str]:
    row = await (
        await conn.execute(
            "SELECT u.full_name, o.name FROM core.users u, core.organizations o WHERE u.id = auth.uid() AND o.id = %s", [org_id]
        )
    ).fetchone()
    return row["full_name"] or "", row["name"]


def _invoice_texts(inv: InvoiceDetail, sign: str, org: str) -> tuple[str, str, str]:
    rest = f"{_n(inv.total_gross - inv.paid_amount)} {inv.currency}"
    if inv.overdue:
        return (
            f"Pripomienka: faktúra {inv.number} po splatnosti",
            f"Dobrý deň,\n\nfaktúra {inv.number} na sumu {rest} bola splatná {_day(inv.due_date)} a úhradu zatiaľ neevidujeme."
            f" Prosíme o jej uhradenie (variabilný symbol {inv.variable_symbol}). Ak ste už zaplatili, považujte túto správu"
            f" za bezpredmetnú.\n\n{sign}",
            f"{org}: faktura {inv.number}, {rest}, bola splatna {_day(inv.due_date)}. Prosime o uhradu, VS {inv.variable_symbol}.",
        )
    return (
        f"Faktúra {inv.number}",
        f"Dobrý deň,\n\nposielame vám faktúru {inv.number} na sumu {rest} so splatnosťou {_day(inv.due_date)}"
        f" (variabilný symbol {inv.variable_symbol}). Faktúra obsahuje QR kód na zaplatenie v aplikácii banky.\n\n{sign}",
        f"{org}: faktura {inv.number}, {rest}, splatnost {_day(inv.due_date)}, VS {inv.variable_symbol}.",
    )


def _order_texts(o: OrderDetail, sign: str, org: str) -> tuple[str, str, str]:
    when = f" s dodaním {_day(o.delivery_date)}" if o.delivery_date else ""
    return (
        f"Objednávka {o.number}",
        f"Dobrý deň,\n\nposielame vám objednávku {o.number} ({o.title}){when}. Prosíme, cez odkaz potvrďte termín dodania.\n\n{sign}",
        f"{org}: objednavka {o.number}{' , dodanie ' + _day(o.delivery_date) if o.delivery_date else ''}. Termin potvrdte tu:".replace(
            " ,", ","
        ),
    )


async def _subject(conn: AsyncConnection, kind: SubjectType, sid: UUID, period: str | None = None):
    """Firma, stavba, texty, navrhovaní príjemcovia a (ak sa posiela dokument) funkcia na vytvorenie PDF."""
    await conn.execute("SELECT * FROM outbound.check_target(%s, %s)", [kind.value, sid])
    if kind in SITE:
        return await _site_subject(conn, kind, sid)
    if kind in PEOPLE:
        return await _people_subject(conn, kind, sid, period)
    recipients: list[Recipient] = []
    render = None
    if kind == SubjectType.invoice:
        inv = await _detail(conn, sid)
        row = await (await conn.execute("SELECT organization_id FROM finance.invoices WHERE id = %s", [sid])).fetchone()
        org_id, project_id = row["organization_id"], inv.project_id
        wanted = ("client", "investor", "accountant")
    elif kind == SubjectType.purchase_order:
        order = await _order(conn, sid)
        row = await (
            await conn.execute(
                "SELECT o.organization_id, s.contact_person, s.name, s.email, s.phone FROM procurement.purchase_orders o"
                " LEFT JOIN procurement.suppliers s ON s.id = o.supplier_id WHERE o.id = %s",
                [sid],
            )
        ).fetchone()
        org_id, project_id, wanted = row["organization_id"], order.project_id, ()
        if row["name"]:
            recipients.append(Recipient(name=row["contact_person"] or row["name"], email=row["email"], phone=row["phone"]))
    elif kind == SubjectType.invitation:
        row = await (
            await conn.execute("SELECT organization_id, email::text AS email, expires_at FROM core.invitations WHERE id = %s", [sid])
        ).fetchone()
        org_id, project_id, wanted = row["organization_id"], None, ()
        recipients.append(Recipient(name=row["email"], email=row["email"], phone=None))
        expires = row["expires_at"]
    else:
        row = await (
            await conn.execute("SELECT organization_id, project_id, label, expires_at FROM diary.share_links WHERE id = %s", [sid])
        ).fetchone()
        org_id, project_id, wanted = row["organization_id"], row["project_id"], ("supervisor", "investor", "client")
    me, org = await _me(conn, org_id)
    sign = "\n".join(filter(None, ["S pozdravom", me, org]))
    if kind == SubjectType.invoice:
        texts = _invoice_texts(inv, sign, org)

        async def render():
            return await render_invoice(conn, inv)
    elif kind == SubjectType.purchase_order:
        texts = _order_texts(order, sign, org)

        async def render():
            return await render_order(conn, order)
    elif kind == SubjectType.invitation:
        texts = (
            f"Pozvánka do aplikácie firmy {org}",
            f"Dobrý deň,\n\nfirma {org} vás pozýva do aplikácie AI Construction Manager. Cez odkaz si vytvoríte účet s e-mailom"
            f" {recipients[0].email}. Odkaz platí do {_day(expires)}.\n\n{sign}",
            f"{org}: pozvanka do aplikacie. Ucet si vytvorte s e-mailom {recipients[0].email} tu:",
        )
    else:
        proj = await (await conn.execute("SELECT project_number, name FROM projects.projects WHERE id = %s", [project_id])).fetchone()
        texts = (
            f"Stavebný denník: {proj['name']}",
            f"Dobrý deň,\n\nposielam vám odkaz na stavebný denník stavby {proj['project_number']} {proj['name']} (PDF)."
            f" Platí do {_day(row['expires_at'])}.\n\n{sign}",
            f"{org}: stavebny dennik {proj['name']}, odkaz plati do {_day(row['expires_at'])}:",
        )
    if wanted:
        recipients += await _contacts_for(conn, org_id, project_id, wanted)
    return org_id, project_id, texts, recipients, render


SITE = {SubjectType.change_order, SubjectType.quality_issue, SubjectType.project_report, SubjectType.portal_link}
TOKEN_PATH = {SubjectType.invitation: "/invite", SubjectType.diary_share: "/share/diary", SubjectType.portal_link: "/share/portal"}
PEOPLE = {SubjectType.timesheet, SubjectType.transfer}


PORTAL_LINK = (
    "SELECT l.project_id, l.can_sign, l.expires_at, l.supplier_id, l.show_orders, s.name AS supplier, s.contact_person, s.email, s.phone"
    " FROM portal.links l LEFT JOIN procurement.suppliers s ON s.id = l.supplier_id"
)


async def _for_supplier(conn: AsyncConnection, kind: SubjectType, sid: UUID) -> bool:
    """Odkaz na portál patrí subdodávateľovi (inak investorovi)."""
    if kind != SubjectType.portal_link:
        return False
    row = await (await conn.execute("SELECT supplier_id FROM portal.links WHERE id = %s", [sid])).fetchone()
    return bool(row and row["supplier_id"])


async def _contacts_for(conn: AsyncConnection, org_id: UUID, project_id: UUID, wanted: tuple[str, ...]) -> list[Recipient]:
    found = await (
        await conn.execute(
            "SELECT name, company, email, phone FROM outbound.contacts WHERE organization_id = %s AND (project_id = %s OR"
            " project_id IS NULL)"
            " ORDER BY project_id IS NULL, coalesce(array_position(%s::text[], kind), 99), name LIMIT 50",
            [org_id, project_id, list(wanted)],
        )
    ).fetchall()
    return [Recipient(name=" · ".join(filter(None, [c["name"], c["company"]])), email=c["email"], phone=c["phone"]) for c in found]


async def _site_subject(conn: AsyncConnection, kind: SubjectType, sid: UUID):
    """Zmenový list, nedostatok a report stavby."""
    if kind == SubjectType.change_order:
        co = await _change(conn, sid)
        project_id = co.project_id
    elif kind == SubjectType.quality_issue:
        issue = await _issue(conn, sid)
        project_id = issue.project_id
    elif kind == SubjectType.portal_link:
        link = await (await conn.execute(f"{PORTAL_LINK} WHERE l.id = %s", [sid])).fetchone()
        project_id = link["project_id"]
    else:
        project_id = sid
    h = await _head(conn, project_id)
    org_id = (await (await conn.execute("SELECT organization_id FROM projects.projects WHERE id = %s", [project_id])).fetchone())[
        "organization_id"
    ]
    me, org = await _me(conn, org_id)
    sign = "\n".join(filter(None, ["S pozdravom", me, org]))
    render = None
    if kind == SubjectType.portal_link and link["supplier_id"]:
        orders = ", objednávky" if link["show_orders"] else ""
        texts = (
            f"Podklady k stavbe {h['project']}"[:200],
            f"Dobrý deň,\n\nv tomto odkaze nájdete všetko pre {link['supplier']} k stavbe {h['project']}: termíny, platné výkresy{orders}"
            f" a nedostatky na odstránenie. Odpovedať môžete priamo tam, prihlásenie netreba. Odkaz je určený iba vám a platí do"
            f" {_day(link['expires_at'])}.\n\n{sign}",
            f"{org}: stavba {h['project_number']}, vase terminy, vykresy a nedostatky. Odkaz je urceny iba vam:",
        )
        recipients = [Recipient(name=link["contact_person"] or link["supplier"], email=link["email"], phone=link["phone"])]
    elif kind == SubjectType.portal_link:
        extra = " Nájdete tam aj zmenové listy, ktoré si môžete pozrieť a podpísať." if link["can_sign"] else ""
        texts = (
            f"Vaša stavba online: {h['project']}"[:200],
            f"Dobrý deň,\n\ncez tento odkaz môžete kedykoľvek sledovať stavbu {h['project']}: postup prác, termíny, fotky"
            f" a dokumenty.{extra} Prihlásenie netreba. Odkaz je určený iba vám a platí do {_day(link['expires_at'])}.\n\n{sign}",
            f"{org}: stavba {h['project_number']} online, postup, terminy a fotky. Odkaz je urceny iba vam:",
        )
        recipients = await _contacts_for(conn, org_id, project_id, ("investor", "client", "supervisor"))
    elif kind == SubjectType.change_order:
        price = f"{_n(co.total_net)} {co.currency}"
        texts = (
            f"Zmenový list {co.code}: {co.title}"[:200],
            f"Dobrý deň,\n\nposielame vám na schválenie zmenový list {co.code} ({co.title}) k stavbe {h['project']}. "
            f" Zmena ceny bez DPH: {price}. Cez odkaz si ho pozrite"
            f" a schváľte podpisom prstom alebo myšou, prípadne napíšte, s čím nesúhlasíte.\n\n{sign}",
            f"{org}: zmenovy list {co.code} na schvalenie, {price} bez DPH. Pozriet a podpisat:",
        )
        recipients = await _contacts_for(conn, org_id, project_id, ("client", "investor", "supervisor"))

        async def render():
            body = await run_in_threadpool(build_change_pdf, co, h["org"], h["project"], h["client_name"], h["logo"])
            return f"zmenovy-list-{co.code}.pdf", body
    elif kind == SubjectType.quality_issue:
        when = f" Termín odstránenia: {_day(issue.due_date)}." if issue.due_date else ""
        texts = (
            f"Nedostatok na odstránenie: {issue.title}"[:200],
            f"Dobrý deň,\n\nna stavbe {h['project']} evidujeme nedostatok: {issue.title}.{when} Podrobnosti sú v odkaze."
            f" Keď ho odstránite, potvrďte to tam, alebo napíšte, dokedy to stihnete.\n\n{sign}",
            f"{org}: nedostatok na stavbe {h['project_number']}: {issue.title[:60]}."
            f"{' Odstranit do ' + _day(issue.due_date) + '.' if issue.due_date else ''} Podrobnosti:",
        )
        s = await (
            await conn.execute(
                "SELECT name, contact_person, email, phone FROM procurement.suppliers WHERE id = %s", [issue.responsible_supplier_id]
            )
        ).fetchone()
        recipients = [Recipient(name=s["contact_person"] or s["name"], email=s["email"], phone=s["phone"])] if s else []

        async def render():
            rows = await (
                await conn.execute(
                    "SELECT storage_key FROM quality.attachments WHERE issue_id = %s AND status = 'ready' AND mime_type IN"
                    " ('image/jpeg', 'image/png', 'image/webp') ORDER BY created_at",
                    [sid],
                )
            ).fetchall()
            keys = [r["storage_key"] for r in rows]
            return "nedostatok.pdf", await run_in_threadpool(
                build_issue_pdf, issue, keys, _photo_loader(), h["org"], h["project"], h["logo"]
            )
    else:
        texts = (
            f"Report stavby {h['project']}"[:200],
            f"Dobrý deň,\n\nposielame vám aktuálny report stavby {h['project']}: postup prác, nedostatky"
            f" a stavebný denník za posledných 30 dní.\n\n{sign}",
            f"{org}: report stavby {h['project_number']} k {_day(date.today())}:",
        )
        recipients = await _contacts_for(conn, org_id, project_id, ("investor", "client", "supervisor"))

        async def render():
            r = await collect(conn, project_id)
            # Von nejdú ceny, náklady, faktúry ani zoznam častí, ktoré autor nevidí.
            for key in ("economics", "invoices"):
                r.pop(key, None)
            r["project"]["contract_value"], r["hidden"], r["logo"] = None, [], h["logo"]
            return f"report-stavby-{date.today()}.pdf", await run_in_threadpool(project_report.to_pdf, r)

    return org_id, project_id, texts, recipients, render


async def _people_subject(conn: AsyncConnection, kind: SubjectType, sid: UUID, period: str | None):
    """Výkaz hodín a oznámenie o preložení pre pracovníka."""
    who = await (await conn.execute("SELECT * FROM outbound.employee_contact(%s, %s)", [kind.value, sid])).fetchone()
    recipients = [Recipient(name=who["name"], email=who["email"], phone=who["phone"])]
    if kind == SubjectType.transfer:
        t = await (
            await conn.execute(
                "SELECT t.organization_id, t.to_project_id, t.starts_on, t.ends_on, p.name, p.site_address"
                " FROM attendance.transfer_requests t"
                " JOIN projects.projects p ON p.id = t.to_project_id WHERE t.id = %s",
                [sid],
            )
        ).fetchone()
        if t is None:
            raise HTTPException(404, "Preloženie neexistuje alebo k nemu nemáte prístup.")
        me, org = await _me(conn, t["organization_id"])
        till = f" do {_day(t['ends_on'])}" if t["ends_on"] else ""
        place = f", {t['site_address']}" if t["site_address"] else ""
        texts = (
            "Zmena stavby",
            f"Dobrý deň,\n\nod {_day(t['starts_on'])}{till} pracujete na stavbe {t['name']}{place}.\n\n"
            + "\n".join(filter(None, [me, org])),
            f"{org}: od {_day(t['starts_on'])}{till} pracujete na stavbe {t['name']}{place}.",
        )
        return t["organization_id"], t["to_project_id"], texts, recipients, None
    org_id = (await (await conn.execute("SELECT organization_id FROM workforce.employees WHERE id = %s", [sid])).fetchone())[
        "organization_id"
    ]
    me, org = await _me(conn, org_id)
    month = date.fromisoformat(f"{period}-01") if period else date.today().replace(day=1)
    label = f"{month:%m/%Y}"
    rows = await (
        await conn.execute(
            "SELECT t.work_date, t.hours, t.work_type::text AS work_type, t.status::text AS status,"
            " p.project_number || ' ' || p.name AS project"
            " FROM workforce.time_entries t JOIN projects.projects p ON p.id = t.project_id WHERE t.employee_id = %s AND t.work_date >= %s"
            " AND t.work_date < %s::date + interval '1 month' AND t.status <> 'rejected' ORDER BY t.work_date, project, t.created_at",
            [sid, month, month],
        )
    ).fetchall()
    total = _n(sum((r["hours"] for r in rows if r["status"] == "approved"), Decimal(0)))
    texts = (
        f"Výkaz hodín {label}",
        f"Dobrý deň,\n\nposielame vám výkaz hodín za {label}. Schválené hodiny spolu: {total}. Ak niečo nesedí, ozvite sa nám.\n\n"
        + "\n".join(filter(None, [me, org])),
        f"{org}: vykaz hodin {label}, schvalene spolu {total} h. Podrobnosti:",
    )

    async def render():
        if not rows:
            raise HTTPException(409, f"Za {label} nie sú zapísané žiadne hodiny.")
        logo = await (await conn.execute("SELECT image FROM core.organization_logos WHERE organization_id = %s", [org_id])).fetchone()
        pdf = await run_in_threadpool(build_timesheet_pdf, who["name"], label, rows, org, bytes(logo["image"]) if logo else None)
        return f"vykaz-hodin-{month:%Y-%m}.pdf", pdf

    return org_id, None, texts, recipients, render


async def _can_save(conn: AsyncConnection, kind: SubjectType, sid: UUID, org_id: UUID, project_id: UUID | None) -> bool:
    if kind == SubjectType.invitation or kind in PEOPLE:
        return False
    supplier = kind in (SubjectType.purchase_order, SubjectType.quality_issue) or await _for_supplier(conn, kind, sid)
    sql = "SELECT core.has_permission(%s, 'supplier.manage') AS ok" if supplier else "SELECT outbound.can_manage_contacts(%s, %s) AS ok"
    return bool((await (await conn.execute(sql, [org_id] if supplier else [org_id, project_id])).fetchone())["ok"])


@router.get("/send/{kind}/{subject_id}", response_model=SendOptions, summary="Pripraviť odoslanie: príjemcovia, text a história")
async def send_options(
    kind: SubjectType, subject_id: UUID, period: str | None = Query(None, pattern=PERIOD), conn: AsyncConnection = Depends(user_db)
) -> SendOptions:
    org_id, project_id, texts, recipients, render = await _subject(conn, kind, subject_id, period)
    hist = await (await conn.execute("SELECT * FROM outbound.history(%s, %s)", [kind.value, subject_id])).fetchall()
    return SendOptions(
        recipients=recipients,
        subject=texts[0],
        message=texts[1],
        short_message=_ascii(texts[2]),
        company_mail=mailer.configured(),
        can_save_contact=await _can_save(conn, kind, subject_id, org_id, project_id),
        has_pdf=render is not None,
        has_link=kind != SubjectType.transfer,
        history=[Sent(**h) for h in hist],
    )


CONTACT_FOR = {
    SubjectType.invoice: "client",
    SubjectType.change_order: "client",
    SubjectType.project_report: "investor",
    SubjectType.portal_link: "investor",
}


async def _save_contact(conn: AsyncConnection, kind: SubjectType, sid: UUID, org_id: UUID, project_id: UUID | None, body: SendIn) -> None:
    """Zapamätá si nový kontakt: pri objednávke do karty dodávateľa, inak do adresára stavby."""
    column = "email" if body.channel == "email" else "phone"
    if kind == SubjectType.purchase_order:
        await conn.execute(
            f"UPDATE procurement.suppliers s SET {column} = %s FROM procurement.purchase_orders o WHERE o.id = %s AND s.id = o.supplier_id"
            f" AND s.{column} IS DISTINCT FROM %s",
            [body.to, sid, body.to],
        )
        return
    if kind == SubjectType.quality_issue:
        await conn.execute(
            f"UPDATE procurement.suppliers s SET {column} = %s FROM quality.issues q WHERE q.id = %s AND s.id = q.responsible_supplier_id"
            f" AND s.{column} IS DISTINCT FROM %s",
            [body.to, sid, body.to],
        )
        return
    if await _for_supplier(conn, kind, sid):
        await conn.execute(
            f"UPDATE procurement.suppliers s SET {column} = %s FROM portal.links l WHERE l.id = %s AND s.id = l.supplier_id"
            f" AND s.{column} IS DISTINCT FROM %s",
            [body.to, sid, body.to],
        )
        return
    known = await (
        await conn.execute(
            f"SELECT 1 FROM outbound.contacts WHERE organization_id = %s AND (project_id = %s OR project_id IS NULL) AND {column} = %s",
            [org_id, project_id, body.to],
        )
    ).fetchone()
    if not known:
        await conn.execute(
            f"INSERT INTO outbound.contacts (organization_id, project_id, kind, name, {column}) VALUES (%s, %s, %s, %s, %s)",
            [org_id, project_id, CONTACT_FOR.get(kind, "supervisor"), body.name or body.to, body.to],
        )


@router.post("/send/{kind}/{subject_id}", response_model=SendResult, summary="Poslať doklad, oznámenie alebo odkaz")
async def send(kind: SubjectType, subject_id: UUID, body: SendIn, conn: AsyncConnection = Depends(user_db)) -> SendResult:
    to = (body.to or "").strip() or None
    if body.channel == "email":
        if not to:
            raise HTTPException(422, "Zadajte e-mail príjemcu.")
        to = _email(to)
    elif body.channel in ("sms", "whatsapp"):
        if not to:
            raise HTTPException(422, "Zadajte telefón príjemcu.")
        to = phone_e164(to)
    org_id, project_id, texts, _, render = await _subject(conn, kind, subject_id, body.period)
    document = None
    path = None
    if kind == SubjectType.transfer:
        if body.channel == "link":
            raise HTTPException(422, "Oznámenie o preložení je iba správa bez odkazu.")
    elif render:
        name, pdf = await render()
        document = await (
            await conn.execute(
                "SELECT * FROM outbound.create_document(%s, %s, %s, %s, %s, %s)",
                [kind.value, subject_id, texts[0], name, pdf, DOCUMENT_DAYS],
            )
        ).fetchone()
        path = f"/share/doc/{document['token']}"
    else:
        ok = (
            body.token
            and (await (await conn.execute("SELECT outbound.token_ok(%s, %s, %s) AS ok", [kind.value, subject_id, body.token])).fetchone())[
                "ok"
            ]
        )
        if not ok:
            raise HTTPException(409, "Odkaz sa dá poslať iba hneď po vytvorení. Vytvorte nový.")
        base = "/share/supplier" if await _for_supplier(conn, kind, subject_id) else TOKEN_PATH[kind]
        path = f"{base}/{body.token}"
    url = get_settings().public_app_url.rstrip("/") + path if path else ""
    subject = body.subject or texts[0]
    queue = body.channel == "email" and mailer.configured()
    channel = "mailto" if body.channel == "email" and not queue else body.channel
    await conn.execute(
        "SELECT outbound.record_send(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [kind.value, subject_id, channel, to, body.name, document["document_id"] if document else None, queue, subject, body.message, path],
    )
    if body.save_contact and to and await _can_save(conn, kind, subject_id, org_id, project_id):
        await _save_contact(conn, kind, subject_id, org_id, project_id, body.model_copy(update={"to": to}))
    text = (f"{body.message}\n{url}" if body.channel in ("sms", "whatsapp") else f"{body.message}\n\n{url}").rstrip()
    if queue or body.channel == "link":
        return SendResult(status="queued" if queue else "open", to=to, text=text, link=None, url=url)
    qr = None
    if body.channel == "sms":
        import segno

        link = f"sms:{to}?&body={quote(text)}"
        qr = segno.make(f"SMSTO:{to}:{text}", error="l", micro=False).svg_data_uri(scale=4, border=2)
    elif body.channel == "whatsapp":
        link = f"https://wa.me/{to.lstrip('+')}?text={quote(text)}"
    else:
        link = f"mailto:{quote(to, safe='@')}?subject={quote(subject)}&body={quote(text.replace(chr(10), chr(13) + chr(10)))}"
    return SendResult(status="open", to=to, text=text, link=link, url=url, qr=qr)


def _email(value: str) -> str:
    from email_validator import EmailNotValidError, validate_email

    try:
        return validate_email(value, check_deliverability=False).normalized
    except EmailNotValidError as e:
        raise HTTPException(422, "E-mailová adresa nie je správna.") from e
