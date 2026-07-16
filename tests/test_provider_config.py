import os
import unittest
from unittest.mock import patch

from config import Config
from ai.model_registry import _FETCHERS


class ProviderConfigTests(unittest.TestCase):
    def test_requested_provider_priority(self):
        keys = {
            "GROQ_API_KEY": "test-groq",
            "OPENROUTER_API_KEY": "test-openrouter",
            "OPENAI_API_KEY": "test-openai",
            "PERPLEXITY_API_KEY": "test-perplexity",
            "NVIDIA_API_KEY": "test-nvidia",
            "GEMINI_API_KEY": "test-gemini",
            "CHATY_API_KEY": "test-chaty",
            "NOVADESK_ACTIVE_LLM": "auto",
        }
        with patch.dict(os.environ, keys, clear=False):
            cfg = Config()
            self.assertEqual(cfg.llm_provider(), "groq")
            self.assertEqual(
                cfg.available_llm_providers()[:7],
                ["groq", "openrouter", "openai", "perplexity", "nvidia", "chaty", "gemini"],
            )

    def test_runtime_override_selects_configured_provider(self):
        with patch.dict(
            os.environ,
            {"GROQ_API_KEY": "test", "NOVADESK_ACTIVE_LLM": "groq"},
            clear=False,
        ):
            self.assertEqual(Config().llm_provider(), "groq")

    def test_live_model_refresh_covers_requested_providers(self):
        self.assertTrue(
            {"groq", "openrouter", "openai", "perplexity", "nvidia", "chaty", "gemini"}
            <= set(_FETCHERS)
        )


if __name__ == "__main__":
    unittest.main()
