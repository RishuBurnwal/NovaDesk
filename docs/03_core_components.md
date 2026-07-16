# NovaDesk — Core Components

## Component Hierarchy

```
main.py (Entry Point)
├── CompanionManager (Async State Machine / Orchestrator)
│   ├── AmbientListener (Mic Stream + Wake Word)
│   ├── STT Providers (Deepgram / OpenAI / whisper.cpp / Faster-Whisper)
│   ├── LLM Providers (Claude / OpenAI / Gemini / Copilot / Ollama / Chaty / Grok)
│   ├── TTS Providers (ElevenLabs / OpenAI / Edge TTS)
│   ├── Screen Capture (mss multi-monitor)
│   ├── Element Locators (UIA / OCR / Vision Grid)
│   ├── Web Search (DuckDuckGo / Tavily)
│   ├── Skills System (.txt instruction skills)
│   ├── Journal (SQLite + SM-2 spaced repetition)
│   └── Tutor Features (code mode, multilingual, OCR, recording, collab)
├── CursorOverlay (Transparent Qt Window)
│   ├── Cursor Spring (follows real cursor)
│   ├── Visual States (idle/listening/thinking/speaking)
│   ├── Pointer Animation (bezier flight + dwell + return)
│   └── Whiteboard Annotations (progressive strokes)
├── CompanionPanel (Floating Chat Widget)
│   ├── Status Display, Waveform, Response Text
│   ├── Model Selector Dropdown
│   └── Drag-Drop Document Support
├── NovaDeskMainWindow (Premium Settings UI)
│   ├── AI Setup (provider/model selection)
│   ├── Shortcuts, Skills, Automation, Diagnostics
│   └── Updates (GitHub release checker)
├── CommandPalette (Chrome-Style Input)
│   ├── Text Query + Mic Button
│   ├── Skill Picker
│   └── Thinking Dots + Response Area
└── TrayManager (System Tray Icon + Menu)
    ├── Provider Switcher
    ├── Tutor Mode Toggles
    ├── Journal / Recording / Workflow Capture
    └── Setup & Diagnostics
```

## Component Details

### 1. CompanionManager (`companion_manager.py`)
- **Role**: Central async state machine orchestrating all input → processing → output pipeline
- **States**: IDLE → LISTENING → THINKING → SPEAKING → IDLE
- **Signals**: PyQt signals for cross-thread UI updates (response chunks, audio levels, pointing)
- **Key Features**:
  - Automatic provider fallback chain on LLM errors
  - Two-stage screenshot re-request loop (AI can request fresh screenshots)
  - Teacher-paced narrated playback with synchronized drawing
  - Per-app conversation memory (last 20 messages per window)
  - Automatic action-plan confirmation flow

### 2. LLM Providers (`ai/`)
- **Base**: `BaseLLMProvider` ABC with `stream_response()` and `health_check()`
- **Claude** (`claude_provider.py`): Anthropic SDK, Computer Use tool for pixel-precise pointing
- **OpenAI** (`openai_provider.py`): AsyncOpenAI SDK, vision via image_url data URIs
- **Gemini** (`gemini_provider.py`): REST SSE streaming, API key in query param
- **Copilot** (`github_copilot_provider.py`): Device-flow OAuth + live model discovery
- **Ollama** (`ollama_provider.py`): Local HTTP API, auto-switches vision/text model slots
- **Chaty** (`chaty_provider.py`): Anthropic-compatible API at api.chaty.lol
- **Grok** (`grok_provider.py`): OpenAI-compatible at api.x.ai
- **OpenAI-Compatible** (`openai_compatible_provider.py`): Shared adapter for Groq/OpenRouter/Perplexity/NVIDIA

### 3. Audio Pipeline (`audio/`)
- **AmbientListener** (`ambient_listener.py`): Continuous mic stream, VAD-based speech detection, wake-word via tiny whisper
- **STT**: 4 providers — Deepgram (cloud API), OpenAI Whisper (cloud API), whisper.cpp (local GPU), official Whisper (local CPU)
- **TTS**: 3 providers — ElevenLabs (premium), OpenAI TTS (cloud), Edge TTS (free, 400+ voices)
- **Playback** (`playback.py`): PyAV MP3 decoder + sounddevice output with mid-stream Event cancellation

### 4. UI Layer
- **CursorOverlay** (`ui/overlay.py`): Full-screen transparent window, triangle cursor buddy, bezier flight animation, progressive stroke annotation system, waveform bars, thinking spinner, speech bubble
- **CompanionPanel** (`ui/panel.py`): Glass-morphism floating panel, waveform widget, scrollable response, PTT button, model dropdown
- **MainWindow** (`ui/main_window.py`): Premium dark-theme settings center, 7 tabbed pages, model fetch threads, live diagnostics tests
- **CommandPalette** (`ui/command_palette.py`): Chrome-style unified input, skill picker, mic ring, thinking dots, glass painting
- **TrayManager** (`ui/tray.py`): System tray icon, full context menu, dynamic Ollama submenu, toggle plumbing

### 5. Skills System (`skills/`)
- **Loader** (`txt_loader.py`): Parses `.txt` skill files from bundled `skills/txt/` and `~/.novadesk/skills/`
- **Executor** (`txt_executor.py`): Validates + executes JSON action plans via PyAutoGUI (desktop) + Playwright (browser)
- **Browser Automation** (`browser_automation.py`): Sandboxed Playwright manager with URL whitelist, selector sanitization, script safety checks
- **Router** (`skills/__init__.py`): Slash-command + regex trigger matching with priority, prefix, and reverse-prefix strategies

### 6. Tutor Features (`tutor_features/`)
- **journal.py**: SQLite knowledge journal with SM-2 spaced repetition
- **pdf_context.py**: PDF/DOCX/TXT text extraction for drag-drop attachments
- **unlimited_ocr.py**: Baidu Unlimited-OCR via HuggingFace Transformers (GPU-only)
- **code_mode.py**: IDE window detection and code-specialist prompt addendum
- **lesson_recorder.py**: Screen MP4 capture + Markdown transcript via imageio-ffmpeg
- **multilang.py**: Language detection and Edge TTS voice switching
- **workflow_capture.py**: Click/keystroke recorder via pynput
- **collab.py**: WebRTC session skeleton (stub — needs signalling server)

### 7. Pointing Pipeline (`ai/`)
- **Hybrid Pointer** (`hybrid_pointer.py`): 3-tier resolver — UIA (OS accessibility tree, ~5ms) → OCR (RapidOCR, ~300ms) → Vision LLM grid (fallback, ~1-3s)
- **Element Locator** (`element_locator.py`): Claude Computer Use API for pixel-exact coordinates
- **Universal Locator** (`universal_locator.py`): Two-stage grid annotation (Set-of-Mark) for any vision LLM
- **Figure Detector** (`figure_detector.py`): OpenCV geometric shape detection for teaching accuracy

## Configuration

| Source | Priority | Description |
|--------|----------|-------------|
| `.env` | 1 | API keys, model selection, hotkeys |
| `.env.local` | 2 | Overrides `.env` (Next.js convention) |
| Runtime env vars | 3 | `NOVADESK_ACTIVE_LLM`, `NOVADESK_OLLAMA_VISION_MODEL`, etc. |
| UI toggles | 4 | Tray menu switches (search, wake word, slow mode, etc.) |
