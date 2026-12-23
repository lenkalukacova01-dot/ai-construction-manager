"""Odosielanie e-mailov cez SMTP. Prihlasovacie údaje sú iba v premenných prostredia."""
import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr

from .config import get_settings


class MailNotConfigured(RuntimeError):
    pass


def configured() -> bool:
    s = get_settings()
    # Bez hesla by server prihlásenie odmietol a e-maily by sa po piatich pokusoch stratili. Radšej počkajú vo fronte.
    return bool(s.smtp_host and s.smtp_from and (s.smtp_password or not s.smtp_username))


def build_message(to_email: str, to_name: str | None, subject: str, body: str, link: str | None,
                  external: bool = False, sender_name: str | None = None, reply_to: str | None = None,
                  attachment: tuple[str, bytes] | None = None) -> EmailMessage:
    """sender_name = správa posielaná v mene firmy (faktúra, objednávka …): ide pod jej menom a bez dodatku o aplikácii."""
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = formataddr((sender_name, parseaddr(s.smtp_from or "")[1])) if sender_name else s.smtp_from
    if reply_to:
        msg["Reply-To"] = reply_to
    msg["To"] = formataddr((to_name or "", to_email))
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=(s.smtp_from or "acm").rsplit("@", 1)[-1].strip("> "))
    if sender_name:
        text = body + (f"\n\nOtvoriť online: {link}" if link else "")
    elif external:
        # príjemca mimo aplikácie: iba odkaz, bez pokynov k nastaveniu upozornení
        text = body + (f"\n\nOtvoriť výkres: {link}" if link else "")
        text += "\n\n—\nOdoslané cez AI Construction Manager v mene používateľa uvedeného vyššie."
    else:
        text = body + (f"\n\nOtvoriť v aplikácii: {link}" if link else "")
        text += ("\n\n—\nAutomatické upozornenie z AI Construction Manager."
                 " Upozornenia si nastavíte v aplikácii: menu vpravo hore → Moje upozornenia.")
    msg.set_content(text)
    if attachment:
        msg.add_attachment(attachment[1], maintype="application", subtype="pdf", filename=attachment[0])
    return msg


def _send_batch(messages: list[EmailMessage]) -> list[str | None]:
    """Odošle dávku jedným spojením. Vráti chybu (alebo None) pre každú správu."""
    s = get_settings()
    if not configured():
        raise MailNotConfigured("SMTP nie je nastavené.")
    ctx = ssl.create_default_context()
    if s.smtp_security == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=ctx)
    else:
        server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
    results: list[str | None] = []
    try:
        if s.smtp_security == "starttls":
            server.starttls(context=ctx)
        if s.smtp_username:
            server.login(s.smtp_username, s.smtp_password or "")
        for m in messages:
            try:
                server.send_message(m)
                results.append(None)
            except smtplib.SMTPException as e:
                results.append(f"{type(e).__name__}: {e}"[:500])
    finally:
        try:
            server.quit()
        except smtplib.SMTPException:
            pass
    return results


async def send_batch(messages: list[EmailMessage]) -> list[str | None]:
    return await asyncio.to_thread(_send_batch, messages)


async def deliver_pending(limit: int = 20) -> tuple[int, int]:
    """Odošle čakajúce e-maily. Vráti (počet odoslaných, počet neúspešných). Bez nastavenej pošty ostanú vo fronte."""
    if not configured():
        return 0, 0
    from .db import service_transaction

    async with service_transaction() as conn:
        rows = await (await conn.execute("SELECT * FROM core.claim_emails(%s)", [limit])).fetchall()
        files = {}
        for r in rows:
            if r["document_id"]:
                f = await (await conn.execute("SELECT * FROM outbound.email_file(%s)", [r["document_id"]])).fetchone()
                files[r["id"]] = (f["file_name"], bytes(f["content"])) if f else None
    if not rows:
        return 0, 0
    base = get_settings().public_app_url.rstrip("/")
    messages = [build_message(r["to_email"], r["to_name"], r["subject"], r["body"], base + r["link_path"] if r["link_path"] else None,
                              external=r["external"], sender_name=r["sender_name"], reply_to=r["reply_to"], attachment=files.get(r["id"]))
                for r in rows]
    try:
        results = await send_batch(messages)
    except (OSError, smtplib.SMTPException) as e:
        # Spojenie zlyhalo: celá dávka sa vráti do fronty s odkladom (po 5 pokusoch ostane ako neúspešná).
        results = [f"{type(e).__name__}: {e}"[:500]] * len(rows)
    async with service_transaction() as conn:
        for r, err in zip(rows, results, strict=True):
            await conn.execute("SELECT core.finish_email(%s, %s, %s)", [r["id"], err is None, err])
    return sum(e is None for e in results), sum(e is not None for e in results)
