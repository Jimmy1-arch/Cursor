"""
automation/executor.py

Executes desktop OS actions (click, double_click, right_click, type, hotkey, scroll)
using pyautogui and pyperclip, with hybrid safety classification for destructive actions.
"""

import time
import pyautogui
import pyperclip
from typing import Optional, List
from utils.logger import setup_logger

logger = setup_logger("ActionExecutor")

# Fast, snappy execution while keeping pyautogui responsive
pyautogui.PAUSE = 0.05
pyautogui.FAILSAFE = False

DESTRUCTIVE_KEYWORDS = {
    "delete", "remove", "uninstall", "format", "shutdown", "restart",
    "reboot", "sign out", "log out", "logout", "purchase", "buy", "pay",
    "checkout", "place order", "send", "submit", "publish", "erase",
    "clear all", "factory reset", "terminate", "kill", "drop table",
}


def is_destructive_action(action: str, target_name: str = "", text: str = "", summary: str = "", ai_flag: bool = False) -> bool:
    """
    Hybrid safety classifier: returns True if the action should pause for user confirmation.
    """
    if ai_flag:
        return True
    combined = f"{target_name} {text} {summary}".lower()
    for kw in DESTRUCTIVE_KEYWORDS:
        if kw in combined:
            return True
    if action == "hotkey":
        low = text.lower()
        if any(combo in low for combo in ("alt+f4", "ctrl+w", "delete", "shift+delete")):
            return True
    return False


def norm_to_screen(bbox: List[int], monitor: dict) -> tuple[int, int]:
    """
    Converts normalized [ymin, xmin, ymax, xmax] (0..1000) to physical screen (x, y)
    pixels on the given monitor.
    """
    ymin, xmin, ymax, xmax = bbox
    m_left = monitor.get("left", 0)
    m_top = monitor.get("top", 0)
    m_width = monitor.get("width", 1920)
    m_height = monitor.get("height", 1080)

    cx = int(m_left + ((xmin + xmax) / 2.0 / 1000.0) * m_width)
    cy = int(m_top + ((ymin + ymax) / 2.0 / 1000.0) * m_height)
    return cx, cy


class ActionExecutor:
    """
    Performs low-level mouse and keyboard actions on Windows.
    """

    last_synthetic_time: float = 0.0

    @classmethod
    def mark_synthetic(cls):
        cls.last_synthetic_time = time.monotonic()

    @classmethod
    def release_all_keys(cls):
        """Releases common modifier keys so none remain stuck after an abort."""
        cls.mark_synthetic()
        for key in ("ctrl", "alt", "shift", "win"):
            try:
                pyautogui.keyUp(key)
            except Exception:
                pass

    @staticmethod
    def execute(
        action: str,
        x: Optional[int] = None,
        y: Optional[int] = None,
        text: str = "",
        press_enter: bool = False,
    ) -> str:
        action = (action or "").lower().strip()
        logger.info(f"Executing action={action}, pos=({x}, {y}), text={text!r}, enter={press_enter}")
        ActionExecutor.mark_synthetic()

        try:
            if action == "click" and x is not None and y is not None:
                pyautogui.moveTo(x, y, duration=0.12)
                pyautogui.click(x, y)
                return f"Clicked ({x}, {y})"

            elif action == "double_click" and x is not None and y is not None:
                pyautogui.moveTo(x, y, duration=0.12)
                pyautogui.doubleClick(x, y)
                return f"Double-clicked ({x}, {y})"

            elif action == "right_click" and x is not None and y is not None:
                pyautogui.moveTo(x, y, duration=0.12)
                pyautogui.rightClick(x, y)
                return f"Right-clicked ({x}, {y})"

            elif action == "type":
                if x is not None and y is not None and (x > 0 or y > 0):
                    pyautogui.moveTo(x, y, duration=0.10)
                    pyautogui.click(x, y)
                    time.sleep(0.08)
                if text:
                    try:
                        pyperclip.copy(text)
                        pyautogui.hotkey("ctrl", "v")
                    except Exception:
                        pyautogui.write(text, interval=0.01)
                if press_enter:
                    time.sleep(0.05)
                    pyautogui.press("enter")
                return f"Typed '{text[:30]}'"

            elif action == "hotkey":
                keys = [k.strip().lower() for k in text.replace("+", ",").split(",") if k.strip()]
                if keys:
                    pyautogui.hotkey(*keys)
                return f"Pressed hotkey {'+'.join(keys)}"

            elif action == "scroll":
                if x is not None and y is not None and (x > 0 or y > 0):
                    pyautogui.moveTo(x, y, duration=0.08)
                direction = (text or "down").lower()
                clicks = -450 if "down" in direction else 450
                pyautogui.scroll(clicks)
                return f"Scrolled {direction}"

            elif action == "wait":
                time.sleep(1.0)
                return "Waited 1s"

            return f"No-op ({action})"
        finally:
            ActionExecutor.mark_synthetic()
