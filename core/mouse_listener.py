"""
core/mouse_listener.py

Listens for global mouse clicks to determine when a user has completed a step in a multi-step task.
"""

import time
import pynput
from PySide6.QtCore import Signal, QThread

class MouseClickListener(QThread):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.listener = None
        self._running = False

    def run(self):
        self._running = True
        with pynput.mouse.Listener(on_click=self.on_click) as listener:
            self.listener = listener
            listener.join()

    def on_click(self, x, y, button, pressed):
        if not self._running:
            return False
            
        # We only care about left click release
        if button == pynput.mouse.Button.left and not pressed:
            self.clicked.emit()
            return False # Stop listening after detecting the click

    def stop(self):
        self._running = False
        if self.listener:
            self.listener.stop()


class HumanActivityMonitor(QThread):
    """
    Monitors real physical mouse/keyboard input while AutomationWorker is running.
    Ignores events within 0.35s of ActionExecutor.last_synthetic_time so Clicky's
    own actions never trigger a false takeover pause.
    """
    user_intervened = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = False
        self._mouse_listener = None
        self._key_listener = None
        self._last_pos = None

    def _is_synthetic(self) -> bool:
        from automation.executor import ActionExecutor
        return (time.monotonic() - ActionExecutor.last_synthetic_time) <= 0.35

    def run(self):
        self._running = True
        self._last_pos = None

        def on_move(x, y):
            if not self._running or self._is_synthetic():
                self._last_pos = (x, y)
                return
            if self._last_pos is None:
                self._last_pos = (x, y)
                return
            dx = abs(x - self._last_pos[0])
            dy = abs(y - self._last_pos[1])
            if dx + dy > 22:
                self._running = False
                self.user_intervened.emit("Mouse moved")
                return False

        def on_click(x, y, button, pressed):
            if not self._running or self._is_synthetic():
                return
            if pressed:
                self._running = False
                self.user_intervened.emit("Mouse clicked")
                return False

        def on_press(key):
            if not self._running or self._is_synthetic():
                return
            if key == pynput.keyboard.Key.esc:
                return
            self._running = False
            self.user_intervened.emit("Key pressed")
            return False

        self._mouse_listener = pynput.mouse.Listener(on_move=on_move, on_click=on_click)
        self._key_listener = pynput.keyboard.Listener(on_press=on_press)
        self._mouse_listener.start()
        self._key_listener.start()
        while self._running:
            time.sleep(0.05)
        self._cleanup()

    def _cleanup(self):
        for lst in (self._mouse_listener, self._key_listener):
            if lst:
                try:
                    lst.stop()
                except Exception:
                    pass
        self._mouse_listener = None
        self._key_listener = None

    def stop(self):
        self._running = False
        self._cleanup()
