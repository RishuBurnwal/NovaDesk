"""
skills/txt_loader.py — Loads plain-English .txt skill files.

Each .txt file = one skill. Format:
    Line 1 (optional): TRIGGER: <regex pattern>
    Line 2 (optional): DESCRIPTION: <description>
    Rest of file:      The instruction text sent to the AI as its system prompt.

The skill's "handler" sends the instruction + screenshot + user prompt to the AI
and gets back a JSON action plan which is executed by txt_executor.py.

Skill files are loaded from:
  - skills/txt/          (bundled skills, shipped with NovaDesk)
  - ~/.novadesk/skills/  (user-created skills, survives reinstall)
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional


def _bundled_txt_dir() -> Path:
    return Path(__file__).parent / "txt"


def _user_skills_dir() -> Path:
    d = Path.home() / ".novadesk" / "skills"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_txt_skill(path: Path) -> Optional[dict]:
    """Parse a single .txt skill file and return a skill dict."""
    try:
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()

        trigger = None
        description = ""
        instruction_start = 0

        # Parse header lines (TRIGGER: and DESCRIPTION:)
        for i, line in enumerate(lines[:5]):
            stripped = line.strip()
            if stripped.upper().startswith("TRIGGER:"):
                trigger = stripped[8:].strip()
                instruction_start = i + 1
            elif stripped.upper().startswith("DESCRIPTION:"):
                description = stripped[12:].strip()
                instruction_start = max(instruction_start, i + 1)

        # Rest of file is the instruction
        instruction = "\n".join(lines[instruction_start:]).strip()

        # Default trigger based on filename if none specified
        name = path.stem  # e.g. "writing_skill"
        if trigger is None:
            # Auto-trigger: typed skill name or natural-language skill phrase.
            friendly = name.replace("_", " ").replace("-", " ")
            trigger = rf"(/{re.escape(name)}|{re.escape(friendly)})"

        if not description:
            description = f"AI skill: {name.replace('_', ' ').title()}"

        # Build the async handler that calls AI with this skill's instructions
        skill_instruction = instruction

        async def handler(manager, transcript: str) -> str:
            return await _txt_skill_handler(
                manager=manager,
                transcript=transcript,
                skill_instruction=skill_instruction,
                skill_name=name,
            )

        return {
            "name": name,
            "trigger": trigger,
            "description": description,
            "handler": handler,
            "_source_path": str(path),
            "_is_txt": True,
            "_instruction": instruction,
        }

    except Exception as e:
        print(f"[txt_loader] failed to load {path}: {e}")
        return None


async def _txt_skill_handler(
    manager,
    transcript: str,
    skill_instruction: str,
    skill_name: str,
) -> str:
    """
    Core handler for all .txt skills.

    1. Captures current screenshot + cursor position + screen resolution
    2. Builds the AI prompt: skill_instruction + context JSON
    3. Calls the AI (via manager's LLM)
    4. If response is a JSON action plan → execute it
    5. Otherwise → return text as-is for display
    """
    import asyncio
    import json
    import base64

    try:
        from skills.txt_executor import _extract_json, is_action_plan, ActionExecutor

        # Gather screen context
        context = await _build_context(manager, transcript)
        context_json = json.dumps(context, indent=2)

        # Build the full prompt for the AI.
        # Three prompts combine here:
        #   1. Default template — data format, coordinate system, reply format
        #   2. Skill instruction — AI characteristics/behavior for this skill
        #   3. User message — what the user asked + current context
        from companion_manager import _DEFAULT_PROMPT_TEMPLATE
        system_prompt = _DEFAULT_PROMPT_TEMPLATE + "\n\n---\n\n" + (
            skill_instruction
            + "\n\n---\n\n"
            + "IMPORTANT: Respond with ONLY valid JSON matching the OUTPUT format above.\n"
            + "No explanation, no markdown, no extra text. Pure JSON only.\n"
        )

        user_message = (
            f"User request: {transcript}\n\n"
            f"Current context:\n{context_json}"
        )

        # Get screenshot for vision
        screenshots_b64 = []
        if context.get("_screenshot_b64"):
            screenshots_b64 = [context["_screenshot_b64"]]

        # Call the AI
        response_text = ""
        try:
            llm = manager._get_llm()
            async for chunk in llm.stream_response(
                user_text=user_message,
                screenshots_b64=screenshots_b64,
                history=[],
                system_prompt=system_prompt,
                model=manager._current_model,
            ):
                response_text += chunk
        except Exception as e:
            return f"[{skill_name}] AI call failed: {e}"

        # Check if response is an action plan
        if is_action_plan(response_text):
            plan = _extract_json(response_text)
            if plan:
                from skills.txt_executor import validate_action_plan
                screen = context.get("screen", {})
                errors = validate_action_plan(plan, (screen.get("width", 1920), screen.get("height", 1080)))
                if errors:
                    return f"[{skill_name}] Invalid automation plan:\n" + "\n".join(f"  • {e}" for e in errors)
                # Return the raw JSON plan text — the caller (companion_manager)
                # will detect it via is_action_plan() and execute it with
                # the appropriate confirmation flow.
                return response_text

        # Plain text response — return as-is
        return response_text

    except Exception as e:
        return f"[{skill_name}] Error: {e}"


async def _build_context(manager, transcript: str) -> dict:
    """Build the context dict that gets sent to the AI alongside skill instructions.

    Includes:
      - user_prompt:         What the user asked
      - screen:              Screen resolution (width x height)
      - cursor:              Current mouse position (x, y)
      - active_window:       Title of the foreground window
      - keyboard_layout:     Active keyboard language
      - ocr_text:            All visible text extracted via OCR (if available)
      - detected_elements:   UI elements found via Windows UIA (text, type, bounds)
      - _screenshot_b64:     Internal — screenshot for vision API
    """
    import asyncio

    context = {
        "user_prompt": transcript,
        "screen": {"width": 1920, "height": 1080},
        "cursor": {"x": 0, "y": 0},
        "active_window": "",
        "keyboard_layout": "en-US",
        "ocr_text": "",
        "detected_elements": [],
        "_screenshot_b64": None,
    }

    # Get screen resolution
    try:
        import pyautogui
        w, h = pyautogui.size()
        context["screen"] = {"width": w, "height": h}
    except Exception:
        pass

    # Get cursor position
    try:
        import pyautogui
        x, y = pyautogui.position()
        context["cursor"] = {"x": x, "y": y}
    except Exception:
        pass

    # Get active window title
    try:
        from tutor import active_window_title
        context["active_window"] = active_window_title()
    except Exception:
        pass

    # Get screenshot only when the user explicitly keeps screen sharing enabled.
    if getattr(manager, "_screen_sharing_enabled", True):
        try:
            from screen.capture import capture_all_screens
            screenshots = capture_all_screens()
            if screenshots:
                context["_screenshot_b64"] = screenshots[0].base64_jpeg
                context["screen"] = {"width": screenshots[0].width, "height": screenshots[0].height}
        except Exception:
            pass

    # ── OCR text extraction ──────────────────────────────────────────────
    # Extract all visible text from the screenshot so the AI can read fine
    # print, error messages, code, spreadsheet cells, etc. without relying
    # solely on the vision model's text-reading ability.
    if context.get("_screenshot_b64"):
        try:
            import base64
            jpeg_bytes = base64.b64decode(context["_screenshot_b64"])
            try:
                from tutor_features.unlimited_ocr import run_ocr
                ocr_text = run_ocr(jpeg_bytes)
                if ocr_text:
                    context["ocr_text"] = ocr_text[:8000]  # cap at 8K chars
            except Exception:
                pass
        except Exception:
            pass

    # ── UIA element detection ────────────────────────────────────────────
    # Detect interactive UI elements in the foreground window (buttons,
    # inputs, links, etc.) so the AI knows exactly what's clickable and
    # where. This provides pixel-perfect bounding boxes.
    try:
        import uiautomation as auto
        root = auto.GetForegroundControl()
        if root is not None:
            elements = []
            seen_names = set()
            queue = [(root, 0)]
            MAX_NODES = 500
            MAX_DEPTH = 20
            visited = 0
            while queue and visited < MAX_NODES:
                node, depth = queue.pop(0)
                visited += 1
                try:
                    name = (node.Name or "").strip()
                    ctrl_type = node.ControlTypeName or ""
                    rect = node.BoundingRectangle
                except Exception:
                    continue
                if not name or not rect or rect.width() <= 0 or rect.height() <= 0:
                    pass  # still enqueue children
                elif name and name not in seen_names and len(name) < 100:
                    seen_names.add(name)
                    elements.append({
                        "name": name,
                        "type": ctrl_type,
                        "left": int(rect.left),
                        "top": int(rect.top),
                        "right": int(rect.right),
                        "bottom": int(rect.bottom),
                        "width": rect.width(),
                        "height": rect.height(),
                    })
                if depth < MAX_DEPTH:
                    try:
                        for child in node.GetChildren():
                            queue.append((child, depth + 1))
                    except Exception:
                        pass
            # Cap at 100 elements to avoid token waste
            context["detected_elements"] = elements[:100]
    except ImportError:
        pass  # uiautomation not installed — skip UIA detection
    except Exception:
        pass

    return context


def load_all_txt() -> list[dict]:
    """Load all .txt skill files from bundled + user dirs."""
    skills = []
    seen_names = set()

    dirs = [_bundled_txt_dir(), _user_skills_dir()]
    for d in dirs:
        if not d.exists():
            continue
        for path in sorted(d.glob("*.txt")):
            skill = load_txt_skill(path)
            if skill and skill["name"] not in seen_names:
                # Add compiled trigger regex
                try:
                    skill["_compiled"] = re.compile(skill["trigger"], re.IGNORECASE)
                except re.error:
                    skill["_compiled"] = re.compile(re.escape(skill["name"]), re.IGNORECASE)
                skills.append(skill)
                seen_names.add(skill["name"])

    return skills


def save_txt_skill(name: str, trigger: str, description: str, instruction: str) -> bool:
    """Write a new .txt skill file to the user skills directory."""
    try:
        d = _user_skills_dir()
        slug = name.lower().replace(" ", "_").replace("-", "_")
        path = d / f"{slug}.txt"
        content = f"TRIGGER: {trigger}\nDESCRIPTION: {description}\n\n{instruction}"
        path.write_text(content, encoding="utf-8")
        return True
    except Exception as e:
        print(f"[txt_loader] save_txt_skill failed: {e}")
        return False


def delete_txt_skill(name: str) -> bool:
    """Delete a .txt skill from user skills dir."""
    try:
        d = _user_skills_dir()
        slug = name.lower().replace(" ", "_").replace("-", "_")
        path = d / f"{slug}.txt"
        if path.exists():
            path.unlink()
            return True
        return False
    except Exception as e:
        print(f"[txt_loader] delete_txt_skill failed: {e}")
        return False
