from __future__ import annotations

import logging
import os

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from src.database import async_session, engine
from src.models import Base
from src.routes.ai import router as ai_router
from src.routes.analyses import router as analyses_router
from src.routes.auth import router as auth_router
from src.routes.entity_routes import all_entity_routers
from src.routes.directory_proxy import router as directory_router
from src.routes.internal import router as internal_router
from src.routes.users import router as users_router
from src.version_common import version_payload

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("risk-backend")

# The API docs list every route, internal ones included: off unless a
# deployment asks for them.
_API_DOCS = os.getenv("ENABLE_API_DOCS", "").strip().lower() in ("1", "true", "yes")
app = FastAPI(
    title="EBIOS RM Backend", version="0.1.0",
    docs_url="/docs" if _API_DOCS else None,
    redoc_url="/redoc" if _API_DOCS else None,
    openapi_url="/openapi.json" if _API_DOCS else None,
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; form-action 'self'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        # Same cache policy as the suite proxy (nginx $cache_policy):
        # without Cache-Control, a standalone deployment (no proxy) leaves
        # the browser on heuristic caching — old JS on a new backend, the
        # most confusing failure class there is (crossed API formats).
        # Does not touch routes that already set their own policy.
        if "cache-control" not in response.headers:
            ct = response.headers.get("content-type", "")
            if ct.startswith(("image/", "font/")):
                response.headers["Cache-Control"] = "public, max-age=3600"
            else:
                response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response


app.add_middleware(SecurityHeadersMiddleware)
# Generic write journal (FEAT-30 P1.6): every mutating /api request is
# journaled; routes with richer in-handler entries are excluded.
from src.audit import install_write_journal_middleware
install_write_journal_middleware(app, exclude=[
    # Routes with richer in-handler entries (analysis.blob_put/delete/import
    # + analysis.section_put via crud_factory). Everything else under
    # /api/analyses (create, duplicate, recalculate, share, context/settings/
    # risk_matrix singletons) is journaled by the middleware.
    ("PUT", r"/api/analyses/[^/]+"),
    ("DELETE", r"/api/analyses/[^/]+"),
    ("POST", r"/api/analyses/import"),
    ("PUT", r"/api/analyses/[^/]+/(vm|bs|pp|sr|ov|srov|er|ss|eco|sop_detail|sop_summary|measures|residuals|fair|gravity_scale|socle_anssi|socle_iso)"),
])

APP_URL = os.environ.get("APP_URL", "http://localhost:8085")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[APP_URL],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(auth_router)
app.include_router(analyses_router)
app.include_router(ai_router)
app.include_router(users_router)
app.include_router(directory_router)
app.include_router(internal_router)
from src.proxy_settings_common import router as proxy_settings_router  # noqa: E402 — FEAT-58
app.include_router(proxy_settings_router)

# Entity-level CRUD routers (vm, bs, pp, sr, ov, srov, er, ss, etc.)
for entity_router in all_entity_routers:
    app.include_router(entity_router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}



@app.get("/api/version")
async def version():
    """Version identity (FEAT-29): public, used for backup
    compatibility checks before restore."""
    async with async_session() as db:
        return await version_payload("risk", Base.metadata, db)

@app.on_event("startup")
async def on_startup():
    # Fail closed unless AUTH_MODE=none is explicit (see auth_common.assert_auth_posture).
    from src.auth import assert_auth_posture
    assert_auth_posture()
    # The outbound proxy Pilot pushed, before anything goes out.
    from src.database import async_session
    from src.proxy_common import restore_proxy
    await restore_proxy(async_session)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables created")
    # Older owner values (an email, a name, a team) become references to the
    # directory once it answers (FEAT-76).
    import asyncio
    from src.directory_common import run_ref_conversion
    from src.models import AnalysisBS, AnalysisMeasure, AnalysisVM
    from src.routes.directory_proxy import load_directory
    app.state.refs_task = asyncio.create_task(run_ref_conversion(
        async_session, load_directory,
        [(AnalysisVM, "responsable"), (AnalysisBS, "proprietaire"), (AnalysisMeasure, "responsable")]))


app.mount("/", StaticFiles(directory="app", html=True), name="static")
