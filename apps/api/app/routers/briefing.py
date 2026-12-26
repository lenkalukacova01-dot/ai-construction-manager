"""Ranný súhrn na dashboarde: čo mešká, čo je po splatnosti a čo treba dnes schváliť.

Zoznamy počíta aplikácia z údajov, ktoré používateľ smie vidieť (RLS). AI z nich raz za deň napíše krátky text; ak AI nie je nastavená,
je vypnutá alebo zlyhá, zoznamy fungujú rovnako. Text sa ukladá do konverzácie „Ranný súhrn“ v AI asistentovi, kde sa dá pokračovať."""

import json
import re
import time
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection
from pydantic import BaseModel

from .. import ai_providers
from ..ai_tools import AGENTS, ToolResult, build_messages, scrub
from ..deps import USER_DB
from .ai import _log, _settings_row
from .ai_documents import _gate
from .dashboard_ops import _any, _perms
from .waiting import waiting

router = APIRouter(tags=["Ranný súhrn"])
LIMIT = 5
AGENT = "briefing"
QUESTION = (
    "Napíš ranný súhrn pre vedúceho: najviac štyri krátke vety obyčajným textom, bez nadpisov, odrážok a pozdravu."
    " Začni tým, čo treba dnes vyriešiť ako prvé, a povedz prečo. Spomeň iba veci, ktoré sú v údajoch."
)


class BriefItem(BaseModel):
    title: str
    detail: str | None = None
    link: str
    due: date | None = None
    amount: Decimal | None = None
    currency: str | None = None


class BriefSection(BaseModel):
    key: str
    label: str
    count: int
    items: list[BriefItem]


class BriefText(BaseModel):
    text: str
    conversation_id: UUID
    provider: str
    created_at: datetime


class Briefing(BaseModel):
    day: date
    sections: list[BriefSection]
    ai_ready: bool  # firma má nastavenú a zapnutú AI, používateľ ju smie používať
    can_set_ai: bool
    text: BriefText | None


LATE = {
    "schedule.read": """
        SELECT a.name AS title, concat_ws(', ', p.name, 'hotové ' || round(a.progress_pct) || ' %%') AS detail,
               '/projects/' || p.id || '/schedule' AS link, a.end_date AS due
        FROM schedule.activities a JOIN projects.projects p ON p.id = a.project_id
        WHERE a.organization_id = %(o)s AND a.end_date < current_date AND a.status NOT IN ('done', 'approved')""",
    "tasks": """
        SELECT t.title, concat_ws(', ', p.name, core.colleague_name(t.organization_id, t.assignee_id)) AS detail,
               '/projects/' || p.id || '/tasks' AS link, t.due_date AS due
        FROM tasks.tasks t JOIN projects.projects p ON p.id = t.project_id
        WHERE t.organization_id = %(o)s AND t.status IN ('open', 'in_progress') AND t.due_date < current_date""",
    "quality.read": """
        SELECT q.title, 'nedostatok, ' || p.name AS detail, '/projects/' || p.id || '/quality' AS link, q.due_date AS due
        FROM quality.issues q JOIN projects.projects p ON p.id = q.project_id
        WHERE q.organization_id = %(o)s AND q.status = 'open' AND q.due_date < current_date""",
    "purchase.read": """
        SELECT o.title, 'dodávka, ' || s.name AS detail, '/orders/' || o.id AS link, o.delivery_date AS due
        FROM procurement.purchase_orders o JOIN procurement.suppliers s ON s.id = o.supplier_id
        WHERE o.organization_id = %(o)s AND o.status IN ('approved', 'partially_received') AND o.delivery_date < current_date""",
}
UNPAID = """
        SELECT coalesce(i.number || ' ', '') || i.partner_name AS title,
               CASE i.direction WHEN 'issued' THEN 'dlhuje nám' ELSE 'máme zaplatiť' END AS detail,
               '/invoices/' || i.id AS link, i.due_date AS due, i.total_gross - i.paid_amount AS amount, i.currency::text
        FROM finance.invoices i
        WHERE i.organization_id = %(o)s AND i.status = 'approved' AND i.paid_amount < i.total_gross AND i.due_date < current_date"""


def _today() -> date:
    return datetime.now(ZoneInfo("Europe/Bratislava")).date()


async def _section(conn: AsyncConnection, org: UUID, key: str, label: str, query: str) -> BriefSection:
    rows = await (
        await conn.execute(f"SELECT s.*, count(*) OVER () AS total FROM ({query}) s ORDER BY s.due, s.title LIMIT {LIMIT}", {"o": org})
    ).fetchall()
    return BriefSection(key=key, label=label, count=rows[0]["total"] if rows else 0, items=[BriefItem(**r) for r in rows])


async def _sections(conn: AsyncConnection, org: UUID, perms: set[str]) -> list[BriefSection]:
    seen = {k for k in LATE if _any(perms, k)}
    if _any(perms, "tasks.read") or "tasks.own" in perms:
        seen.add("tasks")
    out = []
    if seen:
        out.append(await _section(conn, org, "late", "Čo mešká", " UNION ALL ".join(LATE[k] for k in LATE if k in seen)))
    if _any(perms, "invoice.read"):
        out.append(await _section(conn, org, "unpaid", "Po splatnosti", UNPAID))
    w = [g for g in (await waiting(org, conn)).groups if g.key != "tasks"]
    out.append(
        BriefSection(
            key="approve",
            label="Na schválenie",
            count=sum(g.count for g in w),
            items=[
                BriefItem(title=f"{g.label}: {g.count}", detail=g.items[0].title, link="/approvals", due=g.items[0].due)
                for g in w[:LIMIT]
            ],
        )
    )
    return out


async def _text(conn: AsyncConnection, org: UUID, day: date) -> BriefText | None:
    row = await (
        await conn.execute(
            "SELECT m.content AS text, m.conversation_id, m.provider, m.created_at FROM ai.messages m JOIN ai.conversations c"
            " ON c.id = m.conversation_id WHERE c.organization_id = %s AND c.record_status = 'active' AND c.title = %s"
            " AND m.role = 'assistant' AND m.sources->0->>'tool' = %s ORDER BY m.created_at DESC LIMIT 1",
            [org, _title(day), AGENT],
        )
    ).fetchone()
    return BriefText(**row) if row else None


def _title(day: date) -> str:
    return f"Ranný súhrn {day.day}. {day.month}. {day.year}"


@router.get("/organizations/{org_id}/briefing", response_model=Briefing, summary="Ranný súhrn: čo mešká, čo je po splatnosti, čo schváliť")
async def briefing(org_id: UUID, conn: AsyncConnection = USER_DB) -> Briefing:
    perms = await _perms(conn, org_id)
    s = await _settings_row(conn, org_id)
    day = _today()
    ready = "ai.use" in perms and s["enabled"] and s["provider"] != "mock" and ai_providers.is_configured(s["provider"])
    return Briefing(
        day=day,
        sections=await _sections(conn, org_id, perms),
        ai_ready=ready,
        can_set_ai="ai.settings.manage" in perms,
        text=await _text(conn, org_id, day),
    )


@router.post("/organizations/{org_id}/briefing", response_model=BriefText, summary="Text ranného súhrnu od AI (raz za deň, alebo obnoviť)")
async def write_briefing(org_id: UUID, refresh: bool = False, conn: AsyncConnection = USER_DB):
    perms = await _perms(conn, org_id)
    if "ai.use" not in perms:
        raise HTTPException(403, "AI asistenta nemáte povolené používať.")
    day = _today()
    # Dve otvorené okná nesmú zaplatiť za ten istý súhrn dvakrát.
    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('briefing' || %s::text || auth.uid()::text, 0))", [org_id])
    done = await _text(conn, org_id, day)
    if done and not refresh:
        return done
    s = await _settings_row(conn, org_id)
    provider = ai_providers.PROVIDERS[s["provider"]]
    if provider.code == "mock":
        raise HTTPException(409, "Firma nemá nastavenú AI. Zoznamy v súhrne fungujú aj bez nej.")
    model = s["model"] or provider.default_model
    if blocked := await _gate(conn, org_id, s, provider.code, model, AGENT):
        return blocked
    sections = await _sections(conn, org_id, perms)
    data = [
        {"cast": x.label, "pocet": x.count, "polozky": [i.model_dump(mode="json", exclude={"link"}, exclude_none=True) for i in x.items]}
        for x in sections
    ]
    label = f"Ranný prehľad k {day.day}. {day.month}. {day.year}"
    messages = build_messages(AGENTS["assistant"], [ToolResult(AGENT, label, data, [])], [], QUESTION)
    t0 = time.monotonic()
    try:
        answer, pt, ct = await ai_providers.chat(provider.code, model, messages, max_tokens=400)
    except ai_providers.ProviderError as e:
        await _log(conn, org_id, None, AGENT, provider.code, model, [AGENT], "error", str(e), ms=int((time.monotonic() - t0) * 1000))
        return JSONResponse(status_code=502, content={"detail": str(e)})
    # Zdroj je iba jeden a je uvedený pod textom, preto sa citácie [..] vynechajú.
    text = scrub(re.sub(r"\s*\[[^\]]{1,120}\]", "", answer)).strip()[:4000] or answer[:4000]
    conv = done.conversation_id if done else uuid4()
    if not done:
        await conn.execute(
            "INSERT INTO ai.conversations (id, organization_id, agent, title) VALUES (%s, %s, 'assistant', %s)", [conv, org_id, _title(day)]
        )
    await conn.execute(
        "INSERT INTO ai.messages (organization_id, conversation_id, role, content, sources, provider, model, created_at)"
        " VALUES (%s, %s, 'assistant', %s, %s::jsonb, %s, %s, clock_timestamp())",
        [org_id, conv, text, json.dumps([{"tool": AGENT, "label": label}], ensure_ascii=False), provider.code, model],
    )
    await _log(conn, org_id, conv, AGENT, provider.code, model, [AGENT], "ok", None, pt, ct, int((time.monotonic() - t0) * 1000))
    return await _text(conn, org_id, day)
