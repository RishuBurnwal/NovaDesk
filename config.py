import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

# Load env files in priority order. .env.local overrides .env (Next.js convention,
# which is how many users — including this one — keep their real keys).
_HERE = Path(__file__).parent
for _name in (".env", ".env.local"):
    _p = _HERE / _name
    if _p.exists():
        load_dotenv(_p, override=True)


@dataclass
class Config:
    # LLM
    anthropic_api_key: Optional[str] = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY") or None)
    openai_api_key: Optional[str] = field(default_factory=lambda: os.getenv("OPENAI_API_KEY") or None)
    google_api_key: Optional[str] = field(default_factory=lambda: os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or None)
    groq_api_key: Optional[str] = field(default_factory=lambda: os.getenv("GROQ_API_KEY") or None)
    openrouter_api_key: Optional[str] = field(default_factory=lambda: os.getenv("OPENROUTER_API_KEY") or None)
    perplexity_api_key: Optional[str] = field(default_factory=lambda: os.getenv("PERPLEXITY_API_KEY") or None)
    nvidia_api_key: Optional[str] = field(default_factory=lambda: os.getenv("NVIDIA_API_KEY") or None)
    xai_api_key: Optional[str] = field(default_factory=lambda: os.getenv("XAI_API_KEY") or None)
    chaty_api_key: Optional[str] = field(default_factory=lambda: os.getenv("CHATY_API_KEY") or None)
    # Two-slot model selection for Chaty: vision = screen-aware queries, text =
    # no-screenshot replies. Set via CHATY_VISION_MODEL / CHATY_TEXT_MODEL in .env.
    chaty_vision_model: str = field(default_factory=lambda: os.getenv("CHATY_VISION_MODEL", "auto") or "auto")
    chaty_text_model:   str = field(default_factory=lambda: os.getenv("CHATY_TEXT_MODEL", "deepseek-v4-flash") or "deepseek-v4-flash")
    webkarma_openai_api_key: Optional[str] = field(default_factory=lambda: os.getenv("WEBKARMA_OPENAI_API_KEY") or None)
    ollama_host: str = field(default_factory=lambda: os.getenv("OLLAMA_HOST", "http://localhost:11434"))
    # Legacy single-model knob — still respected as a fallback for both slots
    # below. New users should prefer OLLAMA_VISION_MODEL / OLLAMA_TEXT_MODEL.
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "llama3.2-vision"))
    # Two-slot model selection: vision = screen-aware queries, text = Code Mode
    # / journal Q&A / no-screenshot replies. Either can be overridden at runtime
    # via cfg.set_ollama_model("vision"|"text", name).
    ollama_vision_model: str = field(default_factory=lambda: os.getenv("OLLAMA_VISION_MODEL", "") or os.getenv("OLLAMA_MODEL", "llama3.2-vision"))
    ollama_text_model:   str = field(default_factory=lambda: os.getenv("OLLAMA_TEXT_MODEL", "") or "llama3.2:3b")

    # STT
    deepgram_api_key: Optional[str] = field(default_factory=lambda: os.getenv("DEEPGRAM_API_KEY") or None)
    whisper_model: str = field(default_factory=lambda: os.getenv("WHISPER_MODEL", "base"))
    stt_language: str = field(default_factory=lambda: os.getenv("NOVADESK_STT_LANGUAGE", "en"))

    # TTS
    elevenlabs_api_key: Optional[str] = field(default_factory=lambda: os.getenv("ELEVENLABS_API_KEY") or None)
    elevenlabs_voice_id: str = field(default_factory=lambda: os.getenv("ELEVENLABS_VOICE_ID", ""))

    # Search
    tavily_api_key: Optional[str] = field(default_factory=lambda: os.getenv("TAVILY_API_KEY") or None)

    # Active model — persisted alongside the active provider so the user's
    # model choice survives restarts. Read from .env or NOVADESK_ACTIVE_MODEL.
    _active_model: str = field(default_factory=lambda: os.getenv("NOVADESK_ACTIVE_MODEL", "") or "")

    # App
    # Push-to-talk. Two-key modifier combo — no clash with app shortcuts and
    # easier to hold than a 3-key chord. Override with NOVADESK_HOTKEY in .env.
    hotkey: str = field(default_factory=lambda: os.getenv("NOVADESK_HOTKEY", "ctrl+win"))

    # Command execution delay (ms) — pause between each step in an action plan
    # so commands don't overlap and the system has time to process each action.
    # Default 300ms. Override with NOVADESK_EXECUTION_DELAY_MS in .env.
    command_execution_delay_ms: int = field(
        default_factory=lambda: int(os.getenv("NOVADESK_EXECUTION_DELAY_MS", "300"))
    )

    # Auto-execute action plans without requiring user confirmation.
    # When True, AI-generated action plans run immediately after generation.
    # Override with NOVADESK_AUTO_EXECUTE in .env ("true" / "false").
    auto_execute: bool = field(
        default_factory=lambda: os.getenv("NOVADESK_AUTO_EXECUTE", "true").lower() == "true"
    )
    menu_hotkey: str = field(default_factory=lambda: os.getenv("NOVADESK_MENU_HOTKEY", "ctrl+alt+m"))
    screenshot_hotkey: str = field(default_factory=lambda: os.getenv("NOVADESK_SCREENSHOT_HOTKEY", "ctrl+alt+s"))
    tutorial_hotkey: str = field(default_factory=lambda: os.getenv("NOVADESK_TUTORIAL_HOTKEY", "ctrl+alt+t"))
    record_hotkey: str = field(default_factory=lambda: os.getenv("NOVADESK_RECORD_HOTKEY", "ctrl+alt+r"))
    privacy_hotkey: str = field(default_factory=lambda: os.getenv("NOVADESK_PRIVACY_HOTKEY", "ctrl+alt+p"))
    workflow_hotkey: str = field(default_factory=lambda: os.getenv("NOVADESK_WORKFLOW_HOTKEY", "ctrl+alt+w"))

    def llm_provider(self) -> str:
        """Returns the active LLM provider (runtime override > priority chain).

        Priority chain: Groq > OpenRouter > OpenAI > Perplexity > NVIDIA > Grok >
        Chaty > Gemini > Claude > GitHub Copilot > Ollama.
        """
        override = os.environ.get("NOVADESK_ACTIVE_LLM", "").strip().lower()
        if override in self.available_llm_providers():
            return override
        if self.groq_api_key:
            return "groq"
        if self.openrouter_api_key:
            return "openrouter"
        if self.openai_api_key:
            return "openai"
        if self.perplexity_api_key:
            return "perplexity"
        if self.nvidia_api_key:
            return "nvidia"
        if self.xai_api_key:
            return "grok"
        # Chaty API placed early — unlimited, free, works out of the box
        if self.chaty_api_key:
            return "chaty"
        if self.google_api_key:
            return "gemini"
        if self.anthropic_api_key:
            return "claude"
        try:
            from ai.github_copilot_provider import is_authenticated as _gh_ok
            if _gh_ok():
                return "copilot"
        except Exception:
            pass
        return "ollama"

    def available_llm_providers(self) -> list[str]:
        """All providers the user can switch to right now."""
        out = []
        if self.groq_api_key:
            out.append("groq")
        if self.openrouter_api_key:
            out.append("openrouter")
        if self.openai_api_key:
            out.append("openai")
        if self.perplexity_api_key:
            out.append("perplexity")
        if self.nvidia_api_key:
            out.append("nvidia")
        if self.xai_api_key:
            out.append("grok")
        if self.chaty_api_key:
            out.append("chaty")
        if self.google_api_key:
            out.append("gemini")
        if self.anthropic_api_key:
            out.append("claude")
        try:
            from ai.github_copilot_provider import is_authenticated as _gh_ok
            if _gh_ok():
                out.append("copilot")
        except Exception:
            pass
        out.append("ollama")   # always available if the daemon is running
        return out

    def set_active_llm(self, name: str) -> None:
        """Runtime switch — next query uses this provider. Persisted to .env."""
        name = name.lower()
        os.environ["NOVADESK_ACTIVE_LLM"] = name
        # Write to .env so the choice survives restarts
        env_path = _HERE / ".env"
        try:
            lines = env_path.read_text(encoding="utf-8").splitlines(keepends=True) if env_path.exists() else []
            key = "NOVADESK_ACTIVE_LLM"
            found = False
            for i, line in enumerate(lines):
                if line.startswith(key + "=") or line.startswith(key + " ="):
                    lines[i] = f"{key}={name}\n"
                    found = True
                    break
            if not found:
                lines.append(f"\n{key}={name}\n")
            env_path.write_text("".join(lines), encoding="utf-8")
        except Exception:
            pass  # non-fatal — runtime switch still works via os.environ

    # ── Active model (persisted alongside provider) ──────────────────────

    def active_model(self) -> str:
        """Return the persisted active model, checking runtime env first."""
        runtime = os.environ.get("NOVADESK_ACTIVE_MODEL", "").strip()
        return runtime or self._active_model

    def set_active_model(self, name: str) -> None:
        """Runtime switch — persists model name to .env so it survives restarts."""
        name = (name or "").strip()
        os.environ["NOVADESK_ACTIVE_MODEL"] = name
        self._active_model = name
        # Write to .env so the choice survives restarts
        env_path = _HERE / ".env"
        try:
            lines = env_path.read_text(encoding="utf-8").splitlines(keepends=True) if env_path.exists() else []
            key = "NOVADESK_ACTIVE_MODEL"
            found = False
            for i, line in enumerate(lines):
                if line.startswith(key + "=") or line.startswith(key + " ="):
                    lines[i] = f"{key}={name}\n"
                    found = True
                    break
            if not found:
                lines.append(f"\n{key}={name}\n")
            env_path.write_text("".join(lines), encoding="utf-8")
        except Exception:
            pass  # non-fatal — runtime switch still works via os.environ

    def stt_provider(self) -> str:
        # Allow explicit override via env (so users can force whisper_cpp etc.)
        forced = os.getenv("NOVADESK_STT", "").strip().lower()
        if forced in ("deepgram", "openai", "whisper_cpp", "whisper"):
            return forced
        if self.deepgram_api_key:
            return "deepgram"
        if self.openai_api_key:
            return "openai"
        # Prefer whisper.cpp (GPU-accelerated, same engine as Handy) when the
        # pywhispercpp package is installed; otherwise fall back to official
        # openai-whisper (local, offline, runs on CPU).
        try:
            import pywhispercpp  # noqa: F401
            return "whisper_cpp"
        except ImportError:
            return "whisper"

    def tts_provider(self) -> str:
        if self.elevenlabs_api_key:
            return "elevenlabs"
        if self.openai_api_key:
            return "openai"
        return "edge_tts"

    def search_provider(self) -> str:
        if self.tavily_api_key:
            return "tavily"
        return "duckduckgo"

    def describe(self) -> dict:
        """Human-readable summary of active providers for the setup panel."""
        return {
            "llm": self.llm_provider(),
            "stt": self.stt_provider(),
            "tts": self.tts_provider(),
            "search": self.search_provider(),
            "ollama_model": self.ollama_model,
            "ollama_vision_model": self.get_ollama_model("vision"),
            "ollama_text_model":   self.get_ollama_model("text"),
        }

    # ── Ollama runtime model selection ───────────────────────────────────

    def get_ollama_model(self, kind: str = "vision") -> str:
        """Return the active model for the given kind ("vision" | "text").

        Reads runtime override from NOVADESK_OLLAMA_VISION_MODEL /
        NOVADESK_OLLAMA_TEXT_MODEL first, then the dataclass field, then the
        legacy single-model knob.
        """
        env_key = "NOVADESK_OLLAMA_VISION_MODEL" if kind == "vision" else "NOVADESK_OLLAMA_TEXT_MODEL"
        runtime = os.environ.get(env_key, "").strip()
        if runtime:
            return runtime
        return self.ollama_vision_model if kind == "vision" else self.ollama_text_model

    def set_ollama_model(self, kind: str, name: str) -> None:
        """Runtime switch for vision/text Ollama model. Persists for the session."""
        if kind not in ("vision", "text"):
            return
        env_key = "NOVADESK_OLLAMA_VISION_MODEL" if kind == "vision" else "NOVADESK_OLLAMA_TEXT_MODEL"
        os.environ[env_key] = (name or "").strip()
        # Mirror onto the dataclass so describe() picks it up immediately
        if kind == "vision":
            self.ollama_vision_model = name
        else:
            self.ollama_text_model = name


# Singleton
cfg = Config()
