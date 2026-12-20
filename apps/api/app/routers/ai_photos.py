"""Etapa 22: AI analýza fotiek zo stavebného denníka – návrhy nedostatkov kvality a BOZP, rozhoduje vždy človek."""
import asyncio
import json
import time
from datetime import date, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from psycopg import AsyncConnection
from pydantic import BaseModel, Field

from .. import ai_photos as ap
from .. import ai_providers, storage
from ..ai_documents import parse_model_json
from ..config import get_settings
from ..deps import user_db
from ..schemas import StrictModel
from ..schemas_quality import Severity
from .ai import _log, _settings_row
from .ai_documents import _gate
from .dashboard_ops import _perms

router = APIRouter(tags=["AI fotky"])
AGENT = "quality_inspector"
MAX_PHOTO_BYTES = 15 * 1024 * 1024
DISCLAIMER = ("Návrhy AI sú iba podnet na kontrolu na mieste. AI nepotvrdzuje statickú bezpečnosť ani súlad s normami a predpismi "
              "– to posudzuje oprávnená osoba.")


class PhotoFindingOut(BaseModel):
    id: UUID
    position: int
    category: str
    label: str
    description: str | None
    severity: str | None
    region: dict | None
    confidence: float
    status: str
    issue_id: UUID | None
    decided_by_name: str | None
    decided_at: datetime | None


class PhotoAnalysis(BaseModel):
    id: UUID
    photo_id: UUID
    status: str
    provider: str
    model: str | None
    summary: str | None
    message: str | None
    created_at: datetime
    created_by_name: str | None
    findings: list[PhotoFindingOut]
    can_decide: bool
    disclaimer: str = DISCLAIMER


class PhotoInfo(BaseModel):
    id: UUID
    project_id: UUID
    entry_id: UUID
    entry_date: date
    file_name: str
    caption: str | None
    url: str | None
    author_name: str | None
    created_at: datetime
    can_analyze: bool
    vision_ready: bool
    analyses: list[PhotoAnalysis]


FINDINGS_SQL = """
SELECT f.id, f.position, f.category, f.label, f.description, f.severity, f.region, f.confidence::float AS confidence, f.status,
       f.issue_id, core.colleague_name(f.organization_id, f.decided_by) AS decided_by_name, f.decided_at
FROM ai.photo_findings f WHERE f.analysis_id = %s ORDER BY f.position
"""


async def _analysis(conn: AsyncConnection, analysis_id: UUID) -> PhotoAnalysis:
    a = await (await conn.execute(
        "SELECT a.id, a.photo_id, a.status, a.provider, a.model, a.summary, a.message, a.created_at,"
        " core.colleague_name(a.organization_id, a.created_by) AS created_by_name,"
        " core.has_project_permission(a.project_id, 'quality.write') AS can_decide FROM ai.photo_analyses a WHERE a.id = %s",
        [analysis_id])).fetchone()
    if a is None:
        raise HTTPException(404, "Analýza neexistuje alebo k nej nemáte prístup.")
    rows = await (await conn.execute(FINDINGS_SQL, [analysis_id])).fetchall()
    return PhotoAnalysis(**a, findings=[PhotoFindingOut(**r) for r in rows])


async def _photo(conn: AsyncConnection, photo_id: UUID) -> dict:
    p = await (await conn.execute(
        "SELECT p.id, p.organization_id, p.project_id, p.entry_id, e.entry_date, p.storage_key, p.file_name, p.mime_type, p.size_bytes,"
        " p.caption, p.status::text AS status, p.created_at, core.colleague_name(p.organization_id, p.created_by) AS author_name,"
        " pr.project_number || ' ' || pr.name AS project_label"
        " FROM diary.photos p JOIN diary.entries e ON e.id = p.entry_id JOIN projects.projects pr ON pr.id = p.project_id"
        " WHERE p.id = %s", [photo_id])).fetchone()
    if p is None or p["status"] != "ready":
        raise HTTPException(404, "Fotka neexistuje alebo k nej nemáte prístup.")
    return p


@router.get("/diary-photos/{photo_id}/ai", response_model=PhotoInfo, summary="Fotka a jej AI analýzy")
async def photo_info(photo_id: UUID, conn: AsyncConnection = Depends(user_db)) -> PhotoInfo:
    p = await _photo(conn, photo_id)
    perms = await _perms(conn, p["organization_id"])
    s = await _settings_row(conn, p["organization_id"])
    ids = await (await conn.execute("SELECT id FROM ai.photo_analyses WHERE photo_id = %s ORDER BY created_at DESC LIMIT 10",
                                    [photo_id])).fetchall()
    url = storage.presign_view(p["storage_key"], p["mime_type"]) if get_settings().s3_bucket else None
    return PhotoInfo(id=p["id"], project_id=p["project_id"], entry_id=p["entry_id"], entry_date=p["entry_date"], file_name=p["file_name"],
                     caption=p["caption"], url=url, author_name=p["author_name"], created_at=p["created_at"],
                     can_analyze="ai.use" in perms and s["enabled"], vision_ready=ai_providers.PROVIDERS[s["provider"]].vision,
                     analyses=[await _analysis(conn, r["id"]) for r in ids])


@router.post("/diary-photos/{photo_id}/ai-analysis", response_model=PhotoAnalysis, status_code=201, summary="Analyzovať fotku pomocou AI")
async def analyze_photo(photo_id: UUID, conn: AsyncConnection = Depends(user_db)):
    p = await _photo(conn, photo_id)
    org = p["organization_id"]
    if "ai.use" not in await _perms(conn, org):
        raise HTTPException(403, "AI nemáte povolené používať.")
    s = await _settings_row(conn, org)
    provider = ai_providers.PROVIDERS[s["provider"]]
    if not provider.vision:
        raise HTTPException(422, f"Zvolený poskytovateľ AI ({provider.label}) nevie čítať obrázky. Správca môže v Nastavenia → AI "
                                 "zvoliť poskytovateľa s podporou obrázkov (Google Gemini, OpenAI alebo Mistral).")
    model = s["model"] or provider.default_model
    blocked = await _gate(conn, org, s, provider.code, model)
    if blocked:
        return blocked
    if p["size_bytes"] > MAX_PHOTO_BYTES:
        raise HTTPException(422, "Fotka je na analýzu príliš veľká.")

    storage.ensure_configured()
    t0 = time.monotonic()
    status, summary, message, findings, pt, ct = "ok", None, None, [], None, None
    try:
        data = await asyncio.to_thread(storage.read_bytes, p["storage_key"], MAX_PHOTO_BYTES)
        img = await asyncio.to_thread(ap.prepare_image, data)
    except Exception:  # noqa: BLE001 – poškodený obrázok nesmie zhodiť server
        img = None
        status, message = "error", "Fotku sa nepodarilo načítať ako obrázok."
    if img is not None:
        try:
            text, pt, ct = await ai_providers.chat(provider.code, model, ap.messages(img, p["caption"], p["project_label"]),
                                                   max_tokens=1500)
            summary, findings, dropped = ap.parse(parse_model_json(text))
            if dropped:
                message = (f"Vyradené tvrdenia AI o statickej bezpečnosti alebo súlade s predpismi: {dropped}. "
                           "Tie môže posúdiť iba oprávnená osoba.")
            if not findings and not summary:
                status, message = "error", "AI nevrátila žiadny použiteľný popis fotky."
        except ai_providers.ProviderError as e:
            status, message = "error", str(e)
        except (ValueError, json.JSONDecodeError):
            status, message = "error", "AI model vrátil nečitateľnú odpoveď. Skúste to znova."

    aid = uuid4()
    await conn.execute(
        "INSERT INTO ai.photo_analyses (id, organization_id, project_id, photo_id, status, provider, model, summary, message, created_by)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, auth.uid())",
        [aid, org, p["project_id"], photo_id, status, provider.code, model, summary, message[:1000] if message else None])
    for pos, f in enumerate(findings, start=1):
        await conn.execute(
            "INSERT INTO ai.photo_findings (organization_id, project_id, analysis_id, position, category, label, description, severity,"
            " region, confidence) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)",
            [org, p["project_id"], aid, pos, f.category, f.label, f.description, f.severity,
             json.dumps(f.region) if f.region else None, f.confidence])
    await _log(conn, org, None, AGENT, provider.code, model, ["photo_analysis"], status, message if status == "error" else None,
               pt, ct, int((time.monotonic() - t0) * 1000))
    return await _analysis(conn, aid)


class Decision(StrictModel):
    status: Literal["proposed", "confirmed", "rejected"]


async def _finding(conn: AsyncConnection, finding_id: UUID) -> dict:
    f = await (await conn.execute(
        "SELECT f.id, f.analysis_id, f.project_id, f.category, f.label, f.description, f.severity, f.issue_id, a.photo_id"
        " FROM ai.photo_findings f JOIN ai.photo_analyses a ON a.id = f.analysis_id WHERE f.id = %s", [finding_id])).fetchone()
    if f is None:
        raise HTTPException(404, "Návrh neexistuje alebo k nemu nemáte prístup.")
    return f


@router.patch("/ai-photo-findings/{finding_id}", response_model=PhotoAnalysis, summary="Potvrdiť alebo zamietnuť návrh AI z fotky")
async def decide(finding_id: UUID, body: Decision, conn: AsyncConnection = Depends(user_db)) -> PhotoAnalysis:
    f = await _finding(conn, finding_id)
    cur = await conn.execute("UPDATE ai.photo_findings SET status = %s WHERE id = %s", [body.status, finding_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "O návrhoch rozhoduje iba používateľ s právom zapisovať nedostatky na stavbe.")
    return await _analysis(conn, f["analysis_id"])


class IssueFromFinding(StrictModel):
    title: str | None = Field(None, min_length=2, max_length=200)
    severity: Severity | None = None
    responsible_user_id: UUID | None = None
    due_date: date | None = None


@router.post("/ai-photo-findings/{finding_id}/issue", response_model=PhotoAnalysis, status_code=201,
             summary="Zapísať nedostatok z potvrdeného návrhu AI")
async def issue_from_finding(finding_id: UUID, body: IssueFromFinding, conn: AsyncConnection = Depends(user_db)) -> PhotoAnalysis:
    from ..schemas_quality import IssueIn
    from .quality import create_issue

    f = await _finding(conn, finding_id)
    if f["issue_id"]:
        raise HTTPException(409, "Z návrhu už nedostatok vznikol.")
    if f["category"] not in ("safety", "quality"):
        raise HTTPException(422, "Nedostatok možno zapísať iba z návrhu kvality alebo BOZP.")
    p = await _photo(conn, f["photo_id"])
    desc = ((f["description"] or f["label"]) + f"\n\nZdroj: fotka „{p['file_name']}“ zo stavebného denníka "
            f"{p['entry_date'].strftime('%d.%m.%Y')} – návrh AI potvrdený človekom.")[:4000]
    issue = await create_issue(f["project_id"], IssueIn(
        category=f["category"], title=body.title or f["label"][:200], description=desc,
        severity=body.severity or Severity(f["severity"] or "medium"), responsible_user_id=body.responsible_user_id,
        due_date=body.due_date), conn)
    cur = await conn.execute("UPDATE ai.photo_findings SET status = 'confirmed', issue_id = %s WHERE id = %s", [issue.id, finding_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "O návrhoch rozhoduje iba používateľ s právom zapisovať nedostatky na stavbe.")
    return await _analysis(conn, f["analysis_id"])
