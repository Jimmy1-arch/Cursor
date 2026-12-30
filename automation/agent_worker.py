"""
automation/agent_worker.py

Autonomous Desktop Agent (Observe -> Plan -> Act -> Verify) QThread worker.
Uses hybrid grounding (Windows UIAutomation tree + VLM screenshot) and
supports both Cloud (Gemini) and Local (Ollama) backends.
"""

import json
import time
import threading
from typing import List, Optional
from PIL import Image
from pydantic import BaseModel
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QGuiApplication

from capture.screenshot import capture_screen
from utils.window_manager import get_active_window_title
from utils.logger import setup_logger
from automation.ui_tree import inspect_foreground_ui
from automation.privacy import mask_screenshot
from automation.executor import ActionExecutor, is_destructive_action, norm_to_screen

logger = setup_logger("AutomationWorker")


class AutomationStepSchema(BaseModel):
    thought: str
    action: str  # click, double_click, right_click, type, hotkey, scroll, wait, done, fail
    element_id: Optional[int] = None
    target_coordinates: List[int] = [0, 0, 0, 0]  # [ymin, xmin, ymax, xmax] 0..1000
    text: str = ""
    press_enter: bool = False
    requires_confirmation: bool = False
    summary: str = ""


AUTOMATION_SYSTEM_PROMPT = """You are Clicky Auto-Agent, a fast, precise Windows Desktop Automation Agent.
You operate in an Observe -> Plan -> Act loop to complete the user's goal on their PC.

At each step you receive:
1. The User's Goal.
2. A screenshot of the active monitor.
3. Active window title.
4. A list of interactive UI elements from Windows UIAutomation with exact IDs and [ymin, xmin, ymax, xmax] (0-1000).
5. History of steps already taken.

Rules:
- Pick ONE next action to move closer to the goal.
- Prefer returning `element_id` from the UIAutomation list when your target appears in it (this gives pixel-perfect accuracy). Otherwise provide `target_coordinates` as [ymin, xmin, ymax, xmax] (0-1000).
- Available actions:
  - "click": left-click target
  - "double_click": double-click target (e.g. desktop icons, files)
  - "right_click": right-click target
  - "type": click target (if coordinates/element_id given) and type `text`. Set `press_enter=true` to submit.
  - "hotkey": press keyboard shortcut in `text`, e.g. "ctrl+l", "win+r", "alt+tab", "enter".
  - "scroll": scroll "down" or "up" (put direction in `text`).
  - "wait": wait 1 second if a page/app is still loading.
  - "done": goal is completely achieved! ONLY return "done" when the CURRENT screenshot visibly proves the final outcome is already on screen (done means done). Put a concise final message in `summary`.
  - "fail": impossible or blocked. Explain why in `summary`.
- Set `requires_confirmation: true` ONLY for destructive, irreversible, financial, or sensitive actions (deleting files, sending messages/emails, submitting forms, purchasing, shutting down, running terminal commands). Normal navigation, opening apps, clicking tabs, and typing search queries should have `requires_confirmation: false` for fast execution.
- Keep `summary` short (under 12 words) for the live status HUD.
- Return ONLY valid JSON matching the schema.
"""


class AutomationWorker(QThread):
    step_started = Signal(int, str, int, int)           # step_num, summary, logical_x, logical_y
    confirmation_requested = Signal(int, str, int, int) # step_num, summary, logical_x, logical_y
    paused = Signal(str)
    finished = Signal(str)
    error = Signal(str)

    def __init__(
        self,
        goal: str,
        gemini_client=None,
        local_client=None,
        is_local: bool = False,
        private_app_mode: bool = False,
        max_steps: int = 12,
    ):
        super().__init__()
        self.goal = goal
        self.gemini_client = gemini_client
        self.local_client = local_client
        self.is_local = is_local
        self.private_app_mode = private_app_mode
        self.max_steps = max_steps

        self._abort_event = threading.Event()
        self._confirm_event = threading.Event()
        self._confirm_approved = False
        self._pause_event = threading.Event()
        self._resume_event = threading.Event()
        self._resume_event.set()
        self.step_history: List[str] = []

    def abort(self):
        self._abort_event.set()
        self._confirm_approved = False
        self._confirm_event.set()
        self._pause_event.clear()
        self._resume_event.set()
        ActionExecutor.release_all_keys()

    def pause(self, reason: str = "User intervened"):
        if not self._pause_event.is_set() and not self._abort_event.is_set():
            self._resume_event.clear()
            self._pause_event.set()
            self.paused.emit(reason)

    def resume(self, new_instruction: str = ""):
        if new_instruction and new_instruction.strip():
            steer = new_instruction.strip()
            self.goal = f"{self.goal}\n[User Steering Update]: {steer}"
            self.step_history.append(f"User steered goal: {steer}")
        self._pause_event.clear()
        self._resume_event.set()

    @property
    def is_paused(self) -> bool:
        return self._pause_event.is_set()

    def resolve_confirmation(self, approved: bool):
        self._confirm_approved = approved
        self._confirm_event.set()

    def _plan_next_step(self, image: Image.Image, active_app: str, ui_elements: list) -> dict:
        elements_text = "\n".join(
            f"[{el['id']}] {el['type']} '{el['name']}' bbox={el['bbox']}"
            for el in ui_elements
        ) or "(No UIAutomation elements detected; use visual target_coordinates)"

        history_text = "\n".join(f"{i+1}. {h}" for i, h in enumerate(self.step_history)) or "(None yet)"

        user_prompt = (
            f"GOAL: {self.goal}\n"
            f"ACTIVE WINDOW: {active_app}\n"
            f"STEPS TAKEN SO FAR:\n{history_text}\n\n"
            f"INTERACTIVE UI ELEMENTS (0-1000 normalized):\n{elements_text}\n\n"
            f"Decide the single next action and respond in JSON."
        )

        if not self.is_local and self.gemini_client:
            from google.genai import types
            img_copy = image.copy()
            if max(img_copy.size) > 1600:
                img_copy.thumbnail((1600, 1600), Image.Resampling.LANCZOS)

            response = self.gemini_client.client.models.generate_content(
                model=self.gemini_client.model_name,
                contents=[AUTOMATION_SYSTEM_PROMPT, user_prompt, img_copy],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=AutomationStepSchema,
                    temperature=0.1,
                ),
            )
            return json.loads(response.text)

        elif self.local_client:
            import io
            import base64
            import ollama

            img_copy = image.copy()
            if max(img_copy.size) > 1280:
                img_copy.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img_copy.save(buf, format="JPEG", quality=85)
            img_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

            client = ollama.Client(host=self.local_client.host)
            messages = [
                {"role": "system", "content": AUTOMATION_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt, "images": [img_b64]},
            ]
            try:
                resp = client.chat(
                    model=self.local_client.model,
                    messages=messages,
                    format=AutomationStepSchema.model_json_schema(),
                    options={"temperature": 0.1},
                )
            except Exception:
                resp = client.chat(
                    model=self.local_client.model,
                    messages=messages,
                    format="json",
                    options={"temperature": 0.1},
                )
            raw = resp["message"]["content"].strip()
            return json.loads(raw)

        raise RuntimeError("No AI client available for automation.")

    def run(self):
        try:
            ratio = QGuiApplication.primaryScreen().devicePixelRatio() or 1.0
        except Exception:
            ratio = 1.0

        try:
            for step_num in range(1, self.max_steps + 1):
                if self._pause_event.is_set():
                    self._resume_event.wait()
                if self._abort_event.is_set():
                    self.finished.emit("Automation aborted.")
                    return

                # 1. OBSERVE
                screenshot, monitor = capture_screen()
                active_app = get_active_window_title() or "Desktop"
                ui_elements, sensitive_bboxes, fg_bbox = inspect_foreground_ui(monitor)
                screenshot = mask_screenshot(
                    screenshot,
                    sensitive_bboxes=sensitive_bboxes,
                    private_app_bbox=fg_bbox if self.private_app_mode else None,
                )

                if self._abort_event.is_set():
                    self.finished.emit("Automation aborted.")
                    return

                # 2. PLAN
                plan = self._plan_next_step(screenshot, active_app, ui_elements)
                action = (plan.get("action") or "fail").lower().strip()
                summary = plan.get("summary") or f"{action}"
                element_id = plan.get("element_id")
                bbox = plan.get("target_coordinates") or [0, 0, 0, 0]
                text = plan.get("text") or ""
                press_enter = bool(plan.get("press_enter", False))
                ai_confirm = bool(plan.get("requires_confirmation", False))

                if action == "done":
                    self.finished.emit(summary or "Task completed!")
                    return
                if action == "fail":
                    self.error.emit(summary or "Could not complete the task.")
                    return

                # Resolve target coordinates (prefer UIAutomation element_id when valid)
                target_name = ""
                if element_id is not None and 0 <= element_id < len(ui_elements):
                    el = ui_elements[element_id]
                    bbox = el["bbox"]
                    target_name = el["name"]

                phys_x, phys_y = (None, None)
                logical_x, logical_y = (
                    int(monitor["left"] / ratio + monitor["width"] / (2 * ratio)),
                    int(monitor["top"] / ratio + monitor["height"] / (2 * ratio)),
                )
                if bbox and bbox != [0, 0, 0, 0]:
                    phys_x, phys_y = norm_to_screen(bbox, monitor)
                    logical_x = int(phys_x / ratio)
                    logical_y = int(phys_y / ratio)

                # 3. HYBRID SAFETY CHECK
                needs_confirm = is_destructive_action(
                    action=action,
                    target_name=target_name,
                    text=text,
                    summary=summary,
                    ai_flag=ai_confirm,
                )

                if needs_confirm:
                    self._confirm_event.clear()
                    self._confirm_approved = False
                    self.confirmation_requested.emit(step_num, summary, logical_x, logical_y)
                    self._confirm_event.wait()

                    if self._abort_event.is_set() or not self._confirm_approved:
                        self.finished.emit("Automation stopped by user.")
                        return

                if self._pause_event.is_set():
                    self._resume_event.wait()
                if self._abort_event.is_set():
                    self.finished.emit("Automation aborted.")
                    return

                # 4. ACT
                self.step_started.emit(step_num, summary, logical_x, logical_y)
                time.sleep(0.08)  # allow Clicky widget to glide visually
                exec_result = ActionExecutor.execute(
                    action=action,
                    x=phys_x,
                    y=phys_y,
                    text=text,
                    press_enter=press_enter,
                )
                self.step_history.append(f"{summary} ({exec_result})")

                # Brief settle delay for UI transitions
                time.sleep(0.35)

            self.finished.emit(f"Stopped after {self.max_steps} steps.")
        except Exception as e:
            logger.exception(f"Automation error: {e}")
            self.error.emit(str(e))
