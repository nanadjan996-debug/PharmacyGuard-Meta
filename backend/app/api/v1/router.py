"""Main API v1 router consolidating all modular endpoints."""
from fastapi import APIRouter
from app.config import settings
from app.schemas.common import HealthCheckResponse
from app.api.v1.auth import router as auth_router
from app.api.v1.prescriptions import router as prescriptions_router
from app.api.v1.oversight import router as oversight_router
from app.api.v1.education import router as education_router
from app.api.v1.inventory import router as inventory_router
from app.api.v1.community import router as community_router
from app.api.v1.patients import router as patients_router
from app.api.v1.pharmacy import router as pharmacy_router
from app.api.v1.inventory_v2 import router as inventory_v2_router
from app.api.v1.dispensing import router as dispensing_router
from app.api.v1.staff import router as staff_router
from app.api.v1.reports import router as reports_router
from app.api.v1.platform import router as platform_router

api_router = APIRouter()

# Health check
@api_router.get("/health", response_model=HealthCheckResponse, tags=["Health"])
def health_check() -> HealthCheckResponse:
    """Return system health status and non-clinical advisory disclaimer."""
    return HealthCheckResponse(
        status="ok",
        project=settings.PROJECT_NAME,
        version=settings.VERSION,
        engine_type="deterministic_rule_based",
        disclaimer=settings.SYSTEM_DISCLAIMER,
    )

# Mount feature routers
api_router.include_router(auth_router)
api_router.include_router(prescriptions_router)
api_router.include_router(oversight_router)
api_router.include_router(education_router)
api_router.include_router(inventory_router)
api_router.include_router(community_router)
api_router.include_router(patients_router)
api_router.include_router(pharmacy_router)
api_router.include_router(inventory_v2_router)
api_router.include_router(dispensing_router)
api_router.include_router(staff_router)
api_router.include_router(reports_router)
api_router.include_router(platform_router)
