"""Zmenové listy (dodatky k zmluve) a nastaviteľné schvaľovacie postupy.

Stav, číslovanie, kroky schvaľovania a súčty menia iba databázové funkcie (SECURITY DEFINER);
RLS určuje, kto čo vidí. Pôvodná hodnota zmluvy stavby sa nemení – aktuálna hodnota = pôvodná + schválené zmeny."""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from ..deps import user_db
from ..schemas import StrictModel
from ..sqlutil import versioned_update
from .procurement import _perm, _project
from .workforce import _has, _org_member

router = APIRouter(tags=["Zmenové listy a schvaľovanie"])

Reason = Literal["client_request", "design_change", "unforeseen_conditions", "contractor_error", "legislation", "other"]
CoStatus = Literal["draft", "submitted", "approved", "cancelled"]
BUDGET_CODE = r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$"


# ------------------------------------------------------------------ schémy
class LineIn(StrictModel):
    description: str = Field(min_length=1, max_length=500)
    unit: str = Field(min_length=1, max_length=20)
    quantity: Decimal = Field(max_digits=14, decimal_places=4)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    unit_cost: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=4)   # odhad vlastného nákladu (interný)
    budget_code: str | None = Field(None, pattern=BUDGET_CODE)
    position: int | None = Field(None, ge=0)


class LineUpdate(StrictModel):
    version: int
    description: str | None = Field(None, min_length=1, max_length=500)
    unit: str | None = Field(None, min_length=1, max_length=20)
    quantity: Decimal | None = Field(None, max_digits=14, decimal_places=4)
    unit_price: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=4)
    unit_cost: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=4)
    budget_code: str | None = Field(None, pattern=BUDGET_CODE)
    position: int | None = Field(None, ge=0)


class ChangeIn(StrictModel):
    title: str = Field(min_length=2, max_length=200)
    reason: Reason = "client_request"
    description: str | None = Field(None, max_length=4000)
    client_reference: str | None = Field(None, max_length=100)
    days_extension: int = Field(0, ge=-3650, le=3650)
    lines: list[LineIn] = Field(default_factory=list, max_length=200)


class ChangeUpdate(StrictModel):
    version: int
    title: str | None = Field(None, min_length=2, max_length=200)
    reason: Reason | None = None
    description: str | None = Field(None, max_length=4000)
    client_reference: str | None = Field(None, max_length=100)
    days_extension: int | None = Field(None, ge=-3650, le=3650)


class VersionIn(StrictModel):
    version: int


class DecisionIn(StrictModel):
    version: int
    approve: bool
    comment: str | None = Field(None, max_length=500)


class CancelIn(StrictModel):
    version: int
    reason: str = Field(min_length=3, max_length=500)


class Line(BaseModel):
    id: UUID
    position: int
    description: str
    unit: str
    quantity: Decimal
    unit_price: Decimal
    net_amount: Decimal
    unit_cost: Decimal | None = None         # iba s oprávnením na ekonomiku stavby
    cost_amount: Decimal | None = None
    budget_code: str | None
    version: int


class Step(BaseModel):
    id: UUID
    round: int
    position: int
    label: str
    role_code: str | None
    status: str
    decided_by_name: str | None
    decided_at: datetime | None
    comment: str | None


class ChangeSummary(BaseModel):
    id: UUID
    project_id: UUID
    number: int
    code: str
    title: str
    reason: Reason
    status: CoStatus
    currency: str
    total_net: Decimal
    days_extension: int
    client_reference: str | None
    submitted_at: datetime | None
    approved_at: datetime | None
    current_step: str | None
    version: int


class ChangeDetail(ChangeSummary):
    description: str | None
    rejection_reason: str | None
    cancel_reason: str | None
    workflow_name: str | None
    submitted_by_name: str | None
    created_by_name: str | None
    created_at: datetime
    lines: list[Line]
    steps: list[Step]
    can_write: bool
    can_decide: bool


class ProjectChangeSummary(BaseModel):
    contract_value: Decimal | None
    approved_net: Decimal
    pending_net: Decimal
    approved_count: int
    pending_count: int
    draft_count: int
    approved_days: int
    current_value: Decimal | None
    original_end: date | None
    revised_end: date | None
    currency: str
    approved_cost: Decimal | None = None
    approved_lines_without_cost: int = 0


class ProjectChanges(BaseModel):
    summary: ProjectChangeSummary
    items: list[ChangeSummary]
    can_write: bool


class PendingApproval(BaseModel):
    step_id: UUID
    entity_type: str
    entity_id: UUID
    project_id: UUID
    project_number: str
    project_name: str
    number: int
    code: str
    title: str
    total_net: Decimal
    currency: str
    days_extension: int
    step_label: str
    step_position: int
    steps_total: int
    submitted_at: datetime | None
    submitted_by_name: str | None
    version: int


class WorkflowStepIn(StrictModel):
    role_code: str = Field(pattern=r"^[a-z_]{2,50}$")
    label: str | None = Field(None, max_length=100)


class WorkflowIn(StrictModel):
    name: str = Field(min_length=2, max_length=100)
    min_amount: Decimal = Field(Decimal(0), ge=0, le=1_000_000_000, max_digits=14, decimal_places=2)
    steps: list[WorkflowStepIn] = Field(min_length=1, max_length=10)
    version: int | None = None


class ActiveIn(StrictModel):
    is_active: bool


class WorkflowStep(BaseModel):
    position: int
    role_code: str
    label: str


class Workflow(BaseModel):
    id: UUID
    entity_type: str
    name: str
    min_amount: Decimal
    is_active: bool
    version: int
    steps: list[WorkflowStep]


class RoleOption(BaseModel):
    code: str
    name: str


class Workflows(BaseModel):
    workflows: list[Workflow]
    roles: list[RoleOption]
    can_manage: bool


# ------------------------------------------------------------------ pomocné
def _code(number: int) -> str:
    return f"ZL-{number:02d}"


CURRENT_STEP = ("(SELECT s.label FROM workflow.steps s WHERE s.entity_id = c.id AND s.round = c.round AND s.status = 'pending'"
                " LIMIT 1) AS current_step")
SUMMARY_COLS = ("c.id, c.project_id, c.number, c.title, c.reason, c.status, c.currency, c.total_net, c.days_extension,"
                f" c.client_reference, c.submitted_at, c.approved_at, {CURRENT_STEP}, c.version")


async def _change(conn: AsyncConnection, co_id: UUID) -> ChangeDetail:
    row = await (await conn.execute(
        f"SELECT {SUMMARY_COLS}, c.description, c.rejection_reason, c.cancel_reason, c.workflow_name, c.created_at,"
        " core.colleague_name(c.organization_id, c.submitted_by) AS submitted_by_name,"
        " core.colleague_name(c.organization_id, c.created_by) AS created_by_name,"
        " core.has_project_permission(c.project_id, 'change.write') AS can_write,"
        " coalesce((SELECT workflow.can_decide(s.id) FROM workflow.steps s WHERE s.entity_id = c.id AND s.round = c.round"
        "           AND s.status = 'pending' LIMIT 1), false) AS can_decide"
        " FROM changes.change_orders c WHERE c.id = %s", [co_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Zmenový list neexistuje alebo k nemu nemáte prístup.")
    lines = await (await conn.execute(
        "SELECT l.id, l.position, l.description, l.unit, l.quantity, l.unit_price, l.net_amount, l.budget_code, l.version,"
        " CASE WHEN core.has_project_permission(c.project_id, 'controlling.read') THEN l.unit_cost END AS unit_cost,"
        " CASE WHEN core.has_project_permission(c.project_id, 'controlling.read') THEN l.cost_amount END AS cost_amount"
        " FROM changes.change_order_lines l JOIN changes.change_orders c ON c.id = l.change_order_id"
        " WHERE l.change_order_id = %s ORDER BY l.position, l.created_at", [co_id])).fetchall()
    steps = await (await conn.execute(
        "SELECT s.id, s.round, s.position, s.label, s.role_code, s.status::text AS status, s.decided_at, s.comment,"
        " CASE WHEN s.decided_by IS NOT NULL THEN core.colleague_name(s.organization_id, s.decided_by) END AS decided_by_name"
        " FROM workflow.steps s WHERE s.entity_type = 'change_order' AND s.entity_id = %s ORDER BY s.round DESC, s.position",
        [co_id])).fetchall()
    return ChangeDetail(**row, code=_code(row["number"]), lines=[Line(**r) for r in lines], steps=[Step(**s) for s in steps])


async def _insert_line(conn: AsyncConnection, co_id: UUID, org_id: UUID, ln: LineIn, position: int) -> None:
    if ln.quantity == 0:
        raise HTTPException(422, "Množstvo nesmie byť nulové. Menej práce zadajte záporným množstvom.")
    await conn.execute(
        "INSERT INTO changes.change_order_lines (organization_id, change_order_id, position, description, unit, quantity, unit_price,"
        " unit_cost, budget_code) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [org_id, co_id, ln.position if ln.position is not None else position, ln.description, ln.unit, ln.quantity,
         ln.unit_price, ln.unit_cost, ln.budget_code])


async def _line_owner(conn: AsyncConnection, line_id: UUID) -> UUID:
    row = await (await conn.execute("SELECT change_order_id FROM changes.change_order_lines WHERE id = %s", [line_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Položka neexistuje alebo k nej nemáte prístup.")
    return row["change_order_id"]


# ------------------------------------------------------------------ zmenové listy
@router.get("/projects/{project_id}/changes", response_model=ProjectChanges, summary="Zmenové listy stavby a súhrn zmien zmluvy")
async def project_changes(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ProjectChanges:
    await _project(conn, project_id)
    s = await (await conn.execute("SELECT * FROM changes.project_summary(%s)", [project_id])).fetchone()
    if s is None:
        raise HTTPException(403, "Na zmenové listy tejto stavby nemáte oprávnenie.")
    rows = await (await conn.execute(
        f"SELECT {SUMMARY_COLS} FROM changes.change_orders c WHERE c.project_id = %s ORDER BY c.number DESC", [project_id])).fetchall()
    return ProjectChanges(summary=ProjectChangeSummary(**s), items=[ChangeSummary(**r, code=_code(r["number"])) for r in rows],
                          can_write=await _perm(conn, project_id, "change.write"))


@router.post("/projects/{project_id}/changes", response_model=ChangeDetail, status_code=201, summary="Nový zmenový list (návrh)")
async def create_change(project_id: UUID, body: ChangeIn, conn: AsyncConnection = Depends(user_db)) -> ChangeDetail:
    proj = await _project(conn, project_id)
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO changes.change_orders (id, organization_id, project_id, title, reason, description, client_reference, days_extension)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, proj["organization_id"], project_id, body.title, body.reason, body.description, body.client_reference,
         body.days_extension])
    for i, ln in enumerate(body.lines):
        await _insert_line(conn, new_id, proj["organization_id"], ln, (i + 1) * 10)
    return await _change(conn, new_id)


@router.get("/change-orders/{co_id}", response_model=ChangeDetail, summary="Detail zmenového listu")
async def get_change(co_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ChangeDetail:
    return await _change(conn, co_id)


@router.patch("/change-orders/{co_id}", response_model=ChangeDetail, summary="Upraviť návrh zmenového listu")
async def update_change(co_id: UUID, body: ChangeUpdate, conn: AsyncConnection = Depends(user_db)) -> ChangeDetail:
    await _change(conn, co_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("title", "reason", "days_extension"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Názov, dôvod a zmena termínu sú povinné.")
    await versioned_update(conn, ("changes", "change_orders"), co_id, body.version, changes,
                           {"title", "reason", "description", "client_reference", "days_extension"})
    return await _change(conn, co_id)


@router.delete("/change-orders/{co_id}", status_code=204, summary="Zmazať neodoslaný návrh")
async def delete_change(co_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _change(conn, co_id)
    cur = await conn.execute("DELETE FROM changes.change_orders WHERE id = %s", [co_id])
    if cur.rowcount == 0:
        raise HTTPException(403, "Na zmazanie tohto zmenového listu nemáte oprávnenie.")
    return Response(status_code=204)


@router.post("/change-orders/{co_id}/lines", response_model=ChangeDetail, status_code=201, summary="Pridať položku")
async def add_line(co_id: UUID, body: LineIn, conn: AsyncConnection = Depends(user_db)) -> ChangeDetail:
    co = await _change(conn, co_id)
    org = await (await conn.execute("SELECT organization_id FROM changes.change_orders WHERE id = %s", [co_id])).fetchone()
    await _insert_line(conn, co_id, org["organization_id"], body, max((ln.position for ln in co.lines), default=0) + 10)
    return await _change(conn, co_id)


@router.patch("/change-order-lines/{line_id}", response_model=ChangeDetail, summary="Upraviť položku")
async def update_line(line_id: UUID, body: LineUpdate, conn: AsyncConnection = Depends(user_db)) -> ChangeDetail:
    co_id = await _line_owner(conn, line_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for required in ("description", "unit", "quantity", "unit_price", "position"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, "Popis, jednotka, množstvo a cena sú povinné.")
    if changes.get("quantity") == 0:
        raise HTTPException(422, "Množstvo nesmie byť nulové. Menej práce zadajte záporným množstvom.")
    await versioned_update(conn, ("changes", "change_order_lines"), line_id, body.version, changes,
                           {"description", "unit", "quantity", "unit_price", "unit_cost", "budget_code", "position"})
    return await _change(conn, co_id)


@router.delete("/change-order-lines/{line_id}", response_model=ChangeDetail, summary="Zmazať položku")
async def delete_line(line_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ChangeDetail:
    co_id = await _line_owner(conn, line_id)
    cur = await conn.execute("DELETE FROM changes.change_order_lines WHERE id = %s", [line_id])
    if cur.rowcount == 0:
        raise HTTPException(403, "Na úpravu tohto zmenového listu nemáte oprávnenie.")
    return await _change(conn, co_id)


@router.post("/change-orders/{co_id}/submit", response_model=ChangeDetail, summary="Odoslať na schválenie")
async def submit(co_id: UUID, body: VersionIn, conn: AsyncConnection = Depends(user_db)) -> ChangeDetail:
    await conn.execute("SELECT changes.submit(%s, %s)", [co_id, body.version])
    return await _change(conn, co_id)


@router.post("/change-orders/{co_id}/decide", response_model=ChangeDetail, summary="Schváliť alebo zamietnuť aktuálny krok")
async def decide(co_id: UUID, body: DecisionIn, conn: AsyncConnection = Depends(user_db)) -> ChangeDetail:
    await conn.execute("SELECT changes.decide(%s, %s, %s, %s)", [co_id, body.approve, body.comment, body.version])
    return await _change(conn, co_id)


@router.post("/change-orders/{co_id}/cancel", response_model=ChangeDetail, summary="Stornovať zmenový list (pred schválením)")
async def cancel(co_id: UUID, body: CancelIn, conn: AsyncConnection = Depends(user_db)) -> ChangeDetail:
    await conn.execute("SELECT changes.cancel(%s, %s, %s)", [co_id, body.reason, body.version])
    return await _change(conn, co_id)


# ------------------------------------------------------------------ moje schvaľovania
@router.get("/organizations/{org_id}/approvals", response_model=list[PendingApproval], summary="Čaká na moje schválenie")
async def my_approvals(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> list[PendingApproval]:
    await _org_member(conn, org_id)
    rows = await (await conn.execute("SELECT * FROM workflow.my_pending(%s)", [org_id])).fetchall()
    return [PendingApproval(**r, code=_code(r["number"])) for r in rows]


# ------------------------------------------------------------------ nastavenie postupov
async def _workflows(conn: AsyncConnection, org_id: UUID) -> Workflows:
    rows = await (await conn.execute(
        "SELECT w.id, w.entity_type, w.name, w.min_amount, w.is_active, w.version,"
        " coalesce((SELECT jsonb_agg(jsonb_build_object('position', s.position, 'role_code', s.role_code, 'label', s.label)"
        "                            ORDER BY s.position) FROM workflow.workflow_steps s WHERE s.workflow_id = w.id), '[]') AS steps"
        " FROM workflow.workflows w WHERE w.organization_id = %s ORDER BY w.is_active DESC, w.min_amount", [org_id])).fetchall()
    roles = await (await conn.execute(
        "SELECT code, name FROM core.roles WHERE (organization_id IS NULL OR organization_id = %s)"
        " AND code NOT IN ('subcontractor', 'employee')"
        " ORDER BY organization_id NULLS FIRST, name", [org_id])).fetchall()
    return Workflows(workflows=[Workflow(**r) for r in rows], roles=[RoleOption(**r) for r in roles],
                     can_manage=await _has(conn, org_id, "workflow.manage"))


@router.get("/organizations/{org_id}/workflows", response_model=Workflows, summary="Schvaľovacie postupy firmy")
async def list_workflows(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Workflows:
    await _org_member(conn, org_id)
    return await _workflows(conn, org_id)


@router.post("/organizations/{org_id}/workflows", response_model=Workflows, status_code=201, summary="Nový schvaľovací postup")
async def create_workflow(org_id: UUID, body: WorkflowIn, conn: AsyncConnection = Depends(user_db)) -> Workflows:
    await _org_member(conn, org_id)
    await conn.execute("SELECT workflow.save_workflow(%s, NULL, 'change_order', %s, %s, %s, NULL)",
                       [org_id, body.name, body.min_amount, Jsonb([s.model_dump() for s in body.steps])])
    return await _workflows(conn, org_id)


@router.put("/workflows/{workflow_id}", response_model=Workflows, summary="Upraviť schvaľovací postup")
async def update_workflow(workflow_id: UUID, body: WorkflowIn, conn: AsyncConnection = Depends(user_db)) -> Workflows:
    row = await (await conn.execute("SELECT organization_id FROM workflow.workflows WHERE id = %s", [workflow_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Postup neexistuje alebo k nemu nemáte prístup.")
    await conn.execute("SELECT workflow.save_workflow(%s, %s, 'change_order', %s, %s, %s, %s)",
                       [row["organization_id"], workflow_id, body.name, body.min_amount,
                        Jsonb([s.model_dump() for s in body.steps]), body.version])
    return await _workflows(conn, row["organization_id"])


@router.post("/workflows/{workflow_id}/active", response_model=Workflows, summary="Zapnúť alebo vypnúť postup")
async def set_active(workflow_id: UUID, body: ActiveIn, conn: AsyncConnection = Depends(user_db)) -> Workflows:
    row = await (await conn.execute("SELECT organization_id FROM workflow.workflows WHERE id = %s", [workflow_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Postup neexistuje alebo k nemu nemáte prístup.")
    await conn.execute("SELECT workflow.set_active(%s, %s)", [workflow_id, body.is_active])
    return await _workflows(conn, row["organization_id"])
