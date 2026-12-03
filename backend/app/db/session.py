"""
Database Engine and Session Management.

Exports:
  engine        — SQLAlchemy Engine (psycopg sync)
  SessionLocal  — sessionmaker factory
  get_db()      — FastAPI dependency that yields a Session

Security DB helpers (used by security_service and pipeline):
  get_alerts, acknowledge_alert, resolve_alert
  get_blacklist, add_blacklist_entry, deactivate_blacklist_entry
  get_recent_detection_events, get_security_summary
  log_detection_event, upsert_security_alert
  get_registered_persons
"""
from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Generator, List, Optional, Tuple

import numpy as np
from dotenv import load_dotenv
from sqlalchemy import create_engine, text, update
from sqlalchemy.orm import Session, sessionmaker

load_dotenv()

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Engine & session factory
# ---------------------------------------------------------------------------

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/smart_attendance",
)

# If asyncpg or psycopg2 was passed in DATABASE_URL, switch to psycopg for the sync engine.
SYNC_DATABASE_URL = os.getenv("SYNC_DATABASE_URL", DATABASE_URL)
if "+asyncpg" in SYNC_DATABASE_URL:
    SYNC_DATABASE_URL = SYNC_DATABASE_URL.replace("+asyncpg", "+psycopg")
elif "+psycopg2" in SYNC_DATABASE_URL:
    SYNC_DATABASE_URL = SYNC_DATABASE_URL.replace("+psycopg2", "+psycopg")

engine = create_engine(
    SYNC_DATABASE_URL,
    pool_pre_ping=True,
    echo=False,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency: yields a synchronous SQLAlchemy Session.
    The session is closed in the finally block so the connection is
    returned to the pool regardless of success or error.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _alert_to_dict(alert) -> Dict[str, Any]:
    """Convert a SecurityAlert ORM object to a plain dict."""
    meta = getattr(alert, "metadata_", None)
    if not isinstance(meta, dict):
        meta = {}
    return {
        "id": str(alert.id),
        "alert_type": alert.alert_type,
        "severity": alert.severity,
        "status": alert.status,
        "camera_id": str(alert.camera_id),
        "blacklist_entry_id": str(alert.blacklist_entry_id) if getattr(alert, "blacklist_entry_id", None) else None,
        "student_id": str(alert.student_id) if getattr(alert, "student_id", None) else None,
        "person_name": meta.get("person_name"),
        "camera_location": meta.get("camera_location"),
        "dedup_key": alert.dedup_key,
        "first_seen_at": alert.first_seen_at.isoformat() if alert.first_seen_at else None,
        "last_seen_at": alert.last_seen_at.isoformat() if alert.last_seen_at else None,
        "occurrence_count": alert.occurrence_count,
        "max_similarity": alert.max_similarity,
        "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
        "resolved_at": alert.resolved_at.isoformat() if alert.resolved_at else None,
        "resolution_note": alert.resolution_note,
    }


# ---------------------------------------------------------------------------
# Security alert operations
# ---------------------------------------------------------------------------

def get_alerts(
    status: Optional[str] = None,
    severity: Optional[str] = None,
    db: Optional[Session] = None,
) -> List[Dict[str, Any]]:
    """Return security alerts, optionally filtered by status and/or severity."""
    from backend.app.models.security_alert import SecurityAlert

    def _run(session: Session) -> List[Dict[str, Any]]:
        q = session.query(SecurityAlert)
        if status:
            q = q.filter(SecurityAlert.status == status)
        if severity:
            q = q.filter(SecurityAlert.severity == severity)
        q = q.order_by(SecurityAlert.last_seen_at.desc())
        return [_alert_to_dict(a) for a in q.all()]

    if db is not None:
        return _run(db)
    with SessionLocal() as session:
        return _run(session)


def acknowledge_alert(
    alert_id: str,
    db: Optional[Session] = None,
) -> Optional[Dict[str, Any]]:
    """Set alert status to ACKNOWLEDGED. Raises ValueError if already RESOLVED."""
    from backend.app.models.security_alert import SecurityAlert

    def _run(session: Session) -> Optional[Dict[str, Any]]:
        try:
            alert = session.get(SecurityAlert, uuid.UUID(alert_id))
        except ValueError:
            return None
        if alert is None:
            return None
        if alert.status == "RESOLVED":
            raise ValueError("Cannot acknowledge a resolved alert")
        alert.status = "ACKNOWLEDGED"
        alert.acknowledged_at = datetime.now(timezone.utc)
        session.commit()
        session.refresh(alert)
        return _alert_to_dict(alert)

    if db is not None:
        return _run(db)
    with SessionLocal() as session:
        return _run(session)


def resolve_alert(
    alert_id: str,
    note: str,
    db: Optional[Session] = None,
) -> Optional[Dict[str, Any]]:
    """Set alert status to RESOLVED with an optional resolution note."""
    from backend.app.models.security_alert import SecurityAlert

    def _run(session: Session) -> Optional[Dict[str, Any]]:
        try:
            alert = session.get(SecurityAlert, uuid.UUID(alert_id))
        except ValueError:
            return None
        if alert is None:
            return None
        alert.status = "RESOLVED"
        alert.resolved_at = datetime.now(timezone.utc)
        alert.resolution_note = note
        session.commit()
        session.refresh(alert)
        return _alert_to_dict(alert)

    if db is not None:
        return _run(db)
    with SessionLocal() as session:
        return _run(session)


# ---------------------------------------------------------------------------
# Blacklist operations
# ---------------------------------------------------------------------------

def _blacklist_to_dict(entry) -> Dict[str, Any]:
    return {
        "id": str(entry.id),
        "full_name": entry.full_name,
        "reason": entry.reason,
        "category": entry.category,
        "severity": entry.severity,
        "status": entry.status,
        "notes": entry.notes,
        "created_at": entry.created_at.isoformat() if entry.created_at else None,
        "deactivated_at": entry.deactivated_at.isoformat() if entry.deactivated_at else None,
        # embedding_json is intentionally None — ArcFace vectors live in
        # face_embeddings (linked by blacklist_entry_id).  The legacy
        # FaceRecognizer.identify() checks this key; returning None causes it
        # to skip the cosine comparison, which is the correct safe fallback
        # until the security recognizer is updated to use face_repo.nearest().
        "embedding_json": None,
    }


def get_blacklist(
    status: Optional[str] = None,
    db: Optional[Session] = None,
) -> List[Dict[str, Any]]:
    """Return blacklist entries, optionally filtered by status."""
    from backend.app.models.blacklist import BlacklistEntry

    def _run(session: Session) -> List[Dict[str, Any]]:
        q = session.query(BlacklistEntry)
        if status:
            q = q.filter(BlacklistEntry.status == status)
        q = q.order_by(BlacklistEntry.created_at.desc())
        return [_blacklist_to_dict(b) for b in q.all()]

    if db is not None:
        return _run(db)
    with SessionLocal() as session:
        return _run(session)


def add_blacklist_entry(
    full_name: str,
    reason: str,
    severity: str = "CRITICAL",
    notes: Optional[str] = None,
    category: Optional[str] = None,
    created_by: Optional[uuid.UUID] = None,
    db: Optional[Session] = None,
) -> Dict[str, Any]:
    """Insert a new blacklist entry and return its dict representation."""
    from backend.app.models.blacklist import BlacklistEntry

    def _run(session: Session) -> Dict[str, Any]:
        entry = BlacklistEntry(
            full_name=full_name,
            reason=reason,
            category=category,
            severity=severity,
            status="ACTIVE",
            notes=notes,
            created_by=created_by,
        )
        session.add(entry)
        session.commit()
        session.refresh(entry)
        return _blacklist_to_dict(entry)

    if db is not None:
        return _run(db)
    with SessionLocal() as session:
        return _run(session)


def deactivate_blacklist_entry(
    entry_id: str,
    db: Optional[Session] = None,
) -> bool:
    """Soft-deactivate a blacklist entry and its face embeddings. Returns True if found."""
    from backend.app.models.blacklist import BlacklistEntry
    from backend.app.db.repositories.face_repo import deactivate_for_blacklist

    def _run(session: Session) -> bool:
        try:
            entry = session.get(BlacklistEntry, uuid.UUID(entry_id))
        except ValueError:
            return False
        if entry is None:
            return False
        entry.status = "INACTIVE"
        entry.deactivated_at = datetime.now(timezone.utc)
        deactivate_for_blacklist(session, entry.id)
        session.commit()
        return True

    if db is not None:
        return _run(db)
    with SessionLocal() as session:
        return _run(session)


# ---------------------------------------------------------------------------
# Detection event operations
# ---------------------------------------------------------------------------

def get_recent_detection_events(
    limit: int = 50,
    event_type: Optional[str] = None,
    camera_id: Optional[str] = None,
    db: Optional[Session] = None,
) -> List[Dict[str, Any]]:
    """Return recent detection events ordered by occurred_at DESC with camera and person details."""
    def _run(session: Session) -> List[Dict[str, Any]]:
        rows = session.execute(
            text(
                """
                SELECT
                    de.id,
                    de.occurred_at,
                    de.camera_id::text          AS camera_id,
                    c.name                      AS camera_name,
                    c.location                  AS camera_location,
                    de.event_type,
                    de.student_id::text         AS student_id,
                    de.blacklist_entry_id::text AS blacklist_entry_id,
                    COALESCE(s.name, b.full_name, 'Unknown Person') AS person_name,
                    s.student_id                AS student_code,
                    de.similarity,
                    de.bbox,
                    de.track_id
                FROM detection_events de
                LEFT JOIN cameras c ON c.id = de.camera_id
                LEFT JOIN students s ON s.id = de.student_id
                LEFT JOIN blacklist_entries b ON b.id = de.blacklist_entry_id
                WHERE (CAST(:event_type AS text) IS NULL OR de.event_type = CAST(:event_type AS text))
                  AND (CAST(:camera_id AS text) IS NULL OR de.camera_id::text = CAST(:camera_id AS text))
                ORDER BY de.occurred_at DESC
                LIMIT :limit
                """
            ),
            {"limit": limit, "event_type": event_type, "camera_id": camera_id},
        ).fetchall()
        return [
            {
                "id": r.id,
                "occurred_at": r.occurred_at.isoformat() if r.occurred_at else None,
                "camera_id": r.camera_id,
                "camera_name": r.camera_name,
                "camera_location": r.camera_location,
                "event_type": r.event_type,
                "student_id": r.student_id,
                "blacklist_entry_id": r.blacklist_entry_id,
                "person_name": r.person_name,
                "student_code": r.student_code,
                "similarity": r.similarity,
                "bbox": r.bbox,
                "track_id": r.track_id,
            }
            for r in rows
        ]

    if db is not None:
        return _run(db)
    with SessionLocal() as session:
        return _run(session)


def _normalize_uuid_str(value: Optional[str | uuid.UUID]) -> Optional[str]:
    """Return canonical UUID string or None if unset/invalid."""
    if value is None:
        return None
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        return None


def log_detection_event(
    camera_id: str,
    camera_location: str,
    event_type: str,
    person_name: str,
    similarity: float,
    student_id: Optional[str | uuid.UUID] = None,
    blacklist_entry_id: Optional[str | uuid.UUID] = None,
    track_id: Optional[str] = None,
    bbox: Optional[List[int]] = None,
    db: Optional[Session] = None,
) -> None:
    """
    Insert a detection_event row.

    Normalizes 'STUDENT' to 'RECOGNIZED' to satisfy chk_detection_events_type
    ('RECOGNIZED', 'UNKNOWN', 'BLACKLISTED'). Invalid camera_id values skip
    DB insertion rather than crashing callers without a DB camera row.
    """
    cam_uuid = _normalize_uuid_str(camera_id)
    if cam_uuid is None:
        logger.debug("log_detection_event: skipping invalid camera_id=%r", camera_id)
        return

    db_event_type = "RECOGNIZED" if event_type == "STUDENT" else event_type
    if db_event_type not in ("RECOGNIZED", "UNKNOWN", "BLACKLISTED"):
        logger.warning("log_detection_event: unsupported event_type=%r, mapping to UNKNOWN", event_type)
        db_event_type = "UNKNOWN"

    student_uuid = _normalize_uuid_str(student_id)
    blacklist_uuid = _normalize_uuid_str(blacklist_entry_id)
    safe_bbox = [int(v) for v in bbox] if bbox else None

    def _run(session: Session) -> None:
        try:
            session.execute(
                text(
                    """
                    INSERT INTO detection_events
                        (camera_id, event_type, student_id, blacklist_entry_id,
                         similarity, bbox, track_id, occurred_at, created_at)
                    VALUES
                        (CAST(:camera_id AS uuid), :event_type, CAST(:student_id AS uuid),
                         CAST(:blacklist_entry_id AS uuid), :similarity,
                         :bbox, :track_id, NOW(), NOW())
                    """
                ),
                {
                    "camera_id": cam_uuid,
                    "event_type": db_event_type,
                    "student_id": student_uuid,
                    "blacklist_entry_id": blacklist_uuid,
                    "similarity": similarity,
                    "bbox": safe_bbox,
                    "track_id": track_id[:40] if track_id else None,
                },
            )
            session.commit()
        except Exception as exc:
            session.rollback()
            logger.warning("log_detection_event: DB write failed: %s", exc)

    if db is not None:
        _run(db)
        return
    with SessionLocal() as session:
        _run(session)


def upsert_security_alert(
    alert_type: str,
    severity: str,
    camera_id: str,
    camera_location: str,
    person_name: str,
    dedup_key: str,
    window_seconds: int = 10,
    similarity: Optional[float] = None,
    blacklist_entry_id: Optional[str | uuid.UUID] = None,
    student_id: Optional[str | uuid.UUID] = None,
    db: Optional[Session] = None,
) -> Dict[str, Any]:
    """
    Insert a new security alert or bump occurrence_count on an existing
    unresolved one that shares the same dedup_key.

    Returns a dict with at minimum alert_type and dedup_key so callers can
    append it to an events list. camera_location and person_name are stored
    in the "metadata" JSONB column so no schema change is needed.
    """
    cam_uuid = _normalize_uuid_str(camera_id)
    if cam_uuid is None:
        logger.debug("upsert_security_alert: skipping invalid camera_id=%r", camera_id)
        return {}

    blacklist_uuid = _normalize_uuid_str(blacklist_entry_id)
    student_uuid = _normalize_uuid_str(student_id)
    safe_dedup_key = dedup_key[:128]
    now = datetime.now(timezone.utc)

    def _run(session: Session) -> None:
        try:
            session.execute(
                text(
                    """
                    INSERT INTO security_alerts
                        (id, alert_type, severity, status, camera_id,
                         blacklist_entry_id, student_id,
                         dedup_key, first_seen_at, last_seen_at,
                         occurrence_count, max_similarity, "metadata", created_at)
                    VALUES
                        (gen_random_uuid(), :alert_type, :severity, 'NEW',
                         CAST(:camera_id AS uuid), CAST(:blacklist_entry_id AS uuid),
                         CAST(:student_id AS uuid),
                         :dedup_key, :now, :now,
                         1, CAST(:similarity AS double precision),
                         jsonb_build_object(
                             'camera_location', CAST(:camera_location AS text),
                             'person_name',     CAST(:person_name AS text)
                         ),
                         :now)
                    ON CONFLICT (dedup_key) WHERE status <> 'RESOLVED'
                    DO UPDATE SET
                        last_seen_at     = :now,
                        occurrence_count = security_alerts.occurrence_count + 1,
                        max_similarity   = CASE
                            WHEN CAST(:similarity AS double precision) IS NULL THEN security_alerts.max_similarity
                            ELSE GREATEST(COALESCE(security_alerts.max_similarity, 0), CAST(:similarity AS double precision))
                        END,
                        "metadata"        = security_alerts."metadata" ||
                                           jsonb_build_object(
                                               'camera_location', CAST(:camera_location AS text),
                                               'person_name',     CAST(:person_name AS text)
                                           )
                    """
                ),
                {
                    "alert_type": alert_type,
                    "severity": severity,
                    "camera_id": cam_uuid,
                    "blacklist_entry_id": blacklist_uuid,
                    "student_id": student_uuid,
                    "dedup_key": safe_dedup_key,
                    "camera_location": camera_location,
                    "person_name": person_name,
                    "similarity": similarity,
                    "now": now,
                },
            )
            session.commit()
        except Exception as exc:
            session.rollback()
            logger.warning("upsert_security_alert: DB write failed: %s", exc)

    if db is not None:
        _run(db)
    else:
        with SessionLocal() as session:
            _run(session)

    return {
        "alert_type": alert_type,
        "severity": severity,
        "camera_id": camera_id,
        "dedup_key": safe_dedup_key,
        "person_name": person_name,
    }


# ---------------------------------------------------------------------------
# Security summary
# ---------------------------------------------------------------------------

def get_security_summary(db: Optional[Session] = None) -> Dict[str, Any]:
    """Return aggregate security KPIs from the database."""
    def _run(session: Session) -> Dict[str, Any]:
        try:
            row = session.execute(
                text(
                    """
                    SELECT
                        (SELECT COUNT(*) FROM security_alerts
                         WHERE status = 'NEW')                           AS active_alerts,
                        (SELECT COUNT(*) FROM security_alerts
                         WHERE status = 'ACKNOWLEDGED')                  AS acknowledged_alerts,
                        (SELECT COUNT(*) FROM blacklist_entries
                         WHERE status = 'ACTIVE')                        AS active_blacklist,
                        (SELECT COUNT(*) FROM detection_events
                         WHERE occurred_at > NOW() - INTERVAL '1 hour') AS events_last_hour,
                        (SELECT COUNT(*) FROM detection_events
                         WHERE occurred_at::date = CURRENT_DATE
                           AND event_type = 'UNKNOWN')                   AS unknown_today,
                        (SELECT COUNT(*) FROM detection_events
                         WHERE occurred_at::date = CURRENT_DATE
                           AND event_type = 'BLACKLISTED')               AS blacklisted_today
                    """
                )
            ).fetchone()
            return dict(row._mapping) if row else {}
        except Exception as exc:
            logger.warning("get_security_summary: query failed: %s", exc)
            return {}

    if db is not None:
        return _run(db)
    with SessionLocal() as session:
        return _run(session)


# ---------------------------------------------------------------------------
# Registered-persons lookup (used by legacy FaceRecognizer.identify())
# ---------------------------------------------------------------------------

def get_registered_persons(status: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Return students that have at least one active ArcFace embedding.

    The returned dicts contain 'embedding_json': None because the security
    recognizer's histogram approach is incompatible with the ArcFace vectors
    stored in face_embeddings.  The key is kept so FaceRecognizer.identify()
    can iterate without AttributeError — it will simply skip the None value.
    For proper pgvector matching, use face_repo.nearest() directly.
    """
    with SessionLocal() as db:
        try:
            rows = db.execute(
                text(
                    """
                    SELECT DISTINCT ON (s.id)
                        s.id        AS person_id,
                        s.name      AS name,
                        s.student_id AS student_id,
                        s.status    AS status
                    FROM students s
                    JOIN face_embeddings fe
                      ON fe.student_id = s.id
                     AND fe.is_active  = true
                    WHERE (:status IS NULL OR s.status = :status)
                    ORDER BY s.id
                    """
                ),
                {"status": status},
            ).fetchall()
            return [
                {
                    "person_id": str(r.person_id),
                    "name": r.name,
                    "student_id": r.student_id,
                    "embedding_json": None,  # see docstring
                }
                for r in rows
            ]
        except Exception as exc:
            logger.warning("get_registered_persons: query failed: %s", exc)
            return []
