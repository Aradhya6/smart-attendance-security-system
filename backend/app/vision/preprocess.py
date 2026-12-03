"""
Image validation and quality preprocessing for face pipeline.
Pure functions computing blur (Laplacian variance), brightness, minimum resolution,
and optional enhancements (CLAHE, augmentations - default OFF).
"""
from dataclasses import dataclass
from typing import List, Optional
import cv2
import numpy as np

# Configurable defaults
MIN_IMAGE_SIDE = 240
BLUR_MIN_LAPLACIAN = 60.0
BRIGHTNESS_MIN = 40.0
BRIGHTNESS_MAX = 220.0
BLUR_NORM_TARGET_WIDTH = 240


@dataclass
class QualityMetrics:
    blur_score: float
    brightness: float
    width: int
    height: int


@dataclass
class ValidationResult:
    ok: bool
    reason: Optional[str] = None
    metrics: Optional[QualityMetrics] = None


def compute_blur_laplacian(image_bgr: np.ndarray) -> float:
    """Compute variance of the Laplacian of the grayscale image."""
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def compute_brightness(image_bgr: np.ndarray) -> float:
    """Compute average luminance/brightness in Y channel."""
    # Convert BGR to YCrCb or Grayscale
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    return float(np.mean(gray))


def extract_face_crop_with_margin(
    image_bgr: np.ndarray,
    bbox: List[int],
    margin_ratio: float = 0.25,
) -> np.ndarray:
    """
    Crop [x1, y1, x2, y2] face region with proportional margin, clamped to frame bounds.
    """
    h, w = image_bgr.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in bbox]
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    mx = int(bw * margin_ratio)
    my = int(bh * margin_ratio)
    cx1 = max(0, x1 - mx)
    cy1 = max(0, y1 - my)
    cx2 = min(w, x2 + mx)
    cy2 = min(h, y2 + my)
    if cx2 <= cx1 or cy2 <= cy1:
        return image_bgr
    return image_bgr[cy1:cy2, cx1:cx2]


def compute_resolution_aware_blur(
    image_bgr: np.ndarray,
    target_width: int = BLUR_NORM_TARGET_WIDTH,
) -> float:
    """
    Compute Laplacian variance normalized to target_width using INTER_AREA downsampling
    when the region is wider than target_width so high-resolution frames are comparable.
    """
    h, w = image_bgr.shape[:2]
    if w > target_width and target_width > 0:
        scale = target_width / float(w)
        resized = cv2.resize(
            image_bgr,
            (target_width, max(1, int(round(h * scale)))),
            interpolation=cv2.INTER_AREA,
        )
        return compute_blur_laplacian(resized)
    return compute_blur_laplacian(image_bgr)


def validate_image_quality(
    image: np.ndarray,
    min_side: int = MIN_IMAGE_SIDE,
    min_blur: float = BLUR_MIN_LAPLACIAN,
    min_brightness: float = BRIGHTNESS_MIN,
    max_brightness: float = BRIGHTNESS_MAX,
    face_bbox: Optional[List[int]] = None,
) -> ValidationResult:
    """
    Validate image resolution, sharpness, and illumination.
    When face_bbox is provided, brightness and resolution-aware blur are measured
    on the cropped face region (with margin) rather than out-of-focus background.
    Reasons: TOO_SMALL, TOO_BLURRY, TOO_DARK, TOO_BRIGHT.
    """
    if image is None or image.size == 0 or len(image.shape) < 2:
        return ValidationResult(ok=False, reason="INVALID_IMAGE")

    h, w = image.shape[:2]
    if h < min_side or w < min_side:
        return ValidationResult(
            ok=False,
            reason="TOO_SMALL",
            metrics=QualityMetrics(blur_score=0.0, brightness=0.0, width=w, height=h),
        )

    if face_bbox is not None:
        eval_region = extract_face_crop_with_margin(image, face_bbox, margin_ratio=0.25)
        blur_score = compute_resolution_aware_blur(eval_region)
        brightness = compute_brightness(eval_region)
        eh, ew = eval_region.shape[:2]
        metrics = QualityMetrics(blur_score=blur_score, brightness=brightness, width=ew, height=eh)
    else:
        blur_score = compute_blur_laplacian(image)
        brightness = compute_brightness(image)
        metrics = QualityMetrics(blur_score=blur_score, brightness=brightness, width=w, height=h)

    if brightness < min_brightness:
        return ValidationResult(ok=False, reason="TOO_DARK", metrics=metrics)

    if brightness > max_brightness:
        return ValidationResult(ok=False, reason="TOO_BRIGHT", metrics=metrics)

    if blur_score < min_blur:
        return ValidationResult(ok=False, reason="TOO_BLURRY", metrics=metrics)

    return ValidationResult(ok=True, reason=None, metrics=metrics)


def apply_optional_preprocessing(
    image: np.ndarray,
    enable_clahe: bool = False,
    enable_flip: bool = False,
) -> np.ndarray:
    """
    Apply optional quality enhancements.
    Default OFF to preserve raw pixel data unless specifically enabled.
    """
    if not enable_clahe and not enable_flip:
        return image

    processed = image.copy()

    if enable_clahe:
        # Convert to LAB, apply CLAHE to L channel, convert back
        lab = cv2.cvtColor(processed, cv2.COLOR_BGR2LAB)
        l_chan, a_chan, b_chan = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        cl = clahe.apply(l_chan)
        merged = cv2.merge((cl, a_chan, b_chan))
        processed = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)

    if enable_flip:
        processed = cv2.flip(processed, 1)

    return processed
