"""
Security & Blacklist API endpoints.

Provides:
  - GET  /security/summary           — Security KPIs
  - GET  /security/events            — Recent detection events
  - GET  /security/tracking          — Cross-camera person/track sighting history
  - POST /security/identify          — Single-image security scan (detect/embed/match/alert)
  - GET  /blacklist                  — List blacklist entries
  - POST /blacklist                  — Enroll blacklist entry with photograph + embedding (ADMIN)
  - POST /blacklist/{id}/deactivate  — Deactivate blacklist entry + embeddings (ADMIN)
  - DELETE /blacklist/{id}           — Alias for deactivation (ADMIN)
"""
from __future__ import annotations

import base64
import uuid
from typing import Any, Dict, List, Optional

import cv2
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.deps import get_db, require_role
from backend.app.models.camera import Camera
from backend.app.models.user import User
from backend.app.services.audit_service import create_audit_log
from backend.app.services.security_service import BlacklistEnrollmentError, security_service

router = APIRouter(tags=["Security"])


@router.get("/security/summary")
def get_security_summary_endpoint(
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "SECURITY")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return aggregate security KPIs."""
    return security_service.get_summary(db=db)


@router.get("/security/events")
def get_security_events_endpoint(
    limit: int = Query(50, ge=1, le=200),
    event_type: Optional[str] = Query(None, pattern="^(RECOGNIZED|UNKNOWN|BLACKLISTED)$"),
    camera_id: Optional[str] = Query(None),
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "SECURITY")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Return recent security detection events."""
    return security_service.get_recent_events(
        limit=limit,
        event_type=event_type,
        camera_id=camera_id,
        db=db,
    )


@router.get("/security/tracking")
def get_security_tracking_endpoint(
    q: str = Query("", description="Person name, student ID, or track ID search term"),
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "SECURITY")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Return cross-camera sighting timeline matching person name, student ID, or track ID."""
    return security_service.get_person_tracking_history(q.strip(), db=db)


@router.post("/security/identify")
async def security_identify_image(
    photo: Optional[UploadFile] = File(None, description="JPEG/PNG image <= 5MB"),
    file: Optional[UploadFile] = File(None, description="JPEG/PNG image alias <= 5MB"),
    camera_id: Optional[uuid.UUID] = Form(None, description="Designated camera UUID"),
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "SECURITY")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Run the SecurityVisionPipeline on a single uploaded image.
    Logs detection events and deduplicated security alerts to PostgreSQL.
    Never returns face embedding vectors.
    """
    from backend.app.vision.image_io import MAX_UPLOAD_BYTES, safe_decode_upload
    from backend.app.vision.model_registry import ModelRegistry
    from backend.app.vision.pipeline import SecurityVisionPipeline

    target_file = photo or file
    if target_file is None:
        raise HTTPException(status_code=400, detail="No image file provided.")

    if target_file.content_type and target_file.content_type not in (
        "image/jpeg",
        "image/jpg",
        "image/png",
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {target_file.content_type}. Only JPEG and PNG are accepted.",
        )

    raw_bytes = await target_file.read()
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Image exceeds 5 MB limit.")

    decoded = safe_decode_upload(raw_bytes)
    if not decoded.ok or decoded.image is None:
        raise HTTPException(status_code=422, detail=f"Image rejected: {decoded.reason}")

    settings = get_settings()
    resolved_cam_id = settings.default_camera_id
    resolved_cam_location = settings.default_camera_location

    if camera_id is not None:
        cam = db.get(Camera, camera_id)
        if cam is None:
            raise HTTPException(status_code=404, detail="Camera not found")
        resolved_cam_id = str(cam.id)
        resolved_cam_location = cam.location
    else:
        cam = (
            db.query(Camera)
            .filter(Camera.enabled.is_(True))
            .order_by(Camera.name)
            .first()
        )
        if cam is not None:
            resolved_cam_id = str(cam.id)
            resolved_cam_location = cam.location

    pipeline = SecurityVisionPipeline(
        db_session_factory=None,
        threshold=settings.recognition_threshold,
        margin=settings.recognition_margin,
        top_k=settings.top_k,
        registry=ModelRegistry.instance(),
    )
    annotated, alerts = pipeline.process_frame(
        decoded.image,
        camera_id=resolved_cam_id,
        camera_location=resolved_cam_location,
        db=db,
    )

    annotated_b64: Optional[str] = None
    if annotated is not None and annotated.size > 0:
        ok, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            annotated_b64 = base64.b64encode(buf.tobytes()).decode("ascii")

    faces = [
        {
            "kind": d["kind"],
            "person_id": d["person_id"],
            "person_name": d["person_name"],
            "similarity": round(float(d["similarity"]), 4),
            "is_suspicious": bool(d["is_suspicious"]),
            "bbox": list(d["bbox"]),
        }
        for d in pipeline.last_detections
    ]

    return {
        "camera_id": resolved_cam_id,
        "camera_location": resolved_cam_location,
        "faces": faces,
        "alerts": alerts,
        "annotated_image_b64": annotated_b64,
    }


@router.get("/blacklist")
def list_blacklist(
    status_filter: Optional[str] = Query(
        None, alias="status", pattern="^(ACTIVE|INACTIVE)$"
    ),
    current_user: User = Depends(require_role("ADMIN", "OPERATOR", "SECURITY")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """List blacklist entries, optionally filtered by ACTIVE/INACTIVE."""
    return security_service.get_blacklist_entries(status=status_filter, db=db)


@router.post("/blacklist", status_code=status.HTTP_201_CREATED)
async def enroll_blacklist_entry(
    request: Request,
    full_name: str = Form(..., description="Full name of blacklisted person"),
    reason: str = Form(..., description="Reason for blacklisting"),
    severity: str = Form("CRITICAL", description="HIGH or CRITICAL"),
    category: Optional[str] = Form(None, description="Optional category"),
    notes: Optional[str] = Form(None, description="Optional notes"),
    photo: Optional[UploadFile] = File(None, description="Face photo (JPEG or PNG, max 5MB)"),
    file: Optional[UploadFile] = File(None, description="Face photo alias (JPEG or PNG, max 5MB)"),
    current_user: User = Depends(require_role("ADMIN", "SECURITY")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Enroll a new blacklist person with a photograph.
    Validates image quality, detects a single face, stores a 512-d normalized
    ArcFace embedding in PostgreSQL via face_repo, and avoids duplicates.
    """
    target_file = photo or file
    if target_file is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No image file provided. Please upload a face photo.",
        )

    raw_bytes = await target_file.read()
    client_ip = request.client.host if request.client else "unknown"

    try:
        return security_service.enroll_blacklist_with_photo(
            full_name=full_name,
            reason=reason,
            raw_bytes=raw_bytes,
            content_type=target_file.content_type,
            severity=severity,
            category=category,
            notes=notes,
            actor_user_id=current_user.id,
            client_ip=client_ip,
            db=db,
        )
    except BlacklistEnrollmentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post("/blacklist/{entry_id}/deactivate")
@router.delete("/blacklist/{entry_id}")
def deactivate_blacklist(
    entry_id: str,
    request: Request,
    current_user: User = Depends(require_role("ADMIN", "SECURITY")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Soft-deactivate a blacklist entry and all associated face embeddings."""
    ok = security_service.deactivate_blacklist(entry_id, db=db)
    if not ok:
        raise HTTPException(status_code=404, detail="Blacklist entry not found")

    client_ip = request.client.host if request.client else "unknown"
    create_audit_log(
        db=db,
        action="BLACKLIST_DEACTIVATE",
        entity_type="BLACKLIST",
        actor_user_id=current_user.id,
        entity_id=entry_id,
        ip=client_ip,
    )
    return {"id": entry_id, "status": "INACTIVE"}
