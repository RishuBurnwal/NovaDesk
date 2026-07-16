"""Premium Chrome-style command palette — text + voice input for NovaDesk."""

from __future__ import annotations

import math
from PyQt6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve, QSize, pyqtSignal, QPoint
)
from PyQt6.QtGui import (
    QColor, QPainter, QPen, QBrush, QLinearGradient, QFont, QCursor,
    QGuiApplication, QFontMetrics
)
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
    QLabel, QScrollArea, QSizePolicy, QGraphicsDropShadowEffect, QListWidget
)


_PALETTE_QSS = """
QWidget#palette_root {
    background: transparent;
}
QLineEdit#command_query {
    background: rgba(15,17,24,240);
    border: none;
    border-radius: 0px;
    color: rgb(240,242,255);
    font-size: 17px;
    font-family: 'Segoe UI', sans-serif;
    padding: 14px 16px;
    selection-background-color: rgba(59,130,246,150);
}
QPushButton#microphone_button {
    background: rgba(37,99,235,40);
    border: 1.5px solid rgba(59,130,246,120);
    border-radius: 20px;
    color: rgb(148,163,184);
    font-size: 18px;
    font-weight: bold;
}
QPushButton#microphone_button:hover {
    background: rgba(37,99,235,80);
    color: rgb(219,234,254);
}
QPushButton#microphone_button:pressed {
    background: rgba(37,99,235,150);
    border-color: rgba(59,130,246,255);
    color: white;
}
QLabel#response_label {
    color: rgb(220,225,240);
    font-size: 14px;
    font-family: 'Segoe UI', sans-serif;
    background: transparent;
    padding: 8px 4px;
}
QLabel#hint_label {
    color: rgb(100,120,160);
    font-size: 12px;
    font-family: 'Segoe UI', sans-serif;
    background: transparent;
    padding: 4px 16px;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 4px;
}
QScrollBar::handle:vertical {
    background: rgba(100,120,200,80);
    border-radius: 2px;
}
"""


class _ThinkingWidget(QWidget):
    """Three animated dots shown while AI is thinking."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(32)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._visible = False

    def _tick(self):
        self._phase += 0.12
        if self._phase > 2 * math.pi:
            self._phase -= 2 * math.pi
        self.update()

    def start(self):
        self._visible = True
        self._timer.start(50)
        self.show()

    def stop(self):
        self._visible = False
        self._timer.stop()
        self.hide()

    def paintEvent(self, _event):
        if not self._visible:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() // 2, self.height() // 2
        for i in range(3):
            offset = i * (2 * math.pi / 3)
            scale = 0.5 + 0.5 * math.sin(self._phase + offset)
            r = int(4 + 3 * scale)
            alpha = int(80 + 175 * scale)
            x = cx + (i - 1) * 20 - r
            y = cy - r
            painter.setBrush(QBrush(QColor(59, 130, 246, alpha)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(x, y, r * 2, r * 2)
        painter.end()


class _MicRingWidget(QWidget):
    """Pulsing ring overlay on the mic button when recording."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._active = False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def _tick(self):
        self._phase += 0.15
        self.update()

    def activate(self):
        self._active = True
        self._timer.start(40)
        self.update()

    def deactivate(self):
        self._active = False
        self._timer.stop()
        self.update()

    def paintEvent(self, _event):
        if not self._active:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() // 2, self.height() // 2
        scale = 0.5 + 0.5 * abs(math.sin(self._phase))
        r = int(28 + 12 * scale)
        alpha = int(180 * (1 - scale * 0.7))
        pen = QPen(QColor(59, 130, 246, alpha))
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(cx - r, cy - r, r * 2, r * 2)
        painter.end()


class CommandPalette(QWidget):
    """Premium glass command palette — type or hold mic to speak."""

    on_submit_text = pyqtSignal(str)
    on_microphone_pressed = pyqtSignal()
    on_microphone_released = pyqtSignal()

    _COLLAPSED_H = 90
    _EXPANDED_H = 420

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("palette_root")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(700)
        self.setStyleSheet(_PALETTE_QSS)
        self._response_text = ""
        self._is_thinking = False
        self._is_recording = False
        self._build_ui()
        self._anim = QPropertyAnimation(self, b"minimumHeight")
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.setDuration(220)
        self._set_collapsed()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Input row ───────────────────────────────────────────────────────
        input_row = QHBoxLayout()
        input_row.setContentsMargins(16, 0, 12, 0)
        input_row.setSpacing(10)

        self.query_input = QLineEdit()
        self.query_input.setObjectName("command_query")
        self.query_input.setPlaceholderText(
            "Ask NovaDesk anything…  type /skills to choose a skill"
        )
        self.query_input.setClearButtonEnabled(False)
        self.query_input.setFixedHeight(64)
        self.query_input.returnPressed.connect(self._submit)
        self.query_input.textChanged.connect(self._on_text_changed)

        # Mic button + ring overlay container
        mic_container = QWidget()
        mic_container.setFixedSize(48, 48)
        mic_container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._mic_ring = _MicRingWidget(mic_container)
        self._mic_ring.setGeometry(0, 0, 48, 48)

        self._mic_btn = QPushButton("🎤", mic_container)
        self._mic_btn.setObjectName("microphone_button")
        self.microphone_button = self._mic_btn
        self._mic_btn.setFixedSize(40, 40)
        self._mic_btn.move(4, 4)
        self._mic_btn.setToolTip("Hold to speak")
        self._mic_btn.pressed.connect(self._on_mic_press)
        self._mic_btn.released.connect(self._on_mic_release)

        input_row.addWidget(self.query_input, stretch=1)
        input_row.addWidget(mic_container)
        root.addLayout(input_row)

        self.context_label = QLabel("AI: auto  •  Model: auto  •  Skill: Writing Skill")
        self.context_label.setObjectName("palette_context_label")
        self.context_label.setStyleSheet("color:#94a3b8; padding:2px 18px 5px 18px; font-size:11px;")
        root.addWidget(self.context_label)

        self.skill_picker = QListWidget()
        self.skill_picker.setObjectName("skill_picker")
        self.skill_picker.setMaximumHeight(150)
        self.skill_picker.setStyleSheet(
            "QListWidget{background:#111522;color:#e2e8f0;border:1px solid #26304a;padding:5px;}"
            "QListWidget::item{padding:8px;border-radius:5px;}"
            "QListWidget::item:selected{background:#2563eb;}"
        )
        self.skill_picker.itemClicked.connect(self._select_skill)
        self.skill_picker.hide()
        root.addWidget(self.skill_picker)

        # ── Hint label (skill prefix / status) ──────────────────────────────
        self._hint_label = QLabel("")
        self._hint_label.setObjectName("hint_label")
        self._hint_label.setFixedHeight(24)
        self._hint_label.hide()
        root.addWidget(self._hint_label)

        # ── Thinking dots ───────────────────────────────────────────────────
        self._thinking = _ThinkingWidget()
        self._thinking.hide()
        root.addWidget(self._thinking)

        # ── Response scroll area ─────────────────────────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setObjectName("response_scroll")

        self._response_label = QLabel()
        self._response_label.setObjectName("response_label")
        self._response_label.setWordWrap(True)
        self._response_label.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self._response_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._response_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        scroll.setWidget(self._response_label)
        self._response_scroll = scroll
        self._response_scroll.hide()
        root.addWidget(scroll, stretch=1)

    # ── Animation helpers ────────────────────────────────────────────────────

    def _set_collapsed(self):
        self.setFixedHeight(self._COLLAPSED_H)

    def _expand(self):
        if self.height() < self._EXPANDED_H:
            self._anim.stop()
            self._anim.setStartValue(self.height())
            self._anim.setEndValue(self._EXPANDED_H)
            self.setMaximumHeight(self._EXPANDED_H)
            self._anim.start()
            self._response_scroll.show()

    def _collapse(self):
        self._response_scroll.hide()
        self._thinking.stop()
        self.setMaximumHeight(self._COLLAPSED_H)
        self._anim.stop()
        self._anim.setStartValue(self.height())
        self._anim.setEndValue(self._COLLAPSED_H)
        self._anim.start()

    # ── Mic ──────────────────────────────────────────────────────────────────

    def _on_mic_press(self):
        self._is_recording = True
        self._mic_ring.activate()
        self._mic_btn.setText("🔴")
        self._show_hint("🎤 Listening… release to send")
        self.on_microphone_pressed.emit()

    def _on_mic_release(self):
        self._is_recording = False
        self._mic_ring.deactivate()
        self._mic_btn.setText("🎤")
        self._hint_label.hide()
        self.on_microphone_released.emit()

    # ── Text change handler ──────────────────────────────────────────────────

    def _on_text_changed(self, text: str):
        if text.startswith("/"):
            skill_name = text[1:].split()[0] if text[1:].split() else ""
            if not skill_name or skill_name.lower() == "skills":
                try:
                    import skills
                    self.skill_picker.clear()
                    for skill in skills.list_skills():
                        self.skill_picker.addItem(skill["name"])
                    self.skill_picker.show()
                    self._expand()
                except Exception:
                    pass
                self._show_hint("Choose a skill, then type your request")
            else:
                try:
                    import skills
                    all_skills = skills.list_skills()
                    matches = [
                        s for s in all_skills
                        if s.get("name", "").lower().startswith(skill_name.lower())
                        or skill_name.lower() in s.get("name", "").lower()
                    ]
                    if matches:
                        self.skill_picker.clear()
                        for skill in matches:
                            self.skill_picker.addItem(skill["name"])
                        self.skill_picker.show()
                        self._expand()
                        names = ", ".join(
                            f"/{s['name']}" for s in matches[:3]
                        )
                        self._show_hint(f"Skills: {names}")
                    else:
                        self._show_hint(f"No skill matching '/{skill_name}'")
                except Exception:
                    self._show_hint("Skills: type /skills to choose an instruction")
        else:
            self.skill_picker.hide()
            self._hint_label.hide()

    def _select_skill(self, item):
        name = item.text()
        try:
            import skills
            skills.set_active_skill(name)
        except Exception:
            pass
        self.query_input.setText("")
        self.skill_picker.hide()
        self.context_label.setText(
            self.context_label.text().rsplit("•", 1)[0] + f"•  Skill: {name.replace('_', ' ').title()}"
        )
        self.query_input.setPlaceholderText(f"[{name.replace('_', ' ').title()}] Ask NovaDesk…")
        self.query_input.setFocus()

    def set_ai_context(self, provider: str, model: str, skill: str | None = None):
        active = (skill or "Writing Skill").replace("_", " ").title()
        self.context_label.setText(f"AI: {provider}  •  Model: {model or 'auto'}  •  Skill: {active}")

    def _show_hint(self, text: str):
        self._hint_label.setText(text)
        self._hint_label.show()

    # ── Submit ───────────────────────────────────────────────────────────────

    def _submit(self):
        query = self.query_input.text().strip()
        if not query:
            return
        self.on_submit_text.emit(query)
        self.query_input.clear()
        self._hint_label.hide()
        self._show_thinking()

    def _show_thinking(self):
        self._is_thinking = True
        self._response_label.setText("")
        self._response_text = ""
        self._thinking.start()
        self._expand()

    # ── Public API ───────────────────────────────────────────────────────────

    def append_response_chunk(self, chunk: str):
        """Called from manager for streaming responses."""
        if self._is_thinking:
            self._is_thinking = False
            self._thinking.stop()
        self._response_text += chunk
        self._response_label.setText(self._response_text)
        self._expand()

    def clear_response(self):
        self._response_text = ""
        self._response_label.setText("")
        self._thinking.stop()
        self._is_thinking = False

    def show_palette(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(
                area.center().x() - self.width() // 2,
                area.top() + area.height() // 5,
            )
        self._set_collapsed()
        self._collapse()
        self.clear_response()
        self.show()
        self.raise_()
        self.activateWindow()
        self.query_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.query_input.selectAll()

    def toggle(self):
        if self.isVisible():
            self.hide()
        else:
            self.show_palette()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            self._collapse()
        else:
            super().keyPressEvent(event)

    # ── Glass painting ───────────────────────────────────────────────────────

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect()

        # Glass background
        painter.setBrush(QBrush(QColor(13, 15, 23, 242)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(r, 18, 18)

        # Blue glow border
        pen = QPen(QColor(59, 130, 246, 180))
        pen.setWidth(1)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(r.adjusted(1, 1, -1, -1), 17, 17)

        # Inner separator line below input
        pen2 = QPen(QColor(30, 40, 70, 120))
        pen2.setWidth(1)
        painter.setPen(pen2)
        y = 70
        painter.drawLine(20, y, r.width() - 20, y)
        painter.end()
