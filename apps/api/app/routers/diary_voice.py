"""Denník hlasom: prepis nahrávky, návrh zápisu a uloženie potvrdeného návrhu.

Nahrávka ani prepis sa na serveri neukladajú. Do denníka a úloh sa zapisuje iba to, čo človek potvrdil, jednou
transakciou cez rovnaké funkcie ako pri ručnom zápise, takže platia tie isté oprávnenia a pravidlá."""
import json
import time
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection
from pydantic import BaseModel, Field, StringConstraints

from .. import ai_providers
from .. import diary_voice as dv
from ..ai_documents import parse_model_json
from ..deps import user_db
from ..schemas import StrictModel
from ..schemas_diary import AddendumCreate, DiaryCreate, DiaryFields, DiaryUpdate, TaskCreate, TaskPriority, Weather
from .ai import _log, _settings_row
from .ai_documents import _gate
from .dashboard_ops import _perms
from .diary import _project_org, add_addendum, create_entry, create_task, update_entry

router = APIRouter(tags=["Denník hlasom"])
AGENT = "diary_voice"
MAX_SECONDS = 120
MAX_WAV_BYTES = 4_000_000          # 120 s pri 16 kHz mono 16 bit = 3,84 MB; Vercel prijme najviac 4,5 MB
Language = Literal["sk", "uk"]
LABELS = {"work_description": "Vykonané práce", "materials": "Materiál a dodávky", "machinery": "Mechanizmy",
          "inspections": "Kontroly a zápisy dozoru", "events": "Udalosti, prekážky, úrazy"}
WEATHER_LABEL = {"sunny": "jasno", "cloudy": "oblačno", "rain": "dážď", "storm": "búrka", "snow": "sneh", "fog": "hmla",
                 "wind": "veterno", "frost": "mráz"}


class VoiceInfo(BaseModel):
    transcription: Literal["server", "browser"]     # kto prepisuje reč: poskytovateľ AI alebo prehliadač
    ai: bool                                        # rozdelenie do kolónok a preklad robí AI (inak pravidlá, iba slovenčina)
    provider_label: str | None
    languages: list[str]
    max_seconds: int = MAX_SECONDS
    can_create_tasks: bool


class Target(BaseModel):
    mode: Literal["create", "append", "addendum"]
    entry_id: UUID | None = None
    version: int | None = None
    workers_count: int | None = None


class Transcript(BaseModel):
    text: str


class ProposeIn(StrictModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=8000)]
    language: Language = "sk"
    entry_date: date


class ProposedTask(BaseModel):
    title: str
    due_date: date | None
    priority: TaskPriority


class ProposedMaterial(BaseModel):
    name: str
    quantity: Decimal | None
    unit: str | None
    needed_on: date | None


class Proposal(BaseModel):
    ai: bool
    message: str | None
    warnings: list[str]
    work_description: str | None
    workers_count: int | None
    weather: Weather | None
    temperature_min: Decimal | None
    temperature_max: Decimal | None
    materials: str | None
    machinery: str | None
    inspections: str | None
    events: str | None
    tasks: list[ProposedTask]
    material_requests: list[ProposedMaterial]


class MaterialIn(StrictModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    quantity: Decimal | None = Field(None, gt=0, le=1_000_000, max_digits=12, decimal_places=3)
    unit: str | None = Field(None, max_length=20)
    needed_on: date | None = None
    assignee_id: UUID | None = None


class SaveIn(DiaryFields):
    entry_date: date
    mode: Literal["create", "append", "addendum"]
    version: int | None = None
    work_description: str | None = Field(None, max_length=10000)
    tasks: list[TaskCreate] = Field(default_factory=list, max_length=dv.MAX_ITEMS)
    material_requests: list[MaterialIn] = Field(default_factory=list, max_length=dv.MAX_ITEMS)


class Saved(BaseModel):
    entry_id: UUID
    mode: str
    tasks_created: int


async def _access(conn: AsyncConnection, project_id: UUID) -> UUID:
    org = await _project_org(conn, project_id)
    row = await (await conn.execute("SELECT core.has_project_permission(%s, 'diary.write') AS ok", [project_id])).fetchone()
    if not row["ok"]:
        raise HTTPException(403, "Do denníka tejto stavby nemáte oprávnenie zapisovať.")
    return org


async def _ai(conn: AsyncConnection, org: UUID) -> tuple[dict, ai_providers.Provider | None]:
    """Nastavenie firmy a poskytovateľ; None, ak sa AI použiť nedá (skúšobný režim, vypnutá, bez práva, bez kľúča)."""
    s = await _settings_row(conn, org)
    p = ai_providers.PROVIDERS[s["provider"]]
    ok = p.code != "mock" and s["enabled"] and ai_providers.is_configured(p.code) and "ai.use" in await _perms(conn, org)
    return s, p if ok else None


async def _target(conn: AsyncConnection, project_id: UUID, day: date) -> Target:
    row = await (await conn.execute("SELECT id, version, status::text AS status, workers_count FROM diary.entries"
                                    " WHERE project_id = %s AND entry_date = %s", [project_id, day])).fetchone()
    if row is None:
        return Target(mode="create")
    return Target(mode="addendum" if row["status"] == "signed" else "append", entry_id=row["id"], version=row["version"],
                  workers_count=row["workers_count"])


@router.get("/projects/{project_id}/diary/voice", response_model=VoiceInfo, summary="Možnosti diktovania denníka")
async def voice_info(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> VoiceInfo:
    org = await _access(conn, project_id)
    _, p = await _ai(conn, org)
    row = await (await conn.execute("SELECT core.has_project_permission(%s, 'tasks.manage') AS ok", [project_id])).fetchone()
    return VoiceInfo(transcription="server" if p and ai_providers.can_transcribe(p.code) else "browser", ai=p is not None,
                     provider_label=p.label if p else None, languages=["sk", "uk"] if p else ["sk"], can_create_tasks=row["ok"])


@router.get("/projects/{project_id}/diary/voice/target", response_model=Target, summary="Kam sa diktát za daný deň zapíše")
async def voice_target(project_id: UUID, day: date, conn: AsyncConnection = Depends(user_db)) -> Target:
    await _access(conn, project_id)
    return await _target(conn, project_id, day)


@router.post("/projects/{project_id}/diary/voice/transcribe", response_model=Transcript, summary="Prepísať nahrávku na text")
async def transcribe(project_id: UUID, language: Language = Form("sk"), file: UploadFile = File(...),
                     conn: AsyncConnection = Depends(user_db)):
    org = await _access(conn, project_id)
    s, p = await _ai(conn, org)
    if p is None or not ai_providers.can_transcribe(p.code):
        raise HTTPException(422, "Prepis reči na serveri nie je zapnutý. Text môžete nadiktovať cez prehliadač alebo napísať.")
    model = ai_providers.stt_model(p.code, s["model"])
    blocked = await _gate(conn, org, s, p.code, model, AGENT)
    if blocked:
        return blocked
    wav = await file.read(MAX_WAV_BYTES + 1)
    if len(wav) > MAX_WAV_BYTES:
        raise HTTPException(413, f"Nahrávka je príliš dlhá. Nahrajte najviac {MAX_SECONDS} sekúnd naraz.")
    if len(wav) < 1000 or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
        raise HTTPException(422, "Nahrávka je prázdna alebo v nepodporovanom formáte.")
    t0 = time.monotonic()
    try:
        text = await ai_providers.transcribe(p.code, s["model"], wav, language, dv.HINT[language])
    except ai_providers.ProviderError as e:
        await _log(conn, org, None, AGENT, p.code, model, ["speech_to_text"], "error", str(e), ms=int((time.monotonic() - t0) * 1000))
        return JSONResponse(status_code=502, content={"detail": str(e)})
    await _log(conn, org, None, AGENT, p.code, model, ["speech_to_text"], "ok", ms=int((time.monotonic() - t0) * 1000))
    if not text:
        return JSONResponse(status_code=422, content={"detail": "V nahrávke sa nenašla reč. Skúste hovoriť bližšie k telefónu."})
    return Transcript(text=text[:8000])


@router.post("/projects/{project_id}/diary/voice/propose", response_model=Proposal, summary="Pripraviť návrh zápisu z diktátu")
async def propose(project_id: UUID, body: ProposeIn, conn: AsyncConnection = Depends(user_db)):
    org = await _access(conn, project_id)
    s, p = await _ai(conn, org)
    failure: str | None = None
    code = 502
    if p is not None:
        model = s["model"] or p.default_model
        blocked = await _gate(conn, org, s, p.code, model, AGENT)
        if blocked:
            failure, code = json.loads(blocked.body)["detail"], blocked.status_code
        else:
            t0 = time.monotonic()
            pt = ct = None
            try:
                text, pt, ct = await ai_providers.chat(p.code, model, dv.messages(body.text, body.entry_date), max_tokens=3000)
                out = dv.parse(parse_model_json(text), body.text, body.entry_date)
                if not any(out[f] for f in dv.TEXT_FIELDS) and not out["tasks"] and not out["material_requests"]:
                    failure = "AI v diktáte nenašla nič na zápis."
            except ai_providers.ProviderError as e:
                failure = str(e)
            except ValueError:
                failure = "AI vrátila nečitateľnú odpoveď."
            await _log(conn, org, None, AGENT, p.code, model, ["diary_proposal"], "error" if failure else "ok", failure, pt, ct,
                       int((time.monotonic() - t0) * 1000))
            if not failure:
                return Proposal(ai=True, message=None, **out)
    if body.language == "uk":
        # Bez AI sa nedá preložiť; ukrajinský text sa do denníka nesmie dostať bez povšimnutia.
        return JSONResponse(status_code=code if failure else 422, content={
            "detail": (failure + " " if failure else "") + "Preklad z ukrajinčiny teraz nie je dostupný. "
                      "Text zostáva v okne, skúste to znova."})
    note = "Text je rozdelený podľa kľúčových slov, bez AI. Skontrolujte ho pozornejšie."
    return Proposal(ai=False, message=f"{failure} {note}" if failure else note, **dv.rules(body.text, body.entry_date))


def _addendum(body: SaveIn) -> str:
    lines = [f"{label}: {v.strip()}" for f, label in LABELS.items() if (v := getattr(body, f)) and v.strip()]
    if body.workers_count is not None:
        lines.append(f"Počet pracovníkov: {body.workers_count}")
    if body.weather:
        lines.append(f"Počasie: {WEATHER_LABEL[body.weather.value]}")
    if body.temperature_min is not None or body.temperature_max is not None:
        lines.append("Teplota: " + " až ".join(f"{t} °C".replace(".", ",") for t in (body.temperature_min, body.temperature_max)
                                               if t is not None))
    return "\n".join(lines)


def _material_title(m: MaterialIn) -> str:
    qty = f"{m.quantity.normalize():f}".replace(".", ",") if m.quantity is not None else None
    return f"Objednať materiál: {m.name}" + (f" ({' '.join(x for x in (qty, m.unit) if x)})" if qty else "")


@router.post("/projects/{project_id}/diary/voice/save", response_model=Saved, status_code=201,
             summary="Zapísať potvrdený návrh do denníka a úloh")
async def save(project_id: UUID, body: SaveIn, conn: AsyncConnection = Depends(user_db)) -> Saved:
    await _access(conn, project_id)
    target = await _target(conn, project_id, body.entry_date)
    if target.mode != body.mode or (body.mode == "append" and target.version != body.version):
        raise HTTPException(409, "Záznam za tento deň medzitým niekto vytvoril, zmenil alebo podpísal. "
                                 "Skontrolujte návrh a uložte ho znova.")
    fields = {f: (v.strip() or None) if (v := getattr(body, f)) else None for f in LABELS}
    rest = {k: v for k in ("weather", "temperature_min", "temperature_max", "workers_count") if (v := getattr(body, k)) is not None}
    if body.mode == "create":
        if not fields["work_description"]:
            raise HTTPException(422, "Doplňte vykonané práce. Bez nich sa denný záznam nedá vytvoriť.")
        entry_id = (await create_entry(project_id, DiaryCreate(entry_date=body.entry_date, **fields, **rest), conn)).id
    elif body.mode == "append":
        entry_id = target.entry_id
        old = await (await conn.execute("SELECT work_description, materials, machinery, inspections, events, temperature_min,"
                                        " temperature_max FROM diary.entries WHERE id = %s", [entry_id])).fetchone()
        changes = {f: f"{old[f]}\n{v}" if old[f] else v for f, v in fields.items() if v} | rest
        for f, limit in dv.TEXT_FIELDS.items():
            if len(changes.get(f) or "") > limit:
                raise HTTPException(422, f"{LABELS[f]}: spolu s doterajším zápisom je text príliš dlhý.")
        lo, hi = (changes.get(k, old[k]) for k in ("temperature_min", "temperature_max"))
        if lo is not None and hi is not None and lo > hi:
            raise HTTPException(422, "Teplota nesedí s doterajším zápisom: minimum by bolo vyššie ako maximum.")
        if changes:
            await update_entry(entry_id, DiaryUpdate(version=target.version, **changes), conn)
        elif not body.tasks and not body.material_requests:
            raise HTTPException(422, "Návrh je prázdny, nie je čo zapísať.")
    else:
        entry_id = target.entry_id
        text = _addendum(body)
        if len(text) > 5000:
            raise HTTPException(422, "Doplnok je príliš dlhý, najviac 5000 znakov.")
        if text:
            await add_addendum(entry_id, AddendumCreate(text=text), conn)
        elif not body.tasks and not body.material_requests:
            raise HTTPException(422, "Návrh je prázdny, nie je čo zapísať.")

    source = f"Z denníka {body.entry_date.day}. {body.entry_date.month}. {body.entry_date.year}, nadiktované hlasom."
    tasks = [t.model_copy(update={"description": t.description or source}) for t in body.tasks] + [
        TaskCreate(title=_material_title(m), description=source, assignee_id=m.assignee_id, due_date=m.needed_on,
                   priority=TaskPriority.high) for m in body.material_requests]
    for t in tasks:
        await create_task(project_id, t, conn)
    return Saved(entry_id=entry_id, mode=body.mode, tasks_created=len(tasks))
