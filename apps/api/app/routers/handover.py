"""Odovzdávacia dokumentácia stavby: kontrola úplnosti a jeden ZIP s pasom budovy, dokumentmi, protokolmi a zmenami."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from psycopg import AsyncConnection
from pydantic import BaseModel

from .. import storage
from ..config import get_settings
from ..deps import user_db
from ..diary_pdf import TZ
from ..handover import Entry, safe_name, stream_zip, unique
from ..protocol_pdf import build_change_pdf, build_inspection_pdf
from ..xlsx import workbook
from .changes import _change
from .exports import _log
from .exports_lists import _head
from .quality import _inspection

router = APIRouter(tags=["Odovzdanie stavby"])

MAX_TOTAL = 400 * 1024 * 1024
MAX_PDF = 300  # protokoly a zmenové listy sa vytvárajú pri sťahovaní
# Zmluvy, faktúry a korešpondencia sa predvolene neponúkajú, patria medzi interné doklady.
Category = Literal["drawing", "permit", "technical_report", "protocol", "photo", "other", "contract"]
FOLDER = {
    "drawing": "Vykresy a projekt",
    "permit": "Povolenia",
    "technical_report": "Technicke spravy",
    "protocol": "Protokoly",
    "photo": "Fotografie",
    "other": "Ostatne",
    "contract": "Zmluvy",
}
FILE_FOLDER = {
    "hidden": "Zakryte rozvody",
    "photo": "Fotky",
    "manual": "Navody",
    "warranty": "Zarucne listy",
    "revision": "Revizne spravy",
    "other": "Ostatne",
}
KIND = {
    "boiler": "Kotolňa / kotol",
    "heat_pump": "Tepelné čerpadlo",
    "switchboard": "Elektrický rozvádzač",
    "hvac": "Vetranie a klimatizácia",
    "water": "Voda a kanalizácia",
    "gas": "Plyn",
    "solar": "Fotovoltika",
    "elevator": "Výťah",
    "fire": "Požiarna ochrana",
    "hidden": "Zakryté rozvody",
    "other": "Iné zariadenie",
}
RESULT = {"ok": "vyhovuje", "defects": "s nedostatkami", "failed": "nevyhovuje"}


class DocGroup(BaseModel):
    category: Category
    files: int
    size_bytes: int


class AssetGap(BaseModel):
    id: UUID
    name: str
    missing: list[Literal["manual", "warranty", "revision"]]


class Handover(BaseModel):
    has_passport: bool
    assets: int
    public_files: int
    public_size: int
    internal_files: int
    internal_size: int
    documents: list[DocGroup]
    inspections: int
    changes: int
    draft_inspections: int
    open_issues: int
    gaps: list[AssetGap]
    max_bytes: int


async def _rows(conn: AsyncConnection, q: str, params: list) -> list[dict]:
    return await (await conn.execute(q, params)).fetchall()


async def _guard(conn: AsyncConnection, project_id: UUID) -> UUID:
    row = await (
        await conn.execute(
            "SELECT organization_id, core.has_project_permission(id, 'passport.publish') AS ok FROM projects.projects WHERE id = %s",
            [project_id],
        )
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Stavba neexistuje alebo k nej nemáte prístup.")
    if not row["ok"]:
        raise HTTPException(403, "Odovzdávaciu dokumentáciu môže pripraviť iba používateľ, ktorý smie zverejniť pas budovy.")
    return row["organization_id"]


DOCS = (
    "SELECT d.category::text AS category, d.title, v.file_name, v.storage_key, v.size_bytes FROM documents.documents d"
    " JOIN documents.document_versions v ON v.document_id = d.id AND v.version_no = d.current_version_no AND v.status = 'ready'"
    " WHERE d.project_id = %s AND d.record_status = 'active' AND d.category::text = ANY(%s) ORDER BY d.category, d.title"
)
FILES = (
    "SELECT a.name AS asset, a.location, f.category, f.caption, f.file_name, f.is_public, f.size_bytes, passport.file_key(f.id) AS key"
    " FROM passport.files f JOIN passport.assets a ON a.id = f.asset_id AND a.record_status = 'active'"
    " WHERE f.project_id = %s AND f.status = 'ready' ORDER BY a.location NULLS LAST, a.name, a.id, f.category, f.created_at"
)
INSPECTIONS = "SELECT id FROM quality.inspections WHERE project_id = %s AND status = 'completed' ORDER BY inspection_date, created_at"
CHANGES = "SELECT id FROM changes.change_orders WHERE project_id = %s AND status = 'approved' ORDER BY number"


@router.get("/projects/{project_id}/handover", response_model=Handover, summary="Čo je pripravené na odovzdanie a čo chýba")
async def overview(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Handover:
    await _guard(conn, project_id)
    docs = await _rows(conn, DOCS, [project_id, list(FOLDER)])
    files = await _rows(conn, FILES, [project_id])
    assets = await _rows(
        conn,
        "SELECT a.id, a.name, a.kind, a.warranty_until,"
        " EXISTS (SELECT 1 FROM passport.files f WHERE f.asset_id = a.id AND f.status = 'ready' AND f.category = 'manual') AS manual,"
        " EXISTS (SELECT 1 FROM passport.files f WHERE f.asset_id = a.id AND f.status = 'ready' AND f.category = 'warranty') AS warranty,"
        " EXISTS (SELECT 1 FROM passport.revisions r WHERE r.asset_id = a.id) AS revision"
        " FROM passport.assets a WHERE a.project_id = %s AND a.record_status = 'active' ORDER BY a.location NULLS LAST, a.name",
        [project_id],
    )
    n = await (
        await conn.execute(
            "SELECT (SELECT count(*) FROM quality.inspections WHERE project_id = %(p)s AND status = 'completed')::int AS inspections,"
            " (SELECT count(*) FROM quality.inspections WHERE project_id = %(p)s AND status = 'draft')::int AS drafts,"
            " (SELECT count(*) FROM quality.issues WHERE project_id = %(p)s AND status IN ('open', 'resolved'))::int AS issues,"
            " (SELECT count(*) FROM changes.change_orders WHERE project_id = %(p)s AND status = 'approved')::int AS changes,"
            " EXISTS (SELECT 1 FROM passport.passports WHERE project_id = %(p)s) AS passport",
            {"p": project_id},
        )
    ).fetchone()
    gaps = []
    for a in assets:
        if a["kind"] == "hidden":  # miesto so zakrytými rozvodmi nemá návod ani revíziu
            continue
        # Záručný list sa pýta iba tam, kde je zadaná záruka.
        checks = (("manual", a["manual"]), ("warranty", a["warranty"] or a["warranty_until"] is None), ("revision", a["revision"]))
        if missing := [k for k, ok in checks if not ok]:
            gaps.append(AssetGap(id=a["id"], name=a["name"], missing=missing))
    groups = {c: [d["size_bytes"] for d in docs if d["category"] == c] for c in FOLDER}
    public = [f["size_bytes"] for f in files if f["is_public"]]
    internal = [f["size_bytes"] for f in files if not f["is_public"]]
    return Handover(
        has_passport=n["passport"],
        assets=len(assets),
        public_files=len(public),
        public_size=sum(public),
        internal_files=len(internal),
        internal_size=sum(internal),
        documents=[DocGroup(category=c, files=len(s), size_bytes=sum(s)) for c, s in groups.items()],
        inspections=n["inspections"],
        changes=n["changes"],
        draft_inspections=n["drafts"],
        open_issues=n["issues"],
        gaps=gaps,
        max_bytes=MAX_TOTAL,
    )


def _slug(row: dict) -> str:
    return safe_name(" - ".join(x for x in (row["location"], row["asset"]) if x))


@router.get("/projects/{project_id}/handover.zip", summary="Odovzdávacia dokumentácia v jednom ZIP", response_class=Response)
async def package(
    project_id: UUID,
    category: Annotated[list[Category], Query(max_length=10)] = [],  # noqa: B006 – FastAPI hodnotu kopíruje
    internal_files: bool = False,
    inspections: bool = True,
    changes: bool = False,
    conn: AsyncConnection = Depends(user_db, scope="function"),  # databáza sa uvoľní pred odosielaním súborov
) -> Response:
    org_id = await _guard(conn, project_id)
    h = await _head(conn, project_id)
    docs = await _rows(conn, DOCS, [project_id, category]) if category else []
    files = [f for f in await _rows(conn, FILES, [project_id]) if f["is_public"] or internal_files]
    ins = await _rows(conn, INSPECTIONS, [project_id]) if inspections else []
    cos = await _rows(conn, CHANGES, [project_id]) if changes else []
    if sum(x["size_bytes"] for x in [*docs, *files]) > MAX_TOTAL:
        raise HTTPException(413, "Vybrané súbory majú spolu viac ako 400 MB. Stiahnite dokumentáciu po častiach.")
    if len(ins) + len(cos) > MAX_PDF:
        raise HTTPException(413, "Protokolov a zmenových listov je príliš veľa naraz. Stiahnite ich zvlášť.")
    if (docs or files) and not get_settings().s3_bucket:
        raise HTTPException(503, "Úložisko dokumentov nie je nastavené. Kontaktujte administrátora.")
    entries: list[Entry] = []

    passport = await (
        await conn.execute(
            "SELECT building_name, address, handover_date, intro, contact_name, contact_phone, contact_email FROM passport.passports"
            " WHERE project_id = %s",
            [project_id],
        )
    ).fetchone()
    assets = await _rows(
        conn,
        "SELECT id, kind, name, location, manufacturer, model, serial_number, installed_on, warranty_until, warranty_note, instructions,"
        " passport.next_due(id) AS next_due FROM passport.assets WHERE project_id = %s AND record_status = 'active'"
        " ORDER BY location NULLS LAST, name",
        [project_id],
    )
    if assets:
        revs = await _rows(
            conn,
            "SELECT a.name, a.location, r.title, r.performed_on, r.performed_by, r.result, r.next_due, r.note FROM passport.revisions r"
            " JOIN passport.assets a ON a.id = r.asset_id AND a.record_status = 'active' WHERE r.project_id = %s"
            " ORDER BY a.name, r.performed_on DESC",
            [project_id],
        )
        cols = ("location", "name", "manufacturer", "model", "serial_number", "installed_on", "warranty_until", "warranty_note", "next_due")
        sheets = [
            (
                "Zariadenia",
                f"{h['org']}: zariadenia, {h['project']}",
                ["Umiestnenie", "Názov", "Výrobca", "Typ", "Výrobné číslo", "Inštalované", "Záruka do", "Podmienky záruky"]
                + ["Najbližšia revízia", "Druh", "Pokyny"],
                [[*(a[c] for c in cols), KIND[a["kind"]], a["instructions"]] for a in assets],
            ),
            (
                "Revízie",
                f"{h['org']}: revízie a servis, {h['project']}",
                ["Zariadenie", "Umiestnenie", "Úkon", "Dňa", "Vykonal", "Výsledok", "Ďalší termín", "Poznámka"],
                [
                    [
                        r["name"],
                        r["location"],
                        r["title"],
                        r["performed_on"],
                        r["performed_by"],
                        RESULT[r["result"]],
                        r["next_due"],
                        r["note"],
                    ]
                    for r in revs
                ],
            ),
        ]
        entries.append(Entry("1 Pas budovy/zariadenia a revizie.xlsx", await run_in_threadpool(workbook, sheets)))
    entries += [
        Entry(f"1 Pas budovy/{_slug(f)}/{FILE_FOLDER[f['category']]}/{safe_name(f['file_name'])}", key=f["key"]) for f in files if f["key"]
    ]
    for d in docs:
        ext = d["file_name"].rpartition(".")[2] if "." in d["file_name"] else ""
        title = d["title"].removesuffix(f".{ext}") if ext else d["title"]
        name = safe_name(f"{safe_name(title, 80)}.{ext}" if ext else title)
        entries.append(Entry(f"2 Dokumenty/{FOLDER[d['category']]}/{name}", key=d["storage_key"]))
    for r in ins:
        i = await _inspection(conn, r["id"])
        body = await run_in_threadpool(build_inspection_pdf, i, h["org"], h["project"], h["logo"])
        entries.append(Entry(f"3 Protokoly z kontrol/{i.inspection_date} {safe_name(i.title, 60)}.pdf", body))
    for r in cos:
        c = await _change(conn, r["id"])
        consent = await (await conn.execute("SELECT * FROM outbound.change_consent(%s)", [c.id])).fetchone()
        body = await run_in_threadpool(build_change_pdf, c, h["org"], h["project"], h["client_name"], h["logo"], consent)
        entries.append(Entry(f"4 Zmenove listy/{c.code} {safe_name(c.title, 60)}.pdf", body))
    if not entries:
        raise HTTPException(422, "Vo výbere nie je žiadny súbor. Označte dokumenty alebo doplňte pas budovy.")

    entries = unique(entries)
    now = datetime.now(TZ)
    text = [f"Odovzdávacia dokumentácia: {h['project']}", f"Zhotoviteľ: {h['org']}", f"Pripravené: {now:%d.%m.%Y %H:%M}"]
    if passport:
        text += ["", f"Budova: {passport['building_name']}", *([f"Adresa: {passport['address']}"] if passport["address"] else [])]
        if passport["handover_date"]:
            text.append(f"Odovzdanie: {passport['handover_date']:%d.%m.%Y}")
        contact = ", ".join(x for x in (passport["contact_name"], passport["contact_phone"], passport["contact_email"]) if x)
        text += [f"Kontakt pre poruchy a reklamácie: {contact}"] if contact else []
        text += ["", passport["intro"]] if passport["intro"] else []
    text += ["", f"Obsah ({len(entries)}):", *(e.path for e in entries)]
    entries.insert(0, Entry("OBSAH.txt", ("\ufeff" + "\r\n".join(text)).encode()))
    await _log(conn, org_id, "handover", {"project": str(project_id), "files": len(entries) - 1, "internal": internal_files})
    name = f"odovzdanie-{safe_name(h['project_number'], 40).replace(' ', '-')}-{date.today()}.zip"
    return StreamingResponse(
        stream_zip(entries, storage.iter_object, now.replace(tzinfo=None)),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Accel-Buffering": "no"},
    )
