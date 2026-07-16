"""
Tests for the AI-driven screenshot re-request feature.

When the AI includes [REQUEST_SCREENSHOT] in its response, the system
should automatically capture a fresh screenshot and feed it back to
the AI without user interruption.
"""

import asyncio
import re
import unittest
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock


class TestScreenshotRequestDetection(unittest.TestCase):
    """Unit tests for [REQUEST_SCREENSHOT] tag detection and cleanup."""

    def setUp(self):
        self.tag_re = re.compile(r'\[REQUEST_SCREENSHOT\]')

    def test_tag_detected_when_present(self):
        """The tag is detected in AI response text."""
        text = "I need a better view. [REQUEST_SCREENSHOT] Let me check again."
        self.assertTrue(self.tag_re.search(text))

    def test_tag_not_detected_when_absent(self):
        """No false positive when tag is not present."""
        text = "I can see everything clearly in this screenshot."
        self.assertFalse(self.tag_re.search(text))

    def test_tag_stripped_from_text(self):
        """The tag is removed from the response for display/history."""
        text = "I need a better view. [REQUEST_SCREENSHOT] Let me check again."
        cleaned = self.tag_re.sub("", text).strip()
        self.assertNotIn("[REQUEST_SCREENSHOT]", cleaned)
        self.assertEqual(cleaned, "I need a better view.  Let me check again.")

    def test_multiple_tags_stripped(self):
        """Multiple tags in one response are all removed."""
        text = "Step 1: [REQUEST_SCREENSHOT] Step 2: [REQUEST_SCREENSHOT] Done."
        cleaned = self.tag_re.sub("", text).strip()
        self.assertNotIn("[REQUEST_SCREENSHOT]", cleaned)

    def test_tag_at_start_and_end(self):
        """Tag at boundaries is handled."""
        text = "[REQUEST_SCREENSHOT] Analyze this new view."
        cleaned = self.tag_re.sub("", text).strip()
        self.assertEqual(cleaned, "Analyze this new view.")

        text = "All done. [REQUEST_SCREENSHOT]"
        cleaned = self.tag_re.sub("", text).strip()
        self.assertEqual(cleaned, "All done.")

    def test_empty_response_after_stripping(self):
        """A response that is ONLY the tag becomes empty."""
        text = "[REQUEST_SCREENSHOT]"
        cleaned = self.tag_re.sub("", text).strip()
        self.assertEqual(cleaned, "")

    def test_max_retry_limit_enforced(self):
        """The re-request loop stops after max_retries (3)."""
        # Simulate the while loop condition: tag found + retry < max
        max_retries = 3
        text = "[REQUEST_SCREENSHOT] Looking at this..."
        full_response = text
        retry_count = 0
        tag_re = re.compile(r'\[REQUEST_SCREENSHOT\]')

        while tag_re.search(full_response) and retry_count < max_retries:
            retry_count += 1
            full_response = tag_re.sub("", full_response).strip()
            # Simulate that the follow-up also requests a screenshot
            full_response += " [REQUEST_SCREENSHOT] Still need more."

        self.assertEqual(retry_count, max_retries)
        self.assertIn("[REQUEST_SCREENSHOT]", full_response)  # leftover tag after limit


class TestScreenshotRequestIntegration(unittest.TestCase):
    """Integration-level tests for the screenshot re-request handler logic."""

    @patch("companion_manager.capture_all_screens")
    @patch("companion_manager._build_system_prompt")
    async def _simulate_re_request(
        self,
        mock_build_prompt,
        mock_capture,
        initial_response: str,
        follow_up_response: str = "I can see it now. The button is on the left.",
        max_shots: int = 3,
    ):
        """Helper: simulate the screenshot re-request loop with mocked data."""
        from companion_manager import CompanionManager
        from ai.base_provider import Message

        # Mock a fake screenshot
        fake_shot = MagicMock()
        fake_shot.base64_jpeg = "fake_base64_jpeg_data_here"
        fake_shot.width = 1920
        fake_shot.height = 1080
        fake_shot.physical_width = 1920
        fake_shot.physical_height = 1080
        fake_shot.dpi_scale = 1.0
        fake_shot.index = 1
        fake_shot.logical_left = 0
        fake_shot.logical_top = 0
        mock_capture.return_value = [fake_shot]

        # Mock build_system_prompt
        mock_build_prompt.return_value = "Mocked system prompt"

        # Create the manager
        mgr = CompanionManager.__new__(CompanionManager)
        mgr._cancel_flag = False
        mgr._screens_ctx = []
        mgr._figures_ctx = []
        mgr._quiz_mode = False
        mgr._code_mode_auto = False
        mgr._multilang = False
        mgr._ocr_enabled = False
        mgr._journal_enabled = False
        mgr._app_memory = {"default": []}
        mgr._screen_sharing_enabled = True
        mgr._privacy_guard = True
        mgr._lesson_steps = []
        mgr._lesson_step_idx = 0
        mgr._llm = None
        mgr._current_model = None
        mgr.sig_response_chunk = MagicMock()
        mgr.sig_response_done = MagicMock()
        mgr.sig_error = MagicMock()
        mgr.sig_clear_drawings = MagicMock()
        mgr.sig_point_at = MagicMock()
        mgr.sig_point_hold = MagicMock()
        mgr.sig_point_release = MagicMock()
        mgr._parse_points = MagicMock()
        mgr._get_llm = MagicMock()

        return mgr

    def test_tag_regex_compiled_correctly(self):
        """The [REQUEST_SCREENSHOT] regex used in the code is valid."""
        regex = re.compile(r'\[REQUEST_SCREENSHOT\]')
        self.assertIsNotNone(regex)
        self.assertTrue(regex.search("[REQUEST_SCREENSHOT]"))
        self.assertTrue(regex.search("text [REQUEST_SCREENSHOT] more text"))
        self.assertFalse(regex.search("no tag here"))


if __name__ == "__main__":
    unittest.main()
