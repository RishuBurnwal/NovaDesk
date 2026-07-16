"""Plain-English, non-executable skills for NovaDesk."""
from __future__ import annotations
import re
from pathlib import Path
from typing import Optional

_loaded: list[dict] = []
_active_skill_name: Optional[str] = None

def _user_skills_dir() -> Path:
    path = Path.home() / ".novadesk" / "skills"; path.mkdir(parents=True, exist_ok=True); return path

def set_active_skill(name: Optional[str]) -> None:
    global _active_skill_name
    _active_skill_name = None if name in (None, "", "__default__") else name

def get_active_skill() -> Optional[dict]:
    if _active_skill_name:
        found = next((s for s in _loaded if s.get("name", "").casefold() == _active_skill_name.casefold()), None)
        if found: return found
    return next((s for s in _loaded if s.get("name") == "writing_skill"), None)

def load_all() -> list[dict]:
    """Load only .txt instructions; Python files are never imported as skills."""
    global _loaded
    from skills.txt_loader import load_all_txt
    _loaded, seen = [], set()
    for skill in load_all_txt():
        name = skill.get("name", "")
        if not name or name in seen: continue
        try: skill["_compiled"] = re.compile(skill["trigger"], re.IGNORECASE)
        except re.error: continue
        skill["_is_txt"] = True; _loaded.append(skill); seen.add(name)
    return _loaded

reload_all = load_all

def match(transcript: str) -> Optional[dict]:
    text = (transcript or "").strip()
    if text.startswith("/"):
        slug = text[1:].split()[0].casefold().replace("-", "_")
        # 1. Exact name match (e.g., /writing_skill -> writing_skill)
        found = next((s for s in _loaded if s.get("name", "").casefold().replace("-", "_") == slug), None)
        if found: return found
        # 2. Prefix match — slug is a prefix of the skill name with _ separator
        #    (e.g., /tutor -> tutor_skill, /browser -> browser_skill)
        found = next(
            (s for s in _loaded
             if s.get("name", "").casefold().replace("-", "_").startswith(slug + "_")),
            None,
        )
        if found: return found
        # 3. Reverse prefix — skill name is a prefix of the slug with _ separator
        #    (e.g., /form-daalo -> form_filler_skill since "form" is prefix of "form_daalo")
        found = next(
            (s for s in _loaded
             if slug.startswith(s.get("name", "").casefold().replace("-", "_") + "_")),
            None,
        )
        if found: return found
    return next((s for s in _loaded if s.get("_compiled") and s["_compiled"].search(text)), None)

def match_or_default(transcript: str) -> Optional[dict]: return match(transcript) or get_active_skill()
def list_skills() -> list[dict]: return [{k:v for k,v in s.items() if not k.startswith("_")} for s in _loaded]
def get_skill(name: str) -> Optional[dict]:
    s = next((x for x in _loaded if x.get("name", "").casefold() == name.casefold()), None)
    return {k:v for k,v in s.items() if not k.startswith("_")} if s else None
def get_skill_instruction(name: str) -> Optional[str]:
    s = next((x for x in _loaded if x.get("name", "").casefold() == name.casefold()), None)
    return s.get("_instruction") if s else None

def add_skill(name: str, trigger: str, description: str, code_or_instruction: str, as_txt: bool=True) -> bool:
    if not as_txt: return False
    from skills.txt_loader import save_txt_skill
    ok = save_txt_skill(name, trigger, description, code_or_instruction)
    if ok: load_all()
    return ok

def edit_skill(name: str, new_name: str|None=None, new_trigger: str|None=None,
               new_description: str|None=None, new_content: str|None=None) -> bool:
    s = next((x for x in _loaded if x.get("name", "").casefold() == name.casefold()), None)
    if not s: return False
    from skills.txt_loader import delete_txt_skill, save_txt_skill
    target = new_name or name
    if new_name and new_name.casefold() != name.casefold(): delete_txt_skill(name)
    ok = save_txt_skill(target, new_trigger if new_trigger is not None else s.get("trigger", ""),
                        new_description if new_description is not None else s.get("description", ""),
                        new_content if new_content is not None else s.get("_instruction", ""))
    if ok: load_all()
    return ok

def delete_skill(name: str) -> bool:
    from skills.txt_loader import delete_txt_skill
    ok = delete_txt_skill(name)
    if ok: load_all()
    return ok

# Compatibility: the main system switch now owns enable/disable state.
def set_skills_enabled(_enabled: bool) -> None: pass
def is_skills_enabled() -> bool: return True

load_all()
