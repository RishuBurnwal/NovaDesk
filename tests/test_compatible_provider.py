import unittest
from unittest.mock import patch

from ai.openai_compatible_provider import provider_settings


class CompatibleProviderTests(unittest.TestCase):
    def test_supported_provider_endpoints_and_defaults(self):
        expected = {
            "groq": "https://api.groq.com/openai/v1",
            "openrouter": "https://openrouter.ai/api/v1",
            "perplexity": "https://api.perplexity.ai",
            "nvidia": "https://integrate.api.nvidia.com/v1",
        }
        for provider, base_url in expected.items():
            with self.subTest(provider=provider):
                settings = provider_settings(provider)
                self.assertEqual(settings.base_url, base_url)
                self.assertTrue(settings.default_model)

    def test_unknown_provider_is_rejected(self):
        with self.assertRaises(ValueError):
            provider_settings("unknown")


if __name__ == "__main__":
    unittest.main()
