from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.core.deps import get_db, require_role
from backend.app.models.user import User
from ...services.security_service import security_service

router = APIRouter(prefix="/alerts", tags=["Security Alerts"])


class AlertResolvePayload(BaseModel):
    resolution_note: str


@router.get("")
def get_alerts(
    status: Optional[str] = Query(None, pattern="^(NEW|ACKNOWLEDGED|RESOLVED)$"),
    severity: Optional[str] = Query(None, pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$"),
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "SECURITY")),
    db: Session = Depends(get_db),
):
    return security_service.get_all_alerts(status=status, severity=severity, db=db)


@router.post("/{alert_id}/acknowledge")
def acknowledge_alert(
    alert_id: str,
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "SECURITY")),
    db: Session = Depends(get_db),
):
    try:
        updated = security_service.acknowledge(alert_id, db=db)
        if not updated:
            raise HTTPException(status_code=404, detail="Alert not found")
        return updated
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/{alert_id}/resolve")
def resolve_alert(
    alert_id: str,
    payload: AlertResolvePayload,
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "SECURITY")),
    db: Session = Depends(get_db),
):
    try:
        updated = security_service.resolve(alert_id, payload.resolution_note, db=db)
        if not updated:
            raise HTTPException(status_code=404, detail="Alert not found")
        return updated
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
