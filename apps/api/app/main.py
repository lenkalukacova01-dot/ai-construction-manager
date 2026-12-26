import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import Error as PgError

from . import mailer, push
from .config import get_settings
from .db import close_pool, open_pool
from .errors import database_error_handler
from .routers import (
    ai,
    ai_documents,
    ai_forecast,
    ai_insights,
    ai_photos,
    attendance_panel,
    audit,
    bim,
    briefing,
    budgets,
    changes,
    chat,
    controlling,
    dashboard,
    dashboard_ops,
    diary,
    diary_voice,
    doc_search,
    documents,
    exports,
    exports_lists,
    finance,
    fleet,
    handover,
    hr,
    inbox,
    invitations,
    links,
    markups,
    me,
    notifications,
    organizations,
    outbound,
    panel,
    passport,
    portal,
    procurement,
    project_setup,
    projects,
    public,
    push_subscriptions,
    quality,
    reports,
    schedule,
    search,
    security,
    stock,
    stock_ops,
    supplier_portal,
    system,
    waiting,
    what_if,
    workforce,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await open_pool()
    yield
    await close_pool()


class DeliverAfterWrite:
    """Push notifikácie a e-maily: zmena (POST/PUT/PATCH/DELETE) mohla vytvoriť upozornenie – odošle sa hneď po odpovedi
    a po potvrdení transakcie, nie až pri dennom crone (Vercel Hobby povoľuje cron iba raz denne).
    Chyba odosielania nikdy nepokazí odpoveď používateľovi."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH", "DELETE") \
                or not (push.configured() or mailer.configured()):
            return await self.app(scope, receive, send)
        status = {"code": 500}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        await self.app(scope, receive, send_wrapper)
        if status["code"] < 400:
            try:
                await asyncio.wait_for(push.deliver_pending(20), timeout=8)
            except Exception:   # noqa: BLE001
                logging.getLogger("acm.push").warning("Odoslanie push notifikácií zlyhalo", exc_info=True)
            try:
                await mailer.deliver_pending(10)   # čas obmedzuje ACM_SMTP_TIMEOUT_SECONDS; prerušenie by mohlo poslať e-mail dvakrát
            except Exception:   # noqa: BLE001
                logging.getLogger("acm.mail").warning("Odoslanie e-mailov zlyhalo", exc_info=True)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AI Construction Manager API",
        version="0.1.0",
        description="Intelligent Construction ERP & Project Management System – aplikačné API",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.env != "production" else None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(DeliverAfterWrite)
    app.add_exception_handler(PgError, database_error_handler)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        errors = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"].removeprefix("Value error, ")}
                  for e in exc.errors()]
        return JSONResponse({"detail": "Skontrolujte zadané údaje.", "errors": errors}, status_code=422)

    app.include_router(system.router)

    @app.get("/api/health", tags=["Systém"])
    async def health() -> dict:
        return {"status": "ok"}

    for r in (me.router, organizations.router, invitations.router, projects.router, budgets.router, controlling.router,
              documents.router, dashboard.router, dashboard_ops.router, workforce.router, diary.router, diary_voice.router, public.router,
              finance.router, stock.router, schedule.router, hr.router, procurement.router, notifications.router, quality.router, ai.router,
              ai_documents.router, ai_insights.router, ai_forecast.router, markups.router, chat.router, ai_photos.router,
              bim.router, inbox.router, reports.router, security.router, changes.router, doc_search.router, audit.router,
              push_subscriptions.router, project_setup.router, fleet.router, stock_ops.router, passport.router,
              what_if.router, panel.router, attendance_panel.router,
              outbound.router, waiting.router, search.router, briefing.router, exports.router, exports_lists.router,
              links.router, handover.router, portal.router, supplier_portal.router):
        app.include_router(r, prefix="/api/v1")
    return app


app = create_app()
