from fastapi import APIRouter, Depends, HTTPException
from psycopg import AsyncConnection

from ..deps import user_db
from ..schemas import Me, Membership

router = APIRouter(tags=["Používateľ"])


@router.get("/me", response_model=Me, summary="Prihlásený používateľ, jeho firmy, roly a oprávnenia")
async def me(conn: AsyncConnection = Depends(user_db)) -> Me:
    user = await (await conn.execute(
        "SELECT id, email::text AS email, full_name FROM core.users WHERE id = auth.uid() AND is_active")).fetchone()
    if user is None:
        raise HTTPException(403, "Používateľský účet neexistuje alebo je deaktivovaný.")
    rows = await (await conn.execute(
        """
        SELECT o.id AS organization_id, o.name AS organization_name, o.logo_path,
               coalesce(l.animation, 'zoom-out') AS logo_animation,
               array_agg(DISTINCT r.code ORDER BY r.code) AS roles,
               core.my_permissions(o.id) AS permissions
        FROM core.user_roles ur
        JOIN core.organizations o ON o.id = ur.organization_id
        JOIN core.roles r ON r.id = ur.role_id
        LEFT JOIN core.organization_logos l ON l.organization_id = o.id
        WHERE ur.user_id = auth.uid() AND ur.status = 'active' AND ur.record_status = 'active'
        GROUP BY o.id, o.name, o.logo_path, l.animation ORDER BY o.name
        """)).fetchall()
    # Firmy s povinným 2FA, kde relácia nie je overená druhým faktorom: bez rolí a oprávnení, iba aby UI vyzvalo na overenie.
    blocked = await (await conn.execute("SELECT organization_id, organization_name FROM core.my_mfa_blocked_orgs()")).fetchall()
    seen = {r["organization_id"] for r in rows}
    extra = [Membership(organization_id=b["organization_id"], organization_name=b["organization_name"], roles=[], permissions=[],
                        mfa_blocked=True) for b in blocked if b["organization_id"] not in seen]
    memberships = [Membership(**r, mfa_blocked=r["organization_id"] in {b["organization_id"] for b in blocked}) for r in rows] + extra
    return Me(**user, memberships=sorted(memberships, key=lambda m: m.organization_name))


@router.post("/me/security-events/logout-all", status_code=204,
             summary="Zaznamenať odhlásenie zo všetkých zariadení (samotné zrušenie relácií vykoná Supabase Auth)")
async def logout_all(conn: AsyncConnection = Depends(user_db)) -> None:
    await conn.execute("SELECT core.log_security_event('logout_all_devices')")
