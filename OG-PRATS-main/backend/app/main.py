"""FastAPI application composition root for the Complaint Management System."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.core.config import get_settings
from app.core.exceptions import install_exception_handlers
from app.core.logging import configure_logging
from app.middleware import RequestContextMiddleware
from app.modules.auth.api.router import router as auth_router
from app.modules.complaints.api.router import router as complaints_router
from app.modules.ingestion.api.router import router as ingestion_router
from app.modules.notifications.api.router import router as notifications_router
from app.modules.reverification import scheduler as reverification_scheduler
from app.modules.reverification.api.router import router as reverification_router
from app.modules.report_intelligence.api.public_router import router as report_intelligence_public_router
from app.modules.report_intelligence.api.router import router as report_intelligence_router
from app.modules.users.api.router import router as users_router


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    # Automatic Re-Resolution checks run only while this process is alive --
    # started here, cancelled on shutdown. See
    # app.modules.reverification.scheduler for why this replaced the
    # earlier external-Task-Scheduler design.
    reverification_scheduler.start()
    try:
        yield
    finally:
        reverification_scheduler.stop()


def create_application() -> FastAPI:
    """Create the configured FastAPI application without feature side effects."""

    settings = get_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url=None,
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        lifespan=_lifespan,
    )
    application.add_middleware(RequestContextMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[str(origin).rstrip("/") for origin in settings.cors_origins],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    install_exception_handlers(application)
    application.include_router(health_router, prefix=settings.api_v1_prefix)
    application.include_router(auth_router, prefix=settings.api_v1_prefix)
    application.include_router(users_router, prefix=settings.api_v1_prefix)
    application.include_router(complaints_router, prefix=settings.api_v1_prefix)
    application.include_router(notifications_router, prefix=settings.api_v1_prefix)
    application.include_router(ingestion_router, prefix=settings.api_v1_prefix)
    application.include_router(reverification_router, prefix=settings.api_v1_prefix)
    application.include_router(report_intelligence_router, prefix=settings.api_v1_prefix)
    # Public, read-only Report Intelligence API — the shared-service boundary
    # consumed by Telegram / Website / APK / Complaint Tracking modules.
    application.include_router(report_intelligence_public_router, prefix=settings.api_v1_prefix)
    return application


app = create_application()