"""Posielanie von: adresár kontaktov, tlačidlo Poslať (SMS, e-mail, WhatsApp, odkaz) a záznam o odoslaní.

SMS a WhatsApp odosiela človek zo svojho telefónu, aplikácia správu iba predvyplní. E-mail odíde z firemnej schránky,
ak je nastavená; inak sa otvorí v poštovom programe používateľa. Kto čo smie poslať, rozhoduje databáza (outbound._target)."""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg import AsyncConnection
from pydantic import BaseModel, EmailStr, Field, model_validator

from .. import mailer
from ..config import get_settings
from ..deps import user_db
from ..invoice_pdf import _n
from ..pin_share import _ascii, phone_e164
from ..schemas import StrictModel
from ..schemas_finance import InvoiceDetail
from ..schemas_procurement import OrderDetail
from ..sqlutil import versioned_update
from .finance import _detail, render_invoice
from .procurement import _order, render_order
from .workforce import _org_member

router = APIRouter(tags=["Kontakty a posielanie"])
DOCUMENT_DAYS = 60
PHONE = r"^[+0-9 ()/-]{5,30}$"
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


class SendOptions(BaseModel):
    recipients: list[Recipient]
    subject: str
    message: str
    short_message: str  # pre SMS: bez diakritiky, krátka
    company_mail: bool  # e-mail odíde z firemnej schránky; inak sa otvorí vlastný poštový program
    can_save_contact: bool
    history: list[Sent]


class SendIn(StrictModel):
    channel: Literal["email", "sms", "whatsapp", "link"]
    to: str | None = Field(None, max_length=254)
    name: str | None = Field(None, max_length=200)
    subject: str | None = Field(None, max_length=200)
    message: str = Field(min_length=2, max_length=5000)
    token: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")  # pozvánka a denník: token pozná iba ten, kto odkaz práve vytvoril
    save_contact: bool = False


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


async def _subject(conn: AsyncConnection, kind: SubjectType, sid: UUID):
    """Firma, stavba, texty, navrhovaní príjemcovia a (pri faktúre a objednávke) funkcia na vytvorenie PDF."""
    await conn.execute("SELECT * FROM outbound.check_target(%s, %s)", [kind.value, sid])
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
        found = await (
            await conn.execute(
                "SELECT name, company, email, phone FROM outbound.contacts WHERE organization_id = %s AND (project_id = %s OR"
                " project_id IS NULL)"
                " ORDER BY project_id IS NULL, coalesce(array_position(%s::text[], kind), 99), name LIMIT 50",
                [org_id, project_id, list(wanted)],
            )
        ).fetchall()
        recipients += [
            Recipient(name=" · ".join(filter(None, [c["name"], c["company"]])), email=c["email"], phone=c["phone"]) for c in found
        ]
    return org_id, project_id, texts, recipients, render


async def _can_save(conn: AsyncConnection, kind: SubjectType, org_id: UUID, project_id: UUID | None) -> bool:
    if kind == SubjectType.invitation:
        return False
    sql = (
        "SELECT core.has_permission(%s, 'supplier.manage') AS ok"
        if kind == SubjectType.purchase_order
        else "SELECT outbound.can_manage_contacts(%s, %s) AS ok"
    )
    return bool(
        (await (await conn.execute(sql, [org_id] if kind == SubjectType.purchase_order else [org_id, project_id])).fetchone())["ok"]
    )


@router.get("/send/{kind}/{subject_id}", response_model=SendOptions, summary="Pripraviť odoslanie: príjemcovia, text a história")
async def send_options(kind: SubjectType, subject_id: UUID, conn: AsyncConnection = Depends(user_db)) -> SendOptions:
    org_id, project_id, texts, recipients, _ = await _subject(conn, kind, subject_id)
    hist = await (await conn.execute("SELECT * FROM outbound.history(%s, %s)", [kind.value, subject_id])).fetchall()
    return SendOptions(
        recipients=recipients,
        subject=texts[0],
        message=texts[1],
        short_message=_ascii(texts[2]),
        company_mail=mailer.configured(),
        can_save_contact=await _can_save(conn, kind, org_id, project_id),
        history=[Sent(**h) for h in hist],
    )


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
    known = await (
        await conn.execute(
            f"SELECT 1 FROM outbound.contacts WHERE organization_id = %s AND (project_id = %s OR project_id IS NULL) AND {column} = %s",
            [org_id, project_id, body.to],
        )
    ).fetchone()
    if not known:
        await conn.execute(
            f"INSERT INTO outbound.contacts (organization_id, project_id, kind, name, {column}) VALUES (%s, %s, %s, %s, %s)",
            [org_id, project_id, "client" if kind == SubjectType.invoice else "supervisor", body.name or body.to, body.to],
        )


@router.post("/send/{kind}/{subject_id}", response_model=SendResult, summary="Poslať faktúru, objednávku, pozvánku alebo odkaz na denník")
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
    org_id, project_id, texts, _, render = await _subject(conn, kind, subject_id)
    document = None
    if render:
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
        path = f"/invite/{body.token}" if kind == SubjectType.invitation else f"/share/diary/{body.token}"
    url = get_settings().public_app_url.rstrip("/") + path
    subject = body.subject or texts[0]
    queue = body.channel == "email" and mailer.configured()
    channel = "mailto" if body.channel == "email" and not queue else body.channel
    await conn.execute(
        "SELECT outbound.record_send(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [kind.value, subject_id, channel, to, body.name, document["document_id"] if document else None, queue, subject, body.message, path],
    )
    if body.save_contact and to and await _can_save(conn, kind, org_id, project_id):
        await _save_contact(conn, kind, subject_id, org_id, project_id, body.model_copy(update={"to": to}))
    text = f"{body.message}\n{url}" if body.channel in ("sms", "whatsapp") else f"{body.message}\n\n{url}"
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
