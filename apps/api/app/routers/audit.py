from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import AsyncConnection

from ..deps import user_db
from ..schemas import AuditEntry, Page

router = APIRouter(tags=["Audit"])


@router.get("/organizations/{org_id}/audit-logs", response_model=Page[AuditEntry], summary="Auditný záznam firmy")
async def list_audit(org_id: UUID, conn: AsyncConnection = Depends(user_db),
                     table: str | None = Query(None, pattern=r"^[a-z_]{2,63}$"),
                     record_id: str | None = Query(None, max_length=64),
                     limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> Page[AuditEntry]:
    allowed = await (await conn.execute("SELECT core.has_permission(%s, 'audit.read') AS ok", [org_id])).fetchone()
    if not allowed["ok"]:
        raise HTTPException(403, "Na čítanie auditného záznamu nemáte oprávnenie.")
    rows = await (await conn.execute(
        """SELECT id, table_schema, table_name, record_id, action, old_values, new_values, actor_user_id, request_id,
                  created_at
           FROM core.audit_logs
           WHERE organization_id = %s AND (%s::text IS NULL OR table_name = %s)
             AND (%s::text IS NULL OR record_id = %s)
           ORDER BY id DESC LIMIT %s OFFSET %s""",
        [org_id, table, table, record_id, record_id, limit, offset])).fetchall()
    return Page[AuditEntry](items=[AuditEntry(**r) for r in rows], limit=limit, offset=offset)
