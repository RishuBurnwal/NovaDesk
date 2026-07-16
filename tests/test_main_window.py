import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from main import launcher_loop, normalize_menu_choice
from ui.main_window import NovaDeskMainWindow, UiHotkeyBridge


class MainWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_enter_defaults_to_start_novadesk(self):
        self.assertEqual(normalize_menu_choice(""), "start")
        self.assertEqual(normalize_menu_choice("1"), "start")
        self.assertEqual(normalize_menu_choice("2"), "menu")
        self.assertEqual(normalize_menu_choice("3"), "diagnostics")
        self.assertEqual(normalize_menu_choice("4"), "exit")

    def test_full_main_window_contains_numbered_options(self):
        window = NovaDeskMainWindow()
        self.assertEqual(window.windowTitle(), "NovaDesk")
        self.assertEqual(window.objectName(), "novadesk_main_window")
        self.assertGreaterEqual(window.option_list.count(), 7)
        self.assertTrue(window.isMaximizeButtonEnabled())

    def test_hotkey_bridge_emits_without_touching_ui_directly(self):
        bridge = UiHotkeyBridge()
        calls = []
        bridge.toggle_requested.connect(lambda: calls.append("toggle"))
        bridge.request_toggle()
        self.app.processEvents()
        self.assertEqual(calls, ["toggle"])

    def test_all_control_center_pages_have_real_controls(self):
        window = NovaDeskMainWindow()
        self.assertGreater(window.provider_combo.count(), 0)
        self.assertIsNotNone(window.model_combo)
        self.assertEqual(window.ptt_hotkey_input.text(), "ctrl+win")
        self.assertEqual(window.menu_hotkey_input.text(), "ctrl+alt+m")
        self.assertGreaterEqual(window.skills_list.count(), 1)
        self.assertGreaterEqual(len(window.automation_checks), 4)
        self.assertTrue(window.diagnostics_text.isReadOnly())

    def test_ask_page_has_skill_dropdown_and_card_skills(self):
        window = NovaDeskMainWindow()
        self.assertEqual(window.main_skill_picker.objectName(), "main_skill_picker")
        self.assertTrue(window.main_skill_picker.isHidden())

        window.query_input.setText("/skills")
        self.app.processEvents()
        self.assertFalse(window.main_skill_picker.isHidden())
        self.assertGreater(window.main_skill_picker.count(), 0)

        item_widget = window.skills_list.itemWidget(window.skills_list.item(0))
        self.assertIsNotNone(item_widget)
        self.assertEqual(item_widget.objectName(), "skill_card")

    def test_skills_page_does_not_show_separate_command_runner(self):
        window = NovaDeskMainWindow()
        self.assertFalse(hasattr(window, "_skill_cmd_input"))
        self.assertFalse(hasattr(window, "run_skill_btn"))

    def test_launcher_keeps_prompting_after_opening_menu(self):
        choices = iter(["2", "3", "4"])
        outputs = []
        spawned = []

        class FakeProcess:
            def poll(self):
                return None

            def terminate(self):
                outputs.append("terminated")

        def spawn(show_menu=False):
            spawned.append(show_menu)
            return FakeProcess()

        result = launcher_loop(
            input_fn=lambda _prompt: next(choices),
            output_fn=outputs.append,
            spawn_fn=spawn,
        )
        self.assertEqual(result, 0)
        self.assertEqual(spawned, [True])
        self.assertIn("terminated", outputs)


if __name__ == "__main__":
    unittest.main()
