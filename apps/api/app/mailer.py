"""Odosielanie e-mailov cez SMTP. Prihlasovacie údaje sú iba v premenných prostredia."""
import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from .config import get_settings


class MailNotConfigured(RuntimeError):
    pass


def configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_from)


def build_message(to_email: str, to_name: str | None, subject: str, body: str, link: str | None,
                  external: bool = False) -> EmailMessage:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = s.smtp_from
    msg["To"] = formataddr((to_name or "", to_email))
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=(s.smtp_from or "acm").rsplit("@", 1)[-1].strip("> "))
    if external:
        # príjemca mimo aplikácie: iba odkaz, bez pokynov k nastaveniu upozornení
        text = body + (f"\n\nOtvoriť výkres: {link}" if link else "")
        text += "\n\n—\nOdoslané cez AI Construction Manager v mene používateľa uvedeného vyššie."
    else:
        text = body + (f"\n\nOtvoriť v aplikácii: {link}" if link else "")
        text += ("\n\n—\nAutomatické upozornenie z AI Construction Manager."
                 " Upozornenia si nastavíte v aplikácii: menu vpravo hore → Moje upozornenia.")
    msg.set_content(text)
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
