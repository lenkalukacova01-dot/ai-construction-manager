from typing import Any

from fastapi import HTTPException
from psycopg import AsyncConnection, sql


async def versioned_update(conn: AsyncConnection, table: tuple[str, str], record_id: Any, version: int,
                           changes: dict[str, Any], allowed: set[str], json_cols: frozenset[str] = frozenset()) -> None:
    """UPDATE s optimistickým zamykaním a whitelistom stĺpcov. RLS rozhodne o oprávnení."""
    from psycopg.types.json import Jsonb

    cols = {k: (Jsonb(v) if k in json_cols else v) for k, v in changes.items() if k in allowed}
    if not cols:
        raise HTTPException(422, "Neboli zadané žiadne zmeny.")
    query = sql.SQL("UPDATE {} SET {} WHERE id = %s AND version = %s").format(
        sql.Identifier(*table),
        sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in cols),
    )
    cur = await conn.execute(query, [*cols.values(), record_id, version])
    if cur.rowcount == 1:
        return
    exists = await conn.execute(sql.SQL("SELECT version FROM {} WHERE id = %s").format(sql.Identifier(*table)), [record_id])
    row = await exists.fetchone()
    if row is None:
        raise HTTPException(404, "Záznam neexistuje alebo k nemu nemáte prístup.")
    if row["version"] != version:
        raise HTTPException(409, "Záznam medzitým zmenil iný používateľ. Načítajte ho znova a zopakujte úpravu.")
    raise HTTPException(403, "Na úpravu tohto záznamu nemáte oprávnenie.")
