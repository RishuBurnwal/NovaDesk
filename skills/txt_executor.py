"""
skills/txt_executor.py — Executes JSON action plans returned by the AI.

The AI returns a strict JSON plan with steps like move_cursor, click, type_text, etc.
This module reads that plan and executes each step using pyautogui / keyboard.

Two execution backends:
  • PyAutoGUI  — desktop automation (mouse, keyboard, screen)
  • Playwright — browser DOM automation (navigate, click_element, type_text_element)

The executor auto-routes: browser actions go to Playwright, desktop actions go to
PyAutoGUI. This means a plan can mix both backends in the same step list.

Supported actions:
  Desktop (PyAutoGUI):
    move_cursor, mouse_down, mouse_up, click, double_click, right_click,
    drag, scroll, wait, hotkey, press_key, release_key, type_text

  Browser (Playwright):
    navigate, click_element, type_text_element, get_element_text,
    get_page_text, press_key_element, select_option, check_element,
    browser_screenshot, browser_wait
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

log = logging.getLogger("novadesk.executor")

# Import config for execution delay
from config import cfg

try:
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = max(0.01, cfg.command_execution_delay_ms / 1000.0)
    _PYAUTOGUI = True
except ImportError:
    _PYAUTOGUI = False

try:
    import keyboard as _keyboard_lib
    _KEYBOARD = True
except ImportError:
    _KEYBOARD = False


# ── Key name mapping (rubber-ducky style → pyautogui/keyboard) ─────────────────
_KEY_MAP = {
    "ENTER":        "enter",
    "TAB":          "tab",
    "SPACE":        "space",
    "ESC":          "escape",
    "ESCAPE":       "escape",
    "BACKSPACE":    "backspace",
    "DELETE":       "delete",
    "HOME":         "home",
    "END":          "end",
    "PAGE_UP":      "pageup",
    "PAGE_DOWN":    "pagedown",
    "UP":           "up",
    "DOWN":         "down",
    "LEFT":         "left",
    "RIGHT":        "right",
    "INSERT":       "insert",
    "PRINT_SCREEN": "printscreen",
    "MENU":         "apps",
    "SHIFT":        "shift",
    "CTRL":         "ctrl",
    "ALT":          "alt",
    "WIN":          "win",
    "CAPS_LOCK":    "capslock",
    "NUM_LOCK":     "numlock",
    "SCROLL_LOCK":  "scrolllock",
    "F1":  "f1",  "F2":  "f2",  "F3":  "f3",  "F4":  "f4",
    "F5":  "f5",  "F6":  "f6",  "F7":  "f7",  "F8":  "f8",
    "F9":  "f9",  "F10": "f10", "F11": "f11", "F12": "f12",
}


def _map_key(k: str) -> str:
    return _KEY_MAP.get(k.upper(), k.lower())


# ── Supported action types ─────────────────────────────────────────────────────
# Desktop actions (PyAutoGUI)
_DESKTOP_ACTIONS = {
    "move_cursor", "mouse_down", "mouse_up", "click", "double_click",
    "right_click", "drag", "scroll", "wait", "hotkey", "press_key",
    "release_key", "type_text",
}

# Browser actions (Playwright) — safer, sandboxed, DOM-aware
_BROWSER_ACTIONS = {
    "navigate",              # Open a URL in the browser
    "click_element",         # Click by CSS/text selector
    "type_text_element",     # Type into a specific input by selector
    "get_element_text",      # Extract text from an element
    "get_page_text",         # Get all visible page text
    "press_key_element",     # Press a key while the page is focused
    "select_option",         # Select from a dropdown
    "check_element",         # Check/uncheck a checkbox
    "browser_screenshot",    # Take page screenshot
    "browser_wait",          # Wait for page load / element visibility
    "browser_close",         # Close the browser
}

_ALLOWED_ACTIONS = _DESKTOP_ACTIONS | _BROWSER_ACTIONS


# ── Validation ─────────────────────────────────────────────────────────────────

def validate_action_plan(
    plan: dict,
    screen_size: tuple[int, int] | None = None,
) -> list[str]:
    """Validate untrusted model output before execution is allowed.

    Validates both desktop actions (coordinate bounds) and browser actions
    (URL schemes, selector safety). Returns a list of error strings; empty
    list = valid plan.
    """
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"]

    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        return ["steps must be a non-empty list"]

    errors: list[str] = []
    width, height = (screen_size or (None, None))

    if len(steps) > 100:
        errors.append("plan exceeds 100 steps")

    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            errors.append(f"step {index+1} must be an object")
            continue

        step_type = step.get("type", "")

        # Check action type is known
        if step_type not in _ALLOWED_ACTIONS:
            errors.append(f"step {index+1}: unsupported action '{step_type}'")

        # Desktop coordinate validation
        if step_type in _DESKTOP_ACTIONS:
            for axis, limit in (
                ("x", width), ("y", height),
                ("from_x", width), ("from_y", height),
                ("to_x", width), ("to_y", height),
            ):
                if axis not in step:
                    continue
                try:
                    value = int(step[axis])
                    if value < 0 or (limit is not None and value >= limit):
                        errors.append(
                            f"step {index+1}: {axis}={value} is outside "
                            f"the screen (max {limit})"
                        )
                except (TypeError, ValueError):
                    errors.append(f"step {index+1}: {axis} must be an integer")

        # Browser URL validation
        if step_type == "navigate":
            url = step.get("url", "")
            if not url.startswith(("http://", "https://")):
                if "." in url and " " not in url:
                    pass  # Will be auto-prefixed at runtime
                else:
                    errors.append(
                        f"step {index+1}: navigate URL must be http(s)://"
                    )

        # Browser selector safety
        if step_type in ("click_element", "type_text_element",
                         "get_element_text", "select_option",
                         "check_element"):
            selector = step.get("selector", "")
            if not selector or not isinstance(selector, str):
                errors.append(f"step {index+1}: missing or invalid 'selector'")
            elif '"' in selector or "'" in selector:
                errors.append(
                    f"step {index+1}: selector contains quotes — possible injection"
                )

        # Browser text safety
        if step_type == "type_text_element":
            text = step.get("text", "")
            if not isinstance(text, str):
                errors.append(f"step {index+1}: 'text' must be a string")
            elif len(text) > 5000:
                errors.append(f"step {index+1}: 'text' exceeds 5000 chars")

    return errors


# ── Action Executor ────────────────────────────────────────────────────────────

class ActionExecutor:
    """Executes a JSON action plan step by step using PyAutoGUI + Playwright.

    Desktop actions (click, move cursor, type_text) use PyAutoGUI.
    Browser actions (navigate, click_element, type_text_element) use Playwright.
    """

    def __init__(self, log_fn=None):
        """
        :param log_fn: Optional callable(str) to receive status messages.
        """
        self._log = log_fn or (lambda msg: None)
        self._browser = None  # Lazy-initialised PlaywrightManager

    def log(self, msg: str):
        self._log(msg)

    # ── Public API ─────────────────────────────────────────────────────────────

    async def execute_plan(
        self,
        plan: dict | str,
        *,
        confirmed: bool = False,
        skip_confirmation: bool = False,
    ) -> str:
        """
        Execute a complete JSON action plan.

        Args:
            plan:              JSON action plan as dict or raw string.
            confirmed:         If True, execute immediately without waiting for
                               user confirmation. If False, return a confirmation
                               prompt (unless skip_confirmation is True).
            skip_confirmation: If True, execute without confirmation even when
                               confirmed=False. This is used when the caller has
                               already confirmed via another mechanism.

        Returns:
            A summary string of what was done (or why it wasn't).
        """
        if isinstance(plan, str):
            plan = _extract_json(plan)

        if not isinstance(plan, dict):
            return "Error: Invalid plan — could not parse JSON"

        errors = validate_action_plan(plan)
        if errors:
            return "Error: Unsafe or invalid action plan\n" + "\n".join(
                f"  • {e}" for e in errors
            )

        if not confirmed and not skip_confirmation:
            goal = plan.get("goal", "Execute automation plan")
            steps = plan.get("steps", [])
            step_summary = "\n".join(
                f"  {i+1}. {s.get('type', '?')}: {_step_summary(s)[:60]}"
                for i, s in enumerate(steps[:8])
            )
            if len(steps) > 8:
                step_summary += f"\n  … and {len(steps) - 8} more steps"
            return (
                f"🔍 **Plan ready: {goal}**\n\n"
                f"Steps ({len(steps)} total):\n{step_summary}\n\n"
                f"_Say 'execute' or 'do it' to run, or 'cancel' to discard._"
            )

        goal = plan.get("goal", "Execute plan")
        steps = plan.get("steps", [])
        confidence = plan.get("confidence", 1.0)
        requires_confirmation = plan.get("requires_confirmation", False)

        self.log(f"🎯 Goal: {goal}")
        self.log(f"📊 Steps: {len(steps)} | Confidence: {confidence:.0%}")

        if requires_confirmation:
            self.log("⚠️  Low confidence — proceeding cautiously")

        executed = 0
        errors_seen: list[str] = []
        delay_ms = cfg.command_execution_delay_ms
        for i, step in enumerate(steps):
            # Apply execution delay between steps (except for wait steps which
            # have their own duration). This ensures commands don't overlap.
            if i > 0 and step.get("type") != "wait" and delay_ms > 0:
                await asyncio.sleep(delay_ms / 1000.0)

            step_type = step.get("type", "unknown")
            self.log(f"  [{i+1}/{len(steps)}] {step_type}")
            try:
                result = await self._execute_step(step)
                if result:
                    self.log(f"    → {str(result)[:80]}")
                executed += 1
            except Exception as e:
                err_msg = str(e)[:120]
                self.log(f"  ❌ Step {i+1} failed: {err_msg}")
                errors_seen.append(f"step {i+1} ({step_type}): {err_msg}")
                # Stop on first error for desktop actions (could mess up the
                # screen state), but continue for browser actions (mostly harmless)
                if step_type in _DESKTOP_ACTIONS:
                    break

        summary = f"✅ Executed {executed}/{len(steps)} steps — {goal}"
        if errors_seen:
            summary += "\n⚠️  Errors:\n" + "\n".join(f"  • {e}" for e in errors_seen)
        return summary

    async def _execute_step(self, step: dict) -> str:
        """Dispatch a single step to the appropriate handler. Returns a result
        description string, or empty string if no result."""
        t = step.get("type", "")

        # ── Browser (Playwright) actions ──────────────────────────────────
        if t in _BROWSER_ACTIONS:
            return await self._execute_browser_step(t, step)

        # ── Desktop (PyAutoGUI) actions ───────────────────────────────────
        if t == "move_cursor":
            await self._move_cursor(step)
        elif t == "mouse_down":
            await self._mouse_down(step)
        elif t == "mouse_up":
            await self._mouse_up(step)
        elif t == "click":
            await self._click(step)
        elif t == "double_click":
            await self._double_click(step)
        elif t == "right_click":
            await self._right_click(step)
        elif t == "drag":
            await self._drag(step)
        elif t == "scroll":
            await self._scroll(step)
        elif t == "wait":
            await self._wait(step)
        elif t == "hotkey":
            await self._hotkey(step)
        elif t == "press_key":
            await self._press_key(step)
        elif t == "release_key":
            await self._release_key(step)
        elif t == "type_text":
            await self._type_text(step)
        else:
            self.log(f"  ⚠️  Unknown step type: {t}")
        return ""

    # ── Browser step handlers ───────────────────────────────────────────────

    async def _get_browser(self):
        """Lazy-init the Playwright browser manager."""
        if self._browser is None:
            from skills.browser_automation import PlaywrightManager
            self._browser = PlaywrightManager.get_instance()
        return self._browser

    async def _execute_browser_step(self, t: str, step: dict) -> str:
        """Execute a browser action step and return a result description."""
        browser = await self._get_browser()

        if t == "navigate":
            url = step.get("url", "")
            title = await browser.navigate(url)
            return f"Navigated to {url} — title: {title}"

        elif t == "click_element":
            selector = step.get("selector", "")
            result = await browser.click_element(selector)
            return f"Clicked '{selector}' — {result}"

        elif t == "type_text_element":
            selector = step.get("selector", "")
            text = step.get("text", "")
            delay = step.get("delay_ms", 30)
            clear = step.get("clear_first", True)
            await browser.type_text_element(selector, text, clear_first=clear, delay_ms=delay)
            return f"Typed into '{selector}' ({len(text)} chars)"

        elif t == "get_element_text":
            selector = step.get("selector", "")
            text = await browser.get_element_text(selector)
            return text or "(empty or not found)"

        elif t == "get_page_text":
            max_chars = step.get("max_chars", 8000)
            text = await browser.get_page_text(max_chars=max_chars)
            return f"({len(text)} chars extracted)"

        elif t == "press_key_element":
            key = step.get("key", "Enter")
            await browser.press_key(key)
            return f"Pressed key: {key}"

        elif t == "select_option":
            selector = step.get("selector", "")
            value = step.get("value", "")
            await browser.select_option(selector, value)
            return f"Selected option in '{selector}'"

        elif t == "check_element":
            selector = step.get("selector", "")
            checked = step.get("checked", True)
            await browser.check_element(selector, checked=checked)
            return f"{'Checked' if checked else 'Unchecked'} '{selector}'"

        elif t == "browser_screenshot":
            b64 = await browser.screenshot()
            return f"Screenshot taken ({len(b64) if b64 else 0} bytes)"

        elif t == "browser_wait":
            ms = step.get("duration_ms", 1000)
            await asyncio.sleep(ms / 1000.0)
            return f"Waited {ms}ms"

        elif t == "browser_close":
            await browser.close()
            self._browser = None
            return "Browser closed"

        return ""

    # ── Desktop step handlers ────────────────────────────────────────────────

    async def _move_cursor(self, step: dict):
        x = int(step.get("x", 0))
        y = int(step.get("y", 0))
        duration = step.get("duration_ms", 300) / 1000.0
        if _PYAUTOGUI:
            await asyncio.to_thread(pyautogui.moveTo, x, y, duration=duration)

    async def _mouse_down(self, step: dict):
        button = step.get("button", "left")
        if _PYAUTOGUI:
            await asyncio.to_thread(pyautogui.mouseDown, button=button)

    async def _mouse_up(self, step: dict):
        button = step.get("button", "left")
        if _PYAUTOGUI:
            await asyncio.to_thread(pyautogui.mouseUp, button=button)

    async def _click(self, step: dict):
        x = step.get("x")
        y = step.get("y")
        button = step.get("button", "left")
        clicks = int(step.get("clicks", 1))
        if _PYAUTOGUI:
            if x is not None and y is not None:
                await asyncio.to_thread(
                    pyautogui.click, int(x), int(y), clicks=clicks, button=button
                )
            else:
                await asyncio.to_thread(pyautogui.click, clicks=clicks, button=button)

    async def _double_click(self, step: dict):
        x = step.get("x")
        y = step.get("y")
        if _PYAUTOGUI:
            if x is not None and y is not None:
                await asyncio.to_thread(pyautogui.doubleClick, int(x), int(y))
            else:
                await asyncio.to_thread(pyautogui.doubleClick)

    async def _right_click(self, step: dict):
        x = step.get("x")
        y = step.get("y")
        if _PYAUTOGUI:
            if x is not None and y is not None:
                await asyncio.to_thread(pyautogui.rightClick, int(x), int(y))
            else:
                await asyncio.to_thread(pyautogui.rightClick)

    async def _drag(self, step: dict):
        fx = int(step.get("from_x", 0))
        fy = int(step.get("from_y", 0))
        tx = int(step.get("to_x", 0))
        ty = int(step.get("to_y", 0))
        duration = step.get("duration_ms", 800) / 1000.0
        if _PYAUTOGUI:
            await asyncio.to_thread(pyautogui.moveTo, fx, fy, duration=0.2)
            await asyncio.to_thread(pyautogui.dragTo, tx, ty, duration=duration, button="left")

    async def _scroll(self, step: dict):
        direction = step.get("direction", "down")
        amount = int(step.get("amount", 300))
        if _PYAUTOGUI:
            clicks = amount // 120
            if direction == "up":
                await asyncio.to_thread(pyautogui.scroll, clicks)
            elif direction == "down":
                await asyncio.to_thread(pyautogui.scroll, -clicks)
            elif direction == "left":
                await asyncio.to_thread(pyautogui.hscroll, -clicks)
            elif direction == "right":
                await asyncio.to_thread(pyautogui.hscroll, clicks)

    async def _wait(self, step: dict):
        ms = step.get("duration_ms", 500)
        await asyncio.sleep(ms / 1000.0)

    async def _hotkey(self, step: dict):
        if _PYAUTOGUI:
            keys = step.get("keys", [])
            mapped = [_map_key(k) for k in keys]
            await asyncio.to_thread(pyautogui.hotkey, *mapped)

    async def _press_key(self, step: dict):
        if _PYAUTOGUI:
            key = _map_key(step.get("key", ""))
            if key:
                await asyncio.to_thread(pyautogui.press, key)

    async def _release_key(self, step: dict):
        if _PYAUTOGUI:
            key = _map_key(step.get("key", ""))
            if key:
                await asyncio.to_thread(pyautogui.keyUp, key)

    async def _type_text(self, step: dict):
        text = step.get("text", "")
        delay = step.get("delay_per_key_ms", 20) / 1000.0
        if not text or not _PYAUTOGUI:
            return
        try:
            import pyperclip
            pyperclip.copy(text)
            await asyncio.to_thread(pyautogui.hotkey, "ctrl", "v")
        except Exception:
            await asyncio.to_thread(pyautogui.typewrite, text, interval=delay)


# ── Step summary helper ────────────────────────────────────────────────────────

def _step_summary(step: dict) -> str:
    """Return a short human-readable summary of a step's parameters."""
    t = step.get("type", "")
    if t == "navigate":
        return f"url={step.get('url', '')}"
    if t in ("click_element", "get_element_text", "select_option", "check_element"):
        return f"selector={step.get('selector', '')}"
    if t in ("type_text_element",):
        text = step.get("text", "")
        return f"selector={step.get('selector', '')} text={text[:40]}"
    if t in ("click", "move_cursor"):
        return f"({step.get('x', '?')}, {step.get('y', '?')})"
    if t == "type_text":
        return f"text={step.get('text', '')[:40]}"
    if t == "hotkey":
        return f"keys={step.get('keys', [])}"
    if t == "wait":
        return f"{step.get('duration_ms', 500)}ms"
    return ""


# ── JSON extraction helper ─────────────────────────────────────────────────────

def _extract_json(text: str) -> dict | None:
    """Extract a JSON object from an AI response that may contain
    markdown code fences, extra text, etc."""
    if not text:
        return None

    text = text.strip()

    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Strip markdown code fence
    for pattern in (
        r'```json\s*([\s\S]+?)\s*```',
        r'```\s*([\s\S]+?)\s*```',
    ):
        m = re.search(pattern, text, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(1))
            except json.JSONDecodeError:
                pass

    # Find first { ... } block
    start = text.find("{")
    if start != -1:
        depth = 0
        for i, ch in enumerate(text[start:], start):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except json.JSONDecodeError:
                        break

    return None


def is_action_plan(text: str) -> bool:
    """Return True if the AI response looks like a JSON action plan."""
    parsed = _extract_json(text)
    if not parsed:
        return False
    return "steps" in parsed and isinstance(parsed.get("steps"), list)


# ── Module-level singleton ─────────────────────────────────────────────────────
_executor: ActionExecutor | None = None


def get_executor(log_fn=None) -> ActionExecutor:
    global _executor
    if _executor is None or log_fn is not None:
        _executor = ActionExecutor(log_fn=log_fn)
    return _executor
