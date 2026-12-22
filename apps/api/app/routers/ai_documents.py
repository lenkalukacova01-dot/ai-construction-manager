"""AI čítanie PDF dokumentácie a faktúr.

Postup: oprávnenie (dokument + ai.use) a limity → načítanie verzie z úložiska → text po stranách (alebo OCR skenu modelom
s obrázkami) → pravidlové vyťaženie + voliteľne jazykový model → overenie úryvkov v texte → uložené NÁVRHY so zdrojom.
Potvrdiť alebo zamietnuť návrh smie iba používateľ s právom zapisovať dokumentáciu stavby. Faktúra v systéme vznikne
iba z potvrdených údajov a iba ako návrh (draft) – schválenie zostáva na účtovníkovi."""
import asyncio
import json
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection
from pydantic import BaseModel, Field, ValidationError

from .. import ai_documents as ad
from .. import ai_providers, storage
from ..deps import user_db
from ..schemas import StrictModel
from ..schemas_budget import CODE_PATTERN, CostType
from ..schemas_finance import Direction, InvoiceCreate, LineIn, VatMode
from ..validators import iban_ok, ico_checksum_ok
from .ai import _log, _settings_row, _usage
from .dashboard_ops import _any, _perms
from .finance import add_line, create_invoice

router = APIRouter(tags=["AI dokumenty"])

AGENT = "document_analyst"
MAX_PDF_BYTES = 25 * 1024 * 1024
OPEN_PO = ("approved", "partially_received", "received")
REQUIRED_FOR_INVOICE = ("invoice.supplier_name", "invoice.number", "invoice.issue_date", "invoice.due_date", "invoice.total_net")


# ------------------------------------------------------------ schémy
class AnalysisIn(StrictModel):
    kind: Literal["technical", "invoice"]
    version_id: UUID | None = None


class FindingOut(BaseModel):
    id: UUID
    position: int
    category: str
    label: str
    value: str
    page: int | None
    excerpt: str | None
    confidence: Decimal | None
    source_verified: bool
    status: str
    decided_by_name: str | None
    decided_at: datetime | None


class Check(BaseModel):
    code: str
    label: str
    status: Literal["ok", "warn", "fail", "unknown"]
    detail: str
    link_id: UUID | None = None


class PoMatch(BaseModel):
    id: UUID
    number: str | None
    title: str
    status: str
    supplier_name: str
    total_net: Decimal
    total_gross: Decimal
    diff_net: Decimal | None
    reference_match: bool


class Analysis(BaseModel):
    id: UUID
    document_id: UUID
    version_id: UUID
    version_no: int
    kind: str
    status: str
    method: str
    provider: str
    model: str | None
    page_count: int | None
    text_chars: int | None
    summary: str | None
    message: str | None
    result: dict
    created_at: datetime
    created_by_name: str | None
    can_decide: bool
    findings: list[FindingOut]
    checks: list[Check] | None = None
    purchase_orders: list[PoMatch] | None = None


class FindingDecision(StrictModel):
    status: Literal["proposed", "confirmed", "rejected"]


class InvoiceFromPdf(StrictModel):
    purchase_order_id: UUID | None = None
    vat_mode: VatMode | None = None
    vat_rate: Decimal | None = None
    budget_code: str | None = Field(None, pattern=CODE_PATTERN)
    cost_type: CostType = CostType.material


# ------------------------------------------------------------ čítanie
ANALYSIS_SELECT = """
SELECT a.id, a.organization_id, a.project_id, a.document_id, a.version_id, v.version_no, a.kind, a.status, a.method, a.provider,
       a.model, a.page_count, a.text_chars, a.summary, a.message, a.result, a.created_at,
       core.colleague_name(a.organization_id, a.created_by) AS created_by_name,
       core.has_project_permission(a.project_id, 'document.write') AS can_decide
FROM ai.document_analyses a JOIN documents.document_versions v ON v.id = a.version_id
"""
FINDING_SELECT = """
SELECT f.id, f.position, f.category, f.label, f.value, f.page, f.excerpt, f.confidence, f.source_verified, f.status,
       core.colleague_name(f.organization_id, f.decided_by) AS decided_by_name, f.decided_at
FROM ai.findings f WHERE f.analysis_id = %s ORDER BY f.position
"""


async def _analysis(conn: AsyncConnection, analysis_id: UUID, with_checks: bool = True) -> Analysis:
    row = await (await conn.execute(ANALYSIS_SELECT + " WHERE a.id = %s", [analysis_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Analýza neexistuje alebo k nej nemáte prístup.")
    findings = [FindingOut(**f) for f in await (await conn.execute(FINDING_SELECT, [analysis_id])).fetchall()]
    out = Analysis(**row, findings=findings)
    if with_checks and row["kind"] == "invoice" and row["status"] == "ok":
        perms = await _perms(conn, row["organization_id"])
        out.checks, out.purchase_orders = await _invoice_checks(conn, row["organization_id"], row["project_id"], perms, findings)
        if row["result"].get("customer_warning"):
            out.checks.insert(0, Check(code="customer", label="Odberateľ", status="warn", detail=row["result"]["customer_warning"]))
        elif row["result"].get("customer_ico_found"):
            out.checks.insert(0, Check(code="customer", label="Odberateľ", status="ok", detail="Faktúra je adresovaná vašej firme (IČO)."))
    return out


def _values(findings: list[FindingOut]) -> dict[str, tuple[str, bool]]:
    """Kľúč → (hodnota, potvrdená?). Potvrdený údaj má prednosť, zamietnuté sa ignorujú, inak najspoľahlivejší návrh."""
    best: dict[str, FindingOut] = {}
    for f in findings:
        if f.status == "rejected" or f.category == "invoice.line":
            continue
        cur = best.get(f.category)
        rank = (f.status == "confirmed", f.confidence or 0)
        if cur is None or rank > (cur.status == "confirmed", cur.confidence or 0):
            best[f.category] = f
    return {k: (f.value, f.status == "confirmed") for k, f in best.items()}


def _dec(v: str | None) -> Decimal | None:
    try:
        return Decimal(v) if v is not None else None
    except ArithmeticError:
        return None


async def _invoice_checks(conn: AsyncConnection, org: UUID, project_id: UUID, perms: set[str],
                          findings: list[FindingOut]) -> tuple[list[Check], list[PoMatch] | None]:
    vals = _values(findings)
    g = lambda k: vals.get(k, (None, False))[0]  # noqa: E731
    checks: list[Check] = []

    ico = g("invoice.supplier_ico")
    if ico:
        ok = ico_checksum_ok(ico) if len(ico) == 8 else False
        checks.append(Check(code="ico", label="IČO dodávateľa", status="ok" if ok else "fail",
                            detail="Kontrolná číslica IČO sedí." if ok else f"IČO {ico} nemá platnú kontrolnú číslicu."))
    else:
        checks.append(Check(code="ico", label="IČO dodávateľa", status="warn", detail="IČO dodávateľa sa vo faktúre nenašlo."))

    iban = g("invoice.iban")
    if iban:
        ok = iban_ok(iban)
        checks.append(Check(code="iban", label="IBAN", status="ok" if ok else "fail",
                            detail="Kontrolné číslice IBAN sedia." if ok else "IBAN má nesprávne kontrolné číslice."))

    net, vat, gross = _dec(g("invoice.total_net")), _dec(g("invoice.total_vat")), _dec(g("invoice.total_gross"))
    if net is not None and vat is not None and gross is not None:
        diff = net + vat - gross
        checks.append(Check(code="totals", label="Súčet základ + DPH = celkom", status="ok" if abs(diff) <= Decimal("0.01") else "fail",
                            detail=f"{net} + {vat} = {net + vat} (na faktúre celkom {gross})."))
        line_rates = [ln for f in findings if f.category == "invoice.line" and f.status != "rejected"
                      and (ln := ad.parse_line_value(f.value))]
        if line_rates and all(ln["vat_rate"] is not None for ln in line_rates):
            expected = sum(((ln["net"] * ln["vat_rate"] / 100).quantize(Decimal("0.01")) for ln in line_rates), Decimal(0))
            ok = abs(expected - vat) <= Decimal("0.02")
            checks.append(Check(code="vat_rate", label="Sadzba DPH", status="ok" if ok else "fail",
                                detail=f"DPH podľa sadzieb v riadkoch je {expected}" + (" a zhoduje sa s faktúrou." if ok
                                       else f", na faktúre je {vat}.")))
        elif net > 0 and vat > 0:
            rates = [r for r in (23, 19, 5) if abs((net * r / 100).quantize(Decimal("0.01")) - vat) <= Decimal("0.02")]
            checks.append(Check(code="vat_rate", label="Sadzba DPH", status="ok" if rates else "warn",
                                detail=f"DPH zodpovedá sadzbe {rates[0]} %." if rates
                                else "DPH nezodpovedá jednej sadzbe (zmiešané sadzby alebo chyba) – skontrolujte riadky."))
    else:
        checks.append(Check(code="totals", label="Súčet základ + DPH = celkom", status="unknown",
                            detail="Na kontrolu chýba niektorá zo súm (základ, DPH, celkom)."))

    lines = [ln for f in findings if f.category == "invoice.line" and f.status != "rejected" and (ln := ad.parse_line_value(f.value))]
    if lines:
        bad = [i + 1 for i, ln in enumerate(lines)
               if abs((ln["quantity"] * ln["unit_price"]).quantize(Decimal("0.01")) - ln["net"]) > Decimal("0.01")]
        total = sum((ln["net"] for ln in lines), Decimal(0))
        if bad:
            checks.append(Check(code="lines", label="Riadky faktúry", status="fail",
                                detail=f"Množstvo × cena nesedí so sumou v riadkoch {', '.join(map(str, bad))}."))
        elif net is None:
            checks.append(Check(code="lines", label="Riadky faktúry", status="unknown",
                                detail=f"Súčet {len(lines)} riadkov je {total}; základ dane na porovnanie chýba."))
        else:
            ok = abs(total - net) <= Decimal("0.01")
            checks.append(Check(code="lines", label="Riadky faktúry", status="ok" if ok else "warn",
                                detail=f"Súčet {len(lines)} riadkov {total} " + ("sa zhoduje so základom dane." if ok
                                       else f"sa líši od základu dane {net} – niektorý riadok chýba alebo je navyše.")))
    else:
        checks.append(Check(code="lines", label="Riadky faktúry", status="warn",
                            detail="Riadky sa nepodarilo rozpoznať; faktúra sa vytvorí s jedným riadkom za základ dane."))

    issue, due = g("invoice.issue_date"), g("invoice.due_date")
    if issue and due:
        ok = date.fromisoformat(due) >= date.fromisoformat(issue)
        days = (date.fromisoformat(due) - date.fromisoformat(issue)).days
        checks.append(Check(code="dates", label="Splatnosť", status="ok" if ok else "fail",
                            detail=f"Splatnosť {days} dní od vystavenia." if ok else "Splatnosť je pred dátumom vystavenia."))

    # dodávateľ v registri a zhoda IBAN
    supplier_ids: list[UUID] = []
    if "supplier.read" in perms:
        name = g("invoice.supplier_name")
        rows = []
        if ico:
            rows = await (await conn.execute("SELECT id, name, iban FROM procurement.suppliers WHERE organization_id = %s AND ico = %s",
                                             [org, ico])).fetchall()
        if not rows and name:
            rows = await (await conn.execute("SELECT id, name, iban FROM procurement.suppliers WHERE organization_id = %s"
                                             " AND lower(name) = lower(%s)", [org, name])).fetchall()
        supplier_ids = [r["id"] for r in rows]
        if rows:
            checks.append(Check(code="supplier", label="Dodávateľ v registri", status="ok", detail=f"Nájdený: {rows[0]['name']}.",
                                link_id=rows[0]["id"]))
            reg_iban = next((r["iban"] for r in rows if r["iban"]), None)
            if iban and reg_iban and reg_iban != iban:
                checks.append(Check(code="iban_registry", label="IBAN podľa registra", status="fail",
                                    detail=f"IBAN na faktúre sa líši od IBAN v registri dodávateľov ({reg_iban}). "
                                           "Pred úhradou overte telefonicky – častý znak podvodnej faktúry."))
            elif iban and reg_iban:
                checks.append(Check(code="iban_registry", label="IBAN podľa registra", status="ok", detail="IBAN sa zhoduje s registrom."))
        else:
            checks.append(Check(code="supplier", label="Dodávateľ v registri", status="warn",
                                detail="Dodávateľ nie je v registri dodávateľov."))
    else:
        checks.append(Check(code="supplier", label="Dodávateľ v registri", status="unknown",
                            detail="Register dodávateľov nemáte povolený."))

    # duplicita
    number = g("invoice.number")
    if number and _any(perms, "invoice.read"):
        dup = await (await conn.execute(
            "SELECT id FROM finance.invoices WHERE organization_id = %s AND direction = 'received' AND number = %s"
            " AND status <> 'cancelled' AND (partner_ico = %s OR lower(partner_name) = lower(%s)) LIMIT 1",
            [org, number, ico, g("invoice.supplier_name") or ""])).fetchone()
        checks.append(Check(code="duplicate", label="Duplicita", status="fail" if dup else "ok",
                            detail="Faktúra s týmto číslom od tohto dodávateľa už v systéme je." if dup
                            else "Faktúra s týmto číslom od dodávateľa v systéme ešte nie je.", link_id=dup["id"] if dup else None))
    elif number:
        checks.append(Check(code="duplicate", label="Duplicita", status="unknown", detail="Faktúry nemáte povolené vidieť."))

    # porovnanie s objednávkami
    pos: list[PoMatch] | None = None
    if _any(perms, "purchase.read") and supplier_ids:
        rows = await (await conn.execute(
            "SELECT o.id, o.number, o.title, o.status::text AS status, s.name AS supplier_name, o.total_net, o.total_gross"
            " FROM procurement.purchase_orders o JOIN procurement.suppliers s ON s.id = o.supplier_id"
            " WHERE o.project_id = %s AND o.supplier_id = ANY(%s) AND o.status::text = ANY(%s)"
            " ORDER BY o.created_at DESC LIMIT 20", [project_id, supplier_ids, list(OPEN_PO)])).fetchall()
        ref = (g("invoice.order_ref") or "").strip().lower()
        pos = []
        for r in rows:
            diff = (net - r["total_net"]) if net is not None else None
            pos.append(PoMatch(**r, diff_net=diff, reference_match=bool(ref and r["number"] and r["number"].lower() == ref)))
        pos.sort(key=lambda p: (not p.reference_match, abs(p.diff_net) if p.diff_net is not None else Decimal("1e12")))
        if not pos:
            checks.append(Check(code="po", label="Objednávka", status="warn",
                                detail="Na tejto stavbe nie je schválená objednávka od tohto dodávateľa."))
        else:
            best = pos[0]
            if best.diff_net is None:
                st, detail = "unknown", f"Kandidát: objednávka {best.number or best.title}; chýba základ dane na porovnanie."
            elif best.diff_net == 0:
                st, detail = "ok", f"Základ dane sa zhoduje s objednávkou {best.number or best.title}."
            elif best.diff_net > 0:
                st, detail = "fail", (f"Faktúra je o {best.diff_net} vyššia ako objednávka {best.number or best.title} "
                                      f"({best.total_net} bez DPH).")
            else:
                st, detail = "warn", (f"Faktúra je o {-best.diff_net} nižšia ako objednávka {best.number or best.title} "
                                      "(čiastočná fakturácia?).")
            checks.append(Check(code="po", label="Objednávka", status=st, detail=detail, link_id=best.id))
    elif not _any(perms, "purchase.read"):
        checks.append(Check(code="po", label="Objednávka", status="unknown", detail="Objednávky nemáte povolené vidieť."))
    return checks, pos


@router.get("/documents/{doc_id}/ai-analyses", response_model=list[Analysis], summary="AI analýzy dokumentu")
async def list_analyses(doc_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[Analysis]:
    doc = await (await conn.execute("SELECT id FROM documents.documents WHERE id = %s", [doc_id])).fetchone()
    if doc is None:
        raise HTTPException(404, "Dokument neexistuje alebo k nemu nemáte prístup.")
    ids = await (await conn.execute("SELECT id FROM ai.document_analyses WHERE document_id = %s ORDER BY created_at DESC LIMIT 10",
                                    [doc_id])).fetchall()
    # kontroly faktúry (živé údaje z registra, objednávok a faktúr) iba pri najnovšej analýze
    return [await _analysis(conn, r["id"], with_checks=i == 0) for i, r in enumerate(ids)]


@router.get("/document-analyses/{analysis_id}", response_model=Analysis, summary="Detail AI analýzy")
async def get_analysis(analysis_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Analysis:
    return await _analysis(conn, analysis_id)


# ------------------------------------------------------------ analýza
async def _gate(conn: AsyncConnection, org: UUID, s: dict, provider: str, model: str | None,
                agent: str = AGENT) -> JSONResponse | None:
    if not s["enabled"]:
        await _log(conn, org, None, agent, provider, model, [], "disabled")
        return JSONResponse(status_code=403, content={"detail": "AI je vo firme vypnutá. Zapnúť ju môže správca v Nastavenia → AI."})
    usage = await _usage(conn, org)
    if usage["user_hour_runs"] >= s["user_hourly_limit"]:
        await _log(conn, org, None, agent, provider, model, [], "limited", "hodinový limit používateľa")
        return JSONResponse(status_code=429, content={"detail": f"Dosiahli ste limit {s['user_hourly_limit']} AI úloh za hodinu."})
    if provider != "mock" and usage["month_runs"] >= s["monthly_limit"]:
        await _log(conn, org, None, agent, provider, model, [], "limited", "mesačný limit firmy")
        return JSONResponse(status_code=429, content={"detail": "Firma vyčerpala mesačný limit AI. Správca ho môže zvýšiť."})
    return None


@router.post("/documents/{doc_id}/ai-analysis", response_model=Analysis, status_code=201, summary="Prečítať PDF pomocou AI")
async def analyze(doc_id: UUID, body: AnalysisIn, conn: AsyncConnection = Depends(user_db)):
    doc = await (await conn.execute("SELECT id, organization_id, project_id, title, current_version_no FROM documents.documents"
                                    " WHERE id = %s AND record_status = 'active'", [doc_id])).fetchone()
    if doc is None:
        raise HTTPException(404, "Dokument neexistuje alebo k nemu nemáte prístup.")
    org = doc["organization_id"]
    perms = await _perms(conn, org)
    if "ai.use" not in perms:
        raise HTTPException(403, "AI nemáte povolené používať.")
    if body.version_id:
        ver = await (await conn.execute("SELECT id, version_no, storage_key, file_name, mime_type, size_bytes, status::text AS status"
                                        " FROM documents.document_versions WHERE id = %s AND document_id = %s",
                                        [body.version_id, doc_id])).fetchone()
    else:
        ver = await (await conn.execute("SELECT id, version_no, storage_key, file_name, mime_type, size_bytes, status::text AS status"
                                        " FROM documents.document_versions WHERE document_id = %s AND version_no = %s",
                                        [doc_id, doc["current_version_no"]])).fetchone()
    if ver is None or ver["status"] != "ready":
        raise HTTPException(409, "Dokument nemá nahratú verziu na analýzu.")
    is_pdf = ver["mime_type"] == "application/pdf" or (
        ver["mime_type"] == "application/octet-stream" and ver["file_name"].lower().endswith(".pdf"))
    if not is_pdf:
        raise HTTPException(422, "AI čítanie podporuje iba PDF súbory.")
    if ver["size_bytes"] > MAX_PDF_BYTES:
        raise HTTPException(422, "PDF je na AI analýzu príliš veľké (najviac 25 MB).")

    s = await _settings_row(conn, org)
    provider = ai_providers.PROVIDERS[s["provider"]]
    model = None if provider.code == "mock" else (s["model"] or provider.default_model)
    blocked = await _gate(conn, org, s, provider.code, model)
    if blocked:
        return blocked

    storage.ensure_configured()
    t0 = time.monotonic()
    data = await asyncio.to_thread(storage.read_bytes, ver["storage_key"], MAX_PDF_BYTES)
    status, method, message, pt, ct = "ok", "rules", None, None, None
    pdf: ad.PdfText | None = None
    ex = ad.Extraction()
    try:
        if not data.startswith(b"%PDF"):
            raise ad.PdfError("Súbor nie je PDF.")
        pdf = await asyncio.to_thread(ad.extract_text, data)
    except ad.PdfError as e:
        status, message = "error", str(e)

    if pdf is not None:
        if pdf.has_text:
            if body.kind == "technical":
                ex = ad.extract_technical(pdf)
            else:
                own = await (await conn.execute("SELECT ico, dic, ic_dph, bank_iban AS iban FROM core.organizations WHERE id = %s",
                                                [org])).fetchone() or {}
                ex = ad.extract_invoice(pdf, dict(own))
        if provider.code != "mock" and (pdf.has_text or provider.vision):
            images = None
            if not pdf.has_text:
                try:
                    images = await asyncio.to_thread(ad.render_pages, data)
                except Exception:  # noqa: BLE001 – zlyhané vykreslenie = bez OCR, nie pád servera
                    images = None
            if pdf.has_text or images:
                try:
                    text, pt, ct = await ai_providers.chat(provider.code, model, ad.model_messages(body.kind, pdf, images),
                                                           max_tokens=2500)
                    ai_ex = ad.model_findings(body.kind, ad.parse_model_json(text), pdf if pdf.has_text else None, bool(images))
                    ex = ad.merge(ex, ai_ex) if ex.findings else ai_ex
                    method = "ai_vision" if images else "ai_text"
                except ai_providers.ProviderError as e:
                    message = f"AI model nebol dostupný ({e}). Použili sa iba pravidlá." if pdf.has_text else str(e)
                    if not pdf.has_text:
                        status = "error"
                except (ValueError, json.JSONDecodeError):
                    message = "AI model vrátil nečitateľnú odpoveď. Použili sa iba pravidlá."
        if not pdf.has_text and method == "rules" and status == "ok":
            status = "no_text"
            message = ("PDF je sken bez textovej vrstvy. Na OCR zvoľte v Nastavenia → AI poskytovateľa s podporou obrázkov "
                       "(Google Gemini, OpenAI alebo Mistral).")
        if pdf.truncated:
            message = ((message + " ") if message else "") + f"Prečítaných bolo prvých {ad.MAX_PAGES} strán z {pdf.page_count}."

    ms = int((time.monotonic() - t0) * 1000)
    result = dict(ex.extra)
    if body.kind == "invoice" and pdf is not None and pdf.has_text and "customer_ico_found" in result and not result["customer_ico_found"]:
        result["customer_warning"] = "IČO vašej firmy sa na faktúre nenašlo – overte, či je faktúra adresovaná vám."
    analysis_id = uuid4()
    await conn.execute(
        "INSERT INTO ai.document_analyses (id, organization_id, project_id, document_id, version_id, kind, status, method, provider,"
        " model, page_count, text_chars, summary, result, message)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)",
        [analysis_id, org, doc["project_id"], doc_id, ver["id"], body.kind, status, method, provider.code,
         model if method != "rules" else None, pdf.page_count if pdf else None, pdf.chars if pdf else None,
         (ex.summary or None) and ex.summary[:4000], json.dumps(result, ensure_ascii=False, default=str),
         message[:1000] if message else None])
    for pos, f in enumerate(ex.findings, start=1):
        r = f.as_row()
        await conn.execute(
            "INSERT INTO ai.findings (organization_id, project_id, analysis_id, position, category, label, value, page, excerpt,"
            " confidence, source_verified) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [org, doc["project_id"], analysis_id, pos * 10, r["category"], r["label"], r["value"], r["page"], r["excerpt"],
             r["confidence"], r["source_verified"]])
    await _log(conn, org, None, AGENT, provider.code, model if method != "rules" else None, [f"pdf_{body.kind}"],
               "error" if status == "error" else "ok", message if status == "error" else None, pt, ct, ms)
    return await _analysis(conn, analysis_id)


# ------------------------------------------------------------ rozhodnutia o návrhoch
@router.patch("/ai-findings/{finding_id}", response_model=FindingOut, summary="Potvrdiť alebo zamietnuť návrh AI")
async def decide(finding_id: UUID, body: FindingDecision, conn: AsyncConnection = Depends(user_db)) -> FindingOut:
    row = await (await conn.execute("SELECT id, project_id FROM ai.findings WHERE id = %s", [finding_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Návrh neexistuje alebo k nemu nemáte prístup.")
    cur = await conn.execute("UPDATE ai.findings SET status = %s WHERE id = %s", [body.status, finding_id])
    if cur.rowcount != 1:
        raise HTTPException(403, "Návrhy AI môže potvrdzovať iba používateľ s právom upravovať dokumentáciu stavby.")
    f = await (await conn.execute(FINDING_SELECT.replace("f.analysis_id = %s ORDER BY f.position", "f.id = %s"), [finding_id])).fetchone()
    return FindingOut(**f)


# ------------------------------------------------------------ faktúra z PDF
@router.post("/document-analyses/{analysis_id}/invoice", status_code=201, summary="Vytvoriť návrh faktúry z potvrdených údajov")
async def invoice_from_pdf(analysis_id: UUID, body: InvoiceFromPdf, conn: AsyncConnection = Depends(user_db)):
    a = await _analysis(conn, analysis_id, with_checks=False)
    if a.kind != "invoice" or a.status != "ok":
        raise HTTPException(422, "Faktúru možno vytvoriť iba z úspešnej analýzy faktúry.")
    confirmed: dict[str, str] = {}
    confirmed_lines = [ad.parse_line_value(f.value) for f in a.findings if f.status == "confirmed" and f.category == "invoice.line"]
    if any(ln is None for ln in confirmed_lines):
        raise HTTPException(422, "Niektorý potvrdený riadok faktúry nie je úplný. Zamietnite ho.")
    for f in a.findings:
        if f.status == "confirmed" and f.category != "invoice.line":
            if f.category in confirmed and confirmed[f.category] != f.value:
                raise HTTPException(422, f"Údaj „{f.label}“ má potvrdené dve rôzne hodnoty. Jednu zamietnite.")
            confirmed[f.category] = f.value
    missing = [ad.INVOICE_FIELDS[k] for k in REQUIRED_FOR_INVOICE if k not in confirmed]
    if missing:
        raise HTTPException(422, "Najprv skontrolujte a potvrďte: " + ", ".join(missing) + ".")

    net = _dec(confirmed["invoice.total_net"])
    vat = _dec(confirmed.get("invoice.total_vat"))
    gross = _dec(confirmed.get("invoice.total_gross"))
    if net is None or net <= 0:
        raise HTTPException(422, "Potvrdený základ dane musí byť kladná suma.")
    if vat is not None and gross is not None and abs(net + vat - gross) > Decimal("0.01"):
        raise HTTPException(422, "Potvrdené sumy nesedia (základ + DPH ≠ celkom). Opravte alebo zamietnite chybný údaj.")
    if confirmed_lines:
        lines_total = sum((ln["net"] for ln in confirmed_lines), Decimal(0))
        if abs(lines_total - net) > Decimal("0.01"):
            raise HTTPException(422, f"Súčet potvrdených riadkov ({lines_total}) sa nezhoduje so základom dane ({net}). "
                                     "Potvrďte všetky riadky alebo zamietnite chybný.")
    vat_mode, rate = body.vat_mode, body.vat_rate
    if vat_mode is None:
        if vat is not None and vat == 0:
            raise HTTPException(422, "Faktúra je bez DPH – zvoľte režim (prenesenie daňovej povinnosti alebo oslobodené).")
        vat_mode = VatMode.standard
    if vat_mode != VatMode.standard:
        rate = Decimal(0)
    elif rate is None and confirmed_lines and all(ln["vat_rate"] is not None for ln in confirmed_lines):
        pass                                   # sadzby sú v riadkoch
    elif rate is None:
        if vat is None:
            raise HTTPException(422, "Potvrďte sumu DPH alebo zvoľte sadzbu DPH.")
        rates = [r for r in (23, 19, 5) if (net * r / 100).quantize(Decimal("0.01")) == vat]
        if len(rates) != 1:
            raise HTTPException(422, "Sadzbu DPH nemožno jednoznačne určiť zo súm (zmiešané sadzby?). Zvoľte ju ručne.")
        rate = Decimal(rates[0])

    perms = await _perms(conn, (await (await conn.execute("SELECT organization_id FROM ai.document_analyses WHERE id = %s",
                                                           [analysis_id])).fetchone())["organization_id"])
    if not _any(perms, "invoice.write"):
        raise HTTPException(403, "Faktúry nemáte oprávnenie zadávať.")
    row = await (await conn.execute("SELECT a.organization_id, a.project_id, d.title FROM ai.document_analyses a"
                                    " JOIN documents.documents d ON d.id = a.document_id WHERE a.id = %s", [analysis_id])).fetchone()
    dup = await (await conn.execute(
        "SELECT id FROM finance.invoices WHERE organization_id = %s AND direction = 'received' AND number = %s AND status <> 'cancelled'"
        " AND (partner_ico = %s OR lower(partner_name) = lower(%s)) LIMIT 1",
        [row["organization_id"], confirmed["invoice.number"], confirmed.get("invoice.supplier_ico"),
         confirmed["invoice.supplier_name"]])).fetchone()
    if dup:
        return JSONResponse(status_code=409, content={"detail": "Táto faktúra už v systéme je.", "invoice_id": str(dup["id"])})

    vs = confirmed.get("invoice.variable_symbol")
    try:
        inv_in = InvoiceCreate(
            direction=Direction.received, partner_name=confirmed["invoice.supplier_name"][:200],
            partner_ico=confirmed.get("invoice.supplier_ico"), partner_dic=confirmed.get("invoice.supplier_dic"),
            partner_ic_dph=confirmed.get("invoice.supplier_ic_dph"), number=confirmed["invoice.number"][:40],
            issue_date=date.fromisoformat(confirmed["invoice.issue_date"]),
            tax_point_date=date.fromisoformat(confirmed["invoice.tax_point_date"]) if "invoice.tax_point_date" in confirmed else None,
            due_date=date.fromisoformat(confirmed["invoice.due_date"]), vat_mode=vat_mode,
            variable_symbol=vs if vs and vs.isdigit() and len(vs) <= 10 else None,
            note=f"Vytvorené z PDF „{row['title']}“ (verzia {a.version_no}) cez AI čítanie; údaje skontroloval a potvrdil používateľ.",
            purchase_order_id=body.purchase_order_id)
        if confirmed_lines:
            line_ins = [LineIn(description=ln["description"], quantity=ln["quantity"], unit=ln["unit"],
                               unit_price=ln["unit_price"].quantize(Decimal("0.0001")),
                               vat_rate=Decimal(0) if vat_mode != VatMode.standard else Decimal(ln["vat_rate"] if ln["vat_rate"] is not None
                                                                                               else rate),
                               budget_code=body.budget_code, cost_type=body.cost_type) for ln in confirmed_lines]
        else:
            line_ins = [LineIn(description=f"Podľa faktúry {confirmed['invoice.number']}"[:500], quantity=Decimal(1), unit="kpl",
                               unit_price=net, vat_rate=rate, budget_code=body.budget_code, cost_type=body.cost_type)]
    except ValidationError as e:
        msg = "; ".join(str(err.get("msg", "")).removeprefix("Value error, ") for err in e.errors())
        raise HTTPException(422, f"Potvrdené údaje nie sú platné: {msg}") from None
    inv = await create_invoice(row["project_id"], inv_in, conn)
    for line_in in line_ins:
        inv = await add_line(inv.id, line_in, conn)
    warning = None
    if gross is not None and inv.total_gross != gross:
        warning = f"Súčet faktúry v systéme ({inv.total_gross}) sa líši od sumy na PDF ({gross}). Skontrolujte riadky."
    if warning is None and vat is not None and inv.total_vat != vat:
        warning = f"DPH vo faktúre ({inv.total_vat}) sa líši od DPH na PDF ({vat}) – zaokrúhlenie po riadkoch? Skontrolujte."
    return {"invoice_id": str(inv.id), "total_gross": str(inv.total_gross), "lines": len(line_ins), "warning": warning}
