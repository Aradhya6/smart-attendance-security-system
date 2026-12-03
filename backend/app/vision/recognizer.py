
"""Face recognition components for Attendance and Security.

Security and Attendance recognition both use InsightFace ArcFace embeddings
and PostgreSQL pgvector nearest-neighbor search. Histogram-based recognition
has been retired.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import text

from ..core.config import get_settings as _get_settings
from ..db.session import SessionLocal
from .embedder import embed_face

logger = logging.getLogger(__name__)


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    a = np.asarray(vec_a, dtype=np.float32)
    b = np.asarray(vec_b, dtype=np.float32)
    if a.shape != b.shape:
        raise ValueError(f"Vector dimensions differ: {a.shape} vs {b.shape}")
    norm_a = float(np.linalg.norm(a))
    norm_b = float(np.linalg.norm(b))

    if norm_a < 1e-12 or norm_b < 1e-12:
        return 0.0

    return float(np.dot(a, b) / (norm_a * norm_b))


# ============================================================
# SHARED RECOGNITION DATA STRUCTURES & DECISION LOGIC
# Uses InsightFace embeddings and pgvector search results.
# ============================================================

@dataclass
class IdentityCandidate:
    """Aggregated similarity result for a single identity."""

    student_id: Optional[uuid.UUID]
    blacklist_entry_id: Optional[uuid.UUID]
    similarity: float

    @property
    def kind(self) -> str:
        if self.blacklist_entry_id is not None:
            return "BLACKLISTED"
        return "STUDENT"


@dataclass
class FaceResult:
    """
    Decision result for a detected face.

    student_id: business student ID, not the internal UUID.
    _student_uuid: internal UUID, not exposed through the API.
    """

    recognized: bool
    kind: str
    student_id: Optional[str]
    name: Optional[str]
    similarity: float
    bbox: List[int]
    det_score: float
    _student_uuid: Optional[uuid.UUID] = field(default=None, repr=False)


def aggregate_candidates(
    raw_results: List[
        Tuple[Optional[uuid.UUID], Optional[uuid.UUID], float]
    ],
) -> List[IdentityCandidate]:
    """Keep the highest similarity score for each identity."""

    scores: dict[tuple, float] = {}

    for sid, blid, sim in raw_results:
        key = (sid, blid)
        scores[key] = max(scores.get(key, -1.0), float(sim))

    candidates = [
        IdentityCandidate(
            student_id=key[0],
            blacklist_entry_id=key[1],
            similarity=value,
        )
        for key, value in scores.items()
    ]

    candidates.sort(key=lambda candidate: candidate.similarity, reverse=True)

    return candidates


def decide(
    candidates: List[IdentityCandidate],
    threshold: float,
    margin: float = 0.05,
) -> Tuple[bool, str, Optional[IdentityCandidate]]:
    """Apply similarity threshold and ambiguity checks."""

    if not candidates:
        return False, "UNKNOWN", None

    best = candidates[0]

    if best.similarity < threshold:
        return False, "UNKNOWN", None

    for candidate in candidates[1:]:
        if (
            candidate.student_id != best.student_id
            or candidate.blacklist_entry_id != best.blacklist_entry_id
        ):
            gap = best.similarity - candidate.similarity

            if gap < margin:
                logger.debug(
                    "Ambiguous identity: gap %.4f < margin %.4f",
                    gap,
                    margin,
                )
                return False, "UNKNOWN", None

            break

    return True, best.kind, best


class FaceRecognizer:
    """ArcFace + pgvector face recognizer for single-face identification.

    Note: ``SecurityVisionPipeline`` invokes ``embed_face()``,
    ``face_repo.nearest()``, ``aggregate_candidates()``, and ``decide()``
    directly; this class is provided as a clean ArcFace-backed facade for
    callers that expect ``FaceRecognizer.identify(frame, detected_face)``.
    """

    def __init__(
        self,
        threshold: Optional[float] = None,
        margin: Optional[float] = None,
        top_k: Optional[int] = None,
        db_session_factory=None,
        registry=None,
    ) -> None:
        settings = _get_settings()
        self.threshold = (
            float(threshold)
            if threshold is not None
            else float(settings.recognition_threshold)
        )
        self.margin = (
            float(margin)
            if margin is not None
            else float(settings.recognition_margin)
        )
        self.top_k = max(
            1,
            int(top_k if top_k is not None else settings.top_k),
        )
        self.db_session_factory = db_session_factory or SessionLocal
        self.registry = registry

    @staticmethod
    def _unknown(similarity: float = 0.0) -> Dict[str, Any]:
        return {
            "kind": "UNKNOWN",
            "person_id": None,
            "person_name": "Unknown Person",
            "similarity": round(max(0.0, float(similarity)), 3),
            "is_suspicious": True,
        }

    def identify(self, frame: np.ndarray, detected_face=None) -> Dict[str, Any]:
        """Identify a detected face using ArcFace embeddings and pgvector."""
        if detected_face is None or frame is None or getattr(frame, "size", 0) == 0:
            return self._unknown()

        embedding_result = embed_face(
            frame,
            detected_face,
            registry=self.registry,
        )
        if embedding_result is None:
            return self._unknown()

        try:
            from backend.app.db.repositories.face_repo import nearest

            with self.db_session_factory() as db:
                raw_candidates = nearest(db, embedding_result.vector, k=self.top_k)
                candidates = aggregate_candidates(raw_candidates)
                accepted, kind, best = decide(
                    candidates,
                    threshold=self.threshold,
                    margin=self.margin,
                )

                if not accepted or best is None:
                    score = candidates[0].similarity if candidates else 0.0
                    return self._unknown(score)

                if kind == "BLACKLISTED":
                    row = db.execute(
                        text(
                            """
                            SELECT full_name
                            FROM blacklist_entries
                            WHERE id = :identity_id
                              AND status = 'ACTIVE'
                            """
                        ),
                        {"identity_id": best.blacklist_entry_id},
                    ).first()
                    if row is None:
                        return self._unknown(best.similarity)
                    return {
                        "kind": "BLACKLISTED",
                        "person_id": str(best.blacklist_entry_id),
                        "person_name": row.full_name,
                        "similarity": round(float(best.similarity), 3),
                        "is_suspicious": True,
                    }

                row = db.execute(
                    text(
                        """
                        SELECT id, student_id, name
                        FROM students
                        WHERE id = :identity_id
                          AND status = 'ACTIVE'
                        """
                    ),
                    {"identity_id": best.student_id},
                ).first()
                if row is None:
                    return self._unknown(best.similarity)

                return {
                    "kind": "STUDENT",
                    "person_id": row.student_id,
                    "student_id": row.student_id,
                    "person_name": row.name,
                    "similarity": round(float(best.similarity), 3),
                    "is_suspicious": False,
                }

        except Exception:
            logger.exception("ArcFace security recognition failed")
            return self._unknown()
