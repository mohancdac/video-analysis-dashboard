"""Unauthenticated liveness and bootstrap readiness routes."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/health", tags=["Health"])


class HealthData(BaseModel):
    """Stable response data for process health checks."""

    status: Literal["ok"]
    service: Literal["cms-backend"]


class HealthResponse(BaseModel):
    """Standard success envelope for health endpoints."""

    success: Literal[True] = True
    message: str
    data: HealthData


@router.get("/live", response_model=HealthResponse, summary="Check process liveness")
def liveness() -> HealthResponse:
    """Return success when the FastAPI process is able to serve requests."""

    return HealthResponse(message="Service is live.", data=HealthData(status="ok", service="cms-backend"))


@router.get("/ready", response_model=HealthResponse, summary="Check bootstrap readiness")
def readiness() -> HealthResponse:
    """Return bootstrap readiness before database/storage dependencies exist.

    Database and storage checks are intentionally introduced with their owning
    milestones rather than represented by placeholder integrations.
    """

    return HealthResponse(message="Service is ready.", data=HealthData(status="ok", service="cms-backend"))
