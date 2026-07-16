# NovaDesk Implementation Memory

## Operating rules

- Implement one feature at a time with a verified RED test followed by GREEN.
- Stop retrying a single blocker after five failed attempts; record the exact error here and revisit later.
- Never claim a provider, updater, or automation action works without a relevant automated or manual verification.

## Completed

### 2026-07-05 - Persistent launcher and populated main menu

- Launcher starts GUI in a child process and continues accepting numbered
  choices; `2 -> 3 -> 4` was manually verified.
- Provider, model, shortcut, skill, automation, and diagnostics pages now have
  real controls instead of placeholder labels.
- Provider/model selection is connected to `CompanionManager` and the live model
  cache refresh path.
- Removed a later invalid duplicate OpenAI environment entry; retained the first
  entry that passed HTTP authentication.
- Perplexity remains pending because the user-provided key returns HTTP 401.
- Verification: 18 tests, real hotkey process test, two UI screenshots,
  compilation, Graphify update, and secret scan.

### 2026-07-05 - Full main window and provider credentials

- Replaced the crash-prone worker-thread command-bar toggle with a thread-safe
  Qt signal bridge and full numbered native control center.
- Added default-Enter launcher behavior: Enter starts NovaDesk.
- Added Groq, OpenRouter, Perplexity, and NVIDIA compatible providers and live
  model-list refresh.
- Live checks succeeded for Groq, OpenRouter, NVIDIA, Gemini, and the secondary
  OpenAI credential. Perplexity and the original OpenAI credential returned 401
  and require rotation.
- Verification: 16 tests, real process/hotkey smoke test, blank-Enter launch,
  screenshot capture, compilation, and secret-residue scan.

### 2026-07-04 - Product rebrand

- Canonical identity: NovaDesk; publisher: RishuBurnwal.
- Renamed distribution spec and demo asset.
- Replaced product-facing legacy identifiers across source, docs, environment keys, paths, installer, and UI.
- Preserved the required upstream MIT copyright notice and added the modification copyright.
- Verification: 4 rebrand contract tests and Python compilation pass; source residue scan returns zero.
- Windows held the original workspace directory open, so its 37 children were safely moved into `C:\Users\rishu\Desktop\NovaDesk`; the old directory is empty but may remain locked until this Codex session exits.

### 2026-07-04 - Command palette

- Added a Chrome-style always-on-top command palette.
- Default menu hotkey: `Ctrl+Alt+M` via `NOVADESK_MENU_HOTKEY`.
- Supports typed queries and hold-to-talk microphone input.
- Typed input reuses the existing screen-aware query pipeline.
- Verification: 4 focused command-palette tests pass and modified modules compile.

## Pending in approved order

1. Native settings window and secure UI-managed configuration.
2. Expanded provider adapters and live model discovery.
3. Consent-gated Playwright control and tutorial mode.
4. Skill manager and live explanation screen.
5. Numbered management CLI, installer automation, and verified updater.
6. Full integration, UI, packaging, security, and coverage verification.

## Attempt ledger

- Graphify AST attempt 1: Windows multiprocessing could not spawn from `<stdin>` (`OSError: [Errno 22]`). Fixed on attempt 2 with a guarded runner file.
- Graphify report attempt 1: Windows cp1252 could not encode the arrow character. Fixed on attempt 2 by explicitly writing UTF-8.
- Workspace root rename attempt 1: Windows process handle locked the current directory. Safe child-move fallback succeeded on attempt 2.
