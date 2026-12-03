"""
Tests for PreviewFaceTracker: stationary jitter smoothing, slow/fast movement,
temporary occlusion hold, timeout removal when face leaves, and multi-face handling.
"""
from types import SimpleNamespace
import cv2
import numpy as np

from backend.app.vision.preview_tracker import PreviewFaceTracker, draw_preview_overlay


def _make_textured_frame(face_x: int, face_y: int, face_w: int = 160, face_h: int = 160) -> np.ndarray:
    frame = np.full((480, 640, 3), 60, dtype=np.uint8)
    cv2.rectangle(frame, (face_x, face_y), (face_x + face_w, face_y + face_h), (200, 175, 155), -1)
    cv2.circle(frame, (face_x + face_w // 3, face_y + face_h // 3), 12, (30, 30, 30), -1)
    cv2.circle(frame, (face_x + 2 * face_w // 3, face_y + face_h // 3), 12, (30, 30, 30), -1)
    cv2.line(
        frame,
        (face_x + face_w // 4, face_y + 2 * face_h // 3),
        (face_x + 3 * face_w // 4, face_y + 2 * face_h // 3),
        (40, 40, 40),
        4,
    )
    return frame


def test_stationary_face_smoothing_reduces_jitter():
    """Stationary face with detector jitter produces smoother tracked_boxes than raw_detections."""
    jitter_boxes = [
        [200, 140, 360, 300],
        [208, 145, 368, 305],
        [195, 136, 355, 296],
        [206, 143, 366, 303],
    ]
    idx = {"i": 0}

    def fake_detect(_frame):
        b = jitter_boxes[min(idx["i"], len(jitter_boxes) - 1)]
        idx["i"] += 1
        return [SimpleNamespace(bbox=b)]

    tracker = PreviewFaceTracker(detect_fn=fake_detect, detect_interval=1)
    frame = _make_textured_frame(200, 140)

    raw_x1 = []
    tracked_x1 = []
    for k in range(len(jitter_boxes)):
        res = tracker.update(frame, now=1.0 + k * 0.05)
        assert res.status == "DETECTED"
        assert res.detection_ran is True
        raw_x1.append(res.raw_detections[0][0])
        tracked_x1.append(res.tracked_boxes[0][0])

    raw_span = max(raw_x1) - min(raw_x1)
    tracked_span = max(tracked_x1) - min(tracked_x1)
    assert tracked_span < raw_span


def test_slow_and_fast_head_movement_tracking():
    """Tracker follows both slow and fast movement across detection & intermediate frames."""
    pos = {"x": 180}

    def fake_detect(_frame):
        return [SimpleNamespace(bbox=[pos["x"], 140, pos["x"] + 160, 300])]

    tracker = PreviewFaceTracker(detect_fn=fake_detect, detect_interval=3)

    # Slow movement: 4px per frame
    for step in range(6):
        pos["x"] = 180 + step * 4
        frame = _make_textured_frame(pos["x"], 140)
        res = tracker.update(frame, now=10.0 + step * 0.033)
        assert res.status == "DETECTED"
        assert len(res.tracked_boxes) == 1

    # Fast movement: jump +60px on next detection frame
    pos["x"] = 270
    frame_fast = _make_textured_frame(pos["x"], 140)
    # Advance to next detection frame
    res_fast = None
    for step in range(3):
        res_fast = tracker.update(frame_fast, now=10.3 + step * 0.033)
        if res_fast.detection_ran:
            break
    assert res_fast is not None and res_fast.detection_ran is True
    assert res_fast.raw_detections == [[270, 140, 430, 300]]
    # Adaptive alpha should move tracked box substantially toward 270
    assert res_fast.tracked_boxes[0][0] > 235


def test_temporary_occlusion_holds_briefly_then_recovers():
    """Brief miss enters TRACKING_HOLD with last valid box, then recovers to DETECTED."""
    visible = {"on": True}

    def fake_detect(_frame):
        if visible["on"]:
            return [SimpleNamespace(bbox=[200, 140, 360, 300])]
        return []

    tracker = PreviewFaceTracker(
        detect_fn=fake_detect,
        detect_interval=3,
        max_missed_frames=5,
        max_missed_seconds=0.45,
    )
    frame = _make_textured_frame(200, 140)

    r1 = tracker.update(frame, now=1.0)
    assert r1.status == "DETECTED"

    # Simulate temporary occlusion for 2 frames
    visible["on"] = False
    # Advance past intermediate frames until detector runs and misses
    r_hold = tracker.update(frame, now=1.05)
    if r_hold.status == "DETECTED":
        r_hold = tracker.update(frame, now=1.10)
    if r_hold.status == "DETECTED":
        r_hold = tracker.update(frame, now=1.15)
    assert r_hold.status == "TRACKING_HOLD"
    assert r_hold.raw_detections == []
    assert len(r_hold.tracked_boxes) == 1

    # Face returns -> immediately recovers to DETECTED
    visible["on"] = True
    r_rec = tracker.update(frame, now=1.20)
    assert r_rec.status == "DETECTED"
    assert r_rec.detection_ran is True
    assert r_rec.raw_detections == [[200, 140, 360, 300]]


def test_face_leaving_frame_expires_stale_box():
    """Once timeout or max_missed_frames expires, box is removed (NO_FACE)."""
    visible = {"on": True}

    def fake_detect(_frame):
        return [SimpleNamespace(bbox=[200, 140, 360, 300])] if visible["on"] else []

    tracker = PreviewFaceTracker(
        detect_fn=fake_detect,
        detect_interval=1,
        max_missed_frames=3,
        max_missed_seconds=0.30,
    )
    frame = _make_textured_frame(200, 140)
    assert tracker.update(frame, now=1.0).status == "DETECTED"

    visible["on"] = False
    # Misses 1, 2, 3 -> still in TRACKING_HOLD within 0.30s
    assert tracker.update(frame, now=1.05).status == "TRACKING_HOLD"
    assert tracker.update(frame, now=1.10).status == "TRACKING_HOLD"
    assert tracker.update(frame, now=1.15).status == "TRACKING_HOLD"

    # Miss 4 exceeds max_missed_frames -> NO_FACE and empty tracked_boxes
    r_lost = tracker.update(frame, now=1.20)
    assert r_lost.status == "NO_FACE"
    assert r_lost.tracked_boxes == []
    assert r_lost.raw_detections == []


def test_multiple_faces_preserved_and_overlay_does_not_mutate_input():
    """Multiple faces are reported as MULTIPLE_FACES and draw_preview_overlay leaves input untouched."""
    def fake_detect(_frame):
        return [
            SimpleNamespace(bbox=[50, 50, 150, 150]),
            SimpleNamespace(bbox=[300, 50, 400, 150]),
        ]

    tracker = PreviewFaceTracker(detect_fn=fake_detect, detect_interval=1)
    frame = _make_textured_frame(50, 50)
    original_copy = frame.copy()

    res = tracker.update(frame, now=1.0)
    assert res.status == "MULTIPLE_FACES"
    assert len(res.raw_detections) == 2
    assert len(res.tracked_boxes) == 2

    annotated = draw_preview_overlay(frame, res)
    assert np.array_equal(frame, original_copy)
    assert not np.array_equal(annotated, original_copy)
