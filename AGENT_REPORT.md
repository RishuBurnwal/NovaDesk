# NovaDesk QA Report - 2026-07-05

## Latest correction

The numbered launcher is now persistent instead of being consumed by the Qt
event loop. The main control center no longer contains placeholder pages: users
can select configured AI providers, choose cached/live models, refresh catalogs,
inspect and edit shortcut fields, reload skills, configure automation safety
toggles, and view redacted diagnostics. Modified `.env` values are used without
displaying secrets. Five configured provider model APIs authenticate; the
Perplexity credential returns HTTP 401 and must be replaced.

The reported menu-hotkey crash is fixed. `Ctrl+Alt+M` now opens the full native
NovaDesk control center through a thread-safe Qt signal bridge. The numbered CLI
launcher defaults to starting NovaDesk when Enter is pressed. Requested API
credentials were stored only in `.env`; five provider model endpoints were
successfully verified, while Perplexity and the original OpenAI credential need
rotation. The focused regression suite passes 16/16 tests, actual Windows launch
and hotkey smoke tests produced zero stderr, and no hardcoded credentials were
found outside `.env`.
