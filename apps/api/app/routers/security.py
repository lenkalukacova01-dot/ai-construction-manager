"""Etapa 25: 2FA vo firme, prihlásené zariadenia, lehoty uchovávania a export mojich údajov (GDPR).

Samotné 2FA (registrácia TOTP, overenie kódu) robí Supabase Auth v prehliadači; tu je politika firmy a jej vynútenie v DB."""
import json
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg import AsyncConnection
from pydantic import BaseModel, Field

from ..deps import user_db
from ..schemas import StrictModel

router = APIRouter(tags=["Bezpečnosť a GDPR"])


class Session(BaseModel):
    id: UUID
    created_at: datetime | None
    last_seen_at: datetime | None
    user_agent: str | None
    ip: str | None
    aal: str | None
    is_current: bool


@router.get("/me/sessions", response_model=list[Session], summary="Moje prihlásené zariadenia")
async def sessions(conn: AsyncConnection = Depends(user_db)) -> list[Session]:
    return [Session(**r) for r in await (await conn.execute("SELECT * FROM core.my_sessions()")).fetchall()]


@router.delete("/me/sessions/{session_id}", status_code=204, summary="Odhlásiť iné zariadenie")
async def revoke(session_id: UUID, conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT core.revoke_session(%s)", [session_id])


@router.get("/me/data-export", summary="Export mojich osobných údajov (JSON)")
async def data_export(conn: AsyncConnection = Depends(user_db)) -> Response:
    row = await (await conn.execute(
        "SELECT (core.export_my_data() || jsonb_build_object('fleet', fleet.export_my_data()))::text AS j")).fetchone()
    await conn.execute("SELECT core.log_security_event('personal_data_export')")
    body = json.dumps(json.loads(row["j"]), ensure_ascii=False, indent=2)
    name = f"moje-udaje-{datetime.now(UTC):%Y-%m-%d}.json"
    return Response(body.encode(), media_type="application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class OrgSecurity(BaseModel):
    mfa_required_for_all: bool
    audit_retention_months: int
    ai_history_months: int
    auto_index_documents: bool
    can_manage: bool
    i_have_aal2: bool
    members: list[dict] | None


class OrgSecurityIn(StrictModel):
    mfa_required_for_all: bool | None = None
    audit_retention_months: int | None = Field(None, ge=24, le=120)
    ai_history_months: int | None = Field(None, ge=1, le=60)
    auto_index_documents: bool | None = None


@router.get("/organizations/{org_id}/security", response_model=OrgSecurity, summary="Zabezpečenie firmy: 2FA a lehoty uchovávania")
async def org_security(org_id: UUID, conn: AsyncConnection = Depends(user_db)) -> OrgSecurity:
    s = await (await conn.execute(
        "SELECT mfa_required_for_all, audit_retention_months, ai_history_months, auto_index_documents,"
        " core.has_permission(organization_id, 'org.settings.manage') AS can_manage,"
        " core.has_permission(organization_id, 'users.read') AS can_users, core.auth_aal2() AS aal2"
        " FROM core.organization_settings WHERE organization_id = %s", [org_id])).fetchone()
    if s is None:
        raise HTTPException(404, "Firma neexistuje alebo k nej nemáte prístup.")
    members = None
    if s["can_users"]:
        rows = await (await conn.execute(
            "SELECT m.user_id, u.full_name, u.email::text AS email, m.has_mfa FROM core.members_mfa(%s) m"
            " JOIN core.users u ON u.id = m.user_id ORDER BY u.full_name", [org_id])).fetchall()
        members = [dict(r) for r in rows]
    return OrgSecurity(mfa_required_for_all=s["mfa_required_for_all"], audit_retention_months=s["audit_retention_months"],
                       ai_history_months=s["ai_history_months"],
                       auto_index_documents=s["auto_index_documents"], can_manage=s["can_manage"], i_have_aal2=s["aal2"], members=members)


@router.patch("/organizations/{org_id}/security", response_model=OrgSecurity, summary="Zmeniť zabezpečenie firmy")
async def update_org_security(org_id: UUID, body: OrgSecurityIn, conn: AsyncConnection = Depends(user_db)) -> OrgSecurity:
    changes = body.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(422, "Neboli zadané žiadne zmeny.")
    cols = ", ".join(f"{k} = %s" for k in changes)   # kľúče sú iba polia modelu
    cur = await conn.execute(f"UPDATE core.organization_settings SET {cols}"
                             " WHERE organization_id = %s", [*changes.values(), org_id])
    if cur.rowcount == 0:
        raise HTTPException(403, "Zabezpečenie firmy môže meniť iba správca firmy.")
    return await org_security(org_id, conn)
