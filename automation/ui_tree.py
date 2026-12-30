"""
automation/ui_tree.py

Extracts interactive UI elements from the foreground Windows application using
uiautomation, normalized to 0..1000 coordinates on the active monitor for
pixel-accurate hybrid grounding alongside VLM screenshots.
"""

from typing import List, Dict, Any, Tuple, Optional
from utils.logger import setup_logger

logger = setup_logger("UITree")

SENSITIVE_KEYWORDS = ("password", "passcode", "pin", "secret", "api key", "token")

INTERACTIVE_CONTROL_TYPES = {
    "ButtonControl",
    "EditControl",
    "MenuItemControl",
    "TabItemControl",
    "CheckBoxControl",
    "RadioButtonControl",
    "ComboBoxControl",
    "HyperlinkControl",
    "ListItemControl",
    "TreeItemControl",
    "SliderControl",
}


def _normalize_rect(rect, m_left: int, m_top: int, m_width: int, m_height: int) -> Optional[List[int]]:
    xmin = int(((rect.left - m_left) / m_width) * 1000)
    ymin = int(((rect.top - m_top) / m_height) * 1000)
    xmax = int(((rect.right - m_left) / m_width) * 1000)
    ymax = int(((rect.bottom - m_top) / m_height) * 1000)
    if xmax <= 0 or ymax <= 0 or xmin >= 1000 or ymin >= 1000:
        return None
    return [
        max(0, min(1000, ymin)),
        max(0, min(1000, xmin)),
        max(0, min(1000, ymax)),
        max(0, min(1000, xmax)),
    ]


def inspect_foreground_ui(
    monitor: dict, max_elements: int = 45
) -> Tuple[List[Dict[str, Any]], List[List[int]], Optional[List[int]]]:
    """
    Walks the foreground window's UI Automation tree once and returns:
    - `elements`: up to `max_elements` interactive controls with normalized [ymin, xmin, ymax, xmax]
    - `sensitive_bboxes`: bounding boxes of password / secret input fields to mask
    - `fg_bbox`: normalized bounding box of the foreground window itself (for Private App Mode)
    """
    elements: List[Dict[str, Any]] = []
    sensitive_bboxes: List[List[int]] = []
    fg_bbox: Optional[List[int]] = None
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            fg = auto.GetForegroundControl()
            if not fg:
                return elements, sensitive_bboxes, fg_bbox

            m_left = monitor.get("left", 0)
            m_top = monitor.get("top", 0)
            m_width = max(1, monitor.get("width", 1920))
            m_height = max(1, monitor.get("height", 1080))

            try:
                fg_rect = fg.BoundingRectangle
                if fg_rect and fg_rect.width() > 20 and fg_rect.height() > 20:
                    fg_bbox = _normalize_rect(fg_rect, m_left, m_top, m_width, m_height)
            except Exception:
                pass

            queue = [(fg, 0)]
            visited = 0
            max_visit = 300

            while queue and len(elements) < max_elements and visited < max_visit:
                ctrl, depth = queue.pop(0)
                visited += 1
                try:
                    if depth > 6:
                        continue
                    rect = ctrl.BoundingRectangle
                    if rect and rect.width() > 4 and rect.height() > 4:
                        ctype = ctrl.ControlTypeName
                        name = (ctrl.Name or "").strip()
                        bbox = _normalize_rect(rect, m_left, m_top, m_width, m_height)

                        if bbox:
                            is_pwd = False
                            try:
                                is_pwd = bool(getattr(ctrl, "IsPassword", False))
                            except Exception:
                                is_pwd = False

                            if is_pwd or (
                                ctype == "EditControl"
                                and any(kw in name.lower() for kw in SENSITIVE_KEYWORDS)
                            ):
                                sensitive_bboxes.append(bbox)

                            if ctype in INTERACTIVE_CONTROL_TYPES and (name or ctype == "EditControl"):
                                elements.append({
                                    "id": len(elements),
                                    "type": ctype.replace("Control", ""),
                                    "name": name[:60],
                                    "bbox": bbox,
                                })

                    # Enqueue children
                    child = ctrl.GetFirstChildControl()
                    while child:
                        queue.append((child, depth + 1))
                        child = child.GetNextSiblingControl()
                except Exception:
                    continue
    except Exception as e:
        logger.debug(f"UIAutomation tree inspection skipped/failed: {e}")

    return elements, sensitive_bboxes, fg_bbox


def get_foreground_ui_elements(monitor: dict, max_elements: int = 45) -> List[Dict[str, Any]]:
    """
    Backwards-compatible wrapper returning only interactive UI elements.
    """
    elements, _, _ = inspect_foreground_ui(monitor, max_elements=max_elements)
    return elements
