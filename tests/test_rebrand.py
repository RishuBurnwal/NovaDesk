import importlib
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LEGACY_TOKEN = "click" + "y"
TEXT_SUFFIXES = {
    ".bat",
    ".env",
    ".iss",
    ".json",
    ".md",
    ".py",
    ".spec",
    ".txt",
    ".yaml",
    ".yml",
}
IGNORED_PARTS = {".git", "__pycache__", "graphify-out"}


class RebrandContractTests(unittest.TestCase):
    def test_central_brand_identity(self):
        branding = importlib.import_module("branding")
        self.assertEqual(branding.PRODUCT_NAME, "NovaDesk")
        self.assertEqual(branding.PUBLISHER, "RishuBurnwal")
        self.assertEqual(branding.APP_SLUG, "novadesk")
        self.assertEqual(branding.DATA_DIR_NAME, "NovaDesk")

    def test_distribution_artifacts_use_new_name(self):
        self.assertTrue((ROOT / "novadesk.spec").is_file())
        self.assertTrue((ROOT / "assets" / "novadesk-demo.gif").is_file())
        self.assertFalse((ROOT / f"{LEGACY_TOKEN}.spec").exists())
        self.assertFalse((ROOT / "assets" / f"{LEGACY_TOKEN}-demo.gif").exists())

    def test_required_license_notices_are_preserved(self):
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("Copyright (c) 2026 Shashank Singh", license_text)
        self.assertIn("Modifications Copyright (c) 2026 RishuBurnwal", license_text)
        self.assertIn("MIT License", license_text)

    def test_no_legacy_brand_in_source_paths_or_text(self):
        findings = []
        for path in ROOT.rglob("*"):
            relative = path.relative_to(ROOT)
            if any(part in IGNORED_PARTS for part in relative.parts):
                continue
            if LEGACY_TOKEN in str(relative).lower():
                findings.append(f"path:{relative}")
            if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES:
                text = path.read_text(encoding="utf-8", errors="ignore")
                if LEGACY_TOKEN in text.lower():
                    findings.append(f"text:{relative}")
        self.assertEqual(findings, [], "Legacy identity remains: " + ", ".join(findings[:30]))


if __name__ == "__main__":
    unittest.main()
