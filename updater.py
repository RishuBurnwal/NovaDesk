"""
NovaDesk Update Mechanism
Checks GitHub releases API for updates, verifies SHA-256 hash, reports status.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable, Optional

# ── Version ──────────────────────────────────────────────────────────────────
CURRENT_VERSION = "1.0.0"
GITHUB_REPO = "RishuBurnwal/novadesk-windows"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


def _current_version() -> str:
    """Read version from VERSION file or return default."""
    v_file = Path(__file__).parent / "VERSION"
    if v_file.exists():
        return v_file.read_text().strip()
    return CURRENT_VERSION


def check_for_updates(timeout: int = 10) -> dict:
    """
    Check GitHub releases for a newer version.
    Returns a dict with keys:
      - up_to_date: bool
      - current_version: str
      - latest_version: str
      - download_url: str (if update available)
      - release_notes: str
      - sha256: str (if provided in release body)
    """
    import urllib.request
    import urllib.error

    current = _current_version()
    result: dict = {
        "up_to_date": True,
        "current_version": current,
        "latest_version": current,
        "download_url": "",
        "release_notes": "",
        "sha256": "",
    }

    try:
        req = urllib.request.Request(
            RELEASES_API,
            headers={
                "Accept": "application/vnd.github.v3+json",
                "User-Agent": f"NovaDesk/{current}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        latest = data.get("tag_name", current).lstrip("v")
        result["latest_version"] = latest
        result["release_notes"] = data.get("body", "")[:2000]

        # Compare versions (simple numeric comparison)
        def _ver_tuple(v: str):
            try:
                return tuple(int(x) for x in v.split("."))
            except Exception:
                return (0, 0, 0)

        if _ver_tuple(latest) > _ver_tuple(current):
            result["up_to_date"] = False
            # Find zip asset
            for asset in data.get("assets", []):
                name = asset.get("name", "").lower()
                if name.endswith(".zip") or name.endswith(".exe"):
                    result["download_url"] = asset.get("browser_download_url", "")
                    break
            # Try to extract SHA256 from release body
            body = data.get("body", "")
            for line in body.splitlines():
                if "sha256" in line.lower() and ":" in line:
                    result["sha256"] = line.split(":", 1)[-1].strip().split()[0]
                    break

    except Exception as e:
        result["error"] = str(e)

    return result


def download_and_verify(
    url: str,
    expected_sha256: str = "",
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Optional[Path]:
    """
    Download update to temp dir. Verifies SHA-256 if provided.
    Returns path to downloaded file, or None on failure.
    """
    import urllib.request

    try:
        tmp = Path(tempfile.mkdtemp()) / "novadesk_update.zip"
        with urllib.request.urlopen(url, timeout=60) as resp:
            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            chunk_size = 65536
            hasher = hashlib.sha256()
            with open(tmp, "wb") as f:
                while True:
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if progress_callback and total:
                        progress_callback(downloaded, total)

        if expected_sha256:
            actual = hasher.hexdigest().lower()
            if actual != expected_sha256.lower():
                tmp.unlink(missing_ok=True)
                return None

        return tmp
    except Exception:
        return None


def apply_update(zip_path: Path, app_dir: Optional[Path] = None) -> bool:
    """
    Extract update zip over the app directory.
    Creates a .bak of existing files before replacing.
    Returns True on success.
    """
    import zipfile
    import shutil

    app_dir = app_dir or Path(__file__).parent

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for name in zf.namelist():
                target = app_dir / name
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    target.rename(target.with_suffix(target.suffix + ".bak"))
                with zf.open(name) as src, open(target, "wb") as dst:
                    dst.write(src.read())
        return True
    except Exception:
        return False


def check_for_updates_async(callback: Callable[[dict], None]) -> None:
    """Run update check in a background thread. Calls callback with result."""
    def _worker():
        result = check_for_updates()
        callback(result)

    threading.Thread(target=_worker, daemon=True).start()
