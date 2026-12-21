"""Príprava stavby z podkladov: po hromadnom nahratí navrhne kategórie dokumentov, rozpočet z Excelu/CSV
a údaje stavby (objednávateľ, miesto stavby) z prečítaného textu. Nič sa nezapíše bez potvrdenia používateľa;
každý návrh uvádza zdroj (názov súboru alebo dokument a stranu). Ručný postup zostáva bez zmeny."""
import asyncio
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import AsyncConnection
from pydantic import BaseModel, Field

from .. import budget_io, storage
from ..ai_documents import norm
from ..deps import user_db
from ..schemas import StrictModel
from ..sqlutil import versioned_update
from .budgets import insert_items

router = APIRouter(tags=["Príprava stavby z podkladov"])

Category = Literal["contract", "drawing", "permit", "technical_report", "protocol", "photo", "invoice", "correspondence", "other"]
LABEL = {"contract": "Zmluvy", "drawing": "Výkresy a projekt", "permit": "Povolenia", "technical_report": "Technické správy",
         "protocol": "Protokoly", "photo": "Fotografie", "invoice": "Faktúry", "correspondence": "Korešpondencia", "other": "Ostatné"}

# Kľúčové slová bez diakritiky. Zhoda v názve súboru váži viac ako v texte.
RULES: dict[str, list[str]] = {
    "technical_report": ["technicka sprava", "suhrnna technicka", "sprievodna sprava", "staticky vypocet", "statika",
                         "posudok", "energeticke hodnotenie", "pozarna bezpecnost", "pbs", "tech sprava", "ts "],
    "drawing": ["vykres", "podorys", "pohlad", "rez a-a", "rez ", "situacia", "detail", "mierka 1:", "cislo vykresu",
                "c. vykresu", "legenda", "vykaz vymer"],
    "contract": ["zmluva o dielo", "zmluva", "dodatok", "zod "],
    "permit": ["stavebne povolenie", "uzemne rozhodnutie", "rozhodnutie", "povolenie", "kolaudac", "ohlasenie"],
    "invoice": ["faktura", "danovy doklad", "variabilny symbol", "dobropis"],
    "protocol": ["protokol", "preberaci", "zapisnica", "zapis z ", "revizna sprava", "skuska"],
    "correspondence": ["list ", "ziadost", "oznamenie", "vyzva", "email"],
}
BUDGET_EXT = (".xlsx", ".csv")
MAX_BUDGET_FILES = 5
FIELD_RULES = {
    "client_name": ("Objednávateľ", r"(?:objedn[áa]vate[lľ]|investor|stavebn[íi]k)\s*:\s*([^\n\r]{3,120})"),
    "site_address": ("Miesto stavby", r"(?:miesto stavby|adresa stavby|umiestnenie stavby)\s*:\s*([^\n\r]{3,200})"),
}


class CategorySuggestion(BaseModel):
    document_id: UUID
    title: str
    file_name: str | None
    version: int
    current: str
    suggested: str
    suggested_label: str
    reason: str
    apply_by_default: bool


class BudgetCandidate(BaseModel):
    document_id: UUID
    title: str
    file_name: str
    items: int
    errors: list[str]


class FieldSuggestion(BaseModel):
    field: Literal["client_name", "site_address"]
    label: str
    current: str | None
    value: str
    source: str
    document_id: UUID
    apply_by_default: bool


class Proposal(BaseModel):
    project_version: int
    documents: int
    indexed: int
    categories: list[CategorySuggestion]
    budgets: list[BudgetCandidate]
    fields: list[FieldSuggestion]
    technical_reports: list[UUID]


def classify(file_name: str, title: str, text: str, mime: str, drawing: bool) -> tuple[str | None, int, str]:
    """Vráti (kategória, skóre, dôvod). Pravidlá sú zámerne jednoduché a vysvetliteľné."""
    name = norm(f"{title} {file_name}").replace("_", " ").replace("-", " ") + " "
    body = norm(text[:20000]) + " "
    ext = file_name.lower().rsplit(".", 1)[-1] if "." in file_name else ""
    scores: dict[str, int] = {}
    why: dict[str, list[str]] = {}
    if mime.startswith("image/"):
        scores["photo"], why["photo"] = 4, ["obrázok"]
    if ext in ("dwg", "dxf") or drawing:
        scores["drawing"] = scores.get("drawing", 0) + 6
        why.setdefault("drawing", []).append("výkresový súbor" if ext in ("dwg", "dxf") else "rozpoznaný výkres")
    for cat, words in RULES.items():
        for w in words:
            if w in name:
                scores[cat] = scores.get(cat, 0) + 3
                why.setdefault(cat, []).append(f"názov obsahuje „{w.strip()}“")
            elif len(w.strip()) > 4 and w in body:
                scores[cat] = scores.get(cat, 0) + (2 if " " in w.strip() else 1)   # celé slovné spojenie je silnejší signál
                why.setdefault(cat, []).append(f"text obsahuje „{w.strip()}“")
    if not scores:
        return None, 0, ""
    best = max(scores, key=lambda c: scores[c])
    return best, scores[best], ", ".join(dict.fromkeys(why[best]))[:300]


async def _project(conn: AsyncConnection, project_id: UUID) -> dict:
    row = await (await conn.execute("SELECT id, version, client_name, site_address FROM projects.projects WHERE id = %s",
                                    [project_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Projekt neexistuje alebo k nemu nemáte prístup.")
    return row


async def _documents(conn: AsyncConnection, project_id: UUID) -> list[dict]:
    return await (await conn.execute(
        "SELECT d.id, d.title, d.category, d.version, v.file_name, v.mime_type, v.storage_key, v.size_bytes,"
        " t.status AS index_status, t.drawing IS NOT NULL AS has_drawing"
        " FROM documents.documents d"
        " JOIN documents.document_versions v ON v.document_id = d.id AND v.version_no = d.current_version_no AND v.status = 'ready'"
        " LEFT JOIN documents.text_index t ON t.version_id = v.id"
        " WHERE d.project_id = %s AND d.record_status = 'active' ORDER BY d.created_at", [project_id])).fetchall()


async def _text(conn: AsyncConnection, doc_id: UUID) -> list[dict]:
    return await (await conn.execute(
        "SELECT c.content, c.page, c.location FROM documents.text_chunks c"
        " JOIN documents.documents d ON d.id = c.document_id"
        " JOIN documents.document_versions v ON v.id = c.version_id AND v.version_no = d.current_version_no"
        " WHERE c.document_id = %s ORDER BY c.chunk_no LIMIT 40", [doc_id])).fetchall()


def _parse_budget(key: str, file_name: str) -> tuple[list, list[str]]:
    try:
        data = storage.read_bytes(key, budget_io.MAX_BYTES)
        return budget_io.parse_items(data, file_name), []
    except budget_io.ImportError_ as e:
        return [], [f"riadok {r}: {m}" if r else m for r, m in e.errors[:5]]
    except HTTPException as e:
        return [], [str(e.detail)]


@router.get("/projects/{project_id}/setup/proposal", response_model=Proposal,
            summary="Návrh prípravy stavby z nahratých podkladov (nič nezapisuje)")
async def proposal(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Proposal:
    p = await _project(conn, project_id)
    docs = await _documents(conn, project_id)
    cats: list[CategorySuggestion] = []
    budgets: list[BudgetCandidate] = []
    fields: dict[str, FieldSuggestion] = {}
    technical: list[UUID] = []
    for d in docs:
        chunks = await _text(conn, d["id"]) if d["index_status"] == "ok" else []
        text = "\n".join(c["content"] for c in chunks)
        cat, score, reason = classify(d["file_name"] or "", d["title"], text, d["mime_type"] or "", d["has_drawing"])
        if cat and cat != d["category"] and score >= 3:
            cats.append(CategorySuggestion(document_id=d["id"], title=d["title"], file_name=d["file_name"], version=d["version"],
                                           current=d["category"], suggested=cat, suggested_label=LABEL[cat], reason=reason,
                                           apply_by_default=d["category"] == "other"))
        final = cat if cat and score >= 3 and d["category"] == "other" else d["category"]
        if final == "technical_report":
            technical.append(d["id"])
        if (d["file_name"] or "").lower().endswith(BUDGET_EXT) and len(budgets) < MAX_BUDGET_FILES:
            items, errors = await asyncio.to_thread(_parse_budget, d["storage_key"], d["file_name"])
            budgets.append(BudgetCandidate(document_id=d["id"], title=d["title"], file_name=d["file_name"],
                                           items=len(items), errors=errors))
        if final in ("technical_report", "permit", "contract"):
            for c in chunks:
                for key, (label, pattern) in FIELD_RULES.items():
                    if key in fields:
                        continue
                    m = re.search(pattern, c["content"], re.IGNORECASE)
                    if not m:
                        continue
                    value = re.split(r"\s{3,}|\t", m.group(1).strip(" .,;"))[0].strip(" .,;")[:200]
                    if len(value) < 3 or (p[key] or "").strip() == value:
                        continue
                    where = f"strana {c['page']}" if c["page"] else c["location"]
                    fields[key] = FieldSuggestion(field=key, label=label, current=p[key], value=value,
                                                  source=f"{d['title']}, {where}", document_id=d["id"],
                                                  apply_by_default=not p[key])
    return Proposal(project_version=p["version"], documents=len(docs), indexed=sum(d["index_status"] is not None for d in docs),
                    categories=cats, budgets=budgets, fields=list(fields.values()), technical_reports=technical)


class CategoryChange(StrictModel):
    document_id: UUID
    version: int
    category: Category


class ApplyBody(StrictModel):
    project_version: int
    categories: list[CategoryChange] = Field(default_factory=list, max_length=500)
    budget_document_ids: list[UUID] = Field(default_factory=list, max_length=MAX_BUDGET_FILES)
    client_name: str | None = Field(None, min_length=1, max_length=300)
    site_address: str | None = Field(None, min_length=1, max_length=500)


class ApplyResult(BaseModel):
    categories: int
    budgets: list[UUID]
    project_updated: bool


@router.post("/projects/{project_id}/setup/apply", response_model=ApplyResult,
             summary="Použiť vybrané návrhy (všetko alebo nič)")
async def apply(project_id: UUID, body: ApplyBody, conn: AsyncConnection = Depends(user_db)) -> ApplyResult:
    await _project(conn, project_id)
    docs = {d["id"]: d for d in await _documents(conn, project_id)}
    for c in body.categories:
        if c.document_id not in docs:
            raise HTTPException(404, "Dokument nepatrí k tejto stavbe.")
        await versioned_update(conn, ("documents", "documents"), c.document_id, c.version, {"category": c.category}, {"category"})
    created: list[UUID] = []
    for doc_id in body.budget_document_ids:
        d = docs.get(doc_id)
        if d is None or not (d["file_name"] or "").lower().endswith(BUDGET_EXT):
            raise HTTPException(422, "Rozpočet sa dá vytvoriť iba zo súboru XLSX alebo CSV tejto stavby.")
        items, errors = await asyncio.to_thread(_parse_budget, d["storage_key"], d["file_name"])
        if errors or not items:
            raise HTTPException(422, f"Súbor {d['file_name']} sa nedá použiť ako rozpočet: {'; '.join(errors) or 'neobsahuje položky'}."
                                " Nič nebolo zmenené.")
        ok = (await (await conn.execute("SELECT core.has_project_permission(%s, 'budget.write') AS ok", [project_id])).fetchone())
        if not ok["ok"]:
            raise HTTPException(403, "Na vytvorenie rozpočtu tohto projektu nemáte oprávnenie.")
        name = f"Z podkladov: {d['title']}"[:200]
        bid = (await (await conn.execute("SELECT budgets.create_budget(%s, %s, %s) AS id", [project_id, name, None])).fetchone())["id"]
        await insert_items(conn, bid, project_id, items)
        created.append(bid)
    changes = {k: v for k, v in (("client_name", body.client_name), ("site_address", body.site_address)) if v is not None}
    if changes:
        await versioned_update(conn, ("projects", "projects"), project_id, body.project_version, changes,
                               {"client_name", "site_address"})
    return ApplyResult(categories=len(body.categories), budgets=created, project_updated=bool(changes))
