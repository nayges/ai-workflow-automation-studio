"""FastAPI application entry point. Run migrations first: `python -m app.cli migrate`."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import logging_config
from .config import get_settings
from .db import session_factory
from .routers import discovery, runs, system, workflows
from .security import BodySizeLimitMiddleware, RateLimitMiddleware, SecurityHeadersMiddleware
from .services.errors import AppError
from .services.worker import Worker

log = logging.getLogger("wfstudio.api")


def create_app() -> FastAPI:
    logging_config.configure()
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if settings.app_mode == "demo":
            from .services.seed import ensure_demo
            try:
                with session_factory()() as s:
                    ensure_demo(s)
            except Exception:  # noqa: BLE001 - the app must still start so /api/health can answer
                log.error("demo_seed_failed")
        worker = Worker(settings)
        _app.state.worker = worker
        if settings.worker_enabled:
            await worker.start()
        yield
        await worker.stop()

    app = FastAPI(lifespan=lifespan, title=settings.app_name, version="1.0.0",
                  description="Visual workflow automation with AI steps, human approvals, retries, dead letters, process "
                              "discovery and ROI analytics. All demo data is synthetic.")
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware, limit_per_minute=settings.rate_limit_per_minute,
                       login_limit_per_minute=settings.login_rate_limit_per_minute)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_bytes)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_methods=["GET", "POST", "PATCH"],
                       allow_headers=["Content-Type", "Authorization", "Idempotency-Key"])

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return JSONResponse({"detail": exc.message, "issues": exc.issues}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        errors = [{"loc": [str(x) for x in e.get("loc", [])], "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return JSONResponse({"detail": "Validation failed", "errors": errors}, status_code=422)

    @app.exception_handler(IntegrityError)
    async def integrity_handler(request: Request, exc: IntegrityError):
        return JSONResponse({"detail": "Conflicts with existing data"}, status_code=409)

    @app.exception_handler(SQLAlchemyError)
    async def db_handler(request: Request, exc: SQLAlchemyError):
        log.error("database_error", extra={"path": request.url.path})
        return JSONResponse({"detail": "Database error"}, status_code=503)

    for r in (system, workflows, runs, discovery):
        app.include_router(r.router)
    return app


app = create_app()
