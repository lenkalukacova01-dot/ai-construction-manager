from fastapi import Request
from fastapi.responses import JSONResponse
from psycopg import errors as pg

# Vlastné SQLSTATE kódy z databázových funkcií (P0xxx) -> HTTP stav.
_CUSTOM = {"P0401": 401, "P0403": 403, "P0404": 404, "P0409": 409, "P0410": 410, "P0422": 422, "P0428": 409, "P0429": 429}

_FRIENDLY = {
    "23505": (409, "Záznam s týmito údajmi už existuje."),
    "23503": (422, "Odkazovaný záznam neexistuje alebo k nemu nemáte prístup."),
    "23514": (422, "Údaje nespĺňajú požadovaný formát alebo pravidlá."),
    "23502": (422, "Chýba povinný údaj."),
    "22P02": (422, "Neplatný formát údaja."),
    "22007": (422, "Neplatný dátum."),
    "22003": (422, "Číslo je mimo povoleného rozsahu."),
    "42501": (403, "Na túto akciu nemáte oprávnenie."),
}


async def database_error_handler(request: Request, exc: pg.Error) -> JSONResponse:
    code = exc.sqlstate or ""
    if code in _CUSTOM:
        msg = exc.diag.message_primary or "Akciu nie je možné vykonať."
        return JSONResponse({"detail": msg, "code": code}, status_code=_CUSTOM[code])
    if code in _FRIENDLY:
        http, msg = _FRIENDLY[code]
        body = {"detail": msg, "code": code}
        if code in ("23505", "23514") and exc.diag.constraint_name:
            body["constraint"] = exc.diag.constraint_name
        return JSONResponse(body, status_code=http)
    return JSONResponse({"detail": "Nastala neočakávaná chyba databázy. Skúste to znova.", "code": "DB"},
                        status_code=500)
