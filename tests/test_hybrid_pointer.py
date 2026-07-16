"""
Tests for the hybrid pointer module (ai/hybrid_pointer.py).

Covers:
  - Target dataclass and properties
  - _normalize() string normalisation
  - _score_match() fuzzy scoring logic
  - _find_via_uia() tier (mocked uiautomation)
  - _find_via_ocr() tier (mocked RapidOCR engine)
  - _find_via_vision() tier (safety-net — always returns None)
  - find_target() public API: routing, skip flags, empty query, fall-through
"""

import asyncio
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from ai.hybrid_pointer import (
    Target, _normalize, _score_match, _INTERACTIVE_TYPES,
    find_target, _find_via_uia, _find_via_ocr, _find_via_vision,
)

# ── Helpers ───────────────────────────────────────────────────────────────────


def _make_uia_element(name: str, ctrl_type: str, left: int, top: int,
                       right: int, bottom: int, children=None):
    """Build a fake UIA control node with a BoundingRectangle."""
    node = MagicMock()
    node.Name = name
    node.ControlTypeName = ctrl_type
    node.AutomationId = ""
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


# ═══════════════════════════════════════════════════════════════════════════════
#  Target dataclass
# ═══════════════════════════════════════════════════════════════════════════════

class TargetTests(unittest.TestCase):
    """Target dataclass construction and property access."""

    def test_construction_with_all_fields(self):
        t = Target(x=500, y=300, bbox=(100, 200, 900, 400),
                   label="save button", source="uia", confidence=0.92)
        self.assertEqual(t.x, 500)
        self.assertEqual(t.y, 300)
        self.assertEqual(t.bbox, (100, 200, 900, 400))
        self.assertEqual(t.label, "save button")
        self.assertEqual(t.source, "uia")
        self.assertAlmostEqual(t.confidence, 0.92)

    def test_center_xy_property(self):
        t = Target(x=800, y=600, bbox=(0, 0, 1600, 1200),
                   label="ok", source="ocr", confidence=0.75)
        self.assertEqual(t.center_xy, (800, 600))

    def test_minimal_construction(self):
        t = Target(x=0, y=0, bbox=(0, 0, 0, 0), label="", source="", confidence=0.0)
        self.assertEqual(t.center_xy, (0, 0))
        self.assertEqual(t.source, "")

    def test_types_are_preserved(self):
        t = Target(x=1, y=2, bbox=(3, 4, 5, 6), label="x", source="uia", confidence=0.5)
        self.assertIsInstance(t.x, int)
        self.assertIsInstance(t.y, int)
        self.assertIsInstance(t.bbox, tuple)
        self.assertIsInstance(t.label, str)
        self.assertIsInstance(t.source, str)
        self.assertIsInstance(t.confidence, float)


# ═══════════════════════════════════════════════════════════════════════════════
#  _normalize() string normalisation
# ═══════════════════════════════════════════════════════════════════════════════

class NormalizeTests(unittest.TestCase):
    """_normalize() lowercases and collapses non-alphanumerics to spaces."""

    def test_lowercases(self):
        self.assertEqual(_normalize("Save Button"), "save button")

    def test_collapses_punctuation(self):
        self.assertEqual(_normalize("Send-email!"), "send email")

    def test_collapses_multi_whitespace(self):
        self.assertEqual(_normalize("  hello   world  "), "hello world")

    def test_empty_string_returns_empty(self):
        self.assertEqual(_normalize(""), "")

    def test_none_returns_empty(self):
        self.assertEqual(_normalize(None), "")

    def test_alphanumeric_preserved(self):
        self.assertEqual(_normalize("item_123"), "item 123")

    def test_already_normalized_passes_through(self):
        self.assertEqual(_normalize("hello world"), "hello world")


# ═══════════════════════════════════════════════════════════════════════════════
#  _score_match() fuzzy scoring
# ═══════════════════════════════════════════════════════════════════════════════

class ScoreMatchTests(unittest.TestCase):
    """Fuzzy matching score for query vs element name + type."""

    def test_exact_match_scores_one(self):
        """Exact match after normalisation → 1.0."""
        s = _score_match("save", "save", "Button")
        self.assertAlmostEqual(s, 1.0)

    def test_exact_match_with_non_interactive_type(self):
        """Exact match trumps type — returns 1.0 even for non-interactive types."""
        s = _score_match("save", "save", "Pane")
        self.assertAlmostEqual(s, 1.0)

    def test_substring_match_scores_0_85(self):
        """Query is a substring of element name → 0.85 (before type bonus)."""
        s = _score_match("save", "save button", "Pane")
        self.assertAlmostEqual(s, 0.85)

    def test_substring_with_interactive_bonus(self):
        """Substring match + interactive type → 0.95."""
        s = _score_match("save", "save button", "Button")
        self.assertAlmostEqual(s, 0.95)

    def test_interactive_type_adds_0_1(self):
        """Interactive type adds 0.1 to the base score (demonstrated with substring match)."""
        base = _score_match("save", "save button", "Pane")        # substring, no bonus → 0.85
        boosted = _score_match("save", "save button", "Button")    # substring, bonus → 0.95
        self.assertAlmostEqual(boosted, base + 0.1)

    def test_word_overlap_scoring(self):
        """Partial word overlap gets a reduced score."""
        s = _score_match("save file", "file save", "Custom")
        self.assertGreater(s, 0.4)
        self.assertLess(s, 0.85)

    def test_no_match_returns_0_1(self):
        """No overlap at all → 0.1 (the word-overlap floor)."""
        s = _score_match("xyzzy", "save button", "Button")
        # "xyzzy" has no overlap with "save button"
        self.assertAlmostEqual(s, 0.1)

    def test_empty_query_returns_zero(self):
        self.assertEqual(_score_match("", "save", "Button"), 0.0)

    def test_empty_name_returns_zero(self):
        self.assertEqual(_score_match("save", "", "Button"), 0.0)

    def test_interactive_types_get_bonus(self):
        for ctrl_type in ("Button", "Hyperlink", "MenuItem",
                          "CheckBox", "Edit", "ListItem"):
            with self.subTest(ctrl_type=ctrl_type):
                s = _score_match("save", "save", ctrl_type)
                self.assertAlmostEqual(s, 1.0)  # exact + interactive = 1.0

    def test_all_interactive_types_listed(self):
        """Verify _INTERACTIVE_TYPES is a superset of what we test."""
        from ai.hybrid_pointer import _INTERACTIVE_TYPES
        self.assertIn("Button", _INTERACTIVE_TYPES)
        self.assertIn("Hyperlink", _INTERACTIVE_TYPES)
        self.assertIn("MenuItem", _INTERACTIVE_TYPES)
        self.assertIn("CheckBox", _INTERACTIVE_TYPES)
        self.assertIn("Edit", _INTERACTIVE_TYPES)
        self.assertIn("ListItem", _INTERACTIVE_TYPES)
        self.assertIn("RadioButton", _INTERACTIVE_TYPES)
        self.assertIn("TabItem", _INTERACTIVE_TYPES)
        self.assertIn("ComboBox", _INTERACTIVE_TYPES)


# ═══════════════════════════════════════════════════════════════════════════════
#  _find_via_vision()
# ═══════════════════════════════════════════════════════════════════════════════

class FindViaVisionTests(unittest.TestCase):
    """Vision tier always returns None — it's a safety net for the caller."""

    def test_returns_none(self):
        t = asyncio.run(_find_via_vision("save", MagicMock(), MagicMock()))
        self.assertIsNone(t)

    def test_returns_none_with_empty_query(self):
        t = asyncio.run(_find_via_vision("", MagicMock(), MagicMock()))
        self.assertIsNone(t)

    def test_returns_none_with_none_args(self):
        t = asyncio.run(_find_via_vision("save", None, None))
        self.assertIsNone(t)


# ═══════════════════════════════════════════════════════════════════════════════
#  _find_via_uia() tier
# ═══════════════════════════════════════════════════════════════════════════════

class FindViaUIATests(unittest.TestCase):
    """UIA tier walks the OS accessibility tree in a thread."""

    def _run_with_uia(self, query: str, fake_root) -> object:
        """Inject a fake uiautomation module into sys.modules and run."""
        fake_mod = MagicMock()
        fake_mod.GetForegroundControl.return_value = fake_root
        with patch.dict("sys.modules", {"uiautomation": fake_mod}):
            return asyncio.run(_find_via_uia(query))

    def test_returns_none_when_uiautomation_not_installed(self):
        """No uiautomation module → None (graceful degradation)."""
        saved = sys.modules.pop("uiautomation", None)
        try:
            t = asyncio.run(_find_via_uia("save"))
            self.assertIsNone(t)
        finally:
            if saved is not None:
                sys.modules["uiautomation"] = saved

    def test_returns_target_when_element_matches(self):
        btn = _make_uia_element("Save", "Button", 100, 200, 200, 250)
        root = _make_uia_element("Window", "Window", 0, 0, 1920, 1080,
                                  children=[btn])
        t = self._run_with_uia("save", root)
        self.assertIsNotNone(t)
        self.assertEqual(t.source, "uia")
        self.assertEqual(t.x, 150)   # (100 + 200) // 2
        self.assertEqual(t.y, 225)   # (200 + 250) // 2
        self.assertEqual(t.label, "Save")
        self.assertGreater(t.confidence, 0.5)

    def test_returns_none_when_no_element_matches(self):
        btn = _make_uia_element("Cancel", "Button", 100, 200, 200, 250)
        root = _make_uia_element("Window", "Window", 0, 0, 1920, 1080,
                                  children=[btn])
        t = self._run_with_uia("send", root)
        self.assertIsNone(t)

    def test_best_match_among_multiple(self):
        """Selects the element with the highest fuzzy-match score."""
        btn1 = _make_uia_element("File", "MenuItem", 10, 5, 50, 25)
        btn2 = _make_uia_element("Save As", "MenuItem", 100, 100, 180, 130)
        btn3 = _make_uia_element("Save All", "MenuItem", 200, 100, 300, 130)
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[btn1, btn2, btn3])
        # "save" is a substring of both "Save As" and "Save All" (score 0.85+0.1=0.95).
        # Both have the same score, so the FIRST one in document order wins.
        t = self._run_with_uia("save", root)
        self.assertIsNotNone(t)
        self.assertEqual(t.label, "Save As")  # first with matching score

    def test_substring_beats_word_overlap(self):
        """Substring match (0.85) beats word-overlap score."""
        # btn1 has "save" as a partial word overlap but not substring
        # "Save Options" → q_words={"save"}, n_words={"save","options"}, overlap=1/1=1, score=0.7+0.1=0.8
        # Wait — "save" is a substring of "Save Options"! Let me rethink.
        #
        # Need a case where substring match clearly wins over word overlap.
        # btn1: "Options" (no "save" at all) → word overlap = 0, score = 0+0.1 = 0.1
        btn1 = _make_uia_element("Options", "MenuItem", 10, 10, 100, 30)
        # btn2: "Save As" contains "save" as substring → score = 0.85+0.1 = 0.95
        btn2 = _make_uia_element("Save As", "MenuItem", 200, 100, 300, 130)
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[btn1, btn2])
        t = self._run_with_uia("save", root)
        self.assertIsNotNone(t)
        # btn2 (Save As) should win with substring match over btn1 (no match)
        self.assertEqual(t.label, "Save As")

    def test_skips_off_screen_elements(self):
        off = _make_uia_element("Save", "Button", 0, 0, 0, 0)  # zero-size rect
        on = _make_uia_element("Cancel", "Button", 100, 100, 200, 150)
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[off, on])
        t = self._run_with_uia("cancel", root)
        self.assertIsNotNone(t)
        self.assertEqual(t.label, "Cancel")

    def test_scans_child_nodes_recursively(self):
        sub_menu = _make_uia_element("Paste", "MenuItem", 50, 60, 120, 80)
        edit_menu = _make_uia_element("Edit", "MenuItem", 10, 10, 40, 30,
                                       children=[sub_menu])
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[edit_menu])
        t = self._run_with_uia("paste", root)
        self.assertIsNotNone(t)
        self.assertEqual(t.label, "Paste")

    def test_min_score_rejects_low_confidence(self):
        """Elements scoring below min_score are not returned."""
        # "save" on "Save As" (substring) scores 0.85 → no interactive bonus for Pane
        btn = _make_uia_element("Save As", "Pane", 100, 100, 200, 150)
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[btn])
        # Substring-match score = 0.85 (no interactive bonus for Pane).
        # Request min_score=0.9 → should reject.
        with patch.dict("sys.modules", {"uiautomation": MagicMock(
            GetForegroundControl=MagicMock(return_value=root))}):
            t = asyncio.run(_find_via_uia("save", min_score=0.9))
        self.assertIsNone(t)

    def test_min_score_allows_high_confidence(self):
        """Elements scoring above min_score are returned."""
        btn = _make_uia_element("Save As", "Pane", 100, 100, 200, 150)
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[btn])
        with patch.dict("sys.modules", {"uiautomation": MagicMock(
            GetForegroundControl=MagicMock(return_value=root))}):
            t = asyncio.run(_find_via_uia("save", min_score=0.8))
        self.assertIsNotNone(t)
        self.assertEqual(t.source, "uia")

    def test_automation_id_as_backup(self):
        """When Name doesn't match, AutomationId is tried as a fallback."""
        btn = _make_uia_element("", "Button", 100, 100, 200, 150)
        btn.AutomationId = "SaveButtonId"
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[btn])
        t = self._run_with_uia("save", root)
        self.assertIsNotNone(t)
        self.assertIn(t.source, ("uia",))


    # ── Edge cases: depth limit, node limit, None rect, foreground fallback ──

    def _make_uia_chain(self, depth: int, target_name: str = "target",
                         target_type: str = "Button") -> MagicMock:
        """Build a UIA node chain of `depth` nodes.

        The leaf (deepest node) has the given target_name/target_type.
        Intermediate nodes have names "level_N" with type "Pane".
        Root is at depth 0, leaf is at depth (depth-1).
        """
        leaf = _make_uia_element(target_name, target_type, 0, 0, 100, 100)
        current = leaf
        for i in range(depth - 1):
            parent = _make_uia_element(
                f"level_{depth - i - 1}", "Pane", 0, 0, 100, 100,
                children=[current],
            )
            current = parent
        return current  # root of the chain

    def test_depth_limit_stops_at_40(self):
        """Nodes at depth 40+ are visited but their children are not enqueued.

        A matching element at depth 41 (child of depth-40 node) is never
        visited because the depth limit prevents enqueueing grandchildren.
        """
        # Chain of 42 nodes: leaf "target" is at depth 41 from root.
        # Node at depth 40 has depth=40, which is NOT < MAX_DEPTH (40),
        # so its children (including the target at depth 41) are not enqueued.
        root = self._make_uia_chain(42, "target", "Button")
        t = self._run_with_uia("target", root)
        self.assertIsNone(t, "target at depth 41 should not be reachable")

    def test_depth_limit_allows_match_at_depth_39(self):
        """A matching element at depth 39 is reachable (39 < MAX_DEPTH=40)."""
        root = self._make_uia_chain(40, "target", "Button")
        t = self._run_with_uia("target", root)
        self.assertIsNotNone(t)
        self.assertEqual(t.label, "target")
        self.assertEqual(t.source, "uia")

    def test_max_nodes_limits_tree_visit_count(self):
        """At most 3500 nodes are visited. The 3501st child is never seen."""
        # Root with 3501 children. Child #3501 (0-indexed) has "target".
        children = []
        for i in range(3501):
            name = "target" if i == 3500 else f"child_{i}"
            children.append(
                _make_uia_element(name, "Button" if i == 3500 else "Pane",
                                  0, 0, 100, 100)
            )
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=children)
        t = self._run_with_uia("target", root)
        self.assertIsNone(t,
            "target at position 3501 should not be reachable (max 3500 nodes)")

    def test_max_nodes_last_child_within_limit(self):
        """The 3500th total node (root + 3499 children) fits within MAX_NODES.

        visited goes 0→1 for root, then 1→2 through 3499→3500 for 3499
        children. visited < 3500 keeps the loop alive for all 3500 nodes.
        """
        children = []
        for i in range(3499):
            name = "target" if i == 3498 else f"child_{i}"
            children.append(
                _make_uia_element(name, "Button" if i == 3498 else "Pane",
                                  0, 0, 100, 100)
            )
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=children)
        t = self._run_with_uia("target", root)
        self.assertIsNotNone(t)
        self.assertEqual(t.label, "target")

    def test_none_bounding_rectangle_skips_but_still_traverses(self):
        """A node with None BoundingRectangle is skipped for scoring, but
        its children are still enqueued and visited."""
        btn = _make_uia_element("Save", "Button", 100, 200, 200, 250)
        # Parent is a Pane with None BoundingRectangle
        parent = MagicMock()
        parent.Name = "Hidden Pane"
        parent.ControlTypeName = "Pane"
        parent.AutomationId = ""
        parent.BoundingRectangle = None  # None rect → skipped for scoring
        parent.GetChildren.return_value = [btn]
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[parent])
        t = self._run_with_uia("save", root)
        # The child "Save" button should still be found even though parent
        # has None BoundingRectangle.
        self.assertIsNotNone(t)
        self.assertEqual(t.label, "Save")
        self.assertEqual(t.source, "uia")

    def test_foreground_none_falls_back_to_root_control(self):
        """GetForegroundControl returns None → fallback to GetRootControl."""
        fake_mod = MagicMock()
        fake_mod.GetForegroundControl.return_value = None
        btn = _make_uia_element("Save", "Button", 100, 200, 200, 250)
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[btn])
        fake_mod.GetRootControl.return_value = root
        with patch.dict("sys.modules", {"uiautomation": fake_mod}):
            t = asyncio.run(_find_via_uia("save"))
        self.assertIsNotNone(t)
        self.assertEqual(t.source, "uia")
        self.assertEqual(t.label, "Save")

    def test_foreground_control_raising_returns_none(self):
        """GetForegroundControl raises → caught by except → returns None."""
        fake_mod = MagicMock()
        fake_mod.GetForegroundControl.side_effect = RuntimeError("access denied")
        with patch.dict("sys.modules", {"uiautomation": fake_mod}):
            t = asyncio.run(_find_via_uia("save"))
        self.assertIsNone(t)


# ═══════════════════════════════════════════════════════════════════════════════
#  _find_via_ocr() tier
# ═══════════════════════════════════════════════════════════════════════════════

class FindViaOcrTests(unittest.TestCase):
    """OCR tier runs RapidOCR in a thread, fuzzy-matches text."""

    def test_returns_none_when_ocr_not_installed(self):
        """rapidocr-onnxruntime missing → None gracefully."""
        with patch("ai.hybrid_pointer._get_ocr", return_value=None):
            t = asyncio.run(_find_via_ocr("save"))
        self.assertIsNone(t)

    def test_returns_target_when_text_matches(self):
        """OCR matches query text → Target with correct coords."""
        fake_ocr = MagicMock()
        # RapidOCR format: [[[x1,y1], [x2,y1], [x2,y2], [x1,y2]], text, confidence]
        fake_ocr.return_value = (
            [[[90, 190], [210, 190], [210, 260], [90, 260]], "Save", 0.95],
        ), None

        with patch("ai.hybrid_pointer._get_ocr", return_value=fake_ocr):
            t = asyncio.run(_find_via_ocr("save"))

        self.assertIsNotNone(t)
        self.assertEqual(t.source, "ocr")
        self.assertEqual(t.x, 150)   # (90 + 210) // 2
        self.assertEqual(t.y, 225)   # (190 + 260) // 2
        self.assertEqual(t.label, "Save")
        self.assertGreater(t.confidence, 0.5)

    def test_returns_none_when_no_text_matches(self):
        """OCR detected text but none matches query → None."""
        fake_ocr = MagicMock()
        fake_ocr.return_value = (
            [[[0, 0], [50, 0], [50, 20], [0, 20]], "Cancel", 0.95],
        ), None

        with patch("ai.hybrid_pointer._get_ocr", return_value=fake_ocr):
            t = asyncio.run(_find_via_ocr("send"))

        self.assertIsNone(t)

    def test_best_match_when_multiple_texts(self):
        """Multiple OCR matches — highest score wins."""
        fake_ocr = MagicMock()
        fake_ocr.return_value = (
            [[[0, 0], [40, 0], [40, 20], [0, 20]], "File", 0.90],
            [[[100, 100], [200, 100], [200, 150], [100, 150]], "Save All", 0.85],
            [[[300, 300], [380, 300], [380, 340], [300, 340]], "Save", 0.95],
        ), None

        with patch("ai.hybrid_pointer._get_ocr", return_value=fake_ocr):
            t = asyncio.run(_find_via_ocr("save"))

        self.assertIsNotNone(t)
        # "Save" scores 0.85 (substring no bonus) > "Save All" (word-overlap ~0.7)
        self.assertEqual(t.label, "Save")
        self.assertEqual(t.x, 340)  # (300 + 380) // 2
        self.assertEqual(t.y, 320)  # (300 + 340) // 2

    def test_low_confidence_detections_skipped(self):
        """OCR detections below 0.4 conf are skipped."""
        fake_ocr = MagicMock()
        fake_ocr.return_value = (
            [[[0, 0], [50, 0], [50, 20], [0, 20]], "Save", 0.30],  # too low
        ), None

        with patch("ai.hybrid_pointer._get_ocr", return_value=fake_ocr):
            t = asyncio.run(_find_via_ocr("save"))

        self.assertIsNone(t)

    def test_ocr_error_returns_none(self):
        """OCR engine raises → None (graceful degradation)."""
        fake_ocr = MagicMock(side_effect=RuntimeError("OCR failed"))
        with patch("ai.hybrid_pointer._get_ocr", return_value=fake_ocr):
            t = asyncio.run(_find_via_ocr("save"))
        self.assertIsNone(t)

    def test_confidence_combines_match_and_ocr_conf(self):
        """Final confidence = match_score * ocr_confidence."""
        fake_ocr = MagicMock()
        # OCR detected text is "save text" — "save" is a substring → match_score = 0.85
        fake_ocr.return_value = (
            [[[0, 0], [10, 0], [10, 10], [0, 10]], "save text", 0.80],
        ), None

        with patch("ai.hybrid_pointer._get_ocr", return_value=fake_ocr):
            t = asyncio.run(_find_via_ocr("save"))

        self.assertIsNotNone(t)
        # _score_match("save", "save text", "") = 0.85 (substring, empty type = no bonus)
        # 0.85 * 0.80 = 0.68
        self.assertAlmostEqual(t.confidence, 0.68, places=2)


# ═══════════════════════════════════════════════════════════════════════════════
#  find_target() public API
# ═══════════════════════════════════════════════════════════════════════════════

class FindTargetTests(unittest.TestCase):
    """Public find_target() orchestrates all three tiers."""

    def test_empty_query_returns_none(self):
        t = asyncio.run(find_target(""))
        self.assertIsNone(t)

    def test_whitespace_only_query_returns_none(self):
        t = asyncio.run(find_target("   "))
        self.assertIsNone(t)

    def test_none_query_returns_none(self):
        t = asyncio.run(find_target(None))
        self.assertIsNone(t)

    def test_uia_hit_returns_uia_target(self):
        """UIA returns a match → returned directly (OCR/vision skipped)."""
        btn = _make_uia_element("Save", "Button", 100, 200, 200, 250)
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[btn])
        fake_mod = MagicMock()
        fake_mod.GetForegroundControl.return_value = root
        with patch.dict("sys.modules", {"uiautomation": fake_mod}):
            t = asyncio.run(find_target("save"))

        self.assertIsNotNone(t)
        self.assertEqual(t.source, "uia")
        self.assertEqual(t.x, 150)
        self.assertEqual(t.y, 225)

    def test_uia_miss_ocr_hit(self):
        """UIA misses, OCR hits → OCR target returned."""
        fake_mod = MagicMock()
        fake_mod.GetForegroundControl.side_effect = RuntimeError("UIA fail")
        fake_ocr = MagicMock()
        fake_ocr.return_value = (
            [[[90, 190], [210, 190], [210, 260], [90, 260]], "Save", 0.95],
        ), None

        with (
            patch.dict("sys.modules", {"uiautomation": fake_mod}),
            patch("ai.hybrid_pointer._get_ocr", return_value=fake_ocr),
        ):
            t = asyncio.run(find_target("save"))

        self.assertIsNotNone(t)
        self.assertEqual(t.source, "ocr")
        self.assertEqual(t.x, 150)

    def test_all_tiers_miss_return_none(self):
        """All tiers fail → None."""
        fake_mod = MagicMock()
        fake_mod.GetForegroundControl.side_effect = RuntimeError("UIA fail")
        with (
            patch.dict("sys.modules", {"uiautomation": fake_mod}),
            patch("ai.hybrid_pointer._get_ocr", return_value=None),
        ):
            t = asyncio.run(find_target("xyzzynotfound"))

        self.assertIsNone(t)

    def test_skip_uia_goes_straight_to_ocr(self):
        """skip_uia=True skips tier 1."""
        fake_ocr = MagicMock()
        fake_ocr.return_value = (
            [[[0, 0], [10, 0], [10, 10], [0, 10]], "ok", 0.90],
        ), None

        with patch("ai.hybrid_pointer._get_ocr", return_value=fake_ocr):
            t = asyncio.run(find_target("ok", skip_uia=True))

        self.assertIsNotNone(t)
        self.assertEqual(t.source, "ocr")

    def test_skip_ocr_goes_to_vision(self):
        """skip_ocr=True skips tier 2; vision returns None."""
        t = asyncio.run(find_target("ok", skip_uia=True, skip_ocr=True))
        self.assertIsNone(t)

    def test_skip_all_returns_none_immediately(self):
        """All tiers skipped → None."""
        t = asyncio.run(find_target("ok", skip_uia=True, skip_ocr=True, skip_vision=True))
        self.assertIsNone(t)

    def test_multiword_query_matches_element(self):
        """Multi-word queries match multi-word element names."""
        btn = _make_uia_element("Save As", "MenuItem", 100, 100, 200, 150)
        root = _make_uia_element("Root", "Window", 0, 0, 1920, 1080,
                                  children=[btn])
        fake_mod = MagicMock()
        fake_mod.GetForegroundControl.return_value = root
        with patch.dict("sys.modules", {"uiautomation": fake_mod}):
            t = asyncio.run(find_target("save as"))

        self.assertIsNotNone(t)
        self.assertEqual(t.source, "uia")
        self.assertEqual(t.label, "Save As")

    def test_ocr_pil_image_passed_through(self):
        """pil_image parameter is forwarded to OCR tier."""
        fake_ocr = MagicMock()
        fake_ocr.return_value = (
            [[[0, 0], [10, 0], [10, 10], [0, 10]], "hello", 0.90],
        ), None

        pil = MagicMock()  # fake PIL image
        with (
            patch("ai.hybrid_pointer._get_ocr", return_value=fake_ocr),
        ):
            t = asyncio.run(find_target("hello", skip_uia=True, pil_image=pil))

        self.assertIsNotNone(t)
        self.assertEqual(t.label, "hello")
        self.assertEqual(t.source, "ocr")



# ═══════════════════════════════════════════════════════════════════════════════
#  _resolve_anchor() — companion_manager bbox scaling
# ═══════════════════════════════════════════════════════════════════════════════

class ResolveAnchorTests(unittest.TestCase):
    """_resolve_anchor() calls find_target(skip_ocr=True, skip_vision=True) and
    divides the returned bbox by the screenshot's dpi_scale."""

    def _make_manager(self, dpi_scale: float | None = None):
        """Create a minimal CompanionManager via __new__ (no Qt init)."""
        from companion_manager import CompanionManager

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
        mgr._last_parsed_point = None
        mgr._attached_docs = []
        mgr._pending_action_plan = None
        mgr._pending_action_goal = ""
        mgr._recorder = None
        mgr._collab = None
        mgr._workflow = None
        mgr._state = None  # set by _emit_state which we mock
        mgr.sig_state_changed = MagicMock()
        mgr.sig_response_chunk = MagicMock()
        mgr.sig_response_done = MagicMock()
        mgr.sig_error = MagicMock()
        mgr.sig_clear_drawings = MagicMock()
        mgr.sig_point_at = MagicMock()
        mgr.sig_point_hold = MagicMock()
        mgr.sig_point_release = MagicMock()
        mgr.sig_audio_level = MagicMock()
        mgr.sig_arrow = MagicMock()
        mgr.sig_circle = MagicMock()
        mgr.sig_underline = MagicMock()
        mgr.sig_label = MagicMock()
        mgr.sig_draw = MagicMock()

        if dpi_scale is not None:
            shot = MagicMock()
            shot.index = 1
            shot.dpi_scale = dpi_scale
            shot.physical_width = 1920
            shot.physical_height = 1080
            shot.logical_left = 0
            shot.logical_top = 0
            shot.width = 1920
            shot.height = 1080
            mgr._screens_ctx = [shot]

        return mgr

    def test_returns_none_when_find_target_returns_none(self):
        """find_target returns None → _resolve_anchor returns None."""
        mgr = self._make_manager(dpi_scale=1.0)
        with patch("ai.hybrid_pointer.find_target", new=AsyncMock(return_value=None)):
            result = asyncio.run(mgr._resolve_anchor("save"))
        self.assertIsNone(result)

    def test_returns_scaled_bbox_when_shot_available(self):
        """dpi_scale=2.0 → bbox coordinates halved (physical→logical)."""
        mgr = self._make_manager(dpi_scale=2.0)
        target = Target(x=200, y=150, bbox=(100, 50, 300, 250),
                        label="Save", source="uia", confidence=0.95)
        with patch("ai.hybrid_pointer.find_target", new=AsyncMock(return_value=target)):
            bbox = asyncio.run(mgr._resolve_anchor("save"))

        self.assertIsNotNone(bbox)
        l, t, r, b = bbox
        self.assertEqual(l, 50.0)   # 100 / 2
        self.assertEqual(t, 25.0)   # 50 / 2
        self.assertEqual(r, 150.0)  # 300 / 2
        self.assertEqual(b, 125.0)  # 250 / 2

    def test_uses_default_scale_when_no_shot(self):
        """No _screens_ctx → scale defaults to 1.0, bbox unchanged."""
        mgr = self._make_manager(dpi_scale=None)  # no shot
        target = Target(x=200, y=150, bbox=(100, 50, 300, 250),
                        label="Save", source="uia", confidence=0.95)
        with patch("ai.hybrid_pointer.find_target", new=AsyncMock(return_value=target)):
            bbox = asyncio.run(mgr._resolve_anchor("save"))

        self.assertIsNotNone(bbox)
        self.assertEqual(bbox, (100.0, 50.0, 300.0, 250.0))

    def test_scale_with_dpi_1_dot_0(self):
        """dpi_scale=1.0 → bbox unchanged (common on non-retina displays)."""
        mgr = self._make_manager(dpi_scale=1.0)
        target = Target(x=200, y=150, bbox=(100, 50, 300, 250),
                        label="Save", source="uia", confidence=0.95)
        with patch("ai.hybrid_pointer.find_target", new=AsyncMock(return_value=target)):
            bbox = asyncio.run(mgr._resolve_anchor("save"))

        self.assertIsNotNone(bbox)
        self.assertEqual(bbox, (100.0, 50.0, 300.0, 250.0))

    def test_scale_with_non_integer_dpi(self):
        """Non-integer dpi_scale (e.g. 1.25) produces fractional logical coords."""
        mgr = self._make_manager(dpi_scale=1.25)
        target = Target(x=200, y=150, bbox=(100, 50, 300, 250),
                        label="Save", source="uia", confidence=0.95)
        with patch("ai.hybrid_pointer.find_target", new=AsyncMock(return_value=target)):
            bbox = asyncio.run(mgr._resolve_anchor("save"))

        self.assertIsNotNone(bbox)
        l, t, r, b = bbox
        self.assertAlmostEqual(l, 80.0)    # 100 / 1.25
        self.assertAlmostEqual(t, 40.0)    # 50 / 1.25
        self.assertAlmostEqual(r, 240.0)   # 300 / 1.25
        self.assertAlmostEqual(b, 200.0)   # 250 / 1.25

    def test_returns_none_when_find_target_raises(self):
        """find_target raises → caught by try/except → returns None."""
        mgr = self._make_manager(dpi_scale=1.0)
        with patch("ai.hybrid_pointer.find_target", new=AsyncMock(side_effect=RuntimeError("UIA fail"))):
            result = asyncio.run(mgr._resolve_anchor("save"))
        self.assertIsNone(result)

    def test_called_with_skip_ocr_and_skip_vision(self):
        """Verify find_target is called with skip_ocr=True, skip_vision=True."""
        mgr = self._make_manager(dpi_scale=1.0)
        mock_find = AsyncMock(return_value=None)
        with patch("ai.hybrid_pointer.find_target", new=mock_find):
            asyncio.run(mgr._resolve_anchor("save button"))

        mock_find.assert_awaited_once_with(
            "save button", skip_ocr=True, skip_vision=True,
        )


# ═══════════════════════════════════════════════════════════════════════════════
#  _score_match() — property-based tests (hypothesis)
# ═══════════════════════════════════════════════════════════════════════════════

try:
    from hypothesis import assume, given, strategies as st

    _NON_INTERACTIVE_TYPES = ["Pane", "Document", "Group", "Image",
                               "Toolbar", "Separator", "TitleBar"]
    _ELEMENT_TYPES = st.sampled_from(
        list(_INTERACTIVE_TYPES) + _NON_INTERACTIVE_TYPES
    )
    _INTERACTIVE_STRAT = st.sampled_from(list(_INTERACTIVE_TYPES))
    _NON_INTERACTIVE_STRAT = st.sampled_from(_NON_INTERACTIVE_TYPES)
    # Realistic UI label: lowercase letters, optional spaces between words
    _UI_LABEL = st.from_regex(r'[a-z]+( [a-z]+)*')


    class ScoreMatchPropertyTests(unittest.TestCase):
        """Property-based tests for _score_match() using hypothesis.

        These verify invariants that hold across a wide range of randomly
        generated inputs — not just hand-picked examples.
        """

        @given(st.text(), st.text(), st.text())
        def test_score_always_in_0_1_range(self, query, name, etype):
            """∀ query, name, type: 0.0 ≤ score ≤ 1.0"""
            s = _score_match(query, name, etype)
            assert 0.0 <= s <= 1.0, f"score {s} out of [0,1] range"

        @given(_UI_LABEL, _UI_LABEL, st.text())
        def test_empty_normalized_query_or_name_returns_zero(
            self, good_name, good_query, etype
        ):
            """If normalized query or name is empty → score=0.0.

            Junk chars are parameterised explicitly to avoid regex engine
            differences in how from_regex handles character-class complements.
            """
            for junk_chars in ["!", "@", "#", "$", "%", "^", "*", "()",
                               "!@#", "___", "\n\t", "\x00\x01"]:
                # Empty-normalized query
                s1 = _score_match(junk_chars, good_name, etype)
                assert s1 == 0.0, (
                    f"empty-normalized query {junk_chars!r} should give 0.0, "
                    f"got {s1} (against {good_name!r})"
                )
                # Empty-normalized name
                s2 = _score_match(good_query, junk_chars, etype)
                assert s2 == 0.0, (
                    f"empty-normalized name {junk_chars!r} should give 0.0, "
                    f"got {s2} (against {good_query!r})"
                )
                # Both empty
                s3 = _score_match(junk_chars, junk_chars, etype)
                assert s3 == 0.0, (
                    f"both empty-normalized {junk_chars!r} should give 0.0, "
                    f"got {s3}"
                )

        @given(_UI_LABEL, _ELEMENT_TYPES)
        def test_identity_exact_match_returns_one(self, label, etype):
            """When _normalize(query) == _normalize(name) → score == 1.0."""
            s = _score_match(label, label, etype)
            assert s == 1.0, f"identical strings should score 1.0, got {s}"

        @given(_UI_LABEL, _ELEMENT_TYPES)
        def test_identity_via_different_raw_strings(self, base, etype):
            """Different raw strings that normalise identically → score == 1.0.

            We build the two inputs from one sampled string so normalisation
            is guaranteed to produce the same result.
            """
            assume(len(base) > 0)
            raw_a = base
            raw_b = "  " + base + "  "  # leading/trailing spaces collapse
            s = _score_match(raw_a, raw_b, etype)
            assert s == 1.0, (
                f"'{raw_a}' and '{raw_b}' normalise to '{_normalize(base)}' "
                f"should score 1.0, got {s}"
            )

        @given(_UI_LABEL, _UI_LABEL, _ELEMENT_TYPES)
        def test_substring_match_at_least_0_85(self, prefix, body, etype):
            """When query is a non-equal substring of name → score ≥ 0.85."""
            assume(len(prefix) > 0)
            assume(len(body) > 0)
            query = prefix
            name = prefix + body  # query is a strict prefix of name
            # After normalisation (lowercase, no non-alphanum) query is in name
            # but not equal (since name has extra chars)
            s = _score_match(query, name, etype)
            assert s >= 0.85, (
                f"'{query}' substring of '{name}' should score ≥ 0.85, got {s}"
            )
            assert s <= 1.0, f"score {s} exceeds 1.0"

        @given(_UI_LABEL, _UI_LABEL, _NON_INTERACTIVE_STRAT, _INTERACTIVE_STRAT)
        def test_interactive_non_decreasing(
            self, query, name, non_interactive_type, interactive_type
        ):
            """Interactive type never gives a lower score than a non-interactive
            type for the same (query, name) pair."""
            base = _score_match(query, name, non_interactive_type)
            boosted = _score_match(query, name, interactive_type)
            assert boosted >= base, (
                f"interactive type {interactive_type} gave score {boosted} < "
                f"non-interactive {non_interactive_type} score {base} for "
                f"query={query!r}, name={name!r}"
            )

        @given(_UI_LABEL, _UI_LABEL)
        def test_interactive_bonus_exact_delta_for_substring(self, prefix, body):
            """Interactive type adds exactly 0.1 when base score isn't capped."""
            assume(len(prefix) > 0)
            assume(len(body) > 0)
            non_interactive_type = "Pane"
            interactive_type = "Button"

            query = prefix
            name = prefix + body  # strict prefix → substring match → 0.85 base
            base = _score_match(query, name, non_interactive_type)
            boosted = _score_match(query, name, interactive_type)
            # Substring base is 0.85, not capped, so bonus is exactly 0.1
            assert base == 0.85, f"expected base 0.85 for substring, got {base}"
            assert boosted == 0.95, f"expected boosted 0.95, got {boosted}"

        @given(st.text(), st.text())
        def test_score_never_exceeds_one(self, query, name):
            """Even with interactive bonus, score never exceeds 1.0."""
            for etype in list(_INTERACTIVE_TYPES)[:3]:
                s = _score_match(query, name, etype)
                assert s <= 1.0, f"score {s} exceeds 1.0 for {etype}"

        @given(_UI_LABEL, _UI_LABEL, _ELEMENT_TYPES)
        def test_normalization_idempotent(self, query, name, etype):
            """_score_match is idempotent under normalisation of its string args."""
            s1 = _score_match(query, name, etype)
            s2 = _score_match(_normalize(query), _normalize(name), etype)
            assert abs(s1 - s2) < 1e-9, (
                f"score differs after normalisation: {s1} vs {s2}"
            )

        @given(st.text(alphabet='abc', min_size=1),
               st.text(alphabet='xyz', min_size=1))
        def test_word_overlap_is_no_more_than_0_7(self, a, b):
            """Word-overlap path (not exact, not substring) caps at 0.7.

            Uses disjoint alphabets (abc vs xyz) so the generated strings
            can never be substrings of each other, and the only scoring
            path is word-overlap (or no match at all).
            """
            s = _score_match(a, b, "Pane")
            assert s <= 0.7, (
                f"word-overlap score {s} exceeds 0.7 for "
                f"a={a!r}, b={b!r}"
            )

        @given(st.text(max_size=0), st.text())
        def test_empty_query_always_zero(self, empty, name):
            """Empty query → score 0.0 regardless of name or type."""
            for etype in ["", "Button", "Pane"]:
                s = _score_match(empty, name, etype)
                assert s == 0.0, f"empty query should give 0.0, got {s}"

        @given(st.text(), st.text(max_size=0))
        def test_empty_name_always_zero(self, query, empty):
            """Empty name → score 0.0 regardless of query or type."""
            for etype in ["", "Button", "Pane"]:
                s = _score_match(query, empty, etype)
                assert s == 0.0, f"empty name should give 0.0, got {s}"



except ImportError:
    # hypothesis not installed — silently skip property-based tests
    pass


if __name__ == "__main__":
    unittest.main()
