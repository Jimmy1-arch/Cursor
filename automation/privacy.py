"""
automation/privacy.py

Privacy protections before screenshots leave the local machine or hit any VLM:
1. Password / secure text-field masking (blacks out sensitive bounding boxes).
2. Private App Mode (blacks out everything outside the active foreground window).
"""

from typing import List, Optional
from PIL import Image, ImageDraw


def _norm_bbox_to_pixels(bbox: List[int], width: int, height: int) -> tuple[int, int, int, int]:
    ymin, xmin, ymax, xmax = bbox
    x1 = max(0, min(width, int((xmin / 1000.0) * width)))
    y1 = max(0, min(height, int((ymin / 1000.0) * height)))
    x2 = max(0, min(width, int((xmax / 1000.0) * width)))
    y2 = max(0, min(height, int((ymax / 1000.0) * height)))
    return x1, y1, x2, y2


def mask_screenshot(
    image: Image.Image,
    sensitive_bboxes: Optional[List[List[int]]] = None,
    private_app_bbox: Optional[List[int]] = None,
) -> Image.Image:
    """
    Returns a copy of `image` with:
    - Any region outside `private_app_bbox` blacked out (when Private App Mode is on).
    - All `sensitive_bboxes` (password/pin/secret fields) blacked out.
    """
    if not sensitive_bboxes and not private_app_bbox:
        return image

    masked = image.copy()
    w, h = masked.size
    draw = ImageDraw.Draw(masked)

    if private_app_bbox and len(private_app_bbox) == 4:
        ax1, ay1, ax2, ay2 = _norm_bbox_to_pixels(private_app_bbox, w, h)
        if ax2 > ax1 and ay2 > ay1:
            # Top, bottom, left, right strips outside the active app window
            if ay1 > 0:
                draw.rectangle([0, 0, w, ay1], fill=(12, 12, 14))
            if ay2 < h:
                draw.rectangle([0, ay2, w, h], fill=(12, 12, 14))
            if ax1 > 0:
                draw.rectangle([0, ay1, ax1, ay2], fill=(12, 12, 14))
            if ax2 < w:
                draw.rectangle([ax2, ay1, w, h], fill=(12, 12, 14))

    if sensitive_bboxes:
        for bbox in sensitive_bboxes:
            if len(bbox) != 4:
                continue
            x1, y1, x2, y2 = _norm_bbox_to_pixels(bbox, w, h)
            if x2 > x1 and y2 > y1:
                draw.rectangle([x1, y1, x2, y2], fill=(0, 0, 0))

    return masked
