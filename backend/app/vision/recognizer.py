
"""Face recognition components for Attendance and Security."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from ..core.config import settings
from ..db.session import get_registered_persons, get_blacklist

logger = logging.getLogger(__name__)


# ============================================================
# SECURITY RECOGNIZER
# Uses histogram embeddings and security database records.
# ============================================================

def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    dot = np.dot(vec_a, vec_b)
    norm_a = np.linalg.norm(vec_a)
    norm_b = np.linalg.norm(vec_b)

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return float(dot / (norm_a * norm_b))


class FaceRecognizer:
    def __init__(self, threshold: float = settings.FACE_MATCH_THRESHOLD):
        self.threshold = threshold

    def extract_embedding(self, face_chip: np.ndarray) -> List[float]:
        """Extract a normalized 512-dimensional histogram embedding."""

        if face_chip is None or face_chip.size == 0:
            return [0.0] * 512

        gray = (
            cv2.cvtColor(face_chip, cv2.COLOR_BGR2GRAY)
            if len(face_chip.shape) == 3
            else face_chip
        )
        resized = cv2.resize(gray, (64, 64))

        blocks = []

        for r in range(4):
            for c in range(4):
                block = resized[
                    r * 16:(r + 1) * 16,
                    c * 16:(c + 1) * 16,
                ]
                hist = cv2.calcHist(
                    [block], [0], None, [32], [0, 256]
                ).flatten()
                blocks.append(hist)

        embedding = np.concatenate(blocks)
        norm = np.linalg.norm(embedding)

        if norm > 0:
            embedding = embedding / norm

        return embedding.tolist()

    def identify(self, face_chip: np.ndarray) -> Dict[str, Any]:
        """Identify a face against blacklist and registered persons."""

        embedding = np.array(self.extract_embedding(face_chip))

        best_similarity = -1.0
        match_kind = "UNKNOWN"
        match_id = None
        match_name = "Unknown Person"

        # Check blacklist first.
        active_blacklist = get_blacklist(status="ACTIVE")

        for blk in active_blacklist:
            emb_json = blk.get("embedding_json")

            if emb_json:
                try:
                    ref_emb = np.array(json.loads(emb_json))
                    sim = cosine_similarity(embedding, ref_emb)

                    if sim > best_similarity:
                        best_similarity = sim

                        if sim >= self.threshold:
                            match_kind = "BLACKLISTED"
                            match_id = blk["id"]
                            match_name = blk["full_name"]

                except Exception:
                    logger.exception("Invalid blacklist embedding")

        # Check registered persons if not blacklisted.
        if match_kind != "BLACKLISTED":
            active_students = get_registered_persons(status="ACTIVE")

            for std in active_students:
                emb_json = std.get("embedding_json")

                if emb_json:
                    try:
                        ref_emb = np.array(json.loads(emb_json))
                        sim = cosine_similarity(embedding, ref_emb)

                        if sim > best_similarity and sim >= self.threshold:
                            best_similarity = sim
                            match_kind = "STUDENT"
                            match_id = std["person_id"]
                            match_name = std["name"]

                    except Exception:
                        logger.exception("Invalid registered-person embedding")

        similarity_score = max(
            0.0,
            best_similarity if best_similarity > 0 else 0.25,
        )

        return {
            "kind": match_kind,
            "person_id": match_id,
            "person_name": match_name,
            "similarity": round(similarity_score, 3),
            "is_suspicious": match_kind in ("UNKNOWN", "BLACKLISTED"),
            "embedding": embedding.tolist(),
        }


# ============================================================
# ATTENDANCE RECOGNIZER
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
        scores[key] = max(scores.get(key, -1.0), sim)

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
