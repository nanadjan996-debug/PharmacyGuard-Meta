"""Operating Pharmacy Profile API endpoints."""
import json
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_pharmacy_admin
from app.models.user import User
from app.models.pharmacy_profile import PharmacyProfile
from app.models.audit import AuditEvent
from app.schemas.pharmacy import (
    PharmacyBrandingResponse,
    PharmacyProfileResponse,
    PharmacyProfileUpdate,
)

router = APIRouter(prefix="/pharmacy", tags=["Pharmacy Profile"])


@router.get("/branding", response_model=PharmacyBrandingResponse)
def get_pharmacy_branding() -> PharmacyBrandingResponse:
    """
    Public sign-in branding. The pharmacy is unknown before sign-in and this deployment
    serves several pharmacies, so it returns the neutral product name and never reveals
    any pharmacy's details.
    """
    return PharmacyBrandingResponse(name="PharmacyGuard")


def _get_profile(db: Session) -> PharmacyProfile:
    """Return the signed-in user's own pharmacy (scoped automatically by the session)."""
    profile = db.query(PharmacyProfile).first()
    if not profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy profile not found.")
    return profile

@router.get("/profile", response_model=PharmacyProfileResponse)
def get_pharmacy_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_pharmacy_admin),
) -> PharmacyProfileResponse:
    """Retrieve pharmacy details and statutory credentials for authorized administrators."""
    profile = _get_profile(db)
    return PharmacyProfileResponse.model_validate(profile)


@router.put("/profile", response_model=PharmacyProfileResponse)
def update_pharmacy_profile(
    payload: PharmacyProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_pharmacy_admin),
) -> PharmacyProfileResponse:
    """Update operating pharmacy details (requires pharmacy administrator authority)."""
    profile = _get_profile(db)
    fields = payload.model_dump(exclude_unset=True)
    if "customer_return_policy" in fields and "chief_pharmacist" not in {
        role.role_id for role in current_user.roles
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Chief Pharmacist may set the customer-return disposition policy.",
        )
    if "customer_return_policy" in fields and fields["customer_return_policy"] is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Customer-return disposition policy cannot be null.",
        )
    for field, val in fields.items():
        if isinstance(val, str):
            val = val.strip()
        setattr(profile, field, val)

    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="PHARMACY_PROFILE_UPDATED",
        entity_type="PharmacyProfile",
        entity_id=profile.id,
        details=json.dumps({"updated_fields": list(fields.keys())}),
    )
    db.add(audit_event)
    db.commit()
    db.refresh(profile)
    return PharmacyProfileResponse.model_validate(profile)
