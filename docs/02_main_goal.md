# NovaDesk — Main Goal

## End-to-End User Outcome

NovaDesk's primary goal is to **eliminate the friction of switching context** while learning on a computer. A user working in any application (browser, IDE, video editor, document) can:

1. **Ask a question** by holding a hotkey or saying a wake word — no alt-tabbing
2. **Get shown the answer** visually — NovaDesk points at UI elements, draws arrows/circles on screen, reads fine print via OCR
3. **Learn step-by-step** — multi-step tasks are broken into "Say 'next' when ready" segments
4. **Review later** — every Q&A is logged with SM-2 spaced repetition reminders

## Correct Pipeline Behavior (End-to-End)

```
Hotkey Press/Wake Word
    → Mic Recording Starts
    → (User Speaks)
Hotkey Release / Silence Detected
    → ASR Transcription (local whisper/Deepgram/OpenAI)
    → Voice Command Classification (stop/next/repeat/journal?)
        → YES: Execute locally, return, no LLM cost
        → NO: Continue to full pipeline
    → Screen Capture (all monitors, JPEG, DPI metadata)
    → Privacy Check (sensitive window?)
        → YES: Skip screenshot
        → NO: Attach screenshot
    → Web Search (parallel, DuckDuckGo/Tavily)
    → Element Location (parallel, UIA → OCR → Vision LLM grid)
    → System Prompt Construction (all context assembled)
    → LLM Streaming (with automatic provider fallback on failure)
    → Tag Parsing ([POINT], [CIRCLE], [ARROW], etc.)
    → UI Rendering (overlay pointer + panel text)
    → TTS Playback (with mid-stream cancel)
    → Journal Logging
    → Back to IDLE
```

## Inputs and Outputs

| Input | Source | Format |
|-------|--------|--------|
| Voice | Microphone | PCM16 @ 16kHz mono |
| Text | Keyboard (command palette) | UTF-8 string |
| Screen | Multi-monitor | JPEG base64 + DPI + origin metadata |
| Window Title | Win32 API | String |
| Web Search | DuckDuckGo/Tavily | Structured text with citations |
| Attached Docs | Drag-drop (PDF/DOCX/TXT) | Extracted text |

| Output | Destination | Format |
|--------|------------|--------|
| Spoken Answer | Speakers via TTS | MP3 → PCM stream |
| Text Answer | Panel + Command Palette | Formatted text |
| Pointer | Cursor Overlay | Animated bezier flight to (x,y) |
| Drawings | Cursor Overlay | Progressive stroke shapes |
| Speech Bubble | Cursor Overlay | Tooltip on pointed element |
| Journal Entry | SQLite DB | Structured Q&A record |

## Business Value

- **Zero-cost education**: works 100% offline with Ollama + whisper.cpp
- **Accessible**: eliminates screen-reader and description barriers
- **Multi-provider**: no vendor lock-in — Claude, OpenAI, Gemini, Copilot, Ollama all supported
- **Student-friendly**: GitHub Copilot free tier, Ollama open models, SM-2 spaced repetition
