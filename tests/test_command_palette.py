import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from companion_manager import CompanionManager
from config import Config
from ui.command_palette import CommandPalette
from ui.panel import AppState


class CommandPaletteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_default_menu_hotkey_is_ctrl_alt_m(self):
        self.assertEqual(Config().menu_hotkey, "ctrl+alt+m")

    def test_palette_exposes_text_and_microphone_controls(self):
        palette = CommandPalette()
        self.assertEqual(palette.query_input.objectName(), "command_query")
        self.assertIn("Ask NovaDesk", palette.query_input.placeholderText())
        self.assertEqual(palette.microphone_button.objectName(), "microphone_button")

    def test_slash_opens_selectable_skill_picker(self):
        palette = CommandPalette()
        palette.query_input.setText("/skills")
        self.app.processEvents()
        self.assertFalse(palette.skill_picker.isHidden())
        self.assertGreater(palette.skill_picker.count(), 0)
        palette.close()

    def test_submit_text_schedules_query_when_idle(self):
        manager = CompanionManager.__new__(CompanionManager)
        manager._state = AppState.IDLE
        scheduled = []
        manager._submit = scheduled.append

        self.assertTrue(manager.submit_text("show me the save button"))
        self.assertEqual(len(scheduled), 1)
        scheduled[0].close()

    def test_submit_text_rejects_blank_or_busy_query(self):
        manager = CompanionManager.__new__(CompanionManager)
        manager._state = AppState.IDLE
        manager._submit = lambda coro: self.fail("blank query was scheduled")
        self.assertFalse(manager.submit_text("   "))

        manager._state = AppState.THINKING
        self.assertFalse(manager.submit_text("hello"))


if __name__ == "__main__":
    unittest.main()
