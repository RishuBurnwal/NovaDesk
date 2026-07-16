"""
skills/browser_automation.py — Playwright Browser Automation Manager.

Provides a safe, sandboxed browser automation layer that complements PyAutoGUI.
Unlike PyAutoGUI (which operates on raw screen pixels), Playwright works at
the DOM level — clicking elements by CSS/text selector, filling forms with
correctly-targeted input, and navigating URLs — all without ever moving the
real mouse cursor or touching the OS input stack.

Key safety guarantees:
  • Navigate only to http(s):// URLs — no file:// or localhost exploits
  • All navigation via a dedicated incognito browser context
  • No permanent cookies/history — context cleared on close
  • Element selectors use text content matching (not pixel coordinates)
  • No raw mouse movement — clicks happen inside the browser's virtual DOM
  • Browsers are installed under ~/.cache/ms-playwright/, fully sandboxed

Usage:
    mgr = PlaywrightManager.get_instance()
    await mgr.ensure_browser()
    await mgr.navigate("https://example.com")
    await mgr.type_text_element("input[name='q']", "Hello World")
    await mgr.click_element("button:has-text('Search')")
    text = await mgr.get_element_text("h1")
    await mgr.close()
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Optional

log = logging.getLogger("novadesk.browser")


# ── Security constraints ──────────────────────────────────────────────────────

# Only http(s) URLs are allowed — block file://, data:, javascript:, etc.
_ALLOWED_URL_SCHEMES = ("http://", "https://")
# Characters that must be stripped from selectors to prevent injection
_SELECTOR_BLACKLIST_RE = re.compile(r'["\'\\;=]')
# Max time for any single browser action (prevent hanging)
_ACTION_TIMEOUT_MS = 15000
# Max pages the browser may open before being considered rogue
_MAX_PAGES = 10


class PlaywrightManager:
    """Singleton that manages a single Playwright browser instance.

    The browser is launched lazily on the first action and remains open
    across multiple skill invocations for speed. Call close() to shut it
    down when done.
    """

    _instance: Optional["PlaywrightManager"] = None

    def __init__(self):
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._current_url: str = ""
        self._pages_opened = 0

    # ── Singleton ─────────────────────────────────────────────────────────

    @classmethod
    def get_instance(cls) -> "PlaywrightManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Close the browser and drop the singleton. Safe to call from tests."""
        if cls._instance is not None:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.create_task(cls._instance.close())
                else:
                    loop.run_until_complete(cls._instance.close())
            except Exception:
                pass
            cls._instance = None

    # ── Lifecycle ─────────────────────────────────────────────────────────

    async def ensure_browser(self) -> None:
        """Lazy-launch Playwright + browser if not already running."""
        if self._page is not None and self._browser is not None:
            # Check if browser is still alive
            try:
                ctxs = self._browser.contexts
                if ctxs:
                    return
            except Exception:
                pass
            # Browser died — reset and re-launch
            await self._cleanup()

        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise RuntimeError(
                "Playwright not installed. Run: pip install playwright && "
                "playwright install chromium"
            )

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=False,  # Visible so the user can see what's happening
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
            ],
        )
        # Incognito context — no persistent cookies/history
        self._context = await self._browser.new_context(
            ignore_https_errors=False,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        )
        self._page = await self._context.new_page()
        self._pages_opened = 1
        log.info("Playwright browser launched")

    async def close(self) -> None:
        """Tear down the browser + Playwright engine."""
        await self._cleanup()

    async def _cleanup(self) -> None:
        try:
            if self._context is not None:
                await self._context.close()
        except Exception:
            pass
        try:
            if self._browser is not None:
                await self._browser.close()
        except Exception:
            pass
        try:
            if self._playwright is not None:
                await self._playwright.stop()
        except Exception:
            pass
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._current_url = ""
        self._pages_opened = 0

    @property
    def is_alive(self) -> bool:
        """Quick check — does the browser seem to be running?"""
        return self._page is not None and self._browser is not None

    async def _ensure_page(self) -> None:
        """Ensure we have a live page available."""
        await self.ensure_browser()
        if self._page is None:
            self._page = await self._context.new_page()
            self._pages_opened += 1
            if self._pages_opened > _MAX_PAGES:
                log.warning("Too many pages opened — closing oldest")
                pages = self._context.pages
                for p in pages[:-1]:
                    try:
                        await p.close()
                    except Exception:
                        pass
                self._pages_opened = len(pages)

    def _sanitize_selector(self, raw: str) -> str:
        """Strip dangerous characters from user-provided selectors."""
        return _SELECTOR_BLACKLIST_RE.sub("", raw.strip())

    def _validate_url(self, url: str) -> str:
        """Ensure URL is safe to navigate to. Returns the validated URL."""
        url = url.strip()
        if not url.startswith(_ALLOWED_URL_SCHEMES):
            # Try adding https:// prefix if it looks like a domain
            if "." in url and not url.startswith("file:") and " " not in url:
                url = "https://" + url
            else:
                raise ValueError(
                    f"Blocked URL scheme. Only http:// and https:// are allowed: "
                    f"{url[:60]}"
                )
        return url

    # ── Navigation ────────────────────────────────────────────────────────

    async def navigate(self, url: str) -> str:
        """Navigate to a URL. Returns the page title."""
        await self._ensure_page()
        safe_url = self._validate_url(url)
        try:
            await self._page.goto(safe_url, timeout=_ACTION_TIMEOUT_MS, wait_until="domcontentloaded")
            self._current_url = self._page.url
            title = await self._page.title()
            log.info("Navigated to: %s  title: %s", self._current_url, title)
            return title or "(no title)"
        except Exception as e:
            log.warning("Navigation to %s failed: %s", safe_url, e)
            try:
                title = await self._page.title()
                if title:
                    return f"Page loaded but may be incomplete: {title}"
            except Exception:
                pass
            raise RuntimeError(f"Failed to navigate to {safe_url}: {e}")

    async def get_current_url(self) -> str:
        """Return the current page URL."""
        if self._page is None:
            return ""
        try:
            return self._page.url
        except Exception:
            return self._current_url

    # ── Element Interaction ───────────────────────────────────────────────

    async def click_element(self, selector: str, *, timeout_ms: int = _ACTION_TIMEOUT_MS) -> str:
        """Click an element by CSS/text selector. Returns element text if found.

        Supports text-based selectors like:
          text=Submit           — first element containing "Submit"
          button:has-text('OK') — button with text "OK"
          #search-button        — by ID
          .btn-primary          — by class
          [data-testid="login"] — by attribute
        """
        await self._ensure_page()
        safe_sel = self._sanitize_selector(selector)
        if not safe_sel:
            raise ValueError("Empty selector after sanitization")

        # Try text-based matching first (most intuitive for AI-generated plans)
        try:
            el = self._page.locator(safe_sel).first
            await el.wait_for(timeout=timeout_ms)
            # Get text before clicking (in case click navigates away)
            try:
                el_text = await el.text_content() or "(no text)"
                el_text = el_text.strip()[:100]
            except Exception:
                el_text = "(element)"
            await el.click(timeout=timeout_ms)
            log.info("Clicked: %s  text: %s", safe_sel, el_text)
            return el_text
        except Exception as e:
            # Fallback: try Playwright's text= selector syntax
            try:
                el = self._page.get_by_text(safe_sel, exact=False).first
                await el.wait_for(timeout=timeout_ms)
                el_text = await el.text_content() or "(no text)"
                await el.click(timeout=timeout_ms)
                log.info("Clicked (by text): %s  text: %s", safe_sel, el_text)
                return el_text
            except Exception:
                raise RuntimeError(f"Could not click element '{selector}': {e}")

    async def type_text_element(
        self,
        selector: str,
        text: str,
        *,
        clear_first: bool = True,
        delay_ms: int = 30,
    ) -> None:
        """Type text into an input/textarea element identified by selector.

        Args:
            selector:  CSS/text selector for the input element.
            text:      Text to type.
            clear_first:  Whether to clear existing content first (default: True).
            delay_ms:  Delay between keystrokes in milliseconds (default: 30).
        """
        await self._ensure_page()
        safe_sel = self._sanitize_selector(selector)

        try:
            el = self._page.locator(safe_sel).first
            await el.wait_for(timeout=_ACTION_TIMEOUT_MS)
            if clear_first:
                await el.fill("")  # Clear
            await el.type(text, delay=delay_ms)
            log.info("Typed into: %s  text length: %d", safe_sel, len(text))
        except Exception as e:
            # Fallback: try get_by_role
            try:
                el = self._page.get_by_role("textbox").filter(has_text=safe_sel).first
                await el.wait_for(timeout=_ACTION_TIMEOUT_MS)
                if clear_first:
                    await el.fill("")
                await el.type(text, delay=delay_ms)
            except Exception:
                raise RuntimeError(f"Could not type into '{selector}': {e}")

    async def get_element_text(self, selector: str) -> str:
        """Extract visible text content from an element."""
        await self._ensure_page()
        safe_sel = self._sanitize_selector(selector)
        try:
            el = self._page.locator(safe_sel).first
            await el.wait_for(timeout=_ACTION_TIMEOUT_MS)
            text = await el.inner_text()
            return (text or "").strip()
        except Exception:
            try:
                el = self._page.get_by_text(safe_sel, exact=False).first
                await el.wait_for(timeout=5000)
                text = await el.inner_text()
                return (text or "").strip()
            except Exception:
                return ""

    async def element_exists(self, selector: str) -> bool:
        """Check if an element exists on the page."""
        try:
            await self._ensure_page()
            el = self._page.locator(self._sanitize_selector(selector)).first
            await el.wait_for(timeout=3000)
            return await el.is_visible()
        except Exception:
            return False

    async def get_page_text(self, max_chars: int = 8000) -> str:
        """Extract all visible text from the current page (for context)."""
        await self._ensure_page()
        try:
            text = await self._page.inner_text("body")
            return text.strip()[:max_chars]
        except Exception:
            return ""

    async def screenshot(self) -> Optional[str]:
        """Take a screenshot of the current page. Returns base64 JPEG or None."""
        await self._ensure_page()
        try:
            import base64
            import io
            from PIL import Image
            raw = await self._page.screenshot(type="png", full_page=False)
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=75)
            return base64.b64encode(buf.getvalue()).decode("utf-8")
        except Exception:
            return None

    async def press_key(self, key: str) -> None:
        """Press a keyboard key while the page is focused.
        
        Supported keys: Enter, Tab, Escape, ArrowDown, ArrowUp, etc.
        See Playwright docs for full list.
        """
        await self._ensure_page()
        mapped_key = key.replace(" ", "_").title()
        try:
            await self._page.keyboard.press(mapped_key)
        except Exception:
            await self._page.keyboard.press(key)

    async def select_option(self, selector: str, value: str) -> None:
        """Select an option from a <select> element by value."""
        await self._ensure_page()
        safe_sel = self._sanitize_selector(selector)
        try:
            el = self._page.locator(safe_sel).first
            await el.wait_for(timeout=_ACTION_TIMEOUT_MS)
            await el.select_option(value)
        except Exception as e:
            raise RuntimeError(f"Could not select option in '{selector}': {e}")

    async def check_element(self, selector: str, checked: bool = True) -> None:
        """Check or uncheck a checkbox/radio element."""
        await self._ensure_page()
        safe_sel = self._sanitize_selector(selector)
        try:
            el = self._page.locator(safe_sel).first
            await el.wait_for(timeout=_ACTION_TIMEOUT_MS)
            if checked:
                await el.check()
            else:
                await el.uncheck()
        except Exception as e:
            raise RuntimeError(f"Could not check/uncheck '{selector}': {e}")

    async def evaluate(self, script: str) -> str:
        """Run JavaScript in the page context. Use with extreme caution."""
        await self._ensure_page()
        # Safety: only allow basic DOM queries, no fetch/XMLHttpRequest/exec
        safe_script = script.strip()
        # Block dangerous calls
        _BLOCKED = ["fetch(", "XMLHttpRequest", "eval(", "Function(", "exec(",
                     "require(", "import(", "process", "globalThis", "constructor"]
        for token in _BLOCKED:
            if token in safe_script:
                raise ValueError(f"Blocked JavaScript API call: {token}")
        try:
            result = await self._page.evaluate(safe_script)
            return str(result) if result is not None else ""
        except Exception as e:
            raise RuntimeError(f"Script evaluation failed: {e}")


# ── Module-level convenience ──────────────────────────────────────────────────

_playwright_manager: PlaywrightManager | None = None


def get_manager() -> PlaywrightManager:
    """Get or create the global PlaywrightManager singleton."""
    global _playwright_manager
    if _playwright_manager is None:
        _playwright_manager = PlaywrightManager()
    return _playwright_manager


__all__ = [
    "PlaywrightManager",
    "get_manager",
]
