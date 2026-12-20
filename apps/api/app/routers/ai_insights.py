"""Etapa 18: AI kontrola súladu dokumentácie a cenové podklady pre rozpočet.

Obe funkcie sú deterministické a pracujú iba s údajmi, ktoré používateľ smie vidieť (RLS):
  * súlad dokumentácie porovná parametre vyťažené z PDF medzi dokumentmi stavby a medzi revíziami jedného dokumentu,
  * cenové podklady nájdu pre položku rozpočtu porovnateľné ceny z vlastných objednávok, faktúr a rozpočtov firmy.
Žiadna cena ani technický údaj sa nevymýšľa: každý výsledok uvádza zdroj, a keď zdroj chýba, povie to."""
import re
import statistics
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import AsyncConnection
from pydantic import BaseModel

from ..ai_documents import norm
from ..deps import user_db

router = APIRouter(tags=["AI kontroly"])

# Parametre, ktoré má stavba jednu hodnotu – rozdiel medzi dokumentmi je rozpor.
SINGLE = {"param.built_area": "Zastavaná plocha", "param.floor_area": "Úžitková / podlahová plocha", "param.volume": "Obostavaný priestor",
          "param.datum": "Výšková úroveň ±0,000", "param.floors": "Počet podlaží", "param.snow": "Snehová oblasť"}
# Parametre s viacerými hodnotami (rôzne konštrukcie) – rozdiel je iba informácia na kontrolu.
MULTI = {"param.concrete": "Trieda betónu", "param.steel": "Betonárska oceľ", "param.exposure": "Stupeň vplyvu prostredia",
         "param.fire": "Požiarna odolnosť", "param.u_value": "Súčiniteľ prechodu tepla U"}


# ------------------------------------------------------------ súlad dokumentácie
class Occurrence(BaseModel):
    document_id: UUID
    title: str
    version_no: int
    value: str
    page: int | None
    status: str


class Issue(BaseModel):
    severity: Literal["fail", "warn", "info"]
    kind: Literal["conflict", "revision_change", "coverage"]
    category: str
    label: str
    detail: str
    items: list[Occurrence]


class Consistency(BaseModel):
    documents: int
    analysed: int
    issues: list[Issue]
    note: str


def _canon(category: str, value: str) -> str:
    """Porovnateľná podoba hodnoty: čísla s bodkou, bez medzier a diakritiky."""
    v = norm(value).replace(" ", "")
    v = re.sub(r"(\d),(\d)", r"\1.\2", v)
    return v


@router.get("/projects/{project_id}/ai-consistency", response_model=Consistency, summary="Súlad parametrov v dokumentácii stavby")
async def consistency(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Consistency:
    proj = await (await conn.execute("SELECT id FROM projects.projects WHERE id = %s", [project_id])).fetchone()
    if proj is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    docs = await (await conn.execute("SELECT count(*) AS n FROM documents.documents WHERE project_id = %s AND record_status = 'active'",
                                     [project_id])).fetchone()
    # najnovšia technická analýza každej verzie (RLS: iba dokumenty, ktoré používateľ vidí)
    rows = await (await conn.execute("""
        SELECT DISTINCT ON (a.version_id) a.id, a.document_id, a.version_id, v.version_no, d.title, d.current_version_no
        FROM ai.document_analyses a
        JOIN documents.document_versions v ON v.id = a.version_id
        JOIN documents.documents d ON d.id = a.document_id
        WHERE a.project_id = %s AND a.kind = 'technical' AND a.status = 'ok' AND d.record_status = 'active'
        ORDER BY a.version_id, a.created_at DESC""", [project_id])).fetchall()
    ids = [r["id"] for r in rows]
    finds = await (await conn.execute(
        "SELECT analysis_id, category, value, page, status FROM ai.findings WHERE analysis_id = ANY(%s) AND status <> 'rejected'"
        " AND category LIKE 'param.%%' ORDER BY position", [ids])).fetchall() if ids else []
    by_analysis: dict[UUID, list[dict]] = {}
    for f in finds:
        by_analysis.setdefault(f["analysis_id"], []).append(f)

    def occ(r: dict, f: dict) -> Occurrence:
        return Occurrence(document_id=r["document_id"], title=r["title"], version_no=r["version_no"], value=f["value"], page=f["page"],
                          status=f["status"])

    issues: list[Issue] = []
    current = [r for r in rows if r["version_no"] == r["current_version_no"]]

    # 1) rozpory medzi aktuálnymi verziami dokumentov
    for cat, label in SINGLE.items():
        vals: dict[str, list[Occurrence]] = {}
        for r in current:
            for f in by_analysis.get(r["id"], []):
                if f["category"] == cat:
                    vals.setdefault(_canon(cat, f["value"]), []).append(occ(r, f))
        if len(vals) > 1:
            items = [o for group in vals.values() for o in group]
            confirmed = {k for k, g in vals.items() if any(o.status == "confirmed" for o in g)}
            sev = "fail" if len(confirmed) > 1 else "warn"
            issues.append(Issue(severity=sev, kind="conflict", category=cat, label=label, items=items,
                                detail=f"Dokumenty uvádzajú {len(vals)} rôzne hodnoty: " + ", ".join(sorted({o.value for o in items})) + "."
                                + (" Rozporné sú aj potvrdené údaje." if sev == "fail" else " Overte, ktorá platí.")))
    for cat, label in MULTI.items():
        per_doc: dict[UUID, set[str]] = {}
        occs: dict[str, list[Occurrence]] = {}
        for r in current:
            for f in by_analysis.get(r["id"], []):
                if f["category"] == cat:
                    k = _canon(cat, f["value"])
                    per_doc.setdefault(r["document_id"], set()).add(k)
                    occs.setdefault(k, []).append(occ(r, f))
        if len(per_doc) > 1:
            only = {k: g for k, g in occs.items() if len({o.document_id for o in g}) == 1}
            if only:
                items = [o for g in only.values() for o in g]
                issues.append(Issue(severity="info", kind="coverage", category=cat, label=label, items=items,
                                    detail="Hodnoty uvedené iba v jednom dokumente: " + ", ".join(sorted({o.value for o in items}))
                                    + ". Môžu patriť rôznym konštrukciám – skontrolujte, či sú v súlade."))

    # 2) zmeny medzi revíziami jedného dokumentu
    by_doc: dict[UUID, list[dict]] = {}
    for r in rows:
        by_doc.setdefault(r["document_id"], []).append(r)
    for versions in by_doc.values():
        if len(versions) < 2:
            continue
        versions.sort(key=lambda r: r["version_no"])
        old, new = versions[-2], versions[-1]
        cats = set(SINGLE) | set(MULTI)
        for cat in sorted(cats):
            a = {_canon(cat, f["value"]): f for f in by_analysis.get(old["id"], []) if f["category"] == cat}
            b = {_canon(cat, f["value"]): f for f in by_analysis.get(new["id"], []) if f["category"] == cat}
            if a and b and set(a) != set(b):
                removed, added = [a[k] for k in set(a) - set(b)], [b[k] for k in set(b) - set(a)]
                label = SINGLE.get(cat) or MULTI[cat]
                issues.append(Issue(
                    severity="warn", kind="revision_change", category=cat, label=label,
                    items=[occ(old, f) for f in removed] + [occ(new, f) for f in added],
                    detail=f"„{new['title']}“ verzia {old['version_no']} → {new['version_no']}: "
                           + (f"zrušené {', '.join(f['value'] for f in removed)}" if removed else "")
                           + ("; " if removed and added else "") + (f"pridané {', '.join(f['value'] for f in added)}" if added else "")
                           + ". Overte, či zmena prešla do rozpočtu a harmonogramu."))
    order = {"fail": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda i: (order[i.severity], i.label))
    return Consistency(documents=docs["n"], analysed=len({r["document_id"] for r in current}), issues=issues,
                       note="Porovnávajú sa parametre vyťažené z PDF (bez zamietnutých). Výsledok je podklad na kontrolu, "
                            "nie potvrdenie súladu s normou ani statickej bezpečnosti.")


# ------------------------------------------------------------ cenové podklady
class PriceSource(BaseModel):
    source: Literal["purchase_order", "invoice", "budget"]
    project_number: str | None
    reference: str | None
    on_date: date | None
    description: str
    unit: str
    unit_price: Decimal
    similarity: float
    match: Literal["code", "name"] = "name"


class PriceHint(BaseModel):
    item_id: UUID
    code: str
    name: str
    unit: str
    unit_cost: Decimal
    samples: int
    median: Decimal | None
    min: Decimal | None
    max: Decimal | None
    latest: Decimal | None
    deviation_pct: Decimal | None
    flag: Literal["ok", "high", "low", "zero", "no_data"]
    matched_by: Literal["code", "name"] | None
    sources: list[PriceSource]


class PriceHints(BaseModel):
    budget_id: UUID
    items: list[PriceHint]
    note: str


STOP = {"a", "na", "z", "zo", "s", "so", "v", "vo", "do", "pre", "od", "the", "dodavka", "montaz", "vratane", "a.s.", "s.r.o."}
UNIT_ALIASES = {"m³": "m3", "m²": "m2", "mb": "bm", "h": "hod", "hodina": "hod", "kus": "ks", "kpl": "kpl", "súb": "kpl", "sub": "kpl"}
THRESHOLD = 0.5
DEVIATION = Decimal(25)


def _unit(u: str) -> str:
    u = norm(u).strip(" .")
    return UNIT_ALIASES.get(u, u)


def _tokens(text: str) -> set[str]:
    t = norm(text)
    words = re.findall(r"[a-z0-9][a-z0-9/.,-]*[a-z0-9]|[a-z0-9]", t)
    return {w for w in words if w not in STOP and (len(w) >= 3 or any(c.isdigit() for c in w))}


def _similar(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


@router.get("/budgets/{budget_id}/ai-price-hints", response_model=PriceHints, summary="Porovnateľné ceny z histórie firmy")
async def price_hints(budget_id: UUID, conn: AsyncConnection = Depends(user_db)) -> PriceHints:
    b = await (await conn.execute("SELECT id, organization_id, project_id FROM budgets.budgets WHERE id = %s", [budget_id])).fetchone()
    if b is None:
        raise HTTPException(404, "Rozpočet neexistuje alebo k nemu nemáte prístup.")
    items = await (await conn.execute("SELECT id, code, name, unit, unit_cost FROM budgets.budget_items WHERE budget_id = %s"
                                      " ORDER BY position, code LIMIT 500", [budget_id])).fetchall()
    org = b["organization_id"]
    pool: list[tuple[PriceSource, set[str], str, str | None]] = []
    # objednávky (schválené a ďalej) – RLS pustí iba tie, ktoré používateľ smie vidieť
    for r in await (await conn.execute("""
            SELECT l.description, l.unit, l.unit_price, coalesce(o.approved_at, o.created_at)::date AS on_date, o.number AS reference,
                   p.project_number, l.budget_code AS code
            FROM procurement.purchase_order_lines l JOIN procurement.purchase_orders o ON o.id = l.order_id
            JOIN projects.projects p ON p.id = o.project_id
            WHERE o.organization_id = %s AND o.status::text IN ('approved', 'partially_received', 'received', 'closed')
            ORDER BY o.created_at DESC LIMIT 3000""", [org])).fetchall():
        code = r.pop("code")
        pool.append((PriceSource(source="purchase_order", similarity=0, **r), _tokens(r["description"]), _unit(r["unit"]), code))
    for r in await (await conn.execute("""
            SELECT l.description, l.unit, l.unit_price, i.issue_date AS on_date, i.number AS reference, p.project_number,
                   l.budget_code AS code
            FROM finance.invoice_lines l JOIN finance.invoices i ON i.id = l.invoice_id JOIN projects.projects p ON p.id = i.project_id
            WHERE i.organization_id = %s AND i.direction = 'received' AND i.status = 'approved' AND l.quantity > 0
            ORDER BY i.issue_date DESC LIMIT 3000""", [org])).fetchall():
        code = r.pop("code")
        pool.append((PriceSource(source="invoice", similarity=0, **r), _tokens(r["description"]), _unit(r["unit"]), code))
    for r in await (await conn.execute("""
            SELECT bi.name AS description, bi.unit, bi.unit_cost AS unit_price, bb.approved_at::date AS on_date,
                   'rozpočet v' || bb.version_no AS reference, p.project_number, bi.code
            FROM budgets.budget_items bi JOIN budgets.budgets bb ON bb.id = bi.budget_id JOIN projects.projects p ON p.id = bb.project_id
            WHERE bb.organization_id = %s AND bb.status = 'approved' AND bb.project_id <> %s AND bi.unit_cost > 0
            ORDER BY bb.approved_at DESC LIMIT 3000""", [org, b["project_id"]])).fetchall():
        code = r.pop("code")
        pool.append((PriceSource(source="budget", similarity=0, **r), _tokens(r["description"]), _unit(r["unit"]), code))

    out: list[PriceHint] = []
    for it in items:
        toks, unit = _tokens(it["name"]), _unit(it["unit"])
        matches = []
        by_code = []
        by_name = []
        for src, stoks, sunit, scode in pool:
            if sunit != unit:
                continue
            if scode and scode.lower() == it["code"].lower():
                # rovnaký kód položky ako v nahranom rozpočte (napr. kód z cenníka) = rovnaká položka
                by_code.append(src.model_copy(update={"similarity": 1.0, "match": "code"}))
                continue
            sim = _similar(toks, stoks)
            if sim >= THRESHOLD:
                by_name.append(src.model_copy(update={"similarity": round(sim, 2)}))
        # keď existujú ceny s rovnakým kódom, podobné názvy sa nepoužijú
        matches = by_code or by_name
        matches.sort(key=lambda m: (-m.similarity, -(m.on_date or date.min).toordinal()))
        prices = [m.unit_price for m in matches]
        med = Decimal(statistics.median(prices)).quantize(Decimal("0.01")) if prices else None
        latest = max(matches, key=lambda m: m.on_date or date.min).unit_price if matches else None
        dev = None
        flag: str = "no_data"
        if med is not None and med > 0:
            if it["unit_cost"] == 0:
                flag = "zero"
            else:
                dev = ((it["unit_cost"] - med) / med * 100).quantize(Decimal("0.1"))
                flag = "high" if dev > DEVIATION else "low" if dev < -DEVIATION else "ok"
        out.append(PriceHint(item_id=it["id"], code=it["code"], name=it["name"], unit=it["unit"], unit_cost=it["unit_cost"],
                             samples=len(prices), median=med, min=min(prices) if prices else None, max=max(prices) if prices else None,
                             latest=latest, deviation_pct=dev, flag=flag, matched_by="code" if by_code else "name" if by_name else None,
                             sources=matches[:8]))
    return PriceHints(budget_id=budget_id, items=out,
                      note=f"Ceny pochádzajú iba z vašich schválených objednávok, schválených prijatých faktúr a schválených rozpočtov "
                           f"iných stavieb, ktoré smiete vidieť. Prednosť má rovnaký kód položky ako v nahranom rozpočte; "
                           f"inak rovnaká jednotka a podobný názov. Odchýlka nad "
                           f"{DEVIATION} % od mediánu je označená. Nie je to cenová ponuka ani záväzná cena.")


