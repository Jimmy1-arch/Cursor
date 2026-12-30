"""
ui/automation_confirm.py

Lightweight floating confirmation HUD for Hybrid safety mode during
autonomous desktop automation. Prompts the user before sensitive/destructive actions.
"""

from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame
from PySide6.QtCore import Qt, Signal, QPoint
from PySide6.QtGui import QFont


class AutomationConfirmWidget(QWidget):
    approved = Signal()
    rejected = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.frame = QFrame(self)
        self.frame.setStyleSheet("""
            QFrame {
                background-color: rgba(20, 24, 34, 242);
                border: 1.5px solid #F59E0B;
                border-radius: 12px;
            }
        """)
        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(14, 10, 14, 10)
        frame_layout.setSpacing(8)

        self.title_lbl = QLabel("⚠️ Confirm Action", self.frame)
        self.title_lbl.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self.title_lbl.setStyleSheet("color: #FBBF24; border: none; background: transparent;")
        frame_layout.addWidget(self.title_lbl)

        self.desc_lbl = QLabel("", self.frame)
        self.desc_lbl.setFont(QFont("Consolas", 9))
        self.desc_lbl.setWordWrap(True)
        self.desc_lbl.setMaximumWidth(300)
        self.desc_lbl.setStyleSheet("color: #F3F4F6; border: none; background: transparent;")
        frame_layout.addWidget(self.desc_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.allow_btn = QPushButton("✓ Allow", self.frame)
        self.allow_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.allow_btn.setStyleSheet("""
            QPushButton {
                background-color: #10B981; color: #0B1120; font-weight: bold;
                border: none; border-radius: 6px; padding: 5px 12px;
            }
            QPushButton:hover { background-color: #34D399; }
        """)
        self.allow_btn.clicked.connect(self._on_allow)

        self.abort_btn = QPushButton("✕ Stop", self.frame)
        self.abort_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.abort_btn.setStyleSheet("""
            QPushButton {
                background-color: #EF4444; color: #FFFFFF; font-weight: bold;
                border: none; border-radius: 6px; padding: 5px 12px;
            }
            QPushButton:hover { background-color: #F87171; }
        """)
        self.abort_btn.clicked.connect(self._on_reject)

        btn_row.addWidget(self.allow_btn)
        btn_row.addWidget(self.abort_btn)
        frame_layout.addLayout(btn_row)

        layout.addWidget(self.frame)

    def show_prompt(self, step_num: int, description: str, pos: QPoint):
        self.title_lbl.setText(f"⚠️ Step {step_num}: Confirm Action")
        self.desc_lbl.setText(description)
        self.adjustSize()
        self.move(pos.x() + 18, pos.y() + 18)
        self.show()
        self.raise_()

    def _on_allow(self):
        self.hide()
        self.approved.emit()

    def _on_reject(self):
        self.hide()
        self.rejected.emit()
