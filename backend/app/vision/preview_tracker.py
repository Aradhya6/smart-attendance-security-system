"""
Lightweight face bounding-box tracker and smoother for webcam registration preview.

Keeps raw face detection results strictly separate from visually smoothed
tracking results. Registration sample validation in `face.py` continues to use
fresh `detect_single_face(frame)` and never relies on tracked boxes.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class PreviewTrackState:
    """Internal state for a single tracked face in the preview stream."""

    smoothed_bbox: List[float]  # [x1, y1, x2, y2]
    raw_bbox: List[int]
    velocity: Tuple[float, float] = (0.0, 0.0)
    last_detected_at: float = field(default_factory=time.monotonic)
    missed_frames: int = 0
    template_gray: Optional[np.ndarray] = None


@dataclass
class PreviewTrackingResult:
    """Result returned for each preview frame, separating raw detections from smoothed tracking."""

    status: str  # "DETECTED" | "TRACKING_HOLD" | "MULTIPLE_FACES" | "NO_FACE"
    detection_ran: bool
    raw_detections: List[List[int]]
    tracked_boxes: List[List[int]]
    missed_frames: int = 0


def _iou(a: List[float], b: List[float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def _clamp_bbox(bbox: List[float], width: int, height: int) -> List[int]:
    x1 = max(0, min(width - 2, int(round(bbox[0]))))
    y1 = max(0, min(height - 2, int(round(bbox[1]))))
    x2 = max(x1 + 1, min(width - 1, int(round(bbox[2]))))
    y2 = max(y1 + 1, min(height - 1, int(round(bbox[3]))))
    return [x1, y1, x2, y2]


class PreviewFaceTracker:
    """
    Lightweight preview tracker combining:
    - Intermittent SCRFD face detection (every `detect_interval` frames, or every frame when acquiring/holding)
    - Fast 0.25x grayscale template matching between detection frames
    - Adaptive EMA smoothing to reduce stationary jitter while following fast head motion
    - Strictly bounded hold timeout (`max_missed_frames` / `max_missed_seconds`) so stale boxes never persist
    """

    def __init__(
        self,
        detect_fn: Optional[Callable[[np.ndarray], list]] = None,
        detect_interval: int = 3,
        ema_alpha_slow: float = 0.35,
        ema_alpha_fast: float = 0.72,
        max_missed_frames: int = 6,
        max_missed_seconds: float = 0.45,
        min_template_confidence: float = 0.65,
    ) -> None:
        self._detect_fn = detect_fn
        self.detect_interval = max(1, detect_interval)
        self.ema_alpha_slow = ema_alpha_slow
        self.ema_alpha_fast = ema_alpha_fast
        self.max_missed_frames = max_missed_frames
        self.max_missed_seconds = max_missed_seconds
        self.min_template_confidence = min_template_confidence

        self._frame_idx = 0
        self._track: Optional[PreviewTrackState] = None
        self._last_status: str = "NO_FACE"

    def _run_detector(self, frame: np.ndarray) -> List[List[int]]:
        if self._detect_fn is None:
            from backend.app.vision.detector import detect_faces
            faces = detect_faces(frame)
        else:
            faces = self._detect_fn(frame)
        boxes: List[List[int]] = []
        for f in faces or []:
            bbox = getattr(f, "bbox", f)
            if bbox is not None and len(bbox) == 4:
                boxes.append([int(v) for v in bbox])
        return boxes

    def _extract_template(self, frame: np.ndarray, bbox: List[int]) -> Optional[np.ndarray]:
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = _clamp_bbox([float(v) for v in bbox], w, h)
        if x2 - x1 < 16 or y2 - y1 < 16:
            return None
        crop = frame[y1:y2, x1:x2]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, (max(8, (x2 - x1) // 4), max(8, (y2 - y1) // 4)), interpolation=cv2.INTER_AREA)
        return small

    def _track_intermediate(self, frame: np.ndarray, track: PreviewTrackState) -> Tuple[bool, List[float]]:
        """Lightweight 0.25x template-match shift between detection frames."""
        if track.template_gray is None:
            return False, track.smoothed_bbox

        h, w = frame.shape[:2]
        tx1, ty1, tx2, ty2 = _clamp_bbox(track.smoothed_bbox, w, h)
        bw = tx2 - tx1
        bh = ty2 - ty1
        margin_x = max(16, bw // 3)
        margin_y = max(16, bh // 3)

        sx1 = max(0, tx1 - margin_x)
        sy1 = max(0, ty1 - margin_y)
        sx2 = min(w, tx2 + margin_x)
        sy2 = min(h, ty2 + margin_y)

        roi = frame[sy1:sy2, sx1:sx2]
        if roi.size == 0:
            return False, track.smoothed_bbox

        roi_gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        roi_small = cv2.resize(
            roi_gray,
            (max(8, (sx2 - sx1) // 4), max(8, (sy2 - sy1) // 4)),
            interpolation=cv2.INTER_AREA,
        )
        tmpl = track.template_gray
        if roi_small.shape[0] <= tmpl.shape[0] or roi_small.shape[1] <= tmpl.shape[1]:
            return False, track.smoothed_bbox

        res = cv2.matchTemplate(roi_small, tmpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val < self.min_template_confidence:
            return False, track.smoothed_bbox

        nx1 = float(sx1 + max_loc[0] * 4)
        ny1 = float(sy1 + max_loc[1] * 4)
        nx2 = nx1 + bw
        ny2 = ny1 + bh
        alpha = self.ema_alpha_fast
        smoothed = [
            alpha * nx1 + (1.0 - alpha) * track.smoothed_bbox[0],
            alpha * ny1 + (1.0 - alpha) * track.smoothed_bbox[1],
            alpha * nx2 + (1.0 - alpha) * track.smoothed_bbox[2],
            alpha * ny2 + (1.0 - alpha) * track.smoothed_bbox[3],
        ]
        return True, smoothed

    def _log_status_change(self, new_status: str, details: str = "") -> None:
        if new_status != self._last_status:
            logger.debug("PreviewFaceTracker: %s -> %s %s", self._last_status, new_status, details)
            self._last_status = new_status

    def update(self, frame: np.ndarray, now: Optional[float] = None) -> PreviewTrackingResult:
        """
        Update tracker with a new preview frame and return both raw detections
        and visually smoothed tracked boxes.
        """
        if frame is None or frame.size == 0:
            return PreviewTrackingResult(
                status="NO_FACE",
                detection_ran=False,
                raw_detections=[],
                tracked_boxes=[],
            )

        t_now = time.monotonic() if now is None else now
        h, w = frame.shape[:2]
        self._frame_idx += 1

        # Always run fresh detection when no active track, when holding after a miss,
        # or on the configured detection cadence.
        should_detect = (
            self._track is None
            or self._track.missed_frames > 0
            or (self._frame_idx % self.detect_interval == 1)
            or self.detect_interval == 1
        )

        if should_detect:
            raw_boxes = self._run_detector(frame)

            if len(raw_boxes) > 1:
                self._track = None
                self._log_status_change("MULTIPLE_FACES", f"count={len(raw_boxes)}")
                return PreviewTrackingResult(
                    status="MULTIPLE_FACES",
                    detection_ran=True,
                    raw_detections=raw_boxes,
                    tracked_boxes=raw_boxes,
                )

            if len(raw_boxes) == 1:
                raw = raw_boxes[0]
                raw_f = [float(v) for v in raw]
                if self._track is None or _iou(self._track.smoothed_bbox, raw_f) < 0.15:
                    # New face or large jump: snap directly without lag
                    smoothed = list(raw_f)
                    vx, vy = 0.0, 0.0
                else:
                    prev = self._track.smoothed_bbox
                    prev_cx = (prev[0] + prev[2]) * 0.5
                    prev_cy = (prev[1] + prev[3]) * 0.5
                    new_cx = (raw_f[0] + raw_f[2]) * 0.5
                    new_cy = (raw_f[1] + raw_f[3]) * 0.5
                    vx = new_cx - prev_cx
                    vy = new_cy - prev_cy
                    move_dist = (vx * vx + vy * vy) ** 0.5
                    box_w = max(1.0, raw_f[2] - raw_f[0])
                    # Adaptive EMA: smooth when stationary, responsive when moving fast
                    alpha = self.ema_alpha_fast if move_dist > box_w * 0.08 else self.ema_alpha_slow
                    smoothed = [
                        alpha * raw_f[i] + (1.0 - alpha) * prev[i]
                        for i in range(4)
                    ]

                tmpl = self._extract_template(frame, raw)
                self._track = PreviewTrackState(
                    smoothed_bbox=smoothed,
                    raw_bbox=raw,
                    velocity=(vx, vy),
                    last_detected_at=t_now,
                    missed_frames=0,
                    template_gray=tmpl,
                )
                self._log_status_change("DETECTED")
                return PreviewTrackingResult(
                    status="DETECTED",
                    detection_ran=True,
                    raw_detections=raw_boxes,
                    tracked_boxes=[_clamp_bbox(smoothed, w, h)],
                )

            # 0 faces detected on this detection frame
            if self._track is not None:
                self._track.missed_frames += 1
                elapsed = t_now - self._track.last_detected_at
                if (
                    self._track.missed_frames <= self.max_missed_frames
                    and elapsed <= self.max_missed_seconds
                ):
                    self._log_status_change(
                        "TRACKING_HOLD",
                        f"missed={self._track.missed_frames} elapsed={elapsed:.2f}s",
                    )
                    return PreviewTrackingResult(
                        status="TRACKING_HOLD",
                        detection_ran=True,
                        raw_detections=[],
                        tracked_boxes=[_clamp_bbox(self._track.smoothed_bbox, w, h)],
                        missed_frames=self._track.missed_frames,
                    )
                # Timeout expired -> clear stale track
                self._track = None

            self._log_status_change("NO_FACE")
            return PreviewTrackingResult(
                status="NO_FACE",
                detection_ran=True,
                raw_detections=[],
                tracked_boxes=[],
            )

        # Intermediate frame (between detection intervals)
        assert self._track is not None
        elapsed = t_now - self._track.last_detected_at
        if elapsed > self.max_missed_seconds:
            self._track = None
            self._log_status_change("NO_FACE", "timeout_on_intermediate")
            return PreviewTrackingResult(
                status="NO_FACE",
                detection_ran=False,
                raw_detections=[],
                tracked_boxes=[],
            )

        ok, next_bbox = self._track_intermediate(frame, self._track)
        if ok:
            self._track.smoothed_bbox = next_bbox
        self._log_status_change("DETECTED")
        return PreviewTrackingResult(
            status="DETECTED",
            detection_ran=False,
            raw_detections=[],
            tracked_boxes=[_clamp_bbox(self._track.smoothed_bbox, w, h)],
        )


def draw_preview_overlay(frame: np.ndarray, result: PreviewTrackingResult) -> np.ndarray:
    """Draw smooth registration preview bounding box and tracking status on a copy of frame."""
    annotated = frame.copy()
    if result.status == "MULTIPLE_FACES":
        color = (0, 140, 255)  # orange
        label = "MULTIPLE FACES"
    elif result.status == "TRACKING_HOLD":
        color = (0, 200, 255)  # amber
        label = "HOLD"
    elif result.status == "DETECTED":
        color = (235, 165, 55)  # clean sky-blue BGR
        label = "FACE TRACKED"
    else:
        return annotated

    for box in result.tracked_boxes:
        x1, y1, x2, y2 = box
        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
        cv2.putText(
            annotated,
            label,
            (x1, max(18, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            color,
            2,
            cv2.LINE_AA,
        )
    return annotated
