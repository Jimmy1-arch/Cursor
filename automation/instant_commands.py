"""
automation/instant_commands.py

Zero-LLM fast path for common desktop commands (scroll, tab/browser navigation,
zoom, clipboard, media/volume, window management, and app launching).
"""

import os
import re
import subprocess
import time
from typing import Optional, Tuple
import pyautogui
from utils.logger import setup_logger

logger = setup_logger("InstantCommands")

# Map spoken/typed app aliases to Windows launch commands
APP_ALIASES = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "paint": ["mspaint.exe"],
    "cmd": ["cmd.exe"],
    "command prompt": ["cmd.exe"],
    "terminal": ["wt.exe"],
    "windows terminal": ["wt.exe"],
    "powershell": ["powershell.exe"],
    "explorer": ["explorer.exe"],
    "file explorer": ["explorer.exe"],
    "files": ["explorer.exe"],
    "task manager": ["taskmgr.exe"],
    "settings": ["cmd", "/c", "start", "ms-settings:"],
    "control panel": ["control.exe"],
    "snipping tool": ["snippingtool.exe"],
    "vs code": ["code"],
    "vscode": ["code"],
    "chrome": ["cmd", "/c", "start", "chrome"],
    "google chrome": ["cmd", "/c", "start", "chrome"],
    "edge": ["cmd", "/c", "start", "msedge"],
    "microsoft edge": ["cmd", "/c", "start", "msedge"],
    "firefox": ["cmd", "/c", "start", "firefox"],
    "spotify": ["cmd", "/c", "start", "spotify:"],
}

# Exact/substring safe keyboard/mouse commands: (patterns, handler_fn, description)
def _scroll(clicks: int):
    pyautogui.scroll(clicks)

def _hotkey(*keys: str):
    pyautogui.hotkey(*keys)

def _press(key: str):
    pyautogui.press(key)

INSTANT_ACTION_TABLE = [
    (("scroll down", "page down"), lambda: _scroll(-600), "Scrolled down"),
    (("scroll up", "page up"), lambda: _scroll(600), "Scrolled up"),
    (("scroll to top", "go to top", "top of page"), lambda: _hotkey("ctrl", "home"), "Scrolled to top"),
    (("scroll to bottom", "go to bottom", "bottom of page"), lambda: _hotkey("ctrl", "end"), "Scrolled to bottom"),
    (("next tab", "switch tab"), lambda: _hotkey("ctrl", "tab"), "Switched to next tab"),
    (("previous tab", "prev tab", "last tab"), lambda: _hotkey("ctrl", "shift", "tab"), "Switched to previous tab"),
    (("new tab", "open tab"), lambda: _hotkey("ctrl", "t"), "Opened new tab"),
    (("close tab",), lambda: _hotkey("ctrl", "w"), "Closed tab"),
    (("reopen tab", "restore tab"), lambda: _hotkey("ctrl", "shift", "t"), "Reopened closed tab"),
    (("go back", "navigate back", "back page"), lambda: _hotkey("alt", "left"), "Navigated back"),
    (("go forward", "navigate forward", "forward page"), lambda: _hotkey("alt", "right"), "Navigated forward"),
    (("refresh", "reload", "reload page", "refresh page"), lambda: _press("f5"), "Refreshed"),
    (("zoom in",), lambda: _hotkey("ctrl", "equal"), "Zoomed in"),
    (("zoom out",), lambda: _hotkey("ctrl", "minus"), "Zoomed out"),
    (("reset zoom", "actual size"), lambda: _hotkey("ctrl", "0"), "Reset zoom"),
    (("copy", "copy that"), lambda: _hotkey("ctrl", "c"), "Copied"),
    (("paste", "paste that"), lambda: _hotkey("ctrl", "v"), "Pasted"),
    (("cut",), lambda: _hotkey("ctrl", "x"), "Cut"),
    (("undo",), lambda: _hotkey("ctrl", "z"), "Undid last action"),
    (("redo",), lambda: _hotkey("ctrl", "y"), "Redid action"),
    (("select all",), lambda: _hotkey("ctrl", "a"), "Selected all"),
    (("save", "save file"), lambda: _hotkey("ctrl", "s"), "Saved"),
    (("volume up", "louder", "increase volume"), lambda: _press("volumeup"), "Volume up"),
    (("volume down", "quieter", "decrease volume"), lambda: _press("volumedown"), "Volume down"),
    (("mute", "unmute", "toggle mute"), lambda: _press("volumemute"), "Toggled mute"),
    (("play", "pause", "play pause", "pause music", "play music"), lambda: _press("playpause"), "Toggled play/pause"),
    (("next track", "next song", "skip song"), lambda: _press("nexttrack"), "Next track"),
    (("previous track", "previous song"), lambda: _press("prevtrack"), "Previous track"),
    (("minimize", "minimize window"), lambda: _hotkey("win", "down"), "Minimized window"),
    (("maximize", "maximize window"), lambda: _hotkey("win", "up"), "Maximized window"),
    (("switch window", "next window", "alt tab"), lambda: _hotkey("alt", "tab"), "Switched window"),
    (("show desktop", "minimize all"), lambda: _hotkey("win", "d"), "Showed desktop"),
]


def _normalize(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", "", (text or "").lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def _launch_app(app_name: str) -> Optional[str]:
    key = _normalize(app_name)
    if not key:
        return None

    if key in APP_ALIASES:
        cmd = APP_ALIASES[key]
        try:
            subprocess.Popen(cmd, shell=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return f"Opened {app_name}"
        except Exception as e:
            logger.warning(f"Alias launch failed for {app_name}: {e}")

    # Fallback: Windows Start search -> type app name -> Enter
    try:
        pyautogui.press("win")
        time.sleep(0.25)
        pyautogui.write(app_name.strip(), interval=0.02)
        time.sleep(0.25)
        pyautogui.press("enter")
        return f"Launched {app_name} via Start"
    except Exception as e:
        logger.warning(f"Start launch failed for {app_name}: {e}")
        return None


def try_instant_command(goal: str) -> Tuple[bool, str]:
    """
    Executes simple, unambiguous desktop commands locally with zero LLM latency.
    Returns (handled, summary).
    """
    from automation.executor import ActionExecutor

    norm = _normalize(goal)
    if not norm:
        return False, ""


QUESTION_PREFIXES = (
    "what ", "whats ", "what's ", "why ", "who ", "when ", "where ", "which ",
    "explain ", "define ", "summarize ", "translate ", "tell me ", "describe ",
    "how does ", "how do i ", "how can i ", "how to ", "is there ", "are there ",
    "can you explain ", "could you explain ",
)

ACTION_PREFIXES = (
    "open ", "launch ", "start ", "click ", "double click ", "right click ",
    "type ", "write ", "enter ", "search ", "google ", "look up ", "go to ",
    "navigate ", "scroll ", "play ", "pause ", "mute", "unmute", "volume ",
    "minimize", "maximize", "switch ", "copy", "paste", "cut", "undo", "redo",
    "save ", "close ", "delete ", "remove ", "create ", "make ", "send ",
    "download ", "turn on ", "turn off ", "enable ", "disable ", "run ",
    "fill ", "submit ", "select ", "press ", "hit ", "set ", "change ",
    "show desktop", "next tab", "previous tab", "prev tab", "new tab",
    "zoom in", "zoom out", "refresh", "reload", "do ",
)


def is_automation_intent(text: str) -> bool:
    """
    Returns True when a voice or text prompt is an actionable desktop command
    (Freefall / Skydive style) rather than a pure informational question.
    """
    norm = _normalize(text)
    if not norm:
        return False

    for prefix in ("please ", "can you ", "could you ", "hey clicky ", "clicky "):
        if norm.startswith(prefix):
            norm = norm[len(prefix):].strip()

    if any(norm.startswith(q) for q in QUESTION_PREFIXES):
        return False

    for phrases, _, _ in INSTANT_ACTION_TABLE:
        if norm in phrases:
            return True

    return any(norm.startswith(a) or norm == a.strip() for a in ACTION_PREFIXES)

    # Strip polite prefixes
    for prefix in ("please ", "can you ", "could you ", "hey clicky ", "clicky "):
        if norm.startswith(prefix):
            norm = norm[len(prefix):].strip()

    for phrases, fn, summary in INSTANT_ACTION_TABLE:
        if norm in phrases:
            ActionExecutor.mark_synthetic()
            fn()
            ActionExecutor.mark_synthetic()
            logger.info(f"Instant command executed: {summary}")
            return True, summary

    # App launch: "open <app>" or "launch <app>" (single short app name only, no multi-step "and")
    match = re.match(r"^(?:open|launch|start)\s+([a-z0-9\s\.\-]+)$", norm)
    if match and " and " not in norm and " then " not in norm:
        target = match.group(1).strip()
        # Only fast-path known aliases or 1-2 word app names; let multi-word complex tasks go to VLM
        if target in APP_ALIASES or len(target.split()) <= 2:
            ActionExecutor.mark_synthetic()
            res = _launch_app(target)
            ActionExecutor.mark_synthetic()
            if res:
                logger.info(f"Instant app launch executed: {res}")
                return True, res

    return False, ""


QUESTION_PREFIXES = (
    "what ", "whats ", "what's ", "why ", "who ", "when ", "where ", "which ",
    "explain ", "define ", "summarize ", "translate ", "tell me ", "describe ",
    "how does ", "how do i ", "how can i ", "how to ", "is there ", "are there ",
    "can you explain ", "could you explain ",
)

ACTION_PREFIXES = (
    "open ", "launch ", "start ", "click ", "double click ", "right click ",
    "type ", "write ", "enter ", "search ", "google ", "look up ", "go to ",
    "navigate ", "scroll ", "play ", "pause ", "mute", "unmute", "volume ",
    "minimize", "maximize", "switch ", "copy", "paste", "cut", "undo", "redo",
    "save ", "close ", "delete ", "remove ", "create ", "make ", "send ",
    "download ", "turn on ", "turn off ", "enable ", "disable ", "run ",
    "fill ", "submit ", "select ", "press ", "hit ", "set ", "change ",
    "show desktop", "next tab", "previous tab", "prev tab", "new tab",
    "zoom in", "zoom out", "refresh", "reload", "do ",
)


def is_automation_intent(text: str) -> bool:
    """
    Returns True when a voice or text prompt is an actionable desktop command
    (Freefall / Skydive style) rather than a pure informational question.
    """
    norm = _normalize(text)
    if not norm:
        return False

    for prefix in ("please ", "can you ", "could you ", "hey clicky ", "clicky "):
        if norm.startswith(prefix):
            norm = norm[len(prefix):].strip()

    if any(norm.startswith(q) for q in QUESTION_PREFIXES):
        return False

    for phrases, _, _ in INSTANT_ACTION_TABLE:
        if norm in phrases:
            return True

    return any(norm.startswith(a) or norm == a.strip() for a in ACTION_PREFIXES)
