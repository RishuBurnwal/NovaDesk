# NovaDesk — Project Overview

## What This Project Is

**NovaDesk** is a Windows-native, screen-aware AI teaching companion built with **Python 3.11+** and **PyQt6**. It lives next to the user's cursor, listens via a hotkey or wake word, captures what's on screen, sends it to a vision-capable LLM, and speaks/points back — providing step-by-step guidance like a real tutor sitting beside you.

## Why It Exists

Users (especially students) struggle to describe their screen to generic AI assistants. NovaDesk eliminates:
- **Alt-Tab friction** — speaks to the AI without leaving your current app
- **Description burden** — the AI sees exactly what you see
- **Generic text directions** — NovaDesk *points* at buttons with pixel-precise arrows, circles, and underlines drawn directly on screen

## High-Level Architecture

```
                    ┌───────────────────────────────────────────────┐
                    │               main.py (Entry Point)            │
                    │   Boots Qt, wires all signals, starts loop     │
                    └──────────────┬────────────────────────────────┘
                                   │
            ┌──────────────────────┼──────────────────────────────┐
            ▼                      ▼                              ▼
    ┌───────────────┐    ┌──────────────────┐    ┌──────────────────────────┐
    │ CompanionPanel│    │ CompanionManager  │    │     CursorOverlay         │
    │ (GUI overlay) │    │ (Async Orchestr)  │    │  (Transparent Qt Window)  │
    └───────────────┘    └──┬───────────────┘    └──────────────────────────┘
                            │
        ┌───────────────────┼───────────────────┬────────────────────┐
        ▼                   ▼                   ▼                    ▼
 ┌──────────┐    ┌────────────────┐    ┌──────────────┐    ┌──────────────┐
 │ Ambient  │    │   LLM Provider │    │  STT Provider │    │ TTS Provider │
 │ Listener │    │  (Claude/OpenAI│    │ (Deepgram/   │    │ (ElevenLabs/ │
 │ (WakeWord)│   │   /Copilot/    │    │  Whisper/    │    │  Edge TTS/   │
 │          │    │   Ollama/etc)  │    │  whisper.cpp)│    │  OpenAI TTS) │
 └──────────┘    └────────────────┘    └──────────────┘    └──────────────┘
```

## Data Flow (End-to-End)

1. **Input**: User holds hotkey (Ctrl+Win) or says "NovaDesk" → `AmbientListener.capture()` starts buffering PCM16 audio
2. **Transcription**: PCM → `STT.transcribe()` → text
3. **Classification**: `tutor.py` classifiers check for voice commands (stop/next/repeat/journal/quiz)
4. **Context gathering**:
   - `screen.capture.capture_all_screens()` → multi-monitor JPEG
   - `tutor.active_window_title()` → current app context
   - `ai.web_search.search()` (parallel) → real-time data
   - `ai.hybrid_pointer.find_target()` or `element_locator.py` → pointing coords
5. **Prompt building**: `_build_system_prompt()` assembles all context into structured system prompt
6. **LLM call**: `BaseLLMProvider.stream_response()` → streaming text + drawing tags
7. **Rendering**:
   - Text → `Panel.append_response_chunk()` + `CommandPalette.append_response_chunk()`
   - Pointing tags → `Overlay.point_at()` (bezier flight + speech bubble)
   - Drawing tags → `Overlay.add_shape()` (progressive stroke animation)
8. **TTS**: `BaseTTS.speak()` → MP3 → audio playback with mid-stream cancellation
9. **Memory**: Q&A logged to SQLite journal with SM-2 spaced repetition

## Configuration System

- `config.py` — `@dataclass` singleton `cfg` loaded from `.env` / `.env.local`
- Priority chain for LLM providers: Groq → OpenRouter → OpenAI → Perplexity → NVIDIA → Grok → Chaty → Gemini → Claude → Copilot → Ollama
- Runtime switching via `cfg.set_active_llm(name)` — persisted to `.env`

## Key Components

| Component | File | Role |
|-----------|------|------|
| Entry Point | `main.py` | Boots Qt, wires signals, spawns all subsystems |
| State Machine | `companion_manager.py` | Async orchestrator — all business logic lives here |
| Config | `config.py` | Env loading, provider detection, persistent settings |
| Tutor Classifiers | `tutor.py` | Window detection, privacy guard, voice command parsing |
| Hotkeys | `hotkey.py` | Global keyboard hooks (push-to-talk, Esc stop) |
| LLM Providers | `ai/*.py` | Adapters for Claude, OpenAI, Gemini, Copilot, Ollama, Chaty, Grok, etc. |
| Audio Pipeline | `audio/` | STT providers, TTS providers, capture, playback |
| Screen Capture | `screen/capture.py` | Multi-monitor JPEG with DPI metadata |
| UI Overlay | `ui/overlay.py` | Cursor buddy, annotations, pointing animations |
| UI Panel | `ui/panel.py` | Floating chat panel with model selector |
| UI Main Window | `ui/main_window.py` | Premium settings window (Ctrl+Alt+M) |
| Command Palette | `ui/command_palette.py` | Chrome-style unified input (Ctrl+Alt+Space) |
| Tray | `ui/tray.py` | System tray icon + context menu |
| Skills System | `skills/` | Extensible .txt instruction skills with action execution |
| Journal | `tutor_features/journal.py` | SQLite Q&A log + SM-2 spaced repetition |
| Figure Detector | `ai/figure_detector.py` | OpenCV geometric shape detection for teaching |
