# NovaDesk QA Notes

## 2026-07-05 - Persistent launcher and functional control center

- Root cause: selecting option 2 ran the Qt event loop in the launcher process,
  so the terminal could not request another choice until the GUI exited.
- The launcher now starts NovaDesk in a managed child process and immediately
  returns to the numbered prompt. Option 2 opens/toggles the main window;
  diagnostics and exit remain usable afterward.
- Replaced every placeholder page with functional controls: provider selection,
  live model selection/refresh, shortcut fields, skill discovery/reload,
  automation safety toggles, and secret-redacted diagnostics.
- `.env` was treated as authoritative. Two `OPENAI_API_KEY` entries were found:
  the first authenticated successfully and the later entry returned 401. The
  invalid duplicate was removed without printing either value.
- Live model authentication: Groq 17, OpenRouter 340, OpenAI 42, NVIDIA 121,
  Gemini 39. Perplexity still returns HTTP 401 and requires a replacement key.
- Manual launcher flow `2, 3, 4` returned to the prompt after every action.
- Real `Ctrl+Alt+M` smoke test kept the process alive and produced zero stderr.
- Regression suite: 18/18 passing; compile and hardcoded-secret scans clean.
- Visual evidence: `test-results/main-window-providers.png` and
  `test-results/main-window-models.png`.

## 2026-07-05 - Main window crash

### Initial finding

`Ctrl+Alt+M` was registered through the keyboard hook and invoked
`CommandPalette.toggle()` directly from the hook worker thread. Qt widgets must
only be manipulated on the Qt UI thread, making this path crash-prone.

### Fix

- Replaced the hotkey target with a full native `NovaDeskMainWindow`.
- Added `UiHotkeyBridge`; the keyboard hook emits a Qt signal and the main
  window toggles on the UI thread.
- Added seven numbered control-center sections and standard Windows
  minimize/maximize/close controls.
- Added a numbered terminal launcher. Empty Enter and option 1 start NovaDesk;
  option 2 starts with the control center visible.

### Provider configuration

- Added Groq, OpenRouter, Perplexity, and NVIDIA configuration fields.
- Added a shared OpenAI-compatible streaming adapter.
- Added live model discovery for the four providers.
- Live model-list checks: Groq, OpenRouter, NVIDIA, Gemini, and the secondary
  OpenAI credential succeeded. The supplied primary OpenAI and Perplexity
  credentials returned HTTP 401.
- The validated secondary OpenAI credential is active; the original is retained
  under `OPENAI_PRIMARY_API_KEY` for the user to rotate or remove.

### Verification

- 16 unit/UI contract tests pass.
- Actual Windows process stayed alive before and after two `Ctrl+Alt+M` toggles.
- Main window title was detected as `NovaDesk - AI Companion`.
- Empty-Enter launcher test started NovaDesk and produced zero stderr.
- No API credentials were found outside ignored `.env` files.
- Screenshot: `test-results/novadesk-main-window.png`.

### Remaining security action

All credentials pasted into chat must be rotated. The Perplexity credential and
the original primary OpenAI credential are currently rejected with HTTP 401.
