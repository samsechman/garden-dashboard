from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter  # noqa: F401 — re-exported for tests
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from .config import settings
from .database import SessionLocal, engine
from .db_init import init_database
from . import models as _models  # noqa: F401 — registers all tables with Base
from .logging_config import get_security_logger, setup_logging
from .rate_limiting import limiter
from .startup import check_production_https
from .middleware.csrf import CSRFMiddleware
from .middleware.security_headers import SecurityHeadersMiddleware
from .routers import auth as auth_router
from .routers import containers as containers_router
from .routers import garden as garden_router
from .routers import moisture as moisture_router
from .routers import plants as plants_router
from .routers import rainfall as rainfall_router
from .routers import settings as settings_router
from .routers import fertilizer_log as fertilizer_log_router
from .routers import recommendations as recommendations_router
from .routers import weather as weather_router
from .routers import dashboard as dashboard_router
from .seed.plants import seed_plants

_security_log = get_security_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    check_production_https(settings)  # refuses to start without TLS in production
    _security_log.info("Garden Dashboard starting — ENV=%s", settings.ENV)
    # Creates and stamps a new database; never migrates an existing one
    # (that is `alembic upgrade head`, run by hand after a backup). Raises,
    # so the app does not start, if the database is at another revision.
    init_database(engine)
    db = SessionLocal()
    try:
        seed_plants(db)
    finally:
        db.close()
    yield
    _security_log.info("Garden Dashboard shutting down")


app = FastAPI(
    title="Garden Dashboard",
    # Disable interactive docs in production — nothing to expose server internals
    docs_url=None if settings.ENV == "production" else "/docs",
    redoc_url=None if settings.ENV == "production" else "/redoc",
    lifespan=lifespan,
)
app.state.limiter = limiter

# ── Middleware stack (outermost added last) ───────────────────────────────────
# Registration order: first added = innermost. Execution order on requests:
#   SecurityHeaders → CORS → SlowAPI → CSRF → route handler
# CSRF is innermost so its 403 responses pass through CORS and SecurityHeaders
# on the way out, receiving the correct cross-origin and security headers.
app.add_middleware(CSRFMiddleware)
app.add_middleware(SlowAPIMiddleware)

# ── CORS ─────────────────────────────────────────────────────────────────────
# Locked to the origins listed in ALLOWED_ORIGINS. Wildcards are never used.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
)

# ── Security headers + global error handler ───────────────────────────────────
# SecurityHeadersMiddleware is a pure ASGI middleware that:
#   - Injects all required security headers on every response
#   - Catches unhandled exceptions to guarantee headers on 500 responses
#     (FastAPI routes @app.exception_handler(Exception) to ServerErrorMiddleware
#      which sits outside this middleware, bypassing header injection)
app.add_middleware(SecurityHeadersMiddleware)


# ── Rate limit handler ────────────────────────────────────────────────────────
# sync (not async) so SlowAPIMiddleware can invoke it directly via sync_check_limits.
@app.exception_handler(RateLimitExceeded)
def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    _security_log.warning(
        "Rate limit exceeded on %s %s",
        request.method,
        request.url.path,
        extra={"event_type": "rate_limited", "client_ip": get_remote_address(request)},
    )
    return JSONResponse(
        status_code=429,
        content={"detail": "Too many requests. Please try again later."},
    )


# ── Validation error handler ─────────────────────────────────────────────────
# Log the full validation detail server-side; return a generic message to the
# client so Pydantic internals are never exposed in API responses.
@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Strip the "input" key from each error dict before logging so that
    # submitted field values (passwords, API keys) never appear in log files.
    # FastAPI's RequestValidationError wraps Pydantic v2 errors which include
    # an "input" field containing the raw submitted value.
    safe_errors = [
        {k: v for k, v in e.items() if k != "input"} if isinstance(e, dict) else e
        for e in exc.errors()
    ]
    _security_log.warning(
        "Validation error on %s %s: %s",
        request.method,
        request.url.path,
        safe_errors,
        extra={"event_type": "validation_error"},
    )
    return JSONResponse(status_code=422, content={"detail": "Invalid request data."})


# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(auth_router.router)
app.include_router(settings_router.router)
app.include_router(plants_router.router)
app.include_router(garden_router.router)
app.include_router(containers_router.router)
app.include_router(moisture_router.router)
app.include_router(rainfall_router.router)
app.include_router(fertilizer_log_router.router)
app.include_router(weather_router.router)
app.include_router(recommendations_router.router)
app.include_router(dashboard_router.router)


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health", tags=["system"])
async def health_check():
    return {"status": "ok"}


# Deliberate crash endpoint — available only outside production for test/debug.
if settings.ENV != "production":
    @app.get("/test-crash", include_in_schema=False)
    async def test_crash():
        raise RuntimeError("Simulated unhandled server error — internal detail that must not leak")
