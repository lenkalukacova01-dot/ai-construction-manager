"""Portál subdodávateľa: správa v aplikácii a verejný pohľad cez odkaz.

Jeden odkaz patrí jednej firme na jednej stavbe. Čo smie zobraziť, rozhodujú funkcie portal.supplier_view a portal.supplier_file."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from fastapi.concurrency import run_in_threadpool
from psycopg import AsyncConnection
from pydantic import BaseModel, Field, model_validator

from .. import storage
from ..deps import anon_db, user_db
from ..schemas import StrictModel
from .passport import _public_image
from .portal import TOKEN, NewLink, PublicActivity, PublicDoc, _guard, _rows

router = APIRouter(tags=["Portál subdodávateľa"])
HIDDEN = "('invoice', 'correspondence', 'contract')"


class SupplierChoice(BaseModel):
    id: UUID
    name: str
    trades: str | None
    links: int  # platné odkazy na tejto stavbe
    open_issues: int
    orders: int


class SupplierDocument(BaseModel):
    id: UUID
    title: str
    category: str
    version_no: int


class SupplierActivity(BaseModel):
    id: UUID
    name: str
    start_date: date
    end_date: date


class SupplierLink(BaseModel):
    id: UUID
    label: str
    show_orders: bool
    expires_at: datetime
    active: bool
    access_count: int
    last_accessed_at: datetime | None


class SupplierAnswer(BaseModel):
    id: UUID
    subject_type: Literal["purchase_order", "quality_issue"]
    subject_id: UUID
    title: str
    response: Literal["confirmed", "other_date", "done"]
    response_date: date | None
    name: str
    note: str | None
    created_at: datetime


class SupplierPortal(BaseModel):
    suppliers: list[SupplierChoice]
    supplier_id: UUID | None
    documents: list[SupplierDocument]
    activities: list[SupplierActivity]
    more_documents: list[SupplierDocument]
    more_activities: list[SupplierActivity]
    links: list[SupplierLink]
    answers: list[SupplierAnswer]
    can_show_orders: bool


class ItemIn(StrictModel):
    document_id: UUID | None = None
    activity_id: UUID | None = None

    @model_validator(mode="after")
    def _one(self):
        if (self.document_id is None) == (self.activity_id is None):
            raise ValueError("Vyberte dokument alebo činnosť.")
        return self


class SupplierLinkIn(StrictModel):
    label: str = Field(min_length=2, max_length=120)
    show_orders: bool = False
    valid_days: int = Field(180, ge=1, le=730)


@router.get("/projects/{project_id}/supplier-portal", response_model=SupplierPortal, summary="Portál subdodávateľa: firmy, obsah a odkazy")
async def get_supplier_portal(
    project_id: UUID, supplier_id: UUID | None = Query(None), conn: AsyncConnection = Depends(user_db)
) -> SupplierPortal:
    await _guard(conn, project_id)
    may = await (await conn.execute("SELECT core.has_project_permission(%s, 'purchase.read') AS ok", [project_id])).fetchone()
    suppliers = await _rows(
        conn,
        "SELECT * FROM (SELECT s.id, s.name, s.trades, s.is_active,"
        " (SELECT count(*)::int FROM portal.links l WHERE l.supplier_id = s.id AND l.project_id = p.id AND l.revoked_at IS NULL"
        "   AND l.expires_at > now()) AS links,"
        " (SELECT count(*)::int FROM quality.issues i WHERE i.responsible_supplier_id = s.id AND i.project_id = p.id AND i.status = 'open')"
        "   AS open_issues,"
        " (SELECT count(*)::int FROM procurement.purchase_orders o WHERE o.supplier_id = s.id AND o.project_id = p.id"
        "   AND o.status IN ('approved', 'partially_received', 'received')) AS orders"
        " FROM projects.projects p JOIN procurement.suppliers s ON s.organization_id = p.organization_id WHERE p.id = %s) x"
        " WHERE is_active OR links > 0 ORDER BY links + open_issues + orders = 0, name LIMIT 500",
        [project_id],
    )
    empty = SupplierPortal(
        suppliers=[SupplierChoice(**{k: v for k, v in r.items() if k != "is_active"}) for r in suppliers],
        supplier_id=None,
        documents=[],
        activities=[],
        more_documents=[],
        more_activities=[],
        links=[],
        answers=[],
        can_show_orders=bool(may["ok"]),
    )
    if supplier_id is None:
        return empty
    if not await _rows(
        conn,
        "SELECT 1 FROM procurement.suppliers s JOIN projects.projects p ON p.organization_id = s.organization_id"
        " WHERE s.id = %s AND p.id = %s",
        [supplier_id, project_id],
    ):
        raise HTTPException(404, "Dodávateľ neexistuje alebo k nemu nemáte prístup.")
    p = [project_id, supplier_id]
    doc = "d.title, d.category::text AS category, d.current_version_no AS version_no"
    act = "a.name, a.start_date, a.end_date"
    docs = await _rows(
        conn,
        f"SELECT x.id, {doc} FROM portal.supplier_items x JOIN documents.documents d ON d.id = x.document_id WHERE x.project_id = %s"
        f" AND x.supplier_id = %s AND d.record_status = 'active' AND d.category NOT IN {HIDDEN} ORDER BY d.category, d.title",
        p,
    )
    acts = await _rows(
        conn,
        f"SELECT x.id, {act} FROM portal.supplier_items x JOIN schedule.activities a ON a.id = x.activity_id WHERE x.project_id = %s"
        " AND x.supplier_id = %s ORDER BY a.start_date, a.name",
        p,
    )
    more_docs = await _rows(
        conn,
        f"SELECT d.id, {doc} FROM documents.documents d WHERE d.project_id = %s AND d.record_status = 'active' AND d.current_version_no"
        f" IS NOT NULL AND d.category NOT IN {HIDDEN} AND NOT EXISTS (SELECT 1 FROM portal.supplier_items x WHERE x.document_id = d.id"
        " AND x.supplier_id = %s) ORDER BY d.category <> 'drawing', d.title LIMIT 500",
        p,
    )
    more_acts = await _rows(
        conn,
        f"SELECT a.id, {act} FROM schedule.activities a WHERE a.project_id = %s AND a.status NOT IN ('done', 'approved') AND NOT EXISTS"
        " (SELECT 1 FROM portal.supplier_items x WHERE x.activity_id = a.id AND x.supplier_id = %s) ORDER BY a.start_date, a.name"
        " LIMIT 500",
        p,
    )
    links = await _rows(
        conn,
        "SELECT id, label, show_orders, expires_at, revoked_at IS NULL AND expires_at > now() AS active, access_count, last_accessed_at"
        " FROM portal.links WHERE project_id = %s AND supplier_id = %s ORDER BY created_at DESC LIMIT 50",
        p,
    )
    answers = await _rows(
        conn,
        "SELECT a.id, a.subject_type, a.subject_id, coalesce(o.number || ' ' || o.title, i.title) AS title, a.response, a.response_date,"
        " a.name, a.note, a.created_at FROM portal.supplier_answers a"
        " LEFT JOIN procurement.purchase_orders o ON a.subject_type = 'purchase_order' AND o.id = a.subject_id"
        " LEFT JOIN quality.issues i ON a.subject_type = 'quality_issue' AND i.id = a.subject_id"
        " WHERE a.project_id = %s AND a.supplier_id = %s AND (o.id IS NOT NULL OR i.id IS NOT NULL) ORDER BY a.created_at DESC LIMIT 30",
        p,
    )
    return empty.model_copy(
        update={
            "supplier_id": supplier_id,
            "documents": [SupplierDocument(**r) for r in docs],
            "activities": [SupplierActivity(**r) for r in acts],
            "more_documents": [SupplierDocument(**r) for r in more_docs],
            "more_activities": [SupplierActivity(**r) for r in more_acts],
            "links": [SupplierLink(**r) for r in links],
            "answers": [SupplierAnswer(**r) for r in answers],
        }
    )


@router.post("/projects/{project_id}/supplier-portal/{supplier_id}/items", status_code=204, summary="Pridať dokument alebo činnosť")
async def add_item(project_id: UUID, supplier_id: UUID, body: ItemIn, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("SELECT portal.add_supplier_item(%s, %s, %s, %s)", [project_id, supplier_id, body.document_id, body.activity_id])
    return Response(status_code=204)


@router.delete("/supplier-portal-items/{item_id}", status_code=204, summary="Odobrať dokument alebo činnosť")
async def remove_item(item_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await conn.execute("SELECT portal.remove_supplier_item(%s)", [item_id])
    return Response(status_code=204)


@router.post(
    "/projects/{project_id}/supplier-portal/{supplier_id}/links", response_model=NewLink, status_code=201, summary="Nový odkaz pre firmu"
)
async def create_link(project_id: UUID, supplier_id: UUID, body: SupplierLinkIn, conn: AsyncConnection = Depends(user_db)) -> NewLink:
    row = await (
        await conn.execute(
            "SELECT * FROM portal.create_supplier_link(%s, %s, %s, %s, %s)",
            [project_id, supplier_id, body.label, body.show_orders, body.valid_days],
        )
    ).fetchone()
    return NewLink(id=row["link_id"], token=row["token"])


# ------------------------------------------------------------ verejný pohľad (bez prihlásenia)
class LastAnswer(BaseModel):
    response: str
    response_date: date | None
    name: str
    note: str | None
    created_at: datetime


class PublicIssue(BaseModel):
    id: UUID
    title: str
    description: str | None
    location: str | None
    severity: str
    corrective_action: str | None
    due_date: date | None
    status: Literal["open", "resolved"]
    reopen_reason: str | None
    answer: LastAnswer | None
    photos: list[UUID]


class PublicOrderLine(BaseModel):
    description: str
    unit: str
    quantity: Decimal
    net_amount: Decimal


class PublicOrder(BaseModel):
    id: UUID
    number: str
    title: str
    status: str
    delivery_date: date | None
    delivery_address: str | None
    total_net: Decimal
    currency: str
    can_respond: bool
    answer: LastAnswer | None
    lines: list[PublicOrderLine]


class PublicSupplierPortal(BaseModel):
    organization: str
    name: str
    address: str | None
    supplier: str
    contact_name: str | None
    contact_phone: str | None
    contact_email: str | None
    show_orders: bool
    expires_at: datetime
    issues: list[PublicIssue]
    activities: list[PublicActivity]
    documents: list[PublicDoc]
    orders: list[PublicOrder]


class AnswerIn(StrictModel):
    response: Literal["done", "other_date"]
    due: date | None = None
    name: str = Field(min_length=2, max_length=120)
    note: str | None = Field(None, max_length=1000)


@router.get("/public/supplier-portals/{token}", response_model=PublicSupplierPortal, summary="Portál subdodávateľa cez odkaz")
async def public_portal(token: str = TOKEN, conn: AsyncConnection = Depends(anon_db)) -> PublicSupplierPortal:
    row = await (await conn.execute("SELECT portal.supplier_view(%s) AS j", [token])).fetchone()
    return PublicSupplierPortal(**row["j"])


@router.get("/public/supplier-portals/{token}/files/{item_id}", summary="Zmenšená fotka nedostatku alebo krátkodobý odkaz na dokument")
async def public_file(
    item_id: UUID, token: str = TOKEN, size: str = Query("full", pattern="^(thumb|full)$"), conn: AsyncConnection = Depends(anon_db)
):
    f = await (await conn.execute("SELECT * FROM portal.supplier_file(%s, %s)", [token, item_id])).fetchone()
    if f is None:
        raise HTTPException(404, "Súbor v portáli nie je.")
    storage.ensure_configured()
    if f["kind"] == "document":
        return {"url": storage.presign_download(f["storage_key"], f["file_name"], f["mime_type"])}
    body = await run_in_threadpool(_public_image, f["storage_key"], 480 if size == "thumb" else 1800)
    return Response(body, media_type="image/jpeg")


@router.post("/public/supplier-portals/{token}/{kind}/{subject_id}/answer", status_code=204, summary="Odpoveď subdodávateľa")
async def public_answer(
    subject_id: UUID,
    body: AnswerIn,
    token: str = TOKEN,
    kind: str = Path(pattern="^(purchase_order|quality_issue)$"),
    conn: AsyncConnection = Depends(anon_db),
) -> Response:
    await conn.execute(
        "SELECT portal.supplier_answer(%s, %s, %s, %s, %s, %s, %s)",
        [token, kind, subject_id, body.response, body.due, body.name, body.note],
    )
    return Response(status_code=204)
