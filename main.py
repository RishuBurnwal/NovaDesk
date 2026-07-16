"""
NovaDesk for Windows — Entry Point.
Boots Qt, spawns overlay+panel+tray, starts ambient mic listener, binds hotkey.
"""

import os
import subprocess
import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt

from config import cfg
from ui.tray import TrayManager
from ui.panel import CompanionPanel, AppState
from ui.main_window import NovaDeskMainWindow, UiHotkeyBridge
from ui.command_palette import CommandPalette
from ui.overlay import (
    CursorOverlay, MODE_IDLE, MODE_LISTENING, MODE_THINKING, MODE_SPEAKING
)
from hotkey import GlobalHotkeyMonitor, StopHotkey
from companion_manager import CompanionManager


STATE_TO_CURSOR_MODE = {
    AppState.IDLE:      MODE_IDLE,
    AppState.LISTENING: MODE_LISTENING,
    AppState.THINKING:  MODE_THINKING,
    AppState.SPEAKING:  MODE_SPEAKING,
}


def _copilot_login_flow(tray, panel, manager):
    """Run the GitHub device-flow login in a worker thread so the UI stays live."""
    import asyncio, threading
    from ai.github_copilot_provider import device_login

    def _on_code(user_code: str, verification_uri: str):
        """Called as soon as the device code arrives — display it in the panel."""
        msg = (
            f"GitHub Copilot Sign-In\n\n"
            f"1. Visit: {verification_uri}\n"
            f"2. Enter code:  {user_code}\n"
            f"3. Click Authorize — NovaDesk will sign in automatically."
        )
        # Show in panel (cross-thread safe via Qt signal)
        panel.show_copilot_code(user_code, verification_uri)
        tray.show_notification("GitHub Copilot — enter this code", user_code)

    def _worker():
        try:
            asyncio.run(device_login(on_code=_on_code))
            tray.show_notification(
                "GitHub Copilot",
                "Signed in! Refreshing model list…"
            )
            manager.refresh_copilot_models()
        except Exception as e:
            tray.show_notification("Copilot login failed", str(e))
            panel.show_copilot_error(str(e))

    threading.Thread(target=_worker, daemon=True).start()


def normalize_menu_choice(value: str) -> str:
    """Map numbered launcher input; empty Enter intentionally starts NovaDesk."""
    return {
        "": "start",
        "1": "start",
        "2": "menu",
        "3": "diagnostics",
        "4": "exit",
    }.get((value or "").strip().lower(), "start")


def _spawn_novadesk(show_menu: bool = False):
    args = [sys.executable, str(Path(__file__).resolve()), "--start"]
    if show_menu:
        args.append("--show-menu")
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(args, cwd=str(Path(__file__).resolve().parent), creationflags=creationflags)


def _signal_show_menu():
    """Write a signal file that the running NovaDesk process watches for."""
    sig_path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "NovaDesk" / "show_menu.signal"
    sig_path.parent.mkdir(parents=True, exist_ok=True)
    sig_path.write_text("show", encoding="utf-8")


def launcher_loop(input_fn=input, output_fn=print, spawn_fn=None) -> int:
    """Persistent numbered launcher; GUI runs in a child so choices remain usable."""
    spawn_fn = spawn_fn or _spawn_novadesk
    process = None
    while True:
        output_fn("\nNovaDesk\n1. Start NovaDesk [default]\n2. Open main menu\n3. Diagnostics\n4. Exit")
        try:
            action = normalize_menu_choice(input_fn("Select option [1]: "))
        except (EOFError, KeyboardInterrupt):
            action = "exit"
        running = process is not None and process.poll() is None
        if action in ("start", "menu"):
            if not running:
                process = spawn_fn(show_menu=action == "menu")
                output_fn("NovaDesk started. Launcher menu remains available.")
            elif action == "menu":
                # First try the signal file (most reliable)
                try:
                    _signal_show_menu()
                    output_fn("Show-menu signal sent to running NovaDesk.")
                except Exception:
                    pass
                # Also try keyboard shortcut as fallback
                try:
                    import keyboard
                    keyboard.press_and_release(cfg.menu_hotkey)
                    output_fn("Ctrl+Alt+M sent to running NovaDesk.")
                except Exception as exc:
                    output_fn(f"Note: keyboard toggle failed ({type(exc).__name__}) — use Ctrl+Alt+M manually")
            else:
                output_fn("NovaDesk is already running.")
            continue
        if action == "diagnostics":
            output_fn(f"Active provider: {cfg.llm_provider()}")
            output_fn("Configured providers: " + ", ".join(cfg.available_llm_providers()))
            continue
        if running:
            process.terminate()
        return 0


def run_app(show_main_window: bool = False):
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("NovaDesk")
    app.setApplicationDisplayName("NovaDesk - AI Companion")

    # ── Core components ───────────────────────────────────────────────────────
    manager = CompanionManager()
    panel   = CompanionPanel()
    main_window = NovaDeskMainWindow()
    command_palette = CommandPalette()
    hotkey_bridge = UiHotkeyBridge()
    overlay = CursorOverlay()
    tray    = TrayManager()

    # ── Wire signals ──────────────────────────────────────────────────────────

    # State changes → Panel + Tray + Cursor
    def _on_state(state: AppState):
        panel.set_state(state)
        tray.set_state_icon(state.name.lower())
        overlay.set_mode(STATE_TO_CURSOR_MODE.get(state, MODE_IDLE))

    manager.sig_state_changed.connect(_on_state)

    # Response streaming → panel + command palette + main window
    manager.sig_response_chunk.connect(panel.append_response_chunk)
    manager.sig_response_chunk.connect(command_palette.append_response_chunk)
    manager.sig_response_chunk.connect(main_window.append_response_chunk)

    # Audio level → cursor waveform (+ panel meter)
    manager.sig_audio_level.connect(panel.set_audio_level)
    manager.sig_audio_level.connect(overlay.set_audio_level)

    # Pointing directives
    manager.sig_point_at.connect(overlay.point_at)
    manager.sig_point_hold.connect(overlay.set_point_hold)
    manager.sig_point_release.connect(overlay.release_point)

    # Whiteboard annotations (legacy per-shape signals)
    manager.sig_arrow.connect(overlay.add_arrow)
    manager.sig_circle.connect(overlay.add_circle)
    manager.sig_underline.connect(overlay.add_underline)
    manager.sig_label.connect(overlay.add_text)
    # Teaching drawings — generic shape channel with progressive animation
    manager.sig_draw.connect(overlay.add_shape)
    manager.sig_clear_drawings.connect(overlay.clear_annotations)

    # Errors
    manager.sig_error.connect(
        lambda e: tray.show_notification("NovaDesk error", str(e))
    )

    # Panel → Manager
    panel.on_model_changed.connect(manager.set_model)

    def _on_doc_dropped(path: str):
        ok = manager.attach_document(path)
        tray.show_notification(
            "Document Attached" if ok else "Attach failed",
            f"{path}\nAsk NovaDesk about it now." if ok else
            "Couldn't read that file."
        )
    panel.on_document_dropped.connect(_on_doc_dropped)

    # Tray → UI / Manager
    tray.on_show_panel.connect(panel.show)
    tray.on_hide_panel.connect(panel.hide)
    main_window.on_submit_text.connect(manager.submit_text)
    main_window.on_microphone_pressed.connect(manager.on_hotkey_press)
    main_window.on_microphone_released.connect(manager.on_hotkey_release)
    main_window.on_screen_sharing.connect(manager.set_screen_sharing)
    def _set_system_enabled(enabled: bool):
        manager.set_system_enabled(enabled)
        overlay.setVisible(enabled)
        command_palette.setEnabled(enabled)
        panel.setEnabled(enabled)
        tray.show_notification("NovaDesk", "Enabled" if enabled else "Paused — cursor and AI input are off")
    main_window.on_system_enabled.connect(_set_system_enabled)
    hotkey_bridge.toggle_requested.connect(main_window.toggle)
    tray.on_toggle_search.connect(manager.set_web_search)
    tray.on_toggle_wake_word.connect(manager.set_wake_word)
    tray.on_toggle_slow_mode.connect(manager.set_slow_mode)
    tray.on_toggle_slow_mode.connect(overlay.set_slow_mode)
    tray.on_toggle_quiz_mode.connect(manager.set_quiz_mode)
    tray.on_toggle_privacy.connect(manager.set_privacy_guard)
    tray.on_toggle_code_mode.connect(manager.set_code_mode_auto)
    tray.on_toggle_multilang.connect(manager.set_multilang)
    tray.on_toggle_journal.connect(manager.set_journal)
    tray.on_toggle_ocr.connect(manager.set_ocr_enabled)

    # Lesson recording
    def _record_start():
        out = manager.start_recording()
        tray.show_notification(
            "Lesson Recording",
            f"Recording to:\n{out}" if out else
            "Failed — install imageio[ffmpeg]: pip install imageio imageio-ffmpeg"
        )
    def _record_stop():
        out = manager.stop_recording()
        if out:
            tray.show_notification("Lesson saved", out)
    tray.on_record_start.connect(_record_start)
    tray.on_record_stop.connect(_record_stop)
    manager.sig_recording_state.connect(
        lambda on, _path: tray.set_recording_state(on)
    )

    # Workflow capture
    def _wf_start():
        ok = manager.workflow_start()
        tray.show_notification(
            "Workflow Capture",
            "Recording your clicks + keys. Stop from tray when done."
            if ok else "Install pynput: pip install pynput"
        )
    def _wf_stop():
        summary = manager.workflow_stop()
        if summary:
            tray.show_notification(
                "Workflow Captured",
                "Sent to NovaDesk as context. Ask: 'what did I just do?'"
            )
            # Stash as an attached doc so the next question sees it
            manager._attached_docs.append(("recorded_workflow.txt", summary))
    tray.on_workflow_start.connect(_wf_start)
    tray.on_workflow_stop.connect(_wf_stop)

    # Live collab
    tray.on_collab_start.connect(manager.collab_start_host)
    def _collab_join():
        from PyQt6.QtWidgets import QInputDialog
        code, ok = QInputDialog.getText(None, "Join Live Session",
                                        "Enter 6-character session code:")
        if ok and code:
            manager.collab_join(code.strip())
    tray.on_collab_join.connect(_collab_join)

    # Journal folder
    def _open_journal():
        import os, subprocess
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        path = os.path.join(base, "NovaDesk")
        try:
            os.startfile(path)
        except Exception:
            subprocess.Popen(["explorer", path])
    tray.on_journal_open.connect(_open_journal)

    # Attach document (drag-drop alternative — file picker)
    def _attach_doc():
        from PyQt6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            None, "Attach a document for NovaDesk",
            "", "Documents (*.pdf *.docx *.txt *.md *.csv)"
        )
        if path:
            ok = manager.attach_document(path)
            tray.show_notification(
                "Document Attached",
                f"{path}\nAsk NovaDesk about it now." if ok else
                "Couldn't read that file."
            )
    tray.on_attach_doc.connect(_attach_doc)

    def _switch(name: str):
        manager.set_active_provider(name)
        panel.refresh_for_provider(name)       # repopulate model dropdown + badge
        try:
            from ai.model_registry import cached_models
            main_window.set_models(name, cached_models(name))
        except Exception:
            main_window.set_models(name, [])
        tray.rebuild_menu()                    # tick mark moves to new provider
        tray.show_notification("NovaDesk", f"Switched to {name}")
        model = main_window.selected_model_id()
        main_window.set_ai_context(name, model)
        command_palette.set_ai_context(name, model)

    tray.on_switch_provider.connect(_switch)
    main_window.on_provider_changed.connect(_switch)
    def _set_model(model: str):
        manager.set_model(model)
        provider = cfg.llm_provider()
        main_window.set_ai_context(provider, model)
        command_palette.set_ai_context(provider, model)
    main_window.on_model_changed.connect(_set_model)
    main_window.on_refresh_models.connect(manager.refresh_provider_models)
    main_window.on_skill_changed.connect(
        lambda skill: (main_window.set_ai_context(cfg.llm_provider(), main_window.selected_model_id(), skill),
                       command_palette.set_ai_context(cfg.llm_provider(), main_window.selected_model_id(), skill))
    )

    # Command palette wiring
    command_palette.on_submit_text.connect(manager.submit_text)
    command_palette.on_microphone_pressed.connect(manager.on_hotkey_press)
    command_palette.on_microphone_released.connect(manager.on_hotkey_release)
    main_window.on_submit_text.connect(manager.submit_text)
    main_window.on_microphone_pressed.connect(manager.on_hotkey_press)
    main_window.on_microphone_released.connect(manager.on_hotkey_release)
    tray.on_stop.connect(manager.stop)
    tray.on_copilot_login.connect(lambda: _copilot_login_flow(tray, panel, manager))
    tray.on_copilot_refresh.connect(manager.refresh_copilot_models)

    # When the live model list arrives, repopulate the panel + show a toast
    def _on_copilot_models_done(count: int):
        if cfg.llm_provider() == "copilot":
            panel.refresh_for_provider("copilot")
            try:
                from ai.github_copilot_provider import cached_models as _copilot_models
                main_window.set_models("copilot", _copilot_models())
            except Exception:
                pass
        tray.show_notification(
            "GitHub Copilot",
            f"Loaded {count} models from your seat. Free models are tagged "
            f"in the Model dropdown."
        )
    manager.sig_copilot_models_done.connect(_on_copilot_models_done)

    # Live model auto-refresh for Claude / OpenAI / Gemini (30-day cache).
    # Repopulate the panel whenever a refresh lands.
    def _on_models_refreshed(provider: str, count: int):
        if cfg.llm_provider() == provider:
            panel.refresh_for_provider(provider)
            try:
                from ai.model_registry import cached_models
                main_window.set_models(provider, cached_models(provider))
            except Exception:
                pass
    manager.sig_models_refreshed.connect(_on_models_refreshed)
    try:
        from ai.model_registry import cached_models
        main_window.set_models(cfg.llm_provider(), cached_models(cfg.llm_provider()))
    except Exception:
        main_window.set_models(cfg.llm_provider(), [])

    # Restore the persisted active model (if any) so the user's model
    # selection survives restarts.
    persisted_model = cfg.active_model()
    if persisted_model:
        manager.set_model(persisted_model)
        main_window.set_ai_context(cfg.llm_provider(), persisted_model)
        command_palette.set_ai_context(cfg.llm_provider(), persisted_model)

    # ── Ollama multi-model wiring ─────────────────────────────────────────
    tray.on_ollama_set_model.connect(manager.set_ollama_model)
    tray.on_ollama_pull.connect(manager.pull_ollama_model)
    tray.on_ollama_refresh.connect(manager.refresh_ollama_models)

    # When the installed-model list arrives, push it into the tray submenu
    manager.sig_ollama_models.connect(tray.set_ollama_models)
    def _on_ollama_models(classified: dict):
        models = [
            {"id": name, "label": name, "vision": kind == "vision"}
            for kind in ("vision", "text")
            for name in classified.get(kind, [])
        ]
        main_window.set_models("ollama", models)
    manager.sig_ollama_models.connect(_on_ollama_models)

    # Surface pull progress as tray toasts so students see download status
    def _on_ollama_pull_status(name: str, status: str):
        tray.show_notification("Ollama", status)
    manager.sig_ollama_pull_status.connect(_on_ollama_pull_status)

    # First-run: poll Ollama if it's the active provider so the menu
    # actually shows installed models from the start.
    if cfg.llm_provider() == "ollama":
        manager.refresh_ollama_models()

    # Setup wizard (re-run) + diagnostics
    def _run_setup_again():
        from ui.setup_wizard import SetupWizard
        wiz = SetupWizard()
        wiz.show()
        _setup_keepalive[0] = wiz
    tray.on_run_setup.connect(_run_setup_again)

    def _save_diagnostics():
        import datetime, json, platform, traceback
        from ai import ollama_bootstrap as ob
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        out = Path(base) / "NovaDesk" / f"diagnostics-{datetime.datetime.now():%Y%m%d-%H%M%S}.txt"
        try:
            providers_d = cfg.describe()
        except Exception:
            providers_d = {}
        report = []
        report.append(f"NovaDesk diagnostics — {datetime.datetime.now().isoformat()}")
        report.append(f"Python: {sys.version.split()[0]}")
        report.append(f"Platform: {platform.platform()}")
        report.append(f"Active LLM: {providers_d.get('llm', '?')}")
        report.append(f"STT: {providers_d.get('stt', '?')}  TTS: {providers_d.get('tts', '?')}")
        report.append("")
        report.append("─── Ollama ───")
        try:
            report.append(f"Host: {cfg.ollama_host}")
            report.append(f"Text model:   {cfg.ollama_text_model}")
            report.append(f"Vision model: {cfg.ollama_vision_model}")
            report.append(f"Binary on PATH: {ob.is_ollama_installed()}")
            report.append(f"Server reachable: {ob.is_ollama_running()}")
            if ob.is_ollama_running():
                report.append(f"Installed models: {ob.list_installed_models()}")
        except Exception:
            report.append(traceback.format_exc())
        report.append("")
        report.append("─── GitHub Copilot ───")
        try:
            from ai.github_copilot_provider import is_authenticated, _token_path
            report.append(f"Token file: {_token_path()}  exists={_token_path().exists()}")
            report.append(f"Authenticated: {is_authenticated()}")
        except Exception:
            report.append(traceback.format_exc())
        try:
            out.write_text("\n".join(report), encoding="utf-8")
            tray.show_notification("Diagnostics saved", str(out))
            try:
                os.startfile(str(out))
            except Exception:
                pass
        except Exception as e:
            tray.show_notification("Diagnostics failed", str(e))
    tray.on_diagnostics.connect(_save_diagnostics)

    tray.on_quit.connect(lambda: (manager.shutdown(), app.quit()))

    # ── Global hotkeys ────────────────────────────────────────────────────────
    # Push-to-talk (PTT)
    hotkey = GlobalHotkeyMonitor(
        on_press=manager.on_hotkey_press,
        on_release=manager.on_hotkey_release,
    )
    hotkey.start()

    # Main menu toggle (Ctrl+Alt+M)
    menu_hotkey = StopHotkey(on_stop=hotkey_bridge.request_toggle, key=cfg.menu_hotkey)
    menu_hotkey.start()

    # Command palette toggle (bound to PTT key but shows palette instead)
    # The palette is toggled via a separate keyboard shortcut: Ctrl+Alt+Space
    palette_bridge = UiHotkeyBridge()
    palette_bridge.toggle_requested.connect(command_palette.toggle)

    try:
        palette_hotkey = StopHotkey(on_stop=palette_bridge.request_toggle, key="ctrl+alt+space")
        palette_hotkey.start()
    except Exception:
        pass  # ctrl+alt+space may conflict on some systems — non-fatal

    # Screenshot hotkey (Ctrl+Alt+S)
    try:
        screenshot_hotkey = StopHotkey(
            on_stop=lambda: manager.submit_text("Take a screenshot and describe what you see"),
            key=cfg.screenshot_hotkey,
        )
        screenshot_hotkey.start()
    except Exception:
        pass

    # Privacy guard toggle (Ctrl+Alt+P)
    try:
        def _toggle_privacy():
            current = manager._privacy_guard
            manager.set_privacy_guard(not current)
            tray.show_notification(
                "NovaDesk",
                f"Privacy Guard {'ON' if not current else 'OFF'}"
            )
        privacy_hotkey = StopHotkey(on_stop=_toggle_privacy, key=cfg.privacy_hotkey)
        privacy_hotkey.start()
    except Exception:
        pass

    # Workflow capture toggle (Ctrl+Alt+W)
    try:
        _wf_running = [False]
        def _wf_toggle():
            if _wf_running[0]:
                _wf_stop()
                _wf_running[0] = False
            else:
                _wf_start()
                _wf_running[0] = True
        workflow_hotkey = StopHotkey(on_stop=_wf_toggle, key=cfg.workflow_hotkey)
        workflow_hotkey.start()
    except Exception:
        pass

    # Lesson recording toggle (Ctrl+Alt+R)
    try:
        _rec_running = [False]
        def _rec_toggle():
            if _rec_running[0]:
                _record_stop()
                _rec_running[0] = False
            else:
                _record_start()
                _rec_running[0] = True
        record_hotkey = StopHotkey(on_stop=_rec_toggle, key=cfg.record_hotkey)
        record_hotkey.start()
    except Exception:
        pass

    # Esc = cancel current generation
    stop_key = StopHotkey(on_stop=manager.stop, key="esc")
    stop_key.start()

    # ── Show UI + start listener ──────────────────────────────────────────────
    overlay.show()        # persistent overlay (cursor follow)
    if show_main_window:
        # Use a short delay so the event loop is running before we grab focus.
        # This beats Windows focus-steal prevention.
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(500, main_window.show_window)
    # Panel is hidden by default — user can open it from the tray menu if needed
    manager.start()        # begin ambient mic + wake-word scanning

    # ── Signal-file watcher (IPC from launcher "Open main menu" option) ───────
    _sig_path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "NovaDesk" / "show_menu.signal"
    def _check_signal_file():
        try:
            if _sig_path.exists():
                _sig_path.unlink(missing_ok=True)
                main_window.show_window()
        except Exception:
            pass
    _sig_timer = __import__("PyQt6.QtCore", fromlist=["QTimer"]).QTimer()
    _sig_timer.timeout.connect(_check_signal_file)
    _sig_timer.start(1000)   # poll every 1 second
    # Keep reference to prevent GC
    _keepalive = [_sig_timer]


    providers = cfg.describe()
    tray.show_notification(
        "NovaDesk is running",
        f"Say 'NovaDesk' or hold {cfg.hotkey}  |  LLM: {providers['llm']}",
    )

    # ── First-run setup wizard ────────────────────────────────────────────────
    # Show the Ollama install / model pull walkthrough on the first launch.
    # If everything is already wired up, the helper is a no-op.
    try:
        from ui.setup_wizard import maybe_show_setup_wizard, SetupWizard

        # Force-show via env var (handy for testing).
        if os.environ.get("NOVADESK_FORCE_SETUP", "").strip() in ("1", "true", "yes"):
            wiz = SetupWizard()
            wiz.show()
            _setup_keepalive[0] = wiz
        else:
            wiz = maybe_show_setup_wizard()
            if wiz is not None:
                _setup_keepalive[0] = wiz   # keep a reference so it isn't GC'd
    except Exception as e:
        print(f"[setup-wizard] skipped: {e}")

    sys.exit(app.exec())


def main():
    if "--start" in sys.argv:
        return run_app(show_main_window="--show-menu" in sys.argv)
    if "--launcher" in sys.argv:
        return launcher_loop()
    if not sys.stdin.isatty():
        return run_app()
    return launcher_loop()


# Module-level slot used to keep a reference to the setup wizard alive while
# Qt is running (PyQt will GC it otherwise and the dialog will vanish).
_setup_keepalive: list = [None]


if __name__ == "__main__":
    main()
