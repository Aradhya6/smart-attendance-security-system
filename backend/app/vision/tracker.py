
"""Face tracking for Attendance and Security workflows."""

from __future__ import annotations

import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any

from backend.app.vision.recognizer import FaceResult


# ============================================================
# ATTENDANCE TRACKER
# IoU-based association and consecutive-frame confirmation.
# ============================================================

IOU_MIN = 0.3
TRACK_TIMEOUT_SECONDS = 1.5


@dataclass
class AttendanceTrack:
    """Internal state for an attendance face track."""

    track_id: str
    bbox: List[int]
    last_seen: float = field(default_factory=time.monotonic)
    last_kind: Optional[str] = None
    last_student_uuid: Optional[uuid.UUID] = None
    consecutive_count: int = 0
    confirmed: bool = False

    def update(self, result: FaceResult, confirm_frames: int) -> None:
        self.bbox = result.bbox
        self.last_seen = time.monotonic()

        same_identity = (
            result.kind == self.last_kind
            and (
                result.kind == "UNKNOWN"
                or (
                    result._student_uuid is not None
                    and result._student_uuid == self.last_student_uuid
                )
            )
        )

        if same_identity:
            self.consecutive_count += 1
        else:
            self.consecutive_count = 1
            self.confirmed = False

        self.last_kind = result.kind
        self.last_student_uuid = result._student_uuid

        if self.consecutive_count >= confirm_frames:
            self.confirmed = True


def _iou(a: List[int], b: List[int]) -> float:
    """Compute IoU of two bounding boxes [x1, y1, x2, y2]."""

    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)

    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)

    if inter == 0:
        return 0.0

    area_a = (ax2 - ax1) * (ay2 - ay1)
    area_b = (bx2 - bx1) * (by2 - by1)

    union = area_a + area_b - inter

    return inter / union if union > 0 else 0.0


class SimpleTracker:
    """Attendance tracker using IoU and identity confirmation."""

    def __init__(self, confirm_frames: int = 3) -> None:
        self.confirm_frames = confirm_frames
        self._tracks: Dict[str, AttendanceTrack] = {}
        self._next_id = 0

    def update(
        self,
        results: List[FaceResult],
    ) -> List[tuple]:
        """
        Return (track_id, FaceResult, confirmed) for each detection.
        """

        now = time.monotonic()

        # Remove stale tracks.
        stale = [
            tid
            for tid, track in self._tracks.items()
            if now - track.last_seen > TRACK_TIMEOUT_SECONDS
        ]

        for tid in stale:
            del self._tracks[tid]

        output = []
        matched_track_ids = set()

        for result in results:
            best_tid = None
            best_iou = IOU_MIN

            for tid, track in self._tracks.items():
                if tid in matched_track_ids:
                    continue

                overlap = _iou(result.bbox, track.bbox)

                if overlap > best_iou:
                    best_iou = overlap
                    best_tid = tid

            if best_tid is not None:
                matched_track_ids.add(best_tid)
                track = self._tracks[best_tid]
                track.update(result, self.confirm_frames)

                output.append(
                    (best_tid, result, track.confirmed)
                )
            else:
                tid = f"T{self._next_id:04d}"
                self._next_id += 1

                track = AttendanceTrack(
                    track_id=tid,
                    bbox=result.bbox,
                )
                track.update(result, self.confirm_frames)
                self._tracks[tid] = track

                output.append((tid, result, track.confirmed))

        return output


# ============================================================
# SECURITY TRACKER
# Centroid-distance association for security detections.
# ============================================================

@dataclass
class SecurityTrack:
    """Internal state for a security tracking result."""

    track_id: str
    bbox: Tuple[int, int, int, int]
    kind: str
    person_name: str
    similarity: float
    first_seen: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    consecutive_frames: int = 1
    person_id: Optional[str] = None
    student_uuid: Optional[uuid.UUID] = None
    blacklist_entry_id: Optional[uuid.UUID] = None

    @property
    def centroid(self) -> Tuple[float, float]:
        x, y, w, h = self.bbox
        return (
            x + w / 2.0,
            y + h / 2.0,
        )


class SecurityTracker:
    """Security tracker using centroid-distance association."""

    def __init__(
        self,
        max_distance: float = 100.0,
        max_disappeared_seconds: float = 2.0,
    ):
        self.next_track_id = 1
        self.tracks: Dict[str, SecurityTrack] = {}
        self.max_distance = max_distance
        self.max_disappeared_seconds = max_disappeared_seconds

    def update(
        self,
        detections: List[Dict[str, Any]],
    ) -> List[SecurityTrack]:

        now = time.time()

        if not detections:
            self._prune(now)
            return list(self.tracks.values())

        det_centroids = [
            (
                d["bbox"][0] + d["bbox"][2] / 2.0,
                d["bbox"][1] + d["bbox"][3] / 2.0,
            )
            for d in detections
        ]

        matched_dets = set()

        for track_id, track in list(self.tracks.items()):
            track_centroid = track.centroid
            best_distance = float("inf")
            best_index = -1

            for index, det_centroid in enumerate(det_centroids):
                if index in matched_dets:
                    continue

                distance = math.hypot(
                    track_centroid[0] - det_centroid[0],
                    track_centroid[1] - det_centroid[1],
                )

                if (
                    distance < best_distance
                    and distance <= self.max_distance
                ):
                    best_distance = distance
                    best_index = index

            if best_index != -1:
                matched_dets.add(best_index)
                detection = detections[best_index]

                track.bbox = detection["bbox"]
                track.kind = detection["kind"]
                track.person_name = detection["person_name"]
                track.similarity = detection["similarity"]
                track.person_id = detection.get("person_id")
                track.student_uuid = detection.get("student_uuid")
                track.blacklist_entry_id = detection.get("blacklist_entry_id")
                track.last_seen = now
                track.consecutive_frames += 1

        for index, detection in enumerate(detections):
            if index not in matched_dets:
                track_id = f"trk-{self.next_track_id}"
                self.next_track_id += 1

                self.tracks[track_id] = SecurityTrack(
                    track_id=track_id,
                    bbox=detection["bbox"],
                    kind=detection["kind"],
                    person_name=detection["person_name"],
                    similarity=detection["similarity"],
                    person_id=detection.get("person_id"),
                    student_uuid=detection.get("student_uuid"),
                    blacklist_entry_id=detection.get("blacklist_entry_id"),
                )

        self._prune(now)

        return list(self.tracks.values())

    def _prune(self, now: float) -> None:
        dead = [
            track_id
            for track_id, track in self.tracks.items()
            if now - track.last_seen > self.max_disappeared_seconds
        ]

        for track_id in dead:
            del self.tracks[track_id]
