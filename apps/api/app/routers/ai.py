"""AI asistent a agenti s vymeniteľným poskytovateľom.

Postup jednej otázky: kontrola oprávnenia a limitov → kontrolované nástroje načítajú údaje s RLS používateľa →
poskytovateľ (alebo skúšobný režim) sformuluje odpoveď → uloží sa otázka, odpoveď so zdrojmi a audit behu."""
import json
import time
from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection
from pydantic import BaseModel, Field, field_validator

from .. import ai_providers
from ..ai_tools import AGENTS, available_tools, build_messages, mock_answer, pick_tools, run_tools, scrub
from ..deps import user_db
from ..schemas import StrictModel
from .dashboard_ops import _perms

router = APIRouter(tags=["AI"])


# ------------------------------------------------------------ schémy
class ProviderInfo(BaseModel):
    code: str
    label: str
    configured: bool
    external: bool
    default_model: str | None
    note: str


class AiSettings(BaseModel):
    provider: str
    provider_label: str
    model: str | None
    effective_model: str | None
    enabled: bool
    allow_external: bool
    monthly_limit: int
    user_hourly_limit: int
    version: int
    month_runs: int
    can_manage: bool
    providers: list[ProviderInfo]


class AiSettingsIn(StrictModel):
    provider: str = Field(pattern="^(mock|openai|mistral|gemini|groq|openrouter|ollama)$")
    model: str | None = Field(None, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}$")
    enabled: bool = True
    allow_external: bool = False
    monthly_limit: int = Field(2000, ge=0, le=1_000_000)
    user_hourly_limit: int = Field(30, ge=1, le=10_000)
    version: int | None = None


class AgentInfo(BaseModel):
    code: str
    name: str
    description: str
    tools: list[str]


class ConversationIn(StrictModel):
    agent: str = Field("assistant", pattern="^[a-z_]{2,40}$")
    project_id: UUID | None = None


class Conversation(BaseModel):
    id: UUID
    agent: str
    agent_name: str
    project_id: UUID | None
    project_number: str | None
    title: str
    created_at: datetime
    updated_at: datetime


class Source(BaseModel):
    tool: str
    label: str


class Message(BaseModel):
    id: UUID
    role: str
    content: str
    sources: list[Source]
    provider: str | None
    model: str | None
    created_at: datetime


class ConversationDetail(Conversation):
    messages: list[Message]


class QuestionIn(StrictModel):
    question: str = Field(min_length=2, max_length=2000)

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Zadajte otázku.")
        return v


class Run(BaseModel):
    id: UUID
    user_name: str | None
    agent: str
    provider: str
    model: str | None
    tools: list[str]
    status: str
    error: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    duration_ms: int | None
    created_at: datetime


# ------------------------------------------------------------ pomocné
async def _settings_row(conn: AsyncConnection, org_id: UUID) -> dict:
    row = await (await conn.execute(
        "SELECT provider, model, enabled, allow_external, monthly_limit, user_hourly_limit, version FROM ai.settings"
        " WHERE organization_id = %s", [org_id])).fetchone()
    return row or {"provider": "mock", "model": None, "enabled": True, "allow_external": False, "monthly_limit": 2000,
                   "user_hourly_limit": 30, "version": 0}


async def _usage(conn: AsyncConnection, org_id: UUID) -> dict:
    return await (await conn.execute("SELECT * FROM ai.usage(%s)", [org_id])).fetchone() or {"month_runs": 0, "user_hour_runs": 0}


def _providers() -> list[ProviderInfo]:
    return [ProviderInfo(code=p.code, label=p.label, configured=ai_providers.is_configured(p.code), external=p.external,
                         default_model=p.default_model, note=p.note) for p in ai_providers.PROVIDERS.values()]


async def _log(conn: AsyncConnection, org_id: UUID, conv: UUID | None, agent: str, provider: str, model: str | None,
               tools: list[str], status: str, error: str | None = None, pt: int | None = None, ct: int | None = None,
               ms: int | None = None) -> None:
    await conn.execute(
        "INSERT INTO ai.runs (organization_id, conversation_id, agent, provider, model, tools, status, error, prompt_tokens,"
        " completion_tokens, duration_ms) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [org_id, conv, agent, provider, model, tools, status, scrub(error)[:1000] if error else None, pt, ct, ms])


# ------------------------------------------------------------ nastavenie
@router.get("/organizations/{org_id}/ai/settings", response_model=AiSettings, summary="Nastavenie AI firmy")
async def get_ai_settings(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> AiSettings:
    perms = await _perms(conn, org_id)
    s = await _settings_row(conn, org_id)
    p = ai_providers.PROVIDERS[s["provider"]]
    usage = await _usage(conn, org_id)
    return AiSettings(**s, provider_label=p.label, effective_model=s["model"] or p.default_model, month_runs=usage["month_runs"],
                      can_manage="ai.settings.manage" in perms, providers=_providers())


@router.put("/organizations/{org_id}/ai/settings", response_model=AiSettings, summary="Zmeniť poskytovateľa AI, model a limity")
async def put_ai_settings(org_id: UUID, body: AiSettingsIn, conn: AsyncConnection = Depends(user_db)) -> AiSettings:
    perms = await _perms(conn, org_id)
    if "ai.settings.manage" not in perms:
        raise HTTPException(403, "Nastavenie AI môže meniť iba správca firmy.")
    p = ai_providers.PROVIDERS[body.provider]
    if not ai_providers.is_configured(p.code):
        raise HTTPException(422, f"Poskytovateľ {p.label} nemá na serveri nastavený kľúč (alebo adresu). Doplňte premennú prostredia.")
    if p.external and not body.allow_external:
        raise HTTPException(422, f"{p.label} je externá služba. Potvrďte súhlas s odosielaním otázok a údajov tomuto poskytovateľovi.")
    cur = await (await conn.execute("SELECT version FROM ai.settings WHERE organization_id = %s FOR UPDATE", [org_id])).fetchone()
    vals = [body.provider, body.model, body.enabled, body.allow_external, body.monthly_limit, body.user_hourly_limit]
    if cur is None:
        await conn.execute("INSERT INTO ai.settings (organization_id, provider, model, enabled, allow_external, monthly_limit,"
                           " user_hourly_limit) VALUES (%s, %s, %s, %s, %s, %s, %s)", [org_id, *vals])
    else:
        if body.version is not None and body.version != cur["version"]:
            raise HTTPException(409, "Nastavenie medzitým zmenil iný používateľ. Načítajte stránku znova.")
        await conn.execute("UPDATE ai.settings SET provider = %s, model = %s, enabled = %s, allow_external = %s, monthly_limit = %s,"
                           " user_hourly_limit = %s WHERE organization_id = %s", [*vals, org_id])
    return await get_ai_settings(org_id, conn)


@router.post("/organizations/{org_id}/ai/settings/test", summary="Overiť spojenie s nastaveným poskytovateľom")
async def test_provider(org_id: UUID, conn: AsyncConnection = Depends(user_db)):
    perms = await _perms(conn, org_id)
    if "ai.settings.manage" not in perms:
        raise HTTPException(403, "Spojenie môže overiť iba správca firmy.")
    s = await _settings_row(conn, org_id)
    p = ai_providers.PROVIDERS[s["provider"]]
    model = s["model"] or p.default_model
    if p.code == "mock":
        return {"ok": True, "message": "Skúšobný režim funguje bez poskytovateľa."}
    t0 = time.monotonic()
    try:
        text, pt, ct = await ai_providers.chat(p.code, model, [{"role": "user", "content": "Odpovedz jedným slovom: funguje?"}])
    except ai_providers.ProviderError as e:
        await _log(conn, org_id, None, "test", p.code, model, [], "error", str(e), ms=int((time.monotonic() - t0) * 1000))
        return JSONResponse(status_code=502, content={"ok": False, "detail": str(e)})
    await _log(conn, org_id, None, "test", p.code, model, [], "test", None, pt, ct, int((time.monotonic() - t0) * 1000))
    return {"ok": True, "message": f"{p.label} ({model}) odpovedal: {text[:80]}"}


@router.get("/organizations/{org_id}/ai/runs", response_model=list[Run], summary="Audit AI behov (správca)")
async def list_runs(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Run]:
    perms = await _perms(conn, org_id)
    if "ai.settings.manage" not in perms:
        raise HTTPException(403, "Audit AI vidí iba správca firmy.")
    rows = await (await conn.execute(
        "SELECT r.id, core.colleague_name(r.organization_id, r.user_id) AS user_name, r.agent, r.provider, r.model, r.tools, r.status,"
        " r.error, r.prompt_tokens, r.completion_tokens, r.duration_ms, r.created_at FROM ai.runs r"
        " WHERE r.organization_id = %s ORDER BY r.created_at DESC LIMIT 200", [org_id])).fetchall()
    return [Run(**r) for r in rows]


# ------------------------------------------------------------ agenti a konverzácie
@router.get("/organizations/{org_id}/ai/agents", response_model=list[AgentInfo], summary="Agenti dostupní pre mňa")
async def list_agents(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[AgentInfo]:
    perms = await _perms(conn, org_id)
    if "ai.use" not in perms:
        return []
    out = []
    for a in AGENTS.values():
        tools = available_tools(a, perms)
        # Agent bez vlastných údajov (iba register projektov) nemá zmysel ponúkať.
        if any(t.code != "projects" for t in tools):
            out.append(AgentInfo(code=a.code, name=a.name, description=a.description, tools=[t.label for t in tools]))
    return out


CONV_SELECT = """
SELECT c.id, c.agent, c.project_id, p.project_number, c.title, c.created_at, c.updated_at
FROM ai.conversations c LEFT JOIN projects.projects p ON p.id = c.project_id
"""


def _conv(r: dict) -> dict:
    a = AGENTS.get(r["agent"])
    return {**r, "agent_name": a.name if a else r["agent"]}


@router.get("/organizations/{org_id}/ai/conversations", response_model=list[Conversation], summary="Moje konverzácie")
async def list_conversations(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Conversation]:
    await _perms(conn, org_id)
    rows = await (await conn.execute(CONV_SELECT + " WHERE c.organization_id = %s AND c.record_status = 'active'"
                                     " ORDER BY c.updated_at DESC LIMIT 100", [org_id])).fetchall()
    return [Conversation(**_conv(r)) for r in rows]


@router.post("/organizations/{org_id}/ai/conversations", response_model=ConversationDetail, status_code=201, summary="Nová konverzácia")
async def create_conversation(org_id: UUID, body: ConversationIn, conn: AsyncConnection = Depends(user_db)) -> ConversationDetail:
    perms = await _perms(conn, org_id)
    if "ai.use" not in perms:
        raise HTTPException(403, "AI asistenta nemáte povolené používať.")
    agent = AGENTS.get(body.agent)
    if agent is None:
        raise HTTPException(422, "Neznámy agent.")
    if body.project_id:
        row = await (await conn.execute("SELECT organization_id FROM projects.projects WHERE id = %s", [body.project_id])).fetchone()
        if row is None or row["organization_id"] != org_id:
            raise HTTPException(404, "Projekt neexistuje alebo k nemu nemáte prístup.")
    new_id = uuid4()
    await conn.execute("INSERT INTO ai.conversations (id, organization_id, project_id, agent, title) VALUES (%s, %s, %s, %s, %s)",
                       [new_id, org_id, body.project_id, agent.code, "Nová konverzácia"])
    return await _detail(conn, new_id)


async def _detail(conn: AsyncConnection, conv_id: UUID) -> ConversationDetail:
    row = await (await conn.execute(CONV_SELECT + " WHERE c.id = %s AND c.record_status = 'active'", [conv_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Konverzácia neexistuje alebo nie je vaša.")
    msgs = await (await conn.execute("SELECT id, role, content, sources, provider, model, created_at FROM ai.messages"
                                     " WHERE conversation_id = %s ORDER BY created_at, role DESC", [conv_id])).fetchall()
    return ConversationDetail(**_conv(row), messages=[Message(**m) for m in msgs])


@router.get("/ai/conversations/{conv_id}", response_model=ConversationDetail, summary="Detail konverzácie")
async def get_conversation(conv_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ConversationDetail:
    return await _detail(conn, conv_id)


@router.delete("/ai/conversations/{conv_id}", status_code=204, summary="Odstrániť konverzáciu zo zoznamu")
async def archive_conversation(conv_id: UUID, conn: AsyncConnection = Depends(user_db)):
    cur = await conn.execute("UPDATE ai.conversations SET record_status = 'archived' WHERE id = %s AND record_status = 'active'", [conv_id])
    if cur.rowcount == 0:
        raise HTTPException(404, "Konverzácia neexistuje alebo nie je vaša.")
    return Response(status_code=204)


@router.post("/ai/conversations/{conv_id}/messages", response_model=ConversationDetail, summary="Položiť otázku")
async def ask(conv_id: UUID, body: QuestionIn, conn: AsyncConnection = Depends(user_db)):
    conv = await (await conn.execute("SELECT id, organization_id, project_id, agent, title FROM ai.conversations"
                                     " WHERE id = %s AND record_status = 'active' FOR UPDATE", [conv_id])).fetchone()
    if conv is None:
        raise HTTPException(404, "Konverzácia neexistuje alebo nie je vaša.")
    org = conv["organization_id"]
    perms = await _perms(conn, org)
    if "ai.use" not in perms:
        raise HTTPException(403, "AI asistenta nemáte povolené používať.")
    agent = AGENTS[conv["agent"]]
    s = await _settings_row(conn, org)
    provider = ai_providers.PROVIDERS[s["provider"]]
    model = None if provider.code == "mock" else (s["model"] or provider.default_model)

    if not s["enabled"]:
        await _log(conn, org, conv_id, agent.code, provider.code, model, [], "disabled")
        return JSONResponse(status_code=403, content={"detail": "AI je vo firme vypnutá. Zapnúť ju môže správca v Nastavenia → AI."})
    usage = await _usage(conn, org)
    if usage["user_hour_runs"] >= s["user_hourly_limit"]:
        await _log(conn, org, conv_id, agent.code, provider.code, model, [], "limited", "hodinový limit používateľa")
        msg = f"Dosiahli ste limit {s['user_hourly_limit']} otázok za hodinu. Skúste to neskôr."
        return JSONResponse(status_code=429, content={"detail": msg})
    if provider.code != "mock" and usage["month_runs"] >= s["monthly_limit"]:
        await _log(conn, org, conv_id, agent.code, provider.code, model, [], "limited", "mesačný limit firmy")
        return JSONResponse(status_code=429, content={"detail": "Firma vyčerpala mesačný limit AI otázok. Správca ho môže zvýšiť."})

    tools = pick_tools(agent, perms, body.question)
    if not tools:
        raise HTTPException(403, "K údajom tohto agenta nemáte oprávnenie.")
    results = await run_tools(conn, org, conv["project_id"], perms, tools)
    sources = [{"tool": r.tool, "label": r.label} for r in results]
    used = [r.tool for r in results]

    history_rows = await (await conn.execute("SELECT role, content FROM ai.messages WHERE conversation_id = %s"
                                             " ORDER BY created_at DESC, role LIMIT 6", [conv_id])).fetchall()
    history = [{"role": r["role"], "content": r["content"][:4000]} for r in reversed(history_rows)]

    t0 = time.monotonic()
    pt = ct = None
    if provider.code == "mock":
        answer = mock_answer(agent, results, body.question)
    else:
        try:
            answer, pt, ct = await ai_providers.chat(provider.code, model, build_messages(agent, results, history, body.question))
        except ai_providers.ProviderError as e:
            await _log(conn, org, conv_id, agent.code, provider.code, model, used, "error", str(e), ms=int((time.monotonic() - t0) * 1000))
            return JSONResponse(status_code=502, content={"detail": str(e)})
    ms = int((time.monotonic() - t0) * 1000)

    await conn.execute("INSERT INTO ai.messages (organization_id, conversation_id, role, content) VALUES (%s, %s, 'user', %s)",
                       [org, conv_id, body.question])
    await conn.execute("INSERT INTO ai.messages (organization_id, conversation_id, role, content, sources, provider, model, created_at)"
                       " VALUES (%s, %s, 'assistant', %s, %s::jsonb, %s, %s, clock_timestamp())",
                       [org, conv_id, scrub(answer)[:20000], json.dumps(sources, ensure_ascii=False), provider.code, model])
    if conv["title"] == "Nová konverzácia":
        await conn.execute("UPDATE ai.conversations SET title = %s WHERE id = %s", [body.question[:120], conv_id])
    else:
        await conn.execute("UPDATE ai.conversations SET updated_at = now() WHERE id = %s", [conv_id])
    await _log(conn, org, conv_id, agent.code, provider.code, model, used, "ok", None, pt, ct, ms)
    return await _detail(conn, conv_id)
