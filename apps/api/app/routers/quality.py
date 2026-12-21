"""Kvalita a BOZP: šablóny kontrolných zoznamov, kontroly, nedostatky s overením, školenia BOZP, udalosti BOZP, prílohy.

Stavové prechody (uzavretie kontroly, odstránenie, overenie, zrušenie, uzavretie udalosti) robia funkcie
v databáze (SECURITY DEFINER) a strážne triggre; RLS určuje, kto čo vidí. Osobné údaje k úrazu sa čítajú
iba cez quality.injury_details() (stĺpce nie sú v SELECT grante)."""
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from psycopg import AsyncConnection

from .. import storage
from ..config import get_settings
from ..deps import user_db
from ..schemas_quality import (
    Attachment,
    Attendee,
    CloseIn,
    CompleteResult,
    DownloadLink,
    Incident,
    IncidentDetail,
    IncidentIn,
    IncidentUpdate,
    InspectionDetail,
    InspectionIn,
    InspectionSummary,
    InspectionUpdate,
    Issue,
    IssueDetail,
    IssueIn,
    IssueStatus,
    IssueUpdate,
    Item,
    ItemIn,
    ItemUpdate,
    ProjectQuality,
    ProjectSafety,
    QualityOverview,
    ReasonIn,
    ResolveIn,
    Template,
    TemplateIn,
    TemplateUpdate,
    Training,
    TrainingIn,
    UploadStart,
    UploadTicket,
    VerifyIn,
)
from ..sqlutil import versioned_update
from .workforce import _has, _org_member

router = APIRouter(tags=["Kvalita a BOZP"])

INSPECTION_SELECT = """
SELECT i.id, i.project_id, p.project_number, i.kind, i.title, i.inspection_date, i.location, i.status, i.result,
       (SELECT count(*) FROM quality.inspection_items x WHERE x.inspection_id = i.id)::int AS items_total,
       (SELECT count(*) FROM quality.inspection_items x WHERE x.inspection_id = i.id AND x.result = 'nok')::int AS items_nok,
       core.colleague_name(i.organization_id, i.created_by) AS created_by_name,
       core.colleague_name(i.organization_id, i.completed_by) AS completed_by_name, i.completed_at, i.version,
       i.participants, i.note, i.template_id
FROM quality.inspections i JOIN projects.projects p ON p.id = i.project_id
"""
ISSUE_SELECT = """
SELECT q.id, q.project_id, p.project_number, p.name AS project_name, q.inspection_id, ins.title AS inspection_title, q.category,
       q.title, q.description, q.location, q.severity, q.corrective_action, q.responsible_user_id,
       core.colleague_name(q.organization_id, q.responsible_user_id) AS responsible_name, q.responsible_supplier_id,
       s.name AS responsible_supplier_name, q.due_date,
       (q.status = 'open' AND q.due_date IS NOT NULL AND q.due_date < current_date) AS overdue,
       q.status, q.resolution_note, q.resolved_at, core.colleague_name(q.organization_id, q.resolved_by) AS resolved_by_name,
       q.verified_at, core.colleague_name(q.organization_id, q.verified_by) AS verified_by_name, q.reopen_reason, q.reopen_count,
       q.cancel_reason, core.colleague_name(q.organization_id, q.created_by) AS created_by_name, q.created_at, q.version
FROM quality.issues q
LEFT JOIN projects.projects p ON p.id = q.project_id
LEFT JOIN quality.inspections ins ON ins.id = q.inspection_id
LEFT JOIN procurement.suppliers s ON s.id = q.responsible_supplier_id
"""
ISSUE_ORDER = (" ORDER BY (q.status = 'open') DESC, CASE q.severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2"
               " ELSE 3 END, q.due_date NULLS LAST, q.created_at DESC")
INCIDENT_SELECT = """
SELECT x.id, x.project_id, p.project_number, x.kind, x.occurred_at, x.location, x.description, x.severity, x.immediate_action,
       x.status, x.closing_measure, x.closed_at, core.colleague_name(x.organization_id, x.closed_by) AS closed_by_name,
       core.colleague_name(x.organization_id, x.created_by) AS reported_by_name, x.created_at, x.version
FROM quality.safety_incidents x LEFT JOIN projects.projects p ON p.id = x.project_id
"""
ATTACH_SELECT = """
SELECT a.id, a.file_name, a.mime_type, a.size_bytes, a.uploaded_at, core.colleague_name(a.organization_id, a.created_by) AS author_name
FROM quality.attachments a WHERE a.status = 'ready' AND {} ORDER BY a.created_at
"""


async def _project(conn: AsyncConnection, project_id: UUID) -> dict:
    row = await (await conn.execute("SELECT id, organization_id, status FROM projects.projects WHERE id = %s", [project_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Projekt neexistuje alebo k nemu nemáte prístup.")
    return row


async def _perm(conn: AsyncConnection, project_id: UUID, base: str) -> bool:
    row = await (await conn.execute("SELECT core.has_project_permission(%s, %s) AS ok", [project_id, base])).fetchone()
    return bool(row["ok"])


async def _me(conn: AsyncConnection) -> UUID:
    return (await (await conn.execute("SELECT auth.uid() AS u")).fetchone())["u"]


# ------------------------------------------------------------ šablóny
@router.get("/organizations/{org_id}/quality/templates", response_model=list[Template], summary="Šablóny kontrolných zoznamov")
async def list_templates(org_id: UUID, include_archived: bool = False, conn: AsyncConnection = Depends(user_db)) -> list[Template]:
    await _org_member(conn, org_id)
    rows = await (await conn.execute(
        "SELECT id, name, kind, items, record_status = 'archived' AS archived, version FROM quality.checklist_templates"
        " WHERE organization_id = %s" + ("" if include_archived else " AND record_status = 'active'") + " ORDER BY name",
        [org_id])).fetchall()
    return [Template(**r) for r in rows]


@router.post("/organizations/{org_id}/quality/templates", response_model=Template, status_code=201, summary="Nová šablóna")
async def create_template(org_id: UUID, body: TemplateIn, conn: AsyncConnection = Depends(user_db)) -> Template:
    await _org_member(conn, org_id)
    if not body.items:
        raise HTTPException(422, "Šablóna musí mať aspoň jednu položku.")
    new_id = uuid4()
    await conn.execute("INSERT INTO quality.checklist_templates (id, organization_id, name, kind, items) VALUES (%s, %s, %s, %s, %s)",
                       [new_id, org_id, body.name, body.kind.value, body.items])
    row = await (await conn.execute("SELECT id, name, kind, items, false AS archived, version FROM quality.checklist_templates"
                                    " WHERE id = %s", [new_id])).fetchone()
    return Template(**row)


@router.patch("/quality-templates/{template_id}", response_model=Template, summary="Upraviť alebo archivovať šablónu")
async def update_template(template_id: UUID, body: TemplateUpdate, conn: AsyncConnection = Depends(user_db)) -> Template:
    changes = body.model_dump(exclude_unset=True, exclude={"version", "archived"})
    for key in ("name", "kind", "items"):
        if key in changes and not changes[key]:
            raise HTTPException(422, "Názov, druh a položky šablóny sú povinné.")
    if "kind" in changes:
        changes["kind"] = changes["kind"].value
    if body.archived is not None:
        changes["record_status"] = "archived" if body.archived else "active"
    await versioned_update(conn, ("quality", "checklist_templates"), template_id, body.version, changes,
                           {"name", "kind", "items", "record_status"})
    row = await (await conn.execute("SELECT id, name, kind, items, record_status = 'archived' AS archived, version"
                                    " FROM quality.checklist_templates WHERE id = %s", [template_id])).fetchone()
    return Template(**row)


# ------------------------------------------------------------ kontroly
async def _inspection(conn: AsyncConnection, inspection_id: UUID) -> InspectionDetail:
    row = await (await conn.execute(INSPECTION_SELECT + " WHERE i.id = %s", [inspection_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Kontrola neexistuje alebo k nej nemáte prístup.")
    items = await (await conn.execute(
        "SELECT x.id, x.position, x.text, x.result, x.note, x.version,"
        " (SELECT q.id FROM quality.issues q WHERE q.inspection_item_id = x.id LIMIT 1) AS issue_id"
        " FROM quality.inspection_items x WHERE x.inspection_id = %s ORDER BY x.position", [inspection_id])).fetchall()
    write = await _perm(conn, row["project_id"], "quality.write")
    return InspectionDetail(**row, items=[Item(**r) for r in items], can_edit=write and row["status"] == "draft")


@router.post("/projects/{project_id}/inspections", response_model=InspectionDetail, status_code=201, summary="Nová kontrola")
async def create_inspection(project_id: UUID, body: InspectionIn, conn: AsyncConnection = Depends(user_db)) -> InspectionDetail:
    await _project(conn, project_id)
    row = await (await conn.execute(
        "SELECT quality.create_inspection(%s, %s, %s, %s, %s, %s, %s, %s, %s) AS id",
        [project_id, body.kind.value, body.title, body.inspection_date, body.location, body.participants, body.note,
         body.template_id, body.items])).fetchone()
    return await _inspection(conn, row["id"])


@router.get("/inspections/{inspection_id}", response_model=InspectionDetail, summary="Detail kontroly")
async def get_inspection(inspection_id: UUID, conn: AsyncConnection = Depends(user_db)) -> InspectionDetail:
    return await _inspection(conn, inspection_id)


@router.patch("/inspections/{inspection_id}", response_model=InspectionDetail, summary="Upraviť rozpracovanú kontrolu")
async def update_inspection(inspection_id: UUID, body: InspectionUpdate, conn: AsyncConnection = Depends(user_db)) -> InspectionDetail:
    await _inspection(conn, inspection_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for key in ("title", "inspection_date"):
        if key in changes and changes[key] is None:
            raise HTTPException(422, "Názov a dátum kontroly sú povinné.")
    await versioned_update(conn, ("quality", "inspections"), inspection_id, body.version, changes,
                           {"title", "inspection_date", "location", "participants", "note"})
    return await _inspection(conn, inspection_id)


@router.delete("/inspections/{inspection_id}", status_code=204, summary="Zmazať rozpracovanú kontrolu")
async def delete_inspection(inspection_id: UUID, conn: AsyncConnection = Depends(user_db)) -> Response:
    await _inspection(conn, inspection_id)
    cur = await conn.execute("DELETE FROM quality.inspections WHERE id = %s", [inspection_id])
    if cur.rowcount == 0:
        raise HTTPException(403, "Na zmazanie tejto kontroly nemáte oprávnenie.")
    return Response(status_code=204)


@router.post("/inspections/{inspection_id}/items", response_model=InspectionDetail, status_code=201, summary="Pridať položku kontroly")
async def add_item(inspection_id: UUID, body: ItemIn, conn: AsyncConnection = Depends(user_db)) -> InspectionDetail:
    ins = await _inspection(conn, inspection_id)
    org = (await (await conn.execute("SELECT organization_id FROM quality.inspections WHERE id = %s", [inspection_id])).fetchone())
    await conn.execute("INSERT INTO quality.inspection_items (organization_id, inspection_id, position, text) VALUES (%s, %s, %s, %s)",
                       [org["organization_id"], inspection_id, max((i.position for i in ins.items), default=0) + 10, body.text])
    return await _inspection(conn, inspection_id)


@router.patch("/inspection-items/{item_id}", response_model=InspectionDetail, summary="Vyhodnotiť alebo upraviť položku")
async def update_item(item_id: UUID, body: ItemUpdate, conn: AsyncConnection = Depends(user_db)) -> InspectionDetail:
    row = await (await conn.execute("SELECT inspection_id FROM quality.inspection_items WHERE id = %s", [item_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Položka neexistuje alebo k nej nemáte prístup.")
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if "text" in changes and not changes["text"]:
        raise HTTPException(422, "Text položky je povinný.")
    if changes.get("result") is not None:
        changes["result"] = changes["result"].value
    await versioned_update(conn, ("quality", "inspection_items"), item_id, body.version, changes, {"text", "result", "note"})
    return await _inspection(conn, row["inspection_id"])


@router.delete("/inspection-items/{item_id}", response_model=InspectionDetail, summary="Odstrániť položku kontroly")
async def delete_item(item_id: UUID, conn: AsyncConnection = Depends(user_db)) -> InspectionDetail:
    row = await (await conn.execute("SELECT inspection_id FROM quality.inspection_items WHERE id = %s", [item_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Položka neexistuje alebo k nej nemáte prístup.")
    cur = await conn.execute("DELETE FROM quality.inspection_items WHERE id = %s", [item_id])
    if cur.rowcount == 0:
        raise HTTPException(403, "Na úpravu tejto kontroly nemáte oprávnenie.")
    return await _inspection(conn, row["inspection_id"])


@router.post("/inspections/{inspection_id}/complete", response_model=CompleteResult,
             summary="Uzavrieť kontrolu (z nevyhovujúcich položiek vzniknú nedostatky)")
async def complete_inspection(inspection_id: UUID, version: int = Query(...),
                              conn: AsyncConnection = Depends(user_db)) -> CompleteResult:
    n = (await (await conn.execute("SELECT quality.complete_inspection(%s, %s) AS n", [inspection_id, version])).fetchone())["n"]
    return CompleteResult(issues_created=n, inspection=await _inspection(conn, inspection_id))


# ------------------------------------------------------------ nedostatky
async def _issue(conn: AsyncConnection, issue_id: UUID) -> IssueDetail:
    row = await (await conn.execute(ISSUE_SELECT + " WHERE q.id = %s", [issue_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Nedostatok neexistuje alebo k nemu nemáte prístup.")
    me = await _me(conn)
    files = await (await conn.execute(ATTACH_SELECT.format("a.issue_id = %s"), [issue_id])).fetchall()
    write = await _perm(conn, row["project_id"], "quality.write")
    verify = await _perm(conn, row["project_id"], "quality.verify")
    st = row["status"]
    created_by = (await (await conn.execute("SELECT created_by, resolved_by FROM quality.issues WHERE id = %s", [issue_id])).fetchone())
    return IssueDetail(
        **row, attachments=[Attachment(**f) for f in files],
        can_edit=write and st == "open",
        can_resolve=st == "open" and (write or row["responsible_user_id"] == me),
        can_verify=st == "resolved" and verify and created_by["resolved_by"] != me,
        can_cancel=st in ("open", "resolved") and verify,
        can_attach=st in ("open", "resolved") and (write or row["responsible_user_id"] == me or created_by["created_by"] == me))


async def _check_supplier(conn: AsyncConnection, org_id: UUID, supplier_id: UUID | None) -> None:
    if supplier_id is None:
        return
    row = await (await conn.execute("SELECT organization_id FROM procurement.suppliers WHERE id = %s", [supplier_id])).fetchone()
    if row is None or row["organization_id"] != org_id:
        raise HTTPException(422, "Subdodávateľ neexistuje alebo k nemu nemáte prístup.")


@router.get("/projects/{project_id}/quality", response_model=ProjectQuality, summary="Kontroly a nedostatky stavby")
async def project_quality(project_id: UUID, status: IssueStatus | None = None,
                          conn: AsyncConnection = Depends(user_db)) -> ProjectQuality:
    await _project(conn, project_id)
    if not await _perm(conn, project_id, "quality.read"):
        raise HTTPException(403, "Kontroly kvality tejto stavby nemáte oprávnenie zobraziť.")
    insp = await (await conn.execute(INSPECTION_SELECT + " WHERE i.project_id = %s ORDER BY i.inspection_date DESC, i.created_at DESC"
                                     " LIMIT 300", [project_id])).fetchall()
    where, params = " WHERE q.project_id = %s", [project_id]
    if status:
        where += " AND q.status = %s"
        params.append(status.value)
    issues = [Issue(**r) for r in await (await conn.execute(ISSUE_SELECT + where + ISSUE_ORDER + " LIMIT 500", params)).fetchall()]
    agg = await (await conn.execute(
        "SELECT count(*) FILTER (WHERE status = 'open')::int AS open,"
        " count(*) FILTER (WHERE status = 'open' AND due_date < current_date)::int AS overdue,"
        " count(*) FILTER (WHERE status = 'open' AND severity = 'critical')::int AS critical"
        " FROM quality.issues WHERE project_id = %s", [project_id])).fetchone()
    return ProjectQuality(inspections=[InspectionSummary(**r) for r in insp], issues=issues, open_issues=agg["open"],
                          overdue_issues=agg["overdue"], critical_issues=agg["critical"],
                          can_write=await _perm(conn, project_id, "quality.write"),
                          can_verify=await _perm(conn, project_id, "quality.verify"))


@router.post("/projects/{project_id}/issues", response_model=IssueDetail, status_code=201, summary="Zapísať nedostatok")
async def create_issue(project_id: UUID, body: IssueIn, conn: AsyncConnection = Depends(user_db)) -> IssueDetail:
    proj = await _project(conn, project_id)
    await _check_supplier(conn, proj["organization_id"], body.responsible_supplier_id)
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO quality.issues (id, organization_id, project_id, category, title, description, location, severity,"
        " corrective_action, responsible_user_id, responsible_supplier_id, due_date)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, proj["organization_id"], project_id, body.category, body.title, body.description, body.location, body.severity.value,
         body.corrective_action, body.responsible_user_id, body.responsible_supplier_id, body.due_date])
    return await _issue(conn, new_id)


@router.get("/issues/{issue_id}", response_model=IssueDetail, summary="Detail nedostatku")
async def get_issue(issue_id: UUID, conn: AsyncConnection = Depends(user_db)) -> IssueDetail:
    return await _issue(conn, issue_id)


@router.patch("/issues/{issue_id}", response_model=IssueDetail, summary="Upraviť otvorený nedostatok")
async def update_issue(issue_id: UUID, body: IssueUpdate, conn: AsyncConnection = Depends(user_db)) -> IssueDetail:
    cur = await _issue(conn, issue_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for key in ("title", "severity"):
        if key in changes and changes[key] is None:
            raise HTTPException(422, "Názov a závažnosť nedostatku sú povinné.")
    if changes.get("severity") is not None:
        changes["severity"] = changes["severity"].value
    if "responsible_supplier_id" in changes:
        org = (await (await conn.execute("SELECT organization_id FROM projects.projects WHERE id = %s", [cur.project_id])).fetchone())
        await _check_supplier(conn, org["organization_id"], changes["responsible_supplier_id"])
    await versioned_update(conn, ("quality", "issues"), issue_id, body.version, changes,
                           {"title", "description", "location", "severity", "corrective_action", "responsible_user_id",
                            "responsible_supplier_id", "due_date"})
    return await _issue(conn, issue_id)


@router.post("/issues/{issue_id}/resolve", response_model=IssueDetail, summary="Nahlásiť odstránenie nedostatku")
async def resolve_issue(issue_id: UUID, body: ResolveIn, conn: AsyncConnection = Depends(user_db)) -> IssueDetail:
    await conn.execute("SELECT quality.resolve_issue(%s, %s, %s)", [issue_id, body.note, body.version])
    return await _issue(conn, issue_id)


@router.post("/issues/{issue_id}/verify", response_model=IssueDetail, summary="Overiť odstránenie (alebo vrátiť)")
async def verify_issue(issue_id: UUID, body: VerifyIn, conn: AsyncConnection = Depends(user_db)) -> IssueDetail:
    await conn.execute("SELECT quality.verify_issue(%s, %s, %s, %s)", [issue_id, body.accept, body.reason, body.version])
    return await _issue(conn, issue_id)


@router.post("/issues/{issue_id}/cancel", response_model=IssueDetail, summary="Zrušiť nedostatok")
async def cancel_issue(issue_id: UUID, body: ReasonIn, conn: AsyncConnection = Depends(user_db)) -> IssueDetail:
    await conn.execute("SELECT quality.cancel_issue(%s, %s, %s)", [issue_id, body.reason, body.version])
    return await _issue(conn, issue_id)


@router.get("/organizations/{org_id}/quality/overview", response_model=QualityOverview, summary="Kvalita a BOZP – prehľad firmy")
async def overview(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> QualityOverview:
    await _org_member(conn, org_id)
    mine = await (await conn.execute(ISSUE_SELECT + " WHERE q.organization_id = %s AND q.responsible_user_id = auth.uid()"
                                     " AND q.status = 'open'" + ISSUE_ORDER, [org_id])).fetchall()
    issues = await (await conn.execute(ISSUE_SELECT + " WHERE q.organization_id = %s AND q.status IN ('open', 'resolved')"
                                       + ISSUE_ORDER + " LIMIT 300", [org_id])).fetchall()
    agg = await (await conn.execute(
        "SELECT count(*) FILTER (WHERE status = 'open')::int AS open,"
        " count(*) FILTER (WHERE status = 'open' AND due_date < current_date)::int AS overdue,"
        " count(*) FILTER (WHERE status = 'open' AND severity = 'critical')::int AS critical,"
        " count(*) FILTER (WHERE status = 'resolved')::int AS waiting"
        " FROM quality.issues WHERE organization_id = %s", [org_id])).fetchone()
    incidents = await (await conn.execute(INCIDENT_SELECT + " WHERE x.organization_id = %s AND x.status = 'open'"
                                          " ORDER BY x.occurred_at DESC LIMIT 200", [org_id])).fetchall()
    return QualityOverview(my_issues=[Issue(**r) for r in mine], open_issues=agg["open"], overdue_issues=agg["overdue"],
                           critical_issues=agg["critical"], waiting_verification=agg["waiting"], open_incidents=len(incidents),
                           issues=[Issue(**r) for r in issues], incidents=[Incident(**r) for r in incidents])


# ------------------------------------------------------------ BOZP
async def _trainings(conn: AsyncConnection, where: str, params: list) -> list[Training]:
    rows = await (await conn.execute(
        "SELECT t.id, t.project_id, t.training_date, t.topic, t.trainer, t.valid_until, t.note,"
        " core.colleague_name(t.organization_id, t.created_by) AS created_by_name,"
        " coalesce((SELECT jsonb_agg(jsonb_build_object('employee_id', e.id, 'name', e.last_name || ' ' || e.first_name)"
        "                            ORDER BY e.last_name, e.first_name)"
        "           FROM quality.safety_training_attendees a JOIN workforce.employees e ON e.id = a.employee_id"
        "           WHERE a.training_id = t.id), '[]'::jsonb) AS attendees"
        " FROM quality.safety_trainings t WHERE " + where + " ORDER BY t.training_date DESC, t.created_at DESC LIMIT 300",
        params)).fetchall()
    return [Training(**{**r, "attendees": [Attendee(**a) for a in r["attendees"]]}) for r in rows]


@router.get("/projects/{project_id}/safety", response_model=ProjectSafety, summary="BOZP stavby: školenia a udalosti")
async def project_safety(project_id: UUID, conn: AsyncConnection = Depends(user_db)) -> ProjectSafety:
    await _project(conn, project_id)
    read = await _perm(conn, project_id, "safety.read")
    report = await _perm(conn, project_id, "safety.report") or await _perm(conn, project_id, "safety.manage")
    if not (read or report):
        raise HTTPException(403, "BOZP záznamy tejto stavby nemáte oprávnenie zobraziť.")
    trainings = await _trainings(conn, "t.project_id = %s", [project_id]) if read else []
    # Bez oprávnenia na čítanie vidí používateľ iba vlastné hlásenia (RLS).
    incidents = [Incident(**r) for r in await (await conn.execute(
        INCIDENT_SELECT + " WHERE x.project_id = %s ORDER BY x.occurred_at DESC LIMIT 300", [project_id])).fetchall()]
    return ProjectSafety(trainings=trainings, incidents=incidents, open_incidents=sum(1 for i in incidents if i.status == "open"),
                         can_manage=await _perm(conn, project_id, "safety.manage"), can_report=report)


@router.post("/projects/{project_id}/safety-trainings", response_model=Training, status_code=201,
             summary="Zapísať školenie BOZP (účastníkom vznikne personálny doklad)")
async def create_training(project_id: UUID, body: TrainingIn, conn: AsyncConnection = Depends(user_db)) -> Training:
    await _project(conn, project_id)
    if body.valid_until and body.valid_until <= body.training_date:
        raise HTTPException(422, "Platnosť školenia musí byť po dátume školenia.")
    row = await (await conn.execute("SELECT quality.record_training(%s, %s, %s, %s, %s, %s, %s) AS id",
                                    [project_id, body.training_date, body.topic, body.trainer, body.valid_until, body.note,
                                     body.employee_ids])).fetchone()
    return (await _trainings(conn, "t.id = %s", [row["id"]]))[0]


async def _incident(conn: AsyncConnection, incident_id: UUID) -> IncidentDetail:
    row = await (await conn.execute(INCIDENT_SELECT + " WHERE x.id = %s", [incident_id])).fetchone()
    if row is None:
        raise HTTPException(404, "BOZP záznam neexistuje alebo k nemu nemáte prístup.")
    inj = await (await conn.execute("SELECT * FROM quality.injury_details(%s)", [incident_id])).fetchone()
    files = await (await conn.execute(ATTACH_SELECT.format("a.incident_id = %s"), [incident_id])).fetchall()
    manage = await _perm(conn, row["project_id"], "safety.manage")
    own = (await (await conn.execute("SELECT created_by = auth.uid() AS own FROM quality.safety_incidents WHERE id = %s",
                                     [incident_id])).fetchone())["own"]
    open_ = row["status"] == "open"
    return IncidentDetail(**row, injured_employee_id=inj["injured_employee_id"] if inj else None,
                          injured_name=inj["injured_name"] if inj else None,
                          injury_description=inj["injury_description"] if inj else None, injury_visible=inj is not None,
                          attachments=[Attachment(**f) for f in files], can_edit=manage and open_, can_close=manage and open_,
                          can_attach=open_ and (manage or bool(own)))


@router.post("/projects/{project_id}/safety-incidents", response_model=IncidentDetail, status_code=201,
             summary="Nahlásiť nebezpečenstvo, skoronehodu, úraz alebo porušenie OOPP")
async def create_incident(project_id: UUID, body: IncidentIn, conn: AsyncConnection = Depends(user_db)) -> IncidentDetail:
    proj = await _project(conn, project_id)
    if body.kind.value != "injury" and (body.injured_employee_id or body.injury_description):
        raise HTTPException(422, "Zranenú osobu a popis zranenia možno uviesť iba pri úraze.")
    occurred = body.occurred_at if body.occurred_at.tzinfo else body.occurred_at.replace(tzinfo=UTC)
    if occurred > datetime.now(UTC):
        raise HTTPException(422, "Čas udalosti nemôže byť v budúcnosti.")
    new_id = uuid4()
    await conn.execute(
        "INSERT INTO quality.safety_incidents (id, organization_id, project_id, kind, occurred_at, location, description, severity,"
        " immediate_action, injured_employee_id, injury_description) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        [new_id, proj["organization_id"], project_id, body.kind.value, occurred, body.location, body.description, body.severity.value,
         body.immediate_action, body.injured_employee_id, body.injury_description])
    return await _incident(conn, new_id)


@router.get("/safety-incidents/{incident_id}", response_model=IncidentDetail, summary="Detail BOZP záznamu")
async def get_incident(incident_id: UUID, conn: AsyncConnection = Depends(user_db)) -> IncidentDetail:
    return await _incident(conn, incident_id)


@router.patch("/safety-incidents/{incident_id}", response_model=IncidentDetail, summary="Upraviť otvorený BOZP záznam")
async def update_incident(incident_id: UUID, body: IncidentUpdate, conn: AsyncConnection = Depends(user_db)) -> IncidentDetail:
    await _incident(conn, incident_id)
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    for key in ("description", "severity"):
        if key in changes and changes[key] is None:
            raise HTTPException(422, "Popis a závažnosť sú povinné.")
    if changes.get("severity") is not None:
        changes["severity"] = changes["severity"].value
    await versioned_update(conn, ("quality", "safety_incidents"), incident_id, body.version, changes,
                           {"location", "description", "severity", "immediate_action"})
    return await _incident(conn, incident_id)


@router.post("/safety-incidents/{incident_id}/close", response_model=IncidentDetail, summary="Uzavrieť BOZP záznam s opatrením")
async def close_incident(incident_id: UUID, body: CloseIn, conn: AsyncConnection = Depends(user_db)) -> IncidentDetail:
    await conn.execute("SELECT quality.close_incident(%s, %s, %s)", [incident_id, body.measure, body.version])
    return await _incident(conn, incident_id)


# ------------------------------------------------------------ prílohy
async def _start_upload(conn: AsyncConnection, issue: UUID | None, incident: UUID | None, body: UploadStart) -> UploadTicket:
    storage.ensure_configured()
    s = get_settings()
    if body.size_bytes > s.hr_file_max_bytes:
        raise HTTPException(422, f"Príloha je väčšia ako povolených {s.hr_file_max_bytes // (1024 * 1024)} MB.")
    row = await (await conn.execute("SELECT * FROM quality.begin_upload(%s, %s, %s, %s, %s)",
                                    [issue, incident, body.file_name, body.mime_type, body.size_bytes])).fetchone()
    t = storage.presign_upload(row["storage_key"], body.mime_type, body.size_bytes)
    return UploadTicket(file_id=row["file_id"], upload_url=t["url"], method=t["method"], headers=t["headers"],
                        expires_in=s.s3_url_ttl_seconds)


@router.post("/issues/{issue_id}/attachments", response_model=UploadTicket, status_code=201, summary="Pridať fotku k nedostatku")
async def issue_upload(issue_id: UUID, body: UploadStart, conn: AsyncConnection = Depends(user_db)) -> UploadTicket:
    return await _start_upload(conn, issue_id, None, body)


@router.post("/safety-incidents/{incident_id}/attachments", response_model=UploadTicket, status_code=201,
             summary="Pridať fotku k BOZP záznamu")
async def incident_upload(incident_id: UUID, body: UploadStart, conn: AsyncConnection = Depends(user_db)) -> UploadTicket:
    return await _start_upload(conn, None, incident_id, body)


async def _attachment(conn: AsyncConnection, file_id: UUID) -> dict:
    row = await (await conn.execute("SELECT id, storage_key, file_name, mime_type, size_bytes, status, issue_id, incident_id"
                                    " FROM quality.attachments WHERE id = %s", [file_id])).fetchone()
    if row is None:
        raise HTTPException(404, "Príloha neexistuje alebo k nej nemáte prístup.")
    return row


@router.post("/quality-attachments/{file_id}/complete", summary="Dokončiť nahrávanie prílohy")
async def complete_upload(file_id: UUID, conn: AsyncConnection = Depends(user_db)):
    storage.ensure_configured()
    a = await _attachment(conn, file_id)
    if a["status"] != "pending":
        raise HTTPException(409, "Nahrávanie tejto prílohy už bolo ukončené.")
    obj = storage.stat_object(a["storage_key"])
    if obj is None:
        raise HTTPException(409, "Súbor sa v úložisku zatiaľ nenachádza. Nahrajte ho a skúste to znova.")
    ok = obj["size"] == a["size_bytes"]
    await conn.execute("SELECT quality.finish_upload(%s, %s)", [file_id, ok])
    if not ok:
        return JSONResponse(status_code=422, content={"detail": "Nahratý súbor nezodpovedá ohlásenej veľkosti. Nahrajte ho znova."})
    return {"ok": True, "issue_id": a["issue_id"], "incident_id": a["incident_id"]}


@router.get("/quality-attachments/{file_id}/download", response_model=DownloadLink, summary="Krátkodobý odkaz na prílohu")
async def download(file_id: UUID, conn: AsyncConnection = Depends(user_db)) -> DownloadLink:
    storage.ensure_configured()
    a = await _attachment(conn, file_id)
    if a["status"] != "ready":
        raise HTTPException(409, "Príloha nie je dostupná.")
    url = storage.presign_view(a["storage_key"], a["mime_type"]) if a["mime_type"].startswith("image/") and a["mime_type"] != "image/heic" \
        else storage.presign_download(a["storage_key"], a["file_name"], a["mime_type"])
    return DownloadLink(url=url, expires_in=get_settings().s3_url_ttl_seconds)


@router.get("/organizations/{org_id}/quality/permissions", summary="Čo smiem v module kvality (pre UI)")
async def my_quality_permissions(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> dict:
    await _org_member(conn, org_id)
    return {"templates_manage": await _has(conn, org_id, "quality.templates.manage")}
