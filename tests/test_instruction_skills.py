import asyncio
import base64
import json
import sys
import unittest
from unittest.mock import MagicMock, patch

import skills
from skills.txt_executor import ActionExecutor, validate_action_plan
from skills.txt_loader import _build_context


# ── Fake base64 "JPEG" for mock screenshots ──────────────────────────────────
# base64 of b"\xff\xd8\xff\xe0" — valid JPEG header bytes
_FAKE_JPEG_B64 = base64.b64encode(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01").decode()


class BuildContextTests(unittest.TestCase):
    """Tests for _build_context() — structure, defaults, screenshot/OCR/UIA paths."""

    def setUp(self):
        self.manager = MagicMock()
        self.manager._screen_sharing_enabled = True

    # ── Helper: create a fake screenshot object ──────────────────────────

    def _make_fake_shot(self, width=1920, height=1080):
        shot = MagicMock()
        shot.base64_jpeg = _FAKE_JPEG_B64
        shot.width = width
        shot.height = height
        return shot

    # ── Structure tests ─────────────────────────────────────────────────

    def test_all_keys_present_with_correct_types(self):
        ctx = asyncio.run(_build_context(self.manager, "test prompt"))
        type_checks = {
            "user_prompt": str,
            "screen": dict,
            "cursor": dict,
            "active_window": str,
            "keyboard_layout": str,
            "ocr_text": str,
            "detected_elements": list,
            "_screenshot_b64": (str, type(None)),
        }
        for key, expected_types in type_checks.items():
            self.assertIn(key, ctx, f"Missing key: {key}")
            self.assertIsInstance(
                ctx[key], expected_types,
                f"Key '{key}' should be {expected_types}, got {type(ctx[key]).__name__}",
            )
        self.assertIn("width", ctx["screen"])
        self.assertIn("height", ctx["screen"])
        self.assertIsInstance(ctx["screen"]["width"], int)
        self.assertIsInstance(ctx["screen"]["height"], int)
        self.assertIn("x", ctx["cursor"])
        self.assertIn("y", ctx["cursor"])

    def test_context_json_serializable(self):
        ctx = asyncio.run(_build_context(self.manager, "test"))
        json_str = json.dumps(ctx, indent=2)
        self.assertIsInstance(json_str, str)
        parsed = json.loads(json_str)
        self.assertEqual(parsed["user_prompt"], "test")

    def test_bare_object_does_not_crash(self):
        bare = object()
        ctx = asyncio.run(_build_context(bare, "test"))
        self.assertIsInstance(ctx, dict)
        self.assertEqual(ctx["user_prompt"], "test")

    # ── "No screenshot" tests ───────────────────────────────────────────

    @patch("screen.capture.capture_all_screens", return_value=None)
    def test_no_screenshot_defaults(self, mock_capture):
        ctx = asyncio.run(_build_context(self.manager, "hello"))
        self.assertIsNone(ctx["_screenshot_b64"])
        self.assertEqual(ctx["ocr_text"], "")
        self.assertEqual(ctx["detected_elements"], [])

    def test_screen_sharing_disabled_skips_screenshot(self):
        self.manager._screen_sharing_enabled = False
        ctx = asyncio.run(_build_context(self.manager, "private"))
        self.assertIsNone(ctx["_screenshot_b64"])
        self.assertEqual(ctx["ocr_text"], "")
        self.assertEqual(ctx["detected_elements"], [])

    # ── Screenshot capture path ─────────────────────────────────────────

    @patch("screen.capture.capture_all_screens")
    def test_screenshot_captured_and_attached(self, mock_capture):
        mock_capture.return_value = [self._make_fake_shot(width=800, height=600)]
        ctx = asyncio.run(_build_context(self.manager, "shots"))
        self.assertIsNotNone(ctx["_screenshot_b64"])
        self.assertEqual(ctx["screen"]["width"], 800)
        self.assertEqual(ctx["screen"]["height"], 600)

    # ── OCR path ────────────────────────────────────────────────────────

    @patch("screen.capture.capture_all_screens")
    def test_ocr_text_flows_through_when_mocked(self, mock_capture):
        """Patch run_ocr via the module attribute to verify text flows through."""
        mock_capture.return_value = [self._make_fake_shot()]
        import tutor_features.unlimited_ocr as ocr_mod

        original = ocr_mod.run_ocr
        try:
            ocr_mod.run_ocr = MagicMock(return_value="Extracted text from OCR")
            ctx = asyncio.run(_build_context(self.manager, "ocr test"))
            self.assertEqual(ctx["ocr_text"], "Extracted text from OCR")
        finally:
            ocr_mod.run_ocr = original

    @patch("screen.capture.capture_all_screens")
    def test_ocr_text_capped_at_8k_chars(self, mock_capture):
        """OCR text >8000 chars is capped at 8000."""
        mock_capture.return_value = [self._make_fake_shot()]
        import tutor_features.unlimited_ocr as ocr_mod

        original = ocr_mod.run_ocr
        try:
            ocr_mod.run_ocr = MagicMock(return_value="A" * 10000)
            ctx = asyncio.run(_build_context(self.manager, "long text"))
            self.assertEqual(len(ctx["ocr_text"]), 8000)
        finally:
            ocr_mod.run_ocr = original

    @patch("screen.capture.capture_all_screens")
    def test_ocr_error_returns_empty_string(self, mock_capture):
        """If OCR raises, ocr_text stays '' without crashing."""
        mock_capture.return_value = [self._make_fake_shot()]
        import tutor_features.unlimited_ocr as ocr_mod

        original = ocr_mod.run_ocr
        try:
            ocr_mod.run_ocr = MagicMock(side_effect=RuntimeError("No Tesseract"))
            ctx = asyncio.run(_build_context(self.manager, "error"))
            self.assertEqual(ctx["ocr_text"], "")
        finally:
            ocr_mod.run_ocr = original

    # ── UIA detected_elements path ──────────────────────────────────────

    def _make_uia_element(self, name, ctrl_type, left, top, right, bottom, children=None):
        """Helper: build a fake UIA control node."""
        node = MagicMock()
        node.Name = name
        node.ControlTypeName = ctrl_type
        rect = MagicMock()
        rect.left = left
        rect.top = top
        rect.right = right
        rect.bottom = bottom
        rect.width.return_value = right - left
        rect.height.return_value = bottom - top
        node.BoundingRectangle = rect
        node.GetChildren.return_value = children or []
        return node

    def _run_with_uia(self, mock_capture, fake_uia_root):
        """Run _build_context with a fake uiautomation module in sys.modules."""
        mock_capture.return_value = [self._make_fake_shot()]
        fake_uia_mod = MagicMock()
        fake_uia_mod.GetForegroundControl.return_value = fake_uia_root
        with patch.dict("sys.modules", {"uiautomation": fake_uia_mod}):
            return asyncio.run(_build_context(self.manager, "uia test"))

    @patch("screen.capture.capture_all_screens")
    def test_detected_elements_populated_when_uia_available(self, mock_capture):
        file_node = self._make_uia_element("File", "MenuItem", 10, 5, 50, 25)
        edit_node = self._make_uia_element("Edit", "MenuItem", 60, 5, 100, 25)
        root = self._make_uia_element("", "Window", 0, 0, 1920, 1080, children=[file_node, edit_node])
        ctx = self._run_with_uia(mock_capture, root)
        elements = ctx["detected_elements"]
        self.assertGreater(len(elements), 0)
        names = [e["name"] for e in elements]
        self.assertIn("File", names)
        self.assertIn("Edit", names)
        file_entry = next(e for e in elements if e["name"] == "File")
        self.assertEqual(file_entry["type"], "MenuItem")
        self.assertEqual(file_entry["left"], 10)
        self.assertEqual(file_entry["top"], 5)
        self.assertEqual(file_entry["right"], 50)
        self.assertEqual(file_entry["bottom"], 25)
        self.assertEqual(file_entry["width"], 40)
        self.assertEqual(file_entry["height"], 20)

    @patch("screen.capture.capture_all_screens")
    def test_detected_elements_capped_at_100(self, mock_capture):
        children = [
            self._make_uia_element(f"Button_{i}", "Button", 10, 10 + i * 10, 50, 20 + i * 10)
            for i in range(150)
        ]
        root = self._make_uia_element("Root", "Window", 0, 0, 1920, 1080, children=children)
        ctx = self._run_with_uia(mock_capture, root)
        self.assertLessEqual(len(ctx["detected_elements"]), 100)

    @patch("screen.capture.capture_all_screens")
    def test_uia_error_returns_empty_list(self, mock_capture):
        mock_capture.return_value = [self._make_fake_shot()]
        fake_uia_mod = MagicMock()
        fake_uia_mod.GetForegroundControl.side_effect = RuntimeError("UIA access denied")
        with patch.dict("sys.modules", {"uiautomation": fake_uia_mod}):
            ctx = asyncio.run(_build_context(self.manager, "uia error"))
        self.assertEqual(ctx["detected_elements"], [])

    # ── Combined screenshot + OCR + UIA test ────────────────────────────

    @patch("screen.capture.capture_all_screens")
    def test_ocr_and_uia_both_populated_when_available(self, mock_capture):
        """With screenshot, OCR returns text AND UIA finds elements."""
        mock_capture.return_value = [self._make_fake_shot()]
        # Patch OCR
        import tutor_features.unlimited_ocr as ocr_mod
        orig_ocr = ocr_mod.run_ocr

        # Patch UIA — root has empty name so it's skipped by tree walk
        fake_uia_mod = MagicMock()
        btn = self._make_uia_element("Submit", "Button", 100, 200, 200, 250)
        root = self._make_uia_element("", "Window", 0, 0, 1920, 1080, children=[btn])
        fake_uia_mod.GetForegroundControl.return_value = root

        try:
            ocr_mod.run_ocr = MagicMock(return_value="Name: John\nEmail: john@test.com")
            with patch.dict("sys.modules", {"uiautomation": fake_uia_mod}):
                ctx = asyncio.run(_build_context(self.manager, "fill form"))

            # OCR populated
            self.assertIn("John", ctx["ocr_text"])
            self.assertIn("john@test.com", ctx["ocr_text"])
            # UIA populated — Submit is first (root with empty name was skipped)
            self.assertGreater(len(ctx["detected_elements"]), 0)
            btn_names = [e["name"] for e in ctx["detected_elements"]]
            self.assertIn("Submit", btn_names)
            submit_entry = next(e for e in ctx["detected_elements"] if e["name"] == "Submit")
            self.assertEqual(submit_entry["type"], "Button")
        finally:
            ocr_mod.run_ocr = orig_ocr

class CrossSkillRoutingTests(unittest.TestCase):
    """Tests verifying that /slash commands correctly route to the right skill
    even when keywords in the command overlap with other skills' triggers."""

    @classmethod
    def setUpClass(cls):
        # Ensure skills are loaded fresh for all tests
        skills.load_all()

    # ── /tutor routing tests ────────────────────────────────────────────

    def test_slash_tutor_how_to_save_file(self):
        """The main request: /tutor how to save file -> tutor_skill"""
        m = skills.match("/tutor how to save file")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    def test_slash_tutor_with_writing_keywords(self):
        """/tutor + 'type' and 'notepad' keywords (writing) still -> tutor"""
        m = skills.match("/tutor type hello in notepad")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    def test_slash_tutor_with_browser_keywords(self):
        """/tutor + 'open website' keywords (browser) still -> tutor"""
        m = skills.match("/tutor open website google.com")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    def test_slash_tutor_with_form_keywords(self):
        """/tutor + 'fill login form' keywords (form_filler) still -> tutor"""
        m = skills.match("/tutor fill login form")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    def test_slash_tutor_with_register_keywords(self):
        """/tutor + 'register form' keywords (form_filler) still -> tutor"""
        m = skills.match("/tutor register form")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    def test_slash_sikhaye_routes_to_tutor(self):
        """/sikhaye -> tutor_skill (regex match on /sikhaye\\b)"""
        m = skills.match("/sikhaye notepad kaise kholen")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    def test_slash_samjhao_routes_to_tutor(self):
        """/samjhao -> tutor_skill (regex match on /samjhao\\b)"""
        m = skills.match("/samjhao ye kaise hota")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    # ── /browser routing tests ──────────────────────────────────────────

    def test_slash_browser_routes_to_browser(self):
        """/browser -> browser_skill (prefix: browse_ matches browser_)"""
        m = skills.match("/browser search cats")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "browser_skill")

    def test_slash_search_routes_to_browser(self):
        """/search -> browser_skill (regex match on /search\\b)"""
        m = skills.match("/search python docs")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "browser_skill")

    def test_slash_search_with_writing_keywords_routes_to_browser(self):
        """/search + 'write' keyword still -> browser"""
        m = skills.match("/search write a poem")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "browser_skill")

    # ── /form routing tests ─────────────────────────────────────────────

    def test_slash_form_routes_to_form_filler(self):
        """/form -> form_filler_skill (prefix: form_ matches form_filler_)"""
        m = skills.match("/form fill registration")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "form_filler_skill")

    def test_slash_form_daalo_routes_to_form_filler(self):
        """/form-daalo -> form_filler_skill (regex match on /form-daalo\\b)"""
        m = skills.match("/form-daalo details")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "form_filler_skill")

    # ── /write / /likho routing tests ───────────────────────────────────

    def test_slash_write_routes_to_writing(self):
        """/write -> writing_skill (regex match on /writ\\b)"""
        m = skills.match("/write open notepad")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "writing_skill")

    def test_slash_writing_routes_to_writing(self):
        """/writing -> writing_skill (prefix: writing_ matches writing_skill)"""
        m = skills.match("/writing type hello")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "writing_skill")

    def test_slash_likho_routes_to_writing(self):
        """/likho -> writing_skill (regex match on /likho\\b)"""
        m = skills.match("/likho kuch bhi")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "writing_skill")

    # ── Non-slash "how to" routing ──────────────────────────────────────

    def test_how_to_save_file_routes_to_tutor(self):
        """'how to save file' (no slash) -> tutor_skill via 'how to\\b'"""
        m = skills.match("how to save file")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    def test_how_to_type_in_notepad_routes_to_tutor(self):
        """'how to type' (no slash) -> tutor_skill (tutor's 'how to\\b' beats writing)"""
        m = skills.match("how to type in notepad")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    def test_how_to_fill_form_routes_to_tutor(self):
        """'how to fill a form' -> tutor_skill (tutor's 'how to\\b' matches before form_filler)"""
        m = skills.match("how to fill a form")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    # ── Make sure normal (non-conflicting) routing still works ──────────

    def test_non_slash_write_a_letter_routes_to_writing(self):
        """'write a letter' -> writing_skill via 'write (?:a|an|the)'"""
        m = skills.match("write a letter")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "writing_skill")

    def test_non_slash_search_cats_routes_to_browser(self):
        """'search for cats on google' -> browser_skill"""
        m = skills.match("search for cats on google")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "browser_skill")

    def test_non_slash_fill_form_routes_to_form_filler(self):
        """'fill this form for me' -> form_filler_skill"""
        m = skills.match("fill this form for me")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "form_filler_skill")

    def test_non_slash_sikhaye_routes_to_tutor(self):
        """Just 'sikhaye' (no slash) -> tutor_skill via regex"""
        m = skills.match("sikhaye")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill")

    def test_slash_tutorial_does_not_falsely_match_tutor(self):
        """/tutorial should NOT falsely route to tutor_skill"""
        # /tutorial doesn't match any skill trigger. /tutor\b doesn't match
        # /tutorial because there's no word boundary between 'r' and 'i'.
        m = skills.match("/tutorial")
        # /tutorial matches no skill, so m is None. That's fine — we just
        # need to ensure it doesn't match tutor_skill.
        self.assertNotEqual(getattr(m, "name", None), "tutor_skill",
                            "/tutorial should not match tutor_skill")


# ── Hindi End-to-End Skill Routing Tests ─────────────────────────────────────

class HindiSkillRoutingTests(unittest.TestCase):
    """End-to-end tests: each skill gets triggered by Hindi phrases (slash + natural
    language) and routes to the correct skill."""

    @classmethod
    def setUpClass(cls):
        skills.load_all()

    # ── Writing skill (Hindi triggers) ───────────────────────────────────

    def test_writing_likho_routes_correctly(self):
        """/likho -> writing_skill"""
        for phrase in ["/likho", "/likho kuch bhi", "/likho notepad me"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "writing_skill", f"'{phrase}' should route to writing_skill")

    def test_writing_likh_do_routes_correctly(self):
        """'likh do' -> writing_skill (natural language, no slash)"""
        for phrase in ["likh do", "kuch likh do", "ye likh do"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "writing_skill", f"'{phrase}' should route to writing_skill")

    def test_writing_notepad_open_karo_routes_correctly(self):
        """'notepad open karo' -> writing_skill"""
        m = skills.match("notepad open karo")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "writing_skill")

    def test_writing_notepad_me_likho_routes_correctly(self):
        """'notepad me likho' -> writing_skill"""
        m = skills.match("notepad me likho")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "writing_skill")

    def test_writing_hindi_phrases_routes_correctly(self):
        """Hindi phrases: type karo, daal do, enter karo -> writing_skill"""
        for phrase in ["/likho text", "text likho", "kuch likho",
                       "document me likho", "file me likho",
                       "type karo", "daal do", "enter karo",
                       "hindi me likho"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "writing_skill",
                                 f"'{phrase}' should route to writing_skill")

    # ── Browser skill (Hindi triggers) ───────────────────────────────────

    def test_browser_search_karo_routes_correctly(self):
        """'search karo' -> browser_skill"""
        for phrase in ["search karo", "search karo cats", "kuch search karo"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "browser_skill",
                                 f"'{phrase}' should route to browser_skill")

    def test_browser_dhundho_routes_correctly(self):
        """'dhundho' -> browser_skill"""
        for phrase in ["dhundho", "kuch dhundho", "dhundho python docs"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "browser_skill",
                                 f"'{phrase}' should route to browser_skill")

    def test_browser_khojo_routes_correctly(self):
        """'khojo' -> browser_skill"""
        m = skills.match("khojo")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "browser_skill")

    def test_browser_google_phrases_routes_correctly(self):
        """Hindi Google phrases -> browser_skill"""
        for phrase in ["google karo", "google pe search", "google me search"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "browser_skill",
                                 f"'{phrase}' should route to browser_skill")

    def test_browser_kholo_phrases_routes_correctly(self):
        """Hindi 'kholo' browser phrases -> browser_skill"""
        for phrase in ["browser kholo", "website kholo", "site kholo",
                       "page kholo", "internet kholo", "website open karo",
                       "web search karo", "internet pe search", "browser me"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "browser_skill",
                                 f"'{phrase}' should route to browser_skill")

    # ── Tutor skill (Hindi triggers) ─────────────────────────────────────

    def test_tutor_sikhaye_slash_routes_correctly(self):
        """/sikhaye -> tutor_skill"""
        for phrase in ["/sikhaye", "/sikhaye notepad kaise kholen",
                       "/sikhaye file save karna"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "tutor_skill",
                                 f"'{phrase}' should route to tutor_skill")

    def test_tutor_sikhaye_natural_routes_correctly(self):
        """'sikhaye' (natural language) -> tutor_skill"""
        for phrase in ["sikhaye", "mujhe sikhaye", "sikhaye na",
                       "sikhao", "mujhe samjhao"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "tutor_skill",
                                 f"'{phrase}' should route to tutor_skill")

    def test_tutor_samjhao_routes_correctly(self):
        """/samjhao + 'samjha do' -> tutor_skill"""
        for phrase in ["/samjhao", "/samjhao ye kaise hota", "samjhao",
                       "samjha do"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "tutor_skill",
                                 f"'{phrase}' should route to tutor_skill")

    def test_tutor_kaise_phrases_routes_correctly(self):
        """Hindi 'kaise' phrases -> tutor_skill"""
        for phrase in ["kaise kare", "kaise hota", "kaise karen",
                       "ye kaam kaise", "ye kya hai"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "tutor_skill",
                                 f"'{phrase}' should route to tutor_skill")

    def test_tutor_batao_dikhao_routes_correctly(self):
        """'batao', 'dikhao', 'guide karo', 'help karo' -> tutor_skill"""
        for phrase in ["batao", "dikhao", "guide karo", "help karo"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "tutor_skill",
                                 f"'{phrase}' should route to tutor_skill")

    # ── Form filler skill (Hindi triggers) ───────────────────────────────

    def test_form_bharo_phrases_routes_correctly(self):
        """Hindi 'form bharo' phrases -> form_filler_skill"""
        for phrase in ["form bharo", "form bharna", "form bhar do",
                       "form fill karo", "form daalo"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "form_filler_skill",
                                 f"'{phrase}' should route to form_filler_skill")

    def test_form_data_daalo_phrases_routes_correctly(self):
        """Hindi 'data daalo' phrases -> form_filler_skill"""
        for phrase in ["data daalo", "information daalo", "details daalo"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "form_filler_skill",
                                 f"'{phrase}' should route to form_filler_skill")

    def test_form_karo_phrases_routes_correctly(self):
        """Hindi 'karo' form phrases -> form_filler_skill"""
        for phrase in ["registration karo", "register karo",
                       "sign up karo", "login karo"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "form_filler_skill",
                                 f"'{phrase}' should route to form_filler_skill")

    def test_form_daalo_slash_routes_correctly(self):
        """/form-daalo -> form_filler_skill"""
        for phrase in ["/form-daalo", "/form-daalo details", "/form"]:
            with self.subTest(phrase=phrase):
                m = skills.match(phrase)
                self.assertIsNotNone(m, f"'{phrase}' should match a skill")
                self.assertEqual(m["name"], "form_filler_skill",
                                 f"'{phrase}' should route to form_filler_skill")

    # ── Cross-skill Hindi ambiguity tests ────────────────────────────────

    def test_hindi_save_file_goes_to_writing_not_tutor(self):
        """'file me likho' = writing intent (not tutor), despite both having triggers"""
        # "file me likho" matches writing_skill's "file me likho" directly
        m = skills.match("file me likho")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "writing_skill",
                         "'file me likho' should route to writing_skill, not tutor_skill")

    def test_hindi_how_to_save_goes_to_tutor(self):
        """'kaise kare' with writing keywords -> tutor (tutor's 'kaise kare\\b' matched first)"""
        m = skills.match("kaise kare file save")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "tutor_skill",
                         "'kaise kare file save' should route to tutor_skill")

    def test_hindi_form_search_ambiguous_goes_correctly(self):
        """'data daalo' should NOT match writing_skill's 'daal do' — different words"""
        m = skills.match("data daalo")
        self.assertIsNotNone(m)
        self.assertEqual(m["name"], "form_filler_skill",
                         "'data daalo' should route to form_filler_skill (not writing via 'daal do')")


# ── Original InstructionSkillTests ────────────────────────────────────────────

class InstructionSkillTests(unittest.TestCase):
    def test_only_text_instruction_skills_are_loaded(self):
        loaded = skills.load_all()
        self.assertTrue(loaded)
        self.assertTrue(all(skill.get("_is_txt") for skill in loaded))
        self.assertTrue(all(str(skill.get("_source_path", "")).endswith(".txt") for skill in loaded))

    def test_python_skill_creation_is_rejected(self):
        self.assertFalse(skills.add_skill("unsafe", "/unsafe", "", "print('x')", as_txt=False))

    def test_default_is_writing_skill(self):
        skills.set_active_skill(None)
        self.assertEqual(skills.get_active_skill()["name"], "writing_skill")

    def test_action_plan_requires_confirmation(self):
        plan = {"goal": "type", "steps": [{"type": "type_text", "text": "hello"}]}
        result = asyncio.run(ActionExecutor().execute_plan(plan))
        self.assertIn("Plan ready", result)
        self.assertIn("Steps (1 total)", result)
        self.assertNotIn("executing", result.lower())

    def test_coordinates_are_screen_bounded(self):
        plan = {"steps": [{"type": "click", "x": 2000, "y": 20}]}
        self.assertTrue(validate_action_plan(plan, (1920, 1080)))

    def test_unknown_actions_are_rejected(self):
        self.assertTrue(validate_action_plan({"steps": [{"type": "run_shell"}]}))

    def test_write_trigger_matches_forward_slash_forms(self):
        loaded = skills.load_all()
        writing = next(s for s in loaded if s["name"] == "writing_skill")
        for phrase in ["/write", "/write hello", "/writing", "/writing open notepad",
                       "writing skill", "help me write", "type this text"]:
            m = skills.match(phrase)
            self.assertIsNotNone(m, f"'{phrase}' should match a skill")
            self.assertEqual(m["name"], "writing_skill", f"'{phrase}' should match writing_skill")

    def test_confirm_flow_full_cycle_executes_after_confirm(self):
        plan = {"goal": "type hello", "steps": [{"type": "type_text", "text": "world"}]}
        executor = ActionExecutor()
        confirmation = asyncio.run(executor.execute_plan(plan, confirmed=False))
        self.assertIn("Plan ready", confirmation)
        self.assertNotIn("executing", confirmation.lower())
        result = asyncio.run(executor.execute_plan(plan, confirmed=True))
        self.assertIn("Executed", result)
        self.assertIn("1/1", result)

    def test_confirm_flow_cancel_returns_cancel_message(self):
        plan = {"goal": "delete files", "steps": [{"type": "press_key", "key": "DELETE"}]}
        result = asyncio.run(ActionExecutor().execute_plan(plan))
        self.assertIn("Plan ready", result)
        self.assertIn("cancel", result.lower())
        self.assertNotIn("executed", result.lower())

    def test_multistep_plan_summary_shows_all_steps(self):
        plan = {
            "goal": "open notepad and type hello",
            "steps": [
                {"type": "hotkey", "keys": ["WIN", "R"]},
                {"type": "wait", "duration_ms": 500},
                {"type": "type_text", "text": "notepad"},
                {"type": "press_key", "key": "ENTER"},
                {"type": "wait", "duration_ms": 1000},
                {"type": "type_text", "text": "Hello World"},
            ]
        }
        result = asyncio.run(ActionExecutor().execute_plan(plan, confirmed=False))
        self.assertIn("Plan ready", result)
        self.assertIn("Steps (6 total)", result)
        self.assertIn("hotkey", result)
        self.assertIn("type_text", result)

    def test_confirm_flow_accepts_skip_confirmation(self):
        plan = {"goal": "fast task", "steps": [{"type": "wait", "duration_ms": 10}]}
        result = asyncio.run(ActionExecutor().execute_plan(plan, confirmed=False, skip_confirmation=True))
        self.assertIn("Executed", result)
        self.assertIn("1/1", result)
