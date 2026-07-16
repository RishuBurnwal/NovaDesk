"""Premium NovaDesk Control Center — opened by the global menu hotkey (Ctrl+Alt+M)."""

from __future__ import annotations

import os
import json
import threading
import asyncio
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import (
    Qt, QTimer, QSize, pyqtSignal, QThread, QObject,
    QPropertyAnimation, QEasingCurve,
)
from PyQt6.QtGui import (
    QColor, QPainter, QBrush, QPen, QFont, QIcon, QPixmap,
    QLinearGradient,
)
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget,
    QTextEdit, QVBoxLayout, QWidget, QFrame, QSplitter,
    QProgressBar, QDialog, QDialogButtonBox, QPlainTextEdit,
    QMessageBox, QGroupBox,
)

from config import cfg


# ── Style constants ────────────────────────────────────────────────────────────
_BG          = "#0d0f17"
_SIDEBAR     = "#0a0c14"
_CARD        = "#131622"
_BORDER      = "#1e2235"
_ACCENT      = "#3b82f6"
_ACCENT_DIM  = "#1d4ed8"
_TEXT        = "#e2e8f0"
_TEXT_MUTED  = "#64748b"
_SUCCESS     = "#22c55e"
_WARNING     = "#f59e0b"
_ERROR       = "#ef4444"
_PURPLE      = "#8b5cf6"

_MAIN_QSS = f"""
QMainWindow, QWidget {{
    background-color: {_BG};
    color: {_TEXT};
    font-family: 'Segoe UI', sans-serif;
    font-size: 13px;
}}
QGroupBox {{
    background: {_CARD};
    border: 1px solid {_BORDER};
    border-radius: 10px;
    margin-top: 14px;
    padding: 12px 12px 8px 12px;
    font-size: 12px;
    font-weight: 600;
    color: {_TEXT_MUTED};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    top: -1px;
    padding: 0 6px;
    background: {_SIDEBAR};
    color: {_TEXT_MUTED};
    font-size: 11px;
    letter-spacing: 0.5px;
}}
QListWidget {{
    background: {_SIDEBAR};
    border: none;
    border-right: 1px solid {_BORDER};
    outline: none;
}}
QListWidget::item {{
    padding: 14px 20px;
    border-radius: 0px;
    color: {_TEXT_MUTED};
    font-size: 13px;
    border-left: 3px solid transparent;
}}
QListWidget::item:selected {{
    background: rgba(59,130,246,15);
    color: {_TEXT};
    border-left: 3px solid {_ACCENT};
}}
QListWidget::item:hover:!selected {{
    background: rgba(255,255,255,4);
    color: {_TEXT};
}}
QTextEdit, QPlainTextEdit {{
    background: {_CARD};
    border: 1px solid {_BORDER};
    border-radius: 8px;
    color: {_TEXT};
    padding: 10px;
    font-size: 13px;
}}
QLineEdit {{
    background: {_CARD};
    border: 1px solid {_BORDER};
    border-radius: 8px;
    color: {_TEXT};
    padding: 10px 14px;
    font-size: 13px;
}}
QLineEdit:focus {{
    border-color: {_ACCENT};
}}
QComboBox {{
    background: {_CARD};
    border: 1px solid {_BORDER};
    border-radius: 8px;
    color: {_TEXT};
    padding: 8px 14px;
    font-size: 13px;
    min-height: 36px;
}}
QComboBox:focus {{
    border-color: {_ACCENT};
}}
QComboBox::drop-down {{
    border: none;
    padding-right: 10px;
}}
QComboBox::down-arrow {{
    image: none;
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background: {_CARD};
    border: 1px solid {_BORDER};
    color: {_TEXT};
    selection-background-color: rgba(59,130,246,60);
    outline: none;
    padding: 4px;
}}
QPushButton {{
    background: {_ACCENT};
    border: none;
    border-radius: 8px;
    color: white;
    font-size: 13px;
    font-weight: 600;
    padding: 10px 20px;
    min-height: 36px;
}}
QPushButton:hover {{
    background: #60a5fa;
}}
QPushButton:pressed {{
    background: {_ACCENT_DIM};
}}
QPushButton#secondary_btn {{
    background: rgba(59,130,246,15);
    border: 1px solid rgba(59,130,246,50);
    color: {_ACCENT};
}}
QPushButton#secondary_btn:hover {{
    background: rgba(59,130,246,30);
}}
QPushButton#danger_btn {{
    background: rgba(239,68,68,15);
    border: 1px solid rgba(239,68,68,50);
    color: {_ERROR};
}}
QPushButton#danger_btn:hover {{
    background: rgba(239,68,68,30);
}}
QPushButton#success_btn {{
    background: rgba(34,197,94,15);
    border: 1px solid rgba(34,197,94,50);
    color: {_SUCCESS};
}}
QPushButton#success_btn:hover {{
    background: rgba(34,197,94,30);
}}
QPushButton#purple_btn {{
    background: rgba(139,92,246,20);
    border: 1px solid rgba(139,92,246,50);
    color: {_PURPLE};
}}
QPushButton#purple_btn:hover {{
    background: rgba(139,92,246,35);
}}
QCheckBox {{
    color: {_TEXT};
    spacing: 10px;
}}
QCheckBox::indicator {{
    width: 18px; height: 18px;
    border-radius: 4px;
    border: 1.5px solid {_BORDER};
    background: {_CARD};
}}
QCheckBox::indicator:checked {{
    background: {_ACCENT};
    border-color: {_ACCENT};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 5px;
}}
QScrollBar::handle:vertical {{
    background: rgba(100,120,200,60);
    border-radius: 2px;
    min-height: 20px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QStatusBar {{
    background: {_SIDEBAR};
    color: {_TEXT_MUTED};
    font-size: 12px;
    border-top: 1px solid {_BORDER};
}}
"""


class UiHotkeyBridge(QObject):
    """Moves keyboard-hook callbacks safely onto Qt's UI thread."""
    toggle_requested = pyqtSignal()

    def request_toggle(self) -> None:
        self.toggle_requested.emit()


class _SectionHeader(QLabel):
    """Styled section header for pages."""
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setStyleSheet(
            f"color: {_TEXT}; font-size: 22px; font-weight: 700;"
            f"padding-bottom: 6px; border-bottom: 1px solid {_BORDER}; margin-bottom: 12px;"
        )


class _SubHeader(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 12px; font-weight: 600;"
                           f"letter-spacing: 0.5px; text-transform: uppercase; margin-top: 8px;")


class _Card(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(
            f"QFrame {{ background: {_CARD}; border: 1px solid {_BORDER};"
            f"border-radius: 12px; padding: 4px; }}"
        )


class _StatusBadge(QLabel):
    def __init__(self, ok: bool, text: str = "", parent=None):
        super().__init__(parent)
        self.set_status(ok, text)

    def set_status(self, ok: bool, text: str = ""):
        color = _SUCCESS if ok else _TEXT_MUTED
        icon = "●" if ok else "○"
        label = text or ("Configured" if ok else "Not set")
        self.setText(f"{icon}  {label}")
        self.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: 600;")


class _ModelFetchThread(QThread):
    """Background thread to fetch live models without blocking UI."""
    done = pyqtSignal(str, list)   # (provider, models)
    error = pyqtSignal(str, str)   # (provider, error_msg)

    def __init__(self, provider: str, parent=None):
        super().__init__(parent)
        self._provider = provider

    def run(self):
        import asyncio
        try:
            from ai.model_registry import refresh
            models = asyncio.run(refresh(self._provider))
            self.done.emit(self._provider, models)
        except Exception as e:
            try:
                from ai.model_registry import cached_models
                models = cached_models(self._provider)
                self.done.emit(self._provider, models)
            except Exception:
                self.error.emit(self._provider, str(e))


class _DiagTestThread(QThread):
    """Background thread for live diagnostics tests."""
    log = pyqtSignal(str)
    done = pyqtSignal(str)

    def __init__(self, test_name: str, parent=None):
        super().__init__(parent)
        self._test_name = test_name

    def run(self):
        import time
        try:
            if self._test_name == "mouse":
                self._test_mouse()
            elif self._test_name == "keyboard":
                self._test_keyboard()
            elif self._test_name == "osk":
                self._test_osk()
            elif self._test_name == "click":
                self._test_click()
        except Exception as e:
            self.log.emit(f"❌ Error: {e}")
        self.done.emit(self._test_name)

    def _test_mouse(self):
        try:
            import pyautogui
            self.log.emit("🖱 Starting mouse movement test…")
            orig_x, orig_y = pyautogui.position()
            self.log.emit(f"  Current position: ({orig_x}, {orig_y})")
            import time

            # Move in a square pattern
            w, h = pyautogui.size()
            cx, cy = w // 2, h // 2
            points = [
                (cx - 100, cy - 100),
                (cx + 100, cy - 100),
                (cx + 100, cy + 100),
                (cx - 100, cy + 100),
                (cx, cy),
            ]
            for px, py in points:
                self.log.emit(f"  Moving to ({px}, {py})")
                pyautogui.moveTo(px, py, duration=0.4)
                time.sleep(0.1)

            # Return home
            pyautogui.moveTo(orig_x, orig_y, duration=0.3)
            self.log.emit("✅ Mouse test complete — cursor returned to start")
        except ImportError:
            self.log.emit("❌ pyautogui not installed. Run: pip install pyautogui")
        except Exception as e:
            self.log.emit(f"❌ Mouse test failed: {e}")

    def _test_keyboard(self):
        try:
            import pyautogui
            import time
            self.log.emit("⌨ Starting keyboard test…")
            self.log.emit("  Opening Notepad for key test…")
            import subprocess
            subprocess.Popen(["notepad.exe"])
            time.sleep(1.5)
            self.log.emit("  Typing test string…")
            pyautogui.typewrite("NovaDesk Keyboard Test OK", interval=0.05)
            time.sleep(0.3)
            pyautogui.hotkey("ctrl", "a")
            time.sleep(0.2)
            pyautogui.hotkey("ctrl", "c")
            self.log.emit("  Pressing Enter…")
            pyautogui.press("enter")
            self.log.emit("✅ Keyboard test complete")
        except ImportError:
            self.log.emit("❌ pyautogui not installed. Run: pip install pyautogui")
        except Exception as e:
            self.log.emit(f"❌ Keyboard test failed: {e}")

    def _test_osk(self):
        try:
            import subprocess, time, pyautogui, ctypes, os
            self.log.emit("⌨ Opening On-Screen Keyboard…")
            # osk.exe needs elevation — use ShellExecuteW
            osk_path = r"C:\Windows\System32\osk.exe"
            if not os.path.exists(osk_path):
                osk_path = "osk.exe"
            ctypes.windll.shell32.ShellExecuteW(None, "open", osk_path, None, None, 1)
            time.sleep(2.5)
            self.log.emit("  OSK opened — checking position…")
            w, h = pyautogui.size()
            self.log.emit(f"  Screen: {w}×{h}")
            # Press a visible key on OSK - typically A key is around center-left
            self.log.emit("  Simulating key press via pyautogui (press 'a')…")
            pyautogui.press("a")
            time.sleep(0.3)
            pyautogui.press("b")
            time.sleep(0.3)
            pyautogui.press("c")
            self.log.emit("✅ OSK test complete — pressed a, b, c")
            time.sleep(0.8)
            subprocess.run(["taskkill", "/f", "/im", "osk.exe"], capture_output=True)
            self.log.emit("  OSK closed.")
        except ImportError:
            self.log.emit("❌ pyautogui not installed. Run: pip install pyautogui")
        except Exception as e:
            self.log.emit(f"❌ OSK test failed: {e}")

    def _test_click(self):
        try:
            import pyautogui, time
            self.log.emit("🖱 Starting click test…")
            x, y = pyautogui.position()
            self.log.emit(f"  Current cursor: ({x}, {y})")
            w, h = pyautogui.size()
            test_x, test_y = w // 2, h // 2
            self.log.emit(f"  Moving to screen center ({test_x}, {test_y})…")
            pyautogui.moveTo(test_x, test_y, duration=0.5)
            time.sleep(0.2)
            self.log.emit("  Performing left click…")
            pyautogui.click()
            time.sleep(0.2)
            self.log.emit("  Performing right click…")
            pyautogui.rightClick()
            time.sleep(0.2)
            pyautogui.press("escape")  # close any context menu
            # Return to start
            pyautogui.moveTo(x, y, duration=0.3)
            self.log.emit("✅ Click test complete")
        except ImportError:
            self.log.emit("❌ pyautogui not installed. Run: pip install pyautogui")
        except Exception as e:
            self.log.emit(f"❌ Click test failed: {e}")


class NovaDeskMainWindow(QMainWindow):
    on_submit_text       = pyqtSignal(str)
    on_microphone_pressed  = pyqtSignal()
    on_microphone_released = pyqtSignal()
    on_provider_changed  = pyqtSignal(str)
    on_model_changed     = pyqtSignal(str)
    on_refresh_models    = pyqtSignal(str)
    on_shortcuts_saved   = pyqtSignal(str, str)
    on_skill_changed     = pyqtSignal(str)   # emitted when active skill changes
    on_system_enabled    = pyqtSignal(bool)
    on_screen_sharing    = pyqtSignal(bool)

    NAV_ITEMS = [
        ("🔍", "Ask NovaDesk"),
        ("🤖", "AI Setup"),
        ("⌨", "Shortcuts"),
        ("🛠", "Skills"),
        ("⚡", "Automation"),
        ("🩺", "Diagnostics"),
        ("🔄", "Updates"),
    ]

    PROVIDER_FIELDS = {
        "groq":       "groq_api_key",
        "openrouter": "openrouter_api_key",
        "openai":     "openai_api_key",
        "perplexity": "perplexity_api_key",
        "nvidia":     "nvidia_api_key",
        "grok":       "xai_api_key",
        "chaty":      "chaty_api_key",
        "gemini":     "google_api_key",
        "claude":     "anthropic_api_key",
    }

    PROVIDER_ICONS = {
        "groq":       "⚡",
        "openrouter": "🔀",
        "openai":     "🟢",
        "perplexity": "🔵",
        "nvidia":     "🟠",
        "grok":       "✨",
        "chaty":      "🔗",
        "gemini":     "💎",
        "claude":     "🟣",
        "copilot":    "🐙",
        "ollama":     "🦙",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("novadesk_main_window")
        self.setWindowTitle("NovaDesk")
        self.setMinimumSize(1000, 680)
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setStyleSheet(_MAIN_QSS)
        self._fetch_thread: Optional[_ModelFetchThread] = None
        self._diag_test_thread: Optional[_DiagTestThread] = None
        self._build_ui()
        self.refresh_diagnostics()

    def _build_ui(self):
        central = QWidget()
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── Sidebar ────────────────────────────────────────────────────────
        sidebar = QWidget()
        sidebar.setFixedWidth(230)
        sidebar.setStyleSheet(f"background: {_SIDEBAR}; border-right: 1px solid {_BORDER};")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        # Logo area
        logo_widget = QWidget()
        logo_widget.setFixedHeight(72)
        logo_widget.setStyleSheet(f"background: {_SIDEBAR}; border-bottom: 1px solid {_BORDER};")
        logo_layout = QHBoxLayout(logo_widget)
        logo_layout.setContentsMargins(20, 0, 20, 0)
        logo_label = QLabel("⬡ NovaDesk")
        logo_label.setStyleSheet(
            f"color: {_TEXT}; font-size: 18px; font-weight: 700;"
            f"letter-spacing: 0.5px;"
        )
        logo_layout.addWidget(logo_label)
        sidebar_layout.addWidget(logo_widget)

        # Nav list
        self._nav = QListWidget()
        self._nav.setObjectName("nav_list")
        self._nav.setSpacing(2)
        for icon, label in self.NAV_ITEMS:
            item = QListWidgetItem(f"  {icon}  {label}")
            self._nav.addItem(item)
        self._nav.setCurrentRow(0)
        sidebar_layout.addWidget(self._nav, stretch=1)

        # Sidebar footer
        sidebar_footer = QLabel("  Ctrl+Alt+M to toggle")
        sidebar_footer.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 11px; padding: 12px 20px;")
        sidebar_layout.addWidget(sidebar_footer)

        main_layout.addWidget(sidebar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        app_header = QWidget()
        app_header.setFixedHeight(54)
        app_header.setStyleSheet(f"background: {_SIDEBAR}; border-bottom: 1px solid {_BORDER};")
        header_layout = QHBoxLayout(app_header)
        header_layout.setContentsMargins(18, 7, 18, 7)
        self.selected_ai_model_label = QLabel(f"AI: {cfg.llm_provider()}  •  Model: auto  •  Skill: Writing Skill")
        self.selected_ai_model_label.setObjectName("selected_ai_model_label")
        self.selected_ai_model_label.setStyleSheet(f"color: {_TEXT}; font-weight: 600;")
        self.screen_sharing_toggle = QCheckBox("Share screen")
        self.screen_sharing_toggle.setChecked(True)
        self.screen_sharing_toggle.toggled.connect(self.on_screen_sharing.emit)
        self.system_enabled_toggle = QCheckBox("NovaDesk enabled")
        self.system_enabled_toggle.setChecked(True)
        self.system_enabled_toggle.toggled.connect(self.on_system_enabled.emit)
        header_layout.addWidget(self.selected_ai_model_label, 1)
        header_layout.addWidget(self.screen_sharing_toggle)
        header_layout.addWidget(self.system_enabled_toggle)
        content_layout.addWidget(app_header)

        # ── Pages ──────────────────────────────────────────────────────────
        self._pages = QStackedWidget()
        page_builders = [
            self._ask_page,
            self._ai_setup_page,      # Combined AI Providers + Models
            self._shortcuts_page,
            self._skills_page,
            self._automation_page,
            self._diagnostics_page,
            self._updates_page,
        ]
        for (_, label), builder in zip(self.NAV_ITEMS, page_builders):
            self._pages.addWidget(builder(label))

        self._nav.currentRowChanged.connect(self._pages.setCurrentIndex)
        # Stable public aliases used by UI tests and external integrations.
        self.option_list = self._nav
        self.ptt_hotkey_input = self._shortcut_inputs["ptt"]
        self.menu_hotkey_input = self._shortcut_inputs["menu"]
        content_layout.addWidget(self._pages, stretch=1)
        main_layout.addWidget(content, stretch=1)
        self.setCentralWidget(central)
        self.statusBar().showMessage(
            f"NovaDesk  |  Active: {cfg.llm_provider()}  |  Ctrl+Alt+M to toggle  |  Hold {cfg.hotkey} to speak"
        )

    @staticmethod
    def _scroll_page(content_widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content_widget)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return scroll

    @staticmethod
    def _page_widget(label: str) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(36, 32, 36, 32)
        lay.setSpacing(16)
        return w, lay

    # ── ASK PAGE ──────────────────────────────────────────────────────────────

    def _ask_page(self, label: str) -> QWidget:
        inner, lay = self._page_widget(label)
        lay.addWidget(_SectionHeader("Ask NovaDesk"))
        lay.addWidget(QLabel("Ask normally, or type /skills to choose an instruction skill for the next AI action."))

        input_row = QHBoxLayout()
        self.query_input = QLineEdit()
        self.query_input.setObjectName("main_query_input")
        self.query_input.setPlaceholderText("Ask NovaDesk anything…  type /skills to select a skill")
        self.query_input.setFixedHeight(48)
        self.query_input.returnPressed.connect(self._submit)
        self.query_input.textChanged.connect(self._on_ask_text_changed)

        mic = QPushButton("🎤 Hold to speak")
        mic.setFixedHeight(48)
        mic.pressed.connect(self.on_microphone_pressed.emit)
        mic.released.connect(self.on_microphone_released.emit)

        input_row.addWidget(self.query_input, stretch=1)
        input_row.addWidget(mic)
        lay.addLayout(input_row)

        self.main_skill_picker = QListWidget()
        self.main_skill_picker.setObjectName("main_skill_picker")
        self.main_skill_picker.setMaximumHeight(170)
        self.main_skill_picker.setSpacing(6)
        self.main_skill_picker.setStyleSheet(
            f"QListWidget {{ background: {_CARD}; border: 1px solid {_BORDER}; border-radius: 10px; padding: 8px; }}"
            f"QListWidget::item {{ color: {_TEXT}; padding: 10px 12px; border-radius: 8px; border: 1px solid transparent; }}"
            f"QListWidget::item:selected {{ background: rgba(59,130,246,35); border-color: {_ACCENT}; }}"
        )
        self.main_skill_picker.itemClicked.connect(self._select_ask_skill)
        self.main_skill_picker.hide()
        lay.addWidget(self.main_skill_picker)

        self.ask_skill_chip = QLabel("Skill: Writing Skill")
        self.ask_skill_chip.setObjectName("ask_skill_chip")
        self.ask_skill_chip.setStyleSheet(
            f"QLabel {{ background: rgba(59,130,246,22); border: 1px solid {_BORDER}; "
            f"border-radius: 10px; color: {_TEXT}; padding: 7px 11px; font-weight: 600; }}"
        )
        lay.addWidget(self.ask_skill_chip)

        # Response header with clear button
        response_header = QHBoxLayout()
        response_hdr_label = QLabel("Response")
        response_hdr_label.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 0.5px; text-transform: uppercase;")
        response_header.addWidget(response_hdr_label)
        response_header.addStretch()
        self._clear_response_btn = QPushButton("✕  Clear")
        self._clear_response_btn.setObjectName("secondary_btn")
        self._clear_response_btn.setFixedSize(80, 28)
        self._clear_response_btn.setStyleSheet(
            f"QPushButton {{ background: rgba(239,68,68,12); border: 1px solid rgba(239,68,68,40); "
            f"border-radius: 6px; color: {_ERROR}; font-size: 11px; font-weight: 600; padding: 0; }}"
            f"QPushButton:hover {{ background: rgba(239,68,68,25); }}"
        )
        self._clear_response_btn.clicked.connect(self._clear_ask_response)
        response_header.addWidget(self._clear_response_btn)
        lay.addLayout(response_header)

        self._ask_response = QTextEdit()
        self._ask_response.setReadOnly(True)
        self._ask_response.setObjectName("ask_response")
        self._ask_response.setPlaceholderText("Response will appear here…")
        lay.addWidget(self._ask_response, stretch=1)

        return self._scroll_page(inner)

    # ── AI SETUP PAGE (Combined Providers + Models) ────────────────────────────

    def _ai_setup_page(self, label: str) -> QWidget:
        inner, lay = self._page_widget(label)
        lay.addWidget(_SectionHeader("AI Setup"))
        lay.addWidget(QLabel("Choose your AI provider and model in one place."))

        # ── Provider + Model in one card ──────────────────────────────────
        selector_card = _Card()
        selector_layout = QVBoxLayout(selector_card)
        selector_layout.setContentsMargins(20, 16, 20, 16)
        selector_layout.setSpacing(14)

        # Provider row
        prov_row = QHBoxLayout()
        prov_lbl = QLabel("Provider")
        prov_lbl.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 12px; font-weight: 600; min-width: 80px;")
        self.provider_combo = QComboBox()
        self.provider_combo.setObjectName("provider_combo")
        providers = cfg.available_llm_providers()
        for p in providers:
            icon = self.PROVIDER_ICONS.get(p, "🔵")
            self.provider_combo.addItem(f"{icon}  {p.title()}", userData=p)
        active = cfg.llm_provider()
        idx = next((i for i in range(self.provider_combo.count())
                    if self.provider_combo.itemData(i) == active), 0)
        self.provider_combo.setCurrentIndex(idx)
        self.provider_combo.currentIndexChanged.connect(self._provider_selected)
        prov_row.addWidget(prov_lbl)
        prov_row.addWidget(self.provider_combo, stretch=1)
        selector_layout.addLayout(prov_row)

        # Model row
        model_row = QHBoxLayout()
        model_lbl = QLabel("Model")
        model_lbl.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 12px; font-weight: 600; min-width: 80px;")
        self.model_combo = QComboBox()
        self.model_combo.setObjectName("model_combo")
        self.model_combo.currentIndexChanged.connect(
            lambda _: self.on_model_changed.emit(
                self.model_combo.currentData() or self.model_combo.currentText()
            ) if self.model_combo.currentText() else None
        )
        model_row.addWidget(model_lbl)
        model_row.addWidget(self.model_combo, stretch=1)
        selector_layout.addLayout(model_row)

        # Refresh + status row
        ctrl_row = QHBoxLayout()
        self._refresh_btn = QPushButton("⟳  Refresh Models")
        self._refresh_btn.setObjectName("refresh_models_button")
        self._refresh_btn.setFixedHeight(34)
        self._refresh_btn.clicked.connect(self._do_refresh_models)
        self._refresh_spinner = QLabel("")
        self._refresh_spinner.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 12px;")
        self.model_status = QLabel(f"Provider: {active}")
        self.model_status.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 12px;")
        ctrl_row.addWidget(self._refresh_btn)
        ctrl_row.addWidget(self._refresh_spinner)
        ctrl_row.addStretch()
        ctrl_row.addWidget(self.model_status)
        selector_layout.addLayout(ctrl_row)

        lay.addWidget(selector_card)

        # ── Provider Status Cards ──────────────────────────────────────────
        lay.addWidget(_SubHeader("Provider Status"))
        self._provider_badges: dict[str, _StatusBadge] = {}

        for provider, field in self.PROVIDER_FIELDS.items():
            card = _Card()
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(16, 10, 16, 10)
            icon = self.PROVIDER_ICONS.get(provider, "🔵")
            name_lbl = QLabel(f"{icon}  {provider.title()}")
            name_lbl.setStyleSheet(f"color: {_TEXT}; font-weight: 600; font-size: 13px;")
            has_key = bool(getattr(cfg, field, None))
            badge = _StatusBadge(has_key)
            self._provider_badges[provider] = badge
            card_layout.addWidget(name_lbl)
            card_layout.addStretch()
            card_layout.addWidget(badge)
            lay.addWidget(card)

        # Ollama always available
        ollama_card = _Card()
        ollama_row = QHBoxLayout(ollama_card)
        ollama_row.setContentsMargins(16, 10, 16, 10)
        ollama_lbl = QLabel("🦙  Ollama (Local)")
        ollama_lbl.setStyleSheet(f"color: {_TEXT}; font-weight: 600; font-size: 13px;")
        ollama_badge = _StatusBadge(True, "Local / Free")
        ollama_row.addWidget(ollama_lbl)
        ollama_row.addStretch()
        ollama_row.addWidget(ollama_badge)
        lay.addWidget(ollama_card)

        lay.addStretch()
        return self._scroll_page(inner)

    # ── SHORTCUTS PAGE ────────────────────────────────────────────────────────

    def _shortcuts_page(self, label: str) -> QWidget:
        inner, lay = self._page_widget(label)
        lay.addWidget(_SectionHeader("Shortcuts"))
        lay.addWidget(QLabel("Customize hotkeys. Changes take effect after restart."))

        shortcuts = [
            ("Push to talk",         cfg.hotkey,            "ptt"),
            ("Open main menu",       cfg.menu_hotkey,       "menu"),
            ("Screenshot & analyze", cfg.screenshot_hotkey, "screenshot"),
            ("Tutorial mode",        cfg.tutorial_hotkey,   "tutorial"),
            ("Lesson recording",     cfg.record_hotkey,     "record"),
            ("Privacy guard",        cfg.privacy_hotkey,    "privacy"),
            ("Workflow capture",     cfg.workflow_hotkey,   "workflow"),
        ]

        self._shortcut_inputs: dict[str, QLineEdit] = {}
        for label_text, default, key in shortcuts:
            row = QHBoxLayout()
            lbl = QLabel(label_text)
            lbl.setFixedWidth(200)
            lbl.setStyleSheet(f"color: {_TEXT}; font-size: 13px;")
            inp = QLineEdit(default)
            inp.setObjectName(f"shortcut_{key}")
            inp.setFixedHeight(40)
            self._shortcut_inputs[key] = inp
            row.addWidget(lbl)
            row.addWidget(inp)
            lay.addLayout(row)

        save_btn = QPushButton("Save Shortcuts")
        save_btn.clicked.connect(self._save_shortcuts)
        lay.addWidget(save_btn)

        note = QLabel("⚠ Shortcut changes require a restart to take full effect.")
        note.setStyleSheet(f"color: {_WARNING}; font-size: 12px;")
        lay.addWidget(note)
        lay.addStretch()
        return self._scroll_page(inner)

    # ── SKILLS PAGE ───────────────────────────────────────────────────────────

    def _skills_page(self, label: str) -> QWidget:
        inner, lay = self._page_widget(label)

        # ── Header with On/Off toggle ──────────────────────────────────────
        header_row = QHBoxLayout()
        header_row.addWidget(_SectionHeader("Skills"))
        header_row.addStretch()
        self._skills_enabled_cb = QCheckBox("Enable Skills")
        self._skills_enabled_cb.setChecked(True)
        self._skills_enabled_cb.setStyleSheet(
            f"QCheckBox {{ color: {_SUCCESS}; font-weight: 600; font-size: 13px; }}"
            f"QCheckBox::indicator:checked {{ background: {_SUCCESS}; border-color: {_SUCCESS}; }}"
        )
        self._skills_enabled_cb.toggled.connect(self._on_skills_toggle)
        header_row.addWidget(self._skills_enabled_cb)
        self._skills_enabled_cb.hide()
        lay.addLayout(header_row)

        lay.addWidget(QLabel(
            "Skills are plain-English instructions. The AI reads them and decides what to do.\n"
            "Select an active skill below — it will be used with every AI request."
        ))

        # ── Active Skill Selector ─────────────────────────────────────────
        skill_sel_card = _Card()
        skill_sel_layout = QVBoxLayout(skill_sel_card)
        skill_sel_layout.setContentsMargins(16, 14, 16, 14)
        skill_sel_layout.setSpacing(10)

        sel_hdr = QLabel("Active Skill")
        sel_hdr.setStyleSheet(f"color: {_TEXT}; font-size: 14px; font-weight: 700;")
        skill_sel_layout.addWidget(sel_hdr)

        sel_row = QHBoxLayout()
        self._active_skill_combo = QComboBox()
        self._active_skill_combo.setObjectName("active_skill_combo")
        self._active_skill_combo.setMinimumHeight(40)
        self._active_skill_combo.currentIndexChanged.connect(self._on_active_skill_changed)
        sel_row.addWidget(self._active_skill_combo, stretch=1)
        skill_sel_layout.addLayout(sel_row)

        active_skill_note = QLabel(
            "💡 Default: Writing Skill — AI guides you through writing/typing tasks."
        )
        active_skill_note.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 12px;")
        skill_sel_layout.addWidget(active_skill_note)
        lay.addWidget(skill_sel_card)

        # Skill execution is intentionally handled by the main Ask NovaDesk bar.
        # This page only manages plain-English instruction files.

        # ── Loaded Skills List ────────────────────────────────────────────
        lay.addWidget(_SubHeader("Loaded Skills"))
        self.skills_list = QListWidget()
        self.skills_list.setObjectName("skills_list")
        self.skills_list.setMinimumHeight(220)
        self.skills_list.setSpacing(8)
        self.skills_list.setStyleSheet(
            "QListWidget { background: transparent; border: none; }"
            "QListWidget::item { border: none; padding: 4px; }"
            "QListWidget::item:selected { background: transparent; }"
        )
        self._reload_skills()
        lay.addWidget(self.skills_list)

        # Buttons row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        add_btn = QPushButton("+ Add Skill")
        add_btn.setFixedHeight(36)
        add_btn.clicked.connect(self._add_skill)
        edit_btn = QPushButton("✏ Edit / Rename")
        edit_btn.setObjectName("secondary_btn")
        edit_btn.setFixedHeight(36)
        edit_btn.clicked.connect(self._edit_skill)
        del_btn = QPushButton("🗑 Delete")
        del_btn.setObjectName("danger_btn")
        del_btn.setFixedHeight(36)
        del_btn.clicked.connect(self._delete_skill)
        reload_btn = QPushButton("⟳ Reload")
        reload_btn.setObjectName("secondary_btn")
        reload_btn.setFixedHeight(36)
        reload_btn.clicked.connect(self._reload_skills)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(edit_btn)
        btn_row.addWidget(del_btn)
        btn_row.addStretch()
        btn_row.addWidget(reload_btn)
        lay.addLayout(btn_row)

        skills_folder = Path.home() / ".novadesk" / "skills"
        folder_lbl = QLabel(f"📁 Skills folder: {skills_folder}")
        folder_lbl.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 11px;")
        lay.addWidget(folder_lbl)
        lay.addStretch()
        return self._scroll_page(inner)

    def _on_skills_toggle(self, enabled: bool):
        try:
            import skills
            skills.set_skills_enabled(enabled)
        except Exception:
            pass
        color = _SUCCESS if enabled else _TEXT_MUTED
        self._skills_enabled_cb.setStyleSheet(
            f"QCheckBox {{ color: {color}; font-weight: 600; font-size: 13px; }}"
            f"QCheckBox::indicator:checked {{ background: {color}; border-color: {color}; }}"
        )
        status = "enabled" if enabled else "disabled"
        self.statusBar().showMessage(f"Skills system {status}", 2500)

    def _on_active_skill_changed(self, idx: int):
        skill_name = self._active_skill_combo.itemData(idx)
        try:
            import skills
            skills.set_active_skill(skill_name if skill_name != "__default__" else None)
        except Exception:
            pass
        display = self._active_skill_combo.currentText()
        if hasattr(self, "ask_skill_chip"):
            self.ask_skill_chip.setText(f"Skill: {self._skill_display_name(skill_name)}")
        self.on_skill_changed.emit(skill_name or "")
        self.statusBar().showMessage(f"Active skill: {display}", 2000)

    # ── AUTOMATION PAGE ───────────────────────────────────────────────────────

    def _automation_page(self, label: str) -> QWidget:
        inner, lay = self._page_widget(label)
        lay.addWidget(_SectionHeader("Automation"))
        lay.addWidget(QLabel(
            "Control how NovaDesk performs automated actions on your screen."
        ))

        toggles = [
            ("Require confirmation before clicks or typing", not cfg.auto_execute),
            ("Show action preview before execution", True),
            ("Enable tutorial narration (read steps aloud)", True),
            ("Enable AI explanation overlay panel", True),
            ("Allow NovaDesk to move the mouse cursor", False),
            ("Allow NovaDesk to type for you", False),
        ]
        self.automation_checks: list[QCheckBox] = []
        for text, default in toggles:
            cb = QCheckBox(text)
            cb.setChecked(default)
            cb.toggled.connect(lambda enabled, t=text: self._on_automation_toggle(t, enabled))
            self.automation_checks.append(cb)
            lay.addWidget(cb)

        lay.addSpacing(16)

        # ── Auto-Execute Toggle ──────────────────────────────────────────
        auto_exec_card = _Card()
        auto_exec_layout = QVBoxLayout(auto_exec_card)
        auto_exec_layout.setContentsMargins(20, 14, 20, 14)
        auto_exec_layout.setSpacing(10)

        self._auto_execute_cb = QCheckBox("Auto-execute action plans (no confirmation needed)")
        self._auto_execute_cb.setChecked(cfg.auto_execute)
        self._auto_execute_cb.toggled.connect(self._on_auto_execute_toggled)
        auto_exec_layout.addWidget(self._auto_execute_cb)

        auto_exec_note = QLabel(
            "When enabled, AI-generated action plans run immediately without asking "
            "for confirmation. Disable if you want to review steps before execution."
        )
        auto_exec_note.setWordWrap(True)
        auto_exec_note.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 11px;")
        auto_exec_layout.addWidget(auto_exec_note)

        lay.addWidget(auto_exec_card)

        # ── Command Execution Delay ──────────────────────────────────────
        delay_card = _Card()
        delay_layout = QVBoxLayout(delay_card)
        delay_layout.setContentsMargins(20, 14, 20, 14)
        delay_layout.setSpacing(10)

        delay_hdr = QLabel("Command Execution Delay (ms)")
        delay_hdr.setStyleSheet(f"color: {_TEXT}; font-size: 13px; font-weight: 600;")
        delay_layout.addWidget(delay_hdr)

        # Slider row
        slider_row = QHBoxLayout()
        self._exec_delay_slider = QSlider(Qt.Orientation.Horizontal)
        self._exec_delay_slider.setRange(0, 2000)
        self._exec_delay_slider.setValue(cfg.command_execution_delay_ms)
        self._exec_delay_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._exec_delay_slider.setTickInterval(250)
        self._exec_delay_slider.valueChanged.connect(self._on_exec_delay_changed)

        self._exec_delay_value_label = QLabel(f"{cfg.command_execution_delay_ms} ms")
        self._exec_delay_value_label.setStyleSheet(
            f"color: {_ACCENT}; font-size: 14px; font-weight: 700; min-width: 60px;"
        )
        self._exec_delay_value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        slider_row.addWidget(self._exec_delay_slider, stretch=1)
        slider_row.addWidget(self._exec_delay_value_label)
        delay_layout.addLayout(slider_row)

        delay_note = QLabel(
            "Delay between each action step (e.g., move cursor → PAUSE → click → PAUSE). "
            "Increase if commands overlap or actions don't complete. 0 = no delay, 300 = recommended."
        )
        delay_note.setWordWrap(True)
        delay_note.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 11px;")
        delay_layout.addWidget(delay_note)

        lay.addWidget(delay_card)

        lay.addSpacing(16)

        # Automation Log header with clear button
        auto_log_header = QHBoxLayout()
        auto_log_header.addWidget(_SubHeader("Automation Log"))
        auto_log_header.addStretch()
        self._clear_auto_log_btn = QPushButton("✕  Clear")
        self._clear_auto_log_btn.setObjectName("secondary_btn")
        self._clear_auto_log_btn.setFixedSize(80, 28)
        self._clear_auto_log_btn.setStyleSheet(
            f"QPushButton {{ background: rgba(239,68,68,12); border: 1px solid rgba(239,68,68,40); "
            f"border-radius: 6px; color: {_ERROR}; font-size: 11px; font-weight: 600; padding: 0; }}"
            f"QPushButton:hover {{ background: rgba(239,68,68,25); }}"
        )
        self._clear_auto_log_btn.clicked.connect(self._clear_automation_log)
        auto_log_header.addWidget(self._clear_auto_log_btn)
        lay.addLayout(auto_log_header)

        self._automation_log = QTextEdit()
        self._automation_log.setReadOnly(True)
        self._automation_log.setFixedHeight(180)
        self._automation_log.setPlaceholderText("Automation actions will appear here…")
        lay.addWidget(self._automation_log)
        lay.addStretch()
        return self._scroll_page(inner)

    # ── DIAGNOSTICS PAGE ──────────────────────────────────────────────────────

    def _diagnostics_page(self, label: str) -> QWidget:
        inner, lay = self._page_widget(label)
        lay.addWidget(_SectionHeader("Diagnostics"))

        # ── System info ───────────────────────────────────────────────────
        self.diagnostics_text = QTextEdit()
        self.diagnostics_text.setObjectName("diagnostics_text")
        self.diagnostics_text.setReadOnly(True)
        self.diagnostics_text.setFixedHeight(260)
        lay.addWidget(self.diagnostics_text)

        diag_btn_row = QHBoxLayout()
        refresh = QPushButton("⟳  Refresh")
        refresh.clicked.connect(self.refresh_diagnostics)
        export = QPushButton("Export Report")
        export.setObjectName("secondary_btn")
        export.clicked.connect(self._export_diagnostics)
        diag_btn_row.addWidget(refresh)
        diag_btn_row.addWidget(export)
        diag_btn_row.addStretch()
        lay.addLayout(diag_btn_row)

        # ── Live Test Section ─────────────────────────────────────────────
        lay.addWidget(_SubHeader("Live Tests"))

        test_info = QLabel(
            "Run live tests to verify mouse, keyboard, and click automation.\n"
            "⚠️  Tests will move your mouse and may type on screen."
        )
        test_info.setStyleSheet(f"color: {_WARNING}; font-size: 12px;")
        test_info.setWordWrap(True)
        lay.addWidget(test_info)

        # Test buttons
        test_btn_row = QHBoxLayout()
        test_btn_row.setSpacing(8)

        mouse_btn = QPushButton("🖱 Mouse Movement")
        mouse_btn.setObjectName("secondary_btn")
        mouse_btn.setFixedHeight(38)
        mouse_btn.setToolTip("Moves mouse in a square pattern and returns to start")
        mouse_btn.clicked.connect(lambda: self._run_diag_test("mouse"))

        kbd_btn = QPushButton("⌨ Keyboard Test")
        kbd_btn.setObjectName("secondary_btn")
        kbd_btn.setFixedHeight(38)
        kbd_btn.setToolTip("Opens Notepad and types a test string")
        kbd_btn.clicked.connect(lambda: self._run_diag_test("keyboard"))

        osk_btn = QPushButton("🎹 On-Screen KB")
        osk_btn.setObjectName("purple_btn")
        osk_btn.setFixedHeight(38)
        osk_btn.setToolTip("Opens Windows On-Screen Keyboard and presses test keys")
        osk_btn.clicked.connect(lambda: self._run_diag_test("osk"))

        click_btn = QPushButton("🖱 Click Test")
        click_btn.setObjectName("secondary_btn")
        click_btn.setFixedHeight(38)
        click_btn.setToolTip("Moves mouse to center, performs left and right click")
        click_btn.clicked.connect(lambda: self._run_diag_test("click"))

        test_btn_row.addWidget(mouse_btn)
        test_btn_row.addWidget(kbd_btn)
        test_btn_row.addWidget(osk_btn)
        test_btn_row.addWidget(click_btn)
        lay.addLayout(test_btn_row)

        # Live test log
        self._diag_test_log = QTextEdit()
        self._diag_test_log.setObjectName("diag_test_log")
        self._diag_test_log.setReadOnly(True)
        self._diag_test_log.setFixedHeight(150)
        self._diag_test_log.setPlaceholderText("Test output will appear here…")
        self._diag_test_log.setStyleSheet(
            f"QTextEdit {{ background: #0a0c14; border: 1px solid {_BORDER}; border-radius: 8px;"
            f"color: {_SUCCESS}; font-family: 'Consolas', monospace; font-size: 12px; padding: 8px; }}"
        )
        lay.addWidget(self._diag_test_log)

        lay.addStretch()
        return self._scroll_page(inner)

    def _run_diag_test(self, test_name: str):
        """Start a diagnostics test in a background thread."""
        if self._diag_test_thread and self._diag_test_thread.isRunning():
            self._diag_test_log.append("⚠️  A test is already running, please wait…")
            return
        self._diag_test_log.clear()
        self._diag_test_log.setPlainText(f"Starting {test_name} test…\n")
        self._diag_test_thread = _DiagTestThread(test_name, self)
        self._diag_test_thread.log.connect(
            lambda msg: self._diag_test_log.append(msg)
        )
        self._diag_test_thread.done.connect(
            lambda name: self._diag_test_log.append(f"\n— {name} test finished —")
        )
        self._diag_test_thread.start()

    # ── UPDATES PAGE ──────────────────────────────────────────────────────────

    def _updates_page(self, label: str) -> QWidget:
        inner, lay = self._page_widget(label)
        lay.addWidget(_SectionHeader("Updates"))

        self._version_label = QLabel("Version: 1.0.0 (NovaDesk)")
        self._version_label.setStyleSheet(f"color: {_TEXT}; font-size: 15px; font-weight: 600;")
        lay.addWidget(self._version_label)

        self._update_status = QLabel("Click 'Check for Updates' to check.")
        self._update_status.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 13px;")
        lay.addWidget(self._update_status)

        self._update_progress = QProgressBar()
        self._update_progress.setRange(0, 100)
        self._update_progress.setVisible(False)
        self._update_progress.setStyleSheet(
            f"QProgressBar {{ background: {_CARD}; border: 1px solid {_BORDER};"
            f"border-radius: 6px; color: {_TEXT}; text-align: center; }}"
            f"QProgressBar::chunk {{ background: {_ACCENT}; border-radius: 5px; }}"
        )
        lay.addWidget(self._update_progress)

        self._changelog = QTextEdit()
        self._changelog.setReadOnly(True)
        self._changelog.setFixedHeight(200)
        self._changelog.setPlaceholderText("Changelog will appear here after checking for updates.")
        lay.addWidget(self._changelog)

        check_btn = QPushButton("🔄  Check for Updates")
        check_btn.clicked.connect(self._check_updates)
        lay.addWidget(check_btn)
        lay.addStretch()
        return self._scroll_page(inner)

    # ── Provider selection ─────────────────────────────────────────────────────

    def _provider_selected(self, idx: int):
        provider = self.provider_combo.itemData(idx)
        if provider:
            self.on_provider_changed.emit(provider)
            # Also trigger model refresh for the new provider
            self._do_refresh_models()

    def _do_refresh_models(self):
        provider = self.provider_combo.currentData() or cfg.llm_provider()
        self._refresh_spinner.setText("⟳ Loading…")
        self._refresh_btn.setEnabled(False)
        self.on_refresh_models.emit(provider)
        if self._fetch_thread and self._fetch_thread.isRunning():
            return
        self._fetch_thread = _ModelFetchThread(provider, self)
        self._fetch_thread.done.connect(self._on_models_fetched)
        self._fetch_thread.error.connect(self._on_models_error)
        self._fetch_thread.start()

    def _on_models_fetched(self, provider: str, models: list):
        self.set_models(provider, models)
        self._refresh_spinner.setText(f"✓  {len(models)} models loaded")
        self._refresh_btn.setEnabled(True)

    def _on_models_error(self, provider: str, err: str):
        self._refresh_spinner.setText(f"⚠ Error: {err[:60]}")
        self._refresh_btn.setEnabled(True)

    # ── Public API ─────────────────────────────────────────────────────────────

    def set_models(self, provider: str, models: list) -> None:
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for model in models:
            model_id = model.get("id", "")
            if not model_id:
                continue
            label = model.get("label") or model_id
            if model.get("vision"):
                label += "  👁"
            self.model_combo.addItem(label, userData=model_id)
        self.model_combo.blockSignals(False)
        self.model_status.setText(f"{provider}: {self.model_combo.count()} model(s)")
        if self.model_combo.count():
            self.on_model_changed.emit(
                self.model_combo.currentData() or self.model_combo.currentText()
            )

    def selected_model_id(self) -> str:
        return self.model_combo.currentData() or self.model_combo.currentText()

    def set_ai_context(self, provider: str, model: str, skill: str | None = None) -> None:
        active = (skill or "Writing Skill").replace("_", " ").title()
        self.selected_ai_model_label.setText(
            f"AI: {provider}  •  Model: {model or 'auto'}  •  Skill: {active}"
        )
        if hasattr(self, "ask_skill_chip"):
            self.ask_skill_chip.setText(f"Skill: {active}")

    def _skill_display_name(self, skill_name: str | None) -> str:
        return (skill_name or "writing_skill").replace("_", " ").title()

    def _populate_main_skill_picker(self, filter_text: str = "") -> None:
        if not hasattr(self, "main_skill_picker"):
            return
        self.main_skill_picker.clear()
        needle = filter_text.strip().lower().replace("/skills", "").replace("/", "")
        try:
            import skills
            loaded = skills.list_skills()
        except Exception:
            loaded = []
        for skill in loaded:
            name = skill.get("name", "")
            desc = skill.get("description", "")
            haystack = f"{name} {desc}".lower()
            if needle and needle not in haystack:
                continue
            item = QListWidgetItem(f"{self._skill_display_name(name)}\n{desc}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setSizeHint(QSize(0, 58))
            self.main_skill_picker.addItem(item)

    def _on_ask_text_changed(self, text: str) -> None:
        command = text.strip().lower()
        if command.startswith("/skill") or command == "/":
            self._populate_main_skill_picker(command)
            self.main_skill_picker.setVisible(self.main_skill_picker.count() > 0)
        elif hasattr(self, "main_skill_picker"):
            self.main_skill_picker.hide()

    def _select_ask_skill(self, item: QListWidgetItem) -> None:
        name = item.data(Qt.ItemDataRole.UserRole)
        if not name:
            return
        try:
            import skills
            skills.set_active_skill(name)
        except Exception:
            pass
        display = self._skill_display_name(name)
        if hasattr(self, "ask_skill_chip"):
            self.ask_skill_chip.setText(f"Skill: {display}")
        self.on_skill_changed.emit(name)
        self.query_input.blockSignals(True)
        self.query_input.clear()
        self.query_input.setPlaceholderText(f"[{display}] Ask NovaDesk what to do…")
        self.query_input.blockSignals(False)
        self.main_skill_picker.hide()

    def _make_skill_card(self, skill: dict) -> QWidget:
        card = QFrame()
        card.setObjectName("skill_card")
        card.setStyleSheet(
            f"QFrame#skill_card {{ background: {_CARD}; border: 1px solid {_BORDER}; "
            f"border-radius: 14px; }}"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(6)

        title = QLabel(self._skill_display_name(skill.get("name", "Unnamed")))
        title.setStyleSheet(f"color: {_TEXT}; font-size: 15px; font-weight: 700;")
        layout.addWidget(title)

        desc = QLabel(f"Instruction • {skill.get('description', '')}")
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {_TEXT}; font-size: 12px;")
        layout.addWidget(desc)

        trigger = QLabel(f"Trigger: {skill.get('trigger', '')}")
        trigger.setWordWrap(True)
        trigger.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 11px;")
        layout.addWidget(trigger)
        return card

    # ── Skills CRUD ────────────────────────────────────────────────────────────

    def _reload_skills(self):
        self.skills_list.clear()
        try:
            import skills
            loaded = skills.load_all()
        except Exception:
            loaded = []

        # Repopulate the active skill dropdown
        if hasattr(self, "_active_skill_combo"):
            self._active_skill_combo.blockSignals(True)
            self._active_skill_combo.clear()
            self._active_skill_combo.addItem("🔄  Default (Writing Skill)", userData="__default__")
            if loaded:
                for s in loaded:
                    name = s.get("name", "Unnamed")
                    desc = s.get("description", "")
                    is_txt = s.get("_is_txt", False)
                    icon = "📝" if is_txt else "🛠"
                    self._active_skill_combo.addItem(f"{icon}  {name} — {desc[:35]}", userData=name)
            self._active_skill_combo.blockSignals(False)

        if loaded:
            for s in loaded:
                item = QListWidgetItem()
                item.setSizeHint(QSize(0, 118))
                self.skills_list.addItem(item)
                self.skills_list.setItemWidget(item, self._make_skill_card(s))
        else:
            self.skills_list.addItem(
                "  No skills loaded. Add .txt files to ~/.novadesk/skills/"
            )
        if hasattr(self, "main_skill_picker"):
            self._populate_main_skill_picker("")

    def _add_skill(self):
        dialog = _SkillEditorDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            try:
                import skills
                skills.add_skill(
                    name=data["name"],
                    trigger=data["trigger"],
                    description=data["description"],
                    code_or_instruction=data["content"],
                    as_txt=data.get("is_txt", True),
                )
            except Exception as e:
                QMessageBox.warning(self, "Add Skill", f"Failed to add skill:\n{e}")
            self._reload_skills()

    def _edit_skill(self):
        row = self.skills_list.currentRow()
        try:
            import skills
            loaded = skills.load_all()
        except Exception:
            loaded = []
        if row < 0 or row >= len(loaded):
            QMessageBox.information(self, "Edit Skill", "Please select a skill to edit.")
            return
        skill = loaded[row]
        dialog = _SkillEditorDialog(self, skill)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            old_name = skill.get("name", "")
            new_name = data["name"]
            try:
                import skills
                skills.edit_skill(
                    name=old_name,
                    new_name=new_name if new_name != old_name else None,
                    new_trigger=data["trigger"],
                    new_description=data["description"],
                    new_content=data["content"],
                )
            except Exception as e:
                QMessageBox.warning(self, "Edit Skill", f"Failed to edit skill:\n{e}")
            self._reload_skills()

    def _delete_skill(self):
        row = self.skills_list.currentRow()
        try:
            import skills
            loaded = skills.list_skills()
        except Exception:
            loaded = []
        if row < 0 or row >= len(loaded):
            return
        skill = loaded[row]
        reply = QMessageBox.question(
            self, "Delete Skill",
            f"Delete skill '{skill.get('name', 'this skill')}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                import skills
                skills.delete_skill(skill.get("name", ""))
            except Exception:
                pass
            self._reload_skills()

    # ── Shortcuts save ─────────────────────────────────────────────────────────

    # ── Clear Response / Automation Log Handlers ───────────────────────────

    def _clear_ask_response(self):
        """Clear the AI response text area on the Ask page."""
        self._ask_response.clear()
        self.statusBar().showMessage("Response cleared", 2000)

    def _clear_automation_log(self):
        """Clear the automation log on the Automation page."""
        self._automation_log.clear()
        self.statusBar().showMessage("Automation log cleared", 2000)

    # ── Automation Settings Handlers ────────────────────────────────────────

    def _on_auto_execute_toggled(self, enabled: bool):
        """Save auto-execute preference to .env."""
        env_path = Path(__file__).parent.parent / ".env"
        val = "true" if enabled else "false"
        try:
            lines = env_path.read_text(encoding="utf-8").splitlines(keepends=True) if env_path.exists() else []
            key = "NOVADESK_AUTO_EXECUTE"
            found = False
            for i, line in enumerate(lines):
                if line.startswith(key + "=") or line.startswith(key + " ="):
                    lines[i] = f"{key}={val}\n"
                    found = True
                    break
            if not found:
                lines.append(f"\n{key}={val}\n")
            env_path.write_text("".join(lines), encoding="utf-8")
            self.statusBar().showMessage(f"Auto-execute {'enabled' if enabled else 'disabled'}", 3000)
        except Exception as e:
            self.statusBar().showMessage(f"Save failed: {e}", 5000)
        # Apply to current session
        os.environ["NOVADESK_AUTO_EXECUTE"] = val

    def _on_automation_toggle(self, label: str, enabled: bool):
        """Handle automation toggle changes — log them and apply where relevant."""
        self.statusBar().showMessage(f"{label}: {'ON' if enabled else 'OFF'}", 2000)
        if "mouse" in label.lower():
            # Sync with screen sharing toggle, avoiding signal feedback loop
            self.screen_sharing_toggle.blockSignals(True)
            self.screen_sharing_toggle.setChecked(enabled)
            self.screen_sharing_toggle.blockSignals(False)
        if "type" in label.lower():
            # Type permission doesn't have a dedicated toggle yet
            pass

    def _on_exec_delay_changed(self, value: int):
        """Update execution delay label and save to .env."""
        self._exec_delay_value_label.setText(f"{value} ms")
        env_path = Path(__file__).parent.parent / ".env"
        try:
            lines = env_path.read_text(encoding="utf-8").splitlines(keepends=True) if env_path.exists() else []
            key = "NOVADESK_EXECUTION_DELAY_MS"
            found = False
            for i, line in enumerate(lines):
                if line.startswith(key + "=") or line.startswith(key + " ="):
                    lines[i] = f"{key}={value}\n"
                    found = True
                    break
            if not found:
                lines.append(f"\n{key}={value}\n")
            env_path.write_text("".join(lines), encoding="utf-8")
        except Exception:
            pass
        # Apply to current session
        os.environ["NOVADESK_EXECUTION_DELAY_MS"] = str(value)
        # Also update the pyautogui PAUSE setting used by executor
        try:
            import pyautogui
            pyautogui.PAUSE = max(0.01, value / 1000.0)
        except Exception:
            pass

    def _save_shortcuts(self):
        env_path = Path(__file__).parent.parent / ".env"
        keys_map = {
            "ptt":        "NOVADESK_HOTKEY",
            "menu":       "NOVADESK_MENU_HOTKEY",
            "screenshot": "NOVADESK_SCREENSHOT_HOTKEY",
            "tutorial":   "NOVADESK_TUTORIAL_HOTKEY",
            "record":     "NOVADESK_RECORD_HOTKEY",
            "privacy":    "NOVADESK_PRIVACY_HOTKEY",
            "workflow":   "NOVADESK_WORKFLOW_HOTKEY",
        }
        try:
            lines = env_path.read_text(encoding="utf-8").splitlines(keepends=True)
            for key, env_key in keys_map.items():
                val = self._shortcut_inputs[key].text().strip()
                found = False
                for i, line in enumerate(lines):
                    if line.startswith(env_key + "=") or line.startswith(env_key + " ="):
                        lines[i] = f"{env_key}={val}\n"
                        found = True
                        break
                if not found:
                    lines.append(f"{env_key}={val}\n")
            env_path.write_text("".join(lines), encoding="utf-8")
            self.statusBar().showMessage("Shortcuts saved. Restart to apply.", 3000)
        except Exception as e:
            self.statusBar().showMessage(f"Save failed: {e}", 5000)

    # ── Diagnostics ────────────────────────────────────────────────────────────

    def refresh_diagnostics(self):
        if not hasattr(self, "diagnostics_text"):
            return
        import sys, platform
        lines = []
        lines.append("=== NovaDesk Diagnostics ===")
        lines.append(f"Python: {sys.version.split()[0]}")
        lines.append(f"Platform: {platform.platform()}")
        lines.append("")
        lines.append("=== AI Provider ===")
        lines.append(f"Active LLM:  {cfg.llm_provider()}")
        lines.append(f"Available:   {', '.join(cfg.available_llm_providers())}")
        for prov, field in self.PROVIDER_FIELDS.items():
            val = getattr(cfg, field, None)
            status = "✓ Configured" if val else "✗ Not set"
            lines.append(f"  {prov:12} {status}")
        lines.append("")
        lines.append("=== Speech ===")
        lines.append(f"STT:  {cfg.stt_provider()}")
        lines.append(f"TTS:  {cfg.tts_provider()}")
        lines.append("")
        lines.append("=== Hotkeys ===")
        lines.append(f"Push-to-talk:  {cfg.hotkey}")
        lines.append(f"Menu:          {cfg.menu_hotkey}")
        try:
            lines.append(f"Screenshot:    {cfg.screenshot_hotkey}")
            lines.append(f"Tutorial:      {cfg.tutorial_hotkey}")
            lines.append(f"Recording:     {cfg.record_hotkey}")
            lines.append(f"Privacy:       {cfg.privacy_hotkey}")
            lines.append(f"Workflow:      {cfg.workflow_hotkey}")
        except Exception:
            pass
        lines.append("")
        lines.append("=== Skills ===")
        try:
            import skills
            loaded = skills.list_skills()
            lines.append(f"  Enabled:  {skills.is_skills_enabled()}")
            lines.append(f"  Loaded:   {len(loaded)} skills")
            for s in loaded[:5]:
                kind = "TXT" if s.get("_is_txt") else "PY"
                lines.append(f"    [{kind}] {s.get('name', '?')}: {s.get('description', '')[:40]}")
        except Exception as e:
            lines.append(f"  Error: {e}")
        lines.append("")
        lines.append("=== Dependencies ===")
        deps = ["PyQt6", "keyboard", "httpx", "dotenv", "sounddevice",
                "openai-whisper", "edge_tts", "playwright", "pyautogui"]
        for dep in deps:
            try:
                mod = dep.replace("-", "_").replace("dotenv", "dotenv")
                __import__(mod if mod != "dotenv" else "dotenv")
                lines.append(f"  ✓ {dep}")
            except ImportError:
                lines.append(f"  ✗ {dep} — not installed")
        lines.append("")
        lines.append("=== Ollama ===")
        try:
            from ai import ollama_bootstrap as ob
            lines.append(f"  Binary installed: {ob.is_ollama_installed()}")
            lines.append(f"  Server running:   {ob.is_ollama_running()}")
            if ob.is_ollama_running():
                models = ob.list_installed_models()
                lines.append(f"  Installed models: {', '.join(models[:5]) if models else 'none'}")
        except Exception as e:
            lines.append(f"  Error: {e}")
        self.diagnostics_text.setPlainText("\n".join(lines))

    def _export_diagnostics(self):
        import datetime, os
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        out = Path(base) / "NovaDesk" / f"diagnostics-{datetime.datetime.now():%Y%m%d-%H%M%S}.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.diagnostics_text.toPlainText(), encoding="utf-8")
        try:
            os.startfile(str(out))
        except Exception:
            pass
        self.statusBar().showMessage(f"Saved: {out}", 5000)

    # ── Updates ────────────────────────────────────────────────────────────────

    def _check_updates(self):
        self._update_status.setText("Checking for updates…")
        self._update_progress.setVisible(True)
        self._update_progress.setValue(20)
        QTimer.singleShot(500, self._do_check_updates)

    def _do_check_updates(self):
        try:
            from updater import check_for_updates
            result = check_for_updates()
            self._update_progress.setValue(100)
            if result.get("up_to_date"):
                self._update_status.setText(f"✓ You're up to date! (v{result.get('current_version', '1.0.0')})")
                self._update_status.setStyleSheet(f"color: {_SUCCESS}; font-size: 13px;")
            else:
                new_ver = result.get("latest_version", "?")
                self._update_status.setText(
                    f"🔄 Update available: v{new_ver}"
                )
                self._update_status.setStyleSheet(f"color: {_WARNING}; font-size: 13px;")
                notes = result.get("release_notes", "")
                if notes:
                    self._changelog.setPlainText(notes)
        except Exception as e:
            self._update_progress.setVisible(False)
            self._update_status.setText(f"Check failed: {e}")
            self._update_status.setStyleSheet(f"color: {_ERROR}; font-size: 13px;")

    # ── Submit (Ask page) ──────────────────────────────────────────────────────

    def _submit(self):
        query = self.query_input.text().strip()
        if query:
            self.on_submit_text.emit(query)
            self.query_input.clear()

    def append_response_chunk(self, chunk: str):
        if hasattr(self, "_ask_response"):
            cursor = self._ask_response.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            cursor.insertText(chunk)
            self._ask_response.setTextCursor(cursor)
            self._ask_response.ensureCursorVisible()
        # Also update skill output panel if visible
        if hasattr(self, "_skill_output"):
            current = self._skill_output.toPlainText()
            if current.startswith("Running:") and current.endswith("..."):
                self._skill_output.setPlainText(chunk)
            elif current.startswith("Running:") or len(current) > 0:
                self._skill_output.setPlainText(
                    self._skill_output.toPlainText().rstrip("...") + chunk
                )

    def reload_skills(self):
        self._reload_skills()

    def isMaximizeButtonEnabled(self) -> bool:
        return bool(self.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint)

    def show_window(self):
        """Force the main window to the foreground on Windows."""
        self.refresh_diagnostics()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        try:
            import ctypes
            hwnd = int(self.winId())
            ctypes.windll.user32.SetForegroundWindow(hwnd)
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE = 9
        except Exception:
            pass

    def toggle(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.show_window()


# ── Skill Editor Dialog ────────────────────────────────────────────────────────

class _SkillEditorDialog(QDialog):
    """Editor for plain-English instructions; executable skills are forbidden."""

    def __init__(self, parent=None, skill: dict | None = None):
        super().__init__(parent)
        is_txt = True
        title = "Edit Skill" if skill else "Add New Skill"
        self.setWindowTitle(title)
        self.setMinimumSize(700, 560)
        self.setStyleSheet(_MAIN_QSS)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 24, 24, 20)

        # Header
        hdr = QLabel(title)
        hdr.setStyleSheet(f"color: {_TEXT}; font-size: 18px; font-weight: 700;")
        layout.addWidget(hdr)

        # Skill type indicator
        if skill:
            kind = "📝 Plain-English Skill (TXT)" if is_txt else "🐍 Python Skill (PY)"
            kind_lbl = QLabel(kind)
            kind_lbl.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 12px;")
            layout.addWidget(kind_lbl)

        # Type selector (only for new skills)
        self._is_txt = is_txt
        if False:  # Python skill creation was intentionally removed.
            type_row = QHBoxLayout()
            type_lbl = QLabel("Skill Type:")
            type_lbl.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 12px; font-weight: 600;")
            self._type_combo = QComboBox()
            self._type_combo.addItem("📝 Plain-English (Recommended)", userData=True)
            self._type_combo.addItem("🐍 Python Code (Advanced)", userData=False)
            self._type_combo.currentIndexChanged.connect(self._on_type_changed)
            type_row.addWidget(type_lbl)
            type_row.addWidget(self._type_combo)
            type_row.addStretch()
            layout.addLayout(type_row)

        # Form fields
        form = QFormLayout()
        form.setSpacing(10)

        self._name = QLineEdit(skill.get("name", "") if skill else "")
        self._name.setObjectName("skill_name_input")
        self._name.setPlaceholderText("my_skill")
        self._name.setFixedHeight(38)
        form.addRow("Name:", self._name)

        self._trigger = QLineEdit(skill.get("trigger", "") if skill else "")
        self._trigger.setObjectName("skill_trigger_input")
        self._trigger.setPlaceholderText(r"(/my_skill|my skill|trigger phrase)")
        self._trigger.setFixedHeight(38)
        form.addRow("Trigger:", self._trigger)

        self._desc = QLineEdit(skill.get("description", "") if skill else "")
        self._desc.setObjectName("skill_desc_input")
        self._desc.setPlaceholderText("What this skill does")
        self._desc.setFixedHeight(38)
        form.addRow("Description:", self._desc)

        layout.addLayout(form)

        # Content label
        self._content_label = QLabel("Instructions (plain English — AI will read and follow these):")
        self._content_label.setStyleSheet(f"color: {_TEXT_MUTED}; font-size: 12px;")
        layout.addWidget(self._content_label)

        # Get content for editing
        default_content = skill.get("_instruction", "") if skill else self._default_txt_template()

        self._code = QPlainTextEdit(default_content)
        self._code.setObjectName("skill_content_editor")
        self._code.setFont(QFont("Consolas", 11))
        layout.addWidget(self._code, stretch=1)

        # Buttons
        btn_row = QHBoxLayout()
        ok_btn = QPushButton("💾 Save Skill")
        ok_btn.setFixedHeight(40)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("secondary_btn")
        cancel_btn.setFixedHeight(40)
        ok_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)

    def _on_type_changed(self, idx: int):
        self._is_txt = bool(self._type_combo.itemData(idx))
        if self._is_txt:
            self._content_label.setText("Instructions (plain English — AI will read and follow these):")
            if not self._code.toPlainText().strip():
                self._code.setPlainText(self._default_txt_template())
        else:
            self._content_label.setText("Python code (async def handler(manager, transcript) -> str):")
            if not self._code.toPlainText().strip():
                self._code.setPlainText(self._default_py_template())

    def _default_txt_template(self) -> str:
        return """TRIGGER: (/my_skill|my skill)
DESCRIPTION: What this skill does

# MY SKILL

## ROLE
You are an AI Desktop Automation Planner.
You analyze the screenshot and return a JSON action plan.

## OUTPUT FORMAT
Return ONLY valid JSON:
{
    "version": "1.0",
    "goal": "brief description",
    "confidence": 0.95,
    "requires_confirmation": false,
    "estimated_duration_ms": 1000,
    "steps": [
        {"type": "type_text", "text": "Hello World", "delay_per_key_ms": 20}
    ]
}

## RULES
- NEVER invent UI elements
- ALWAYS return valid JSON
- Use only what is visible in the screenshot
"""

    def _default_py_template(self) -> str:
        return '''async def handler(manager, transcript: str) -> str:
    """Your skill logic here."""
    return "Skill triggered!"

SKILL = {
    "name": "my_skill",
    "trigger": r"(/my_skill|trigger phrase)",
    "description": "What this skill does",
    "handler": handler,
}
'''

    def get_data(self) -> dict:
        name = self._name.text().strip() or "unnamed"
        trigger = self._trigger.text().strip() or f"(/{name})"
        desc = self._desc.text().strip()
        content = self._code.toPlainText()
        return {
            "name": name,
            "trigger": trigger,
            "description": desc,
            "content": content,
            "is_txt": self._is_txt,
        }
