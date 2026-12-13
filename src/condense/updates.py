"""Update check and one-click update.

The check asks GitHub's public API for the latest release (one request; nothing about you or your data is sent
apart from what any web request carries, such as your IP address). It runs at most once a day and can be turned
off (Help ▸ Check for Updates Automatically). Updating runs ~/.condense/install.sh --update, which the one-line
installer puts there; it downloads the release and re-runs the platform installer without sudo or Homebrew.
Help ▸ Install Another Version… lists the published releases and installs the chosen one the same way (--version):
to go back to an earlier version if an update gives trouble, or forward again.
"""
import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from condense import __version__

REPO = os.environ.get("CONDENSE_REPO", "s-hurtado26/condense")
API = os.environ.get("CONDENSE_API", f"https://api.github.com/repos/{REPO}")
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
CHECK_INTERVAL = 24 * 3600


def parse_version(text: str) -> Tuple:
    """'v0.10.0' -> (0, 10, 0, 1, 0); pre-releases sort before the release: '0.11.0rc1' -> (0, 11, 0, 0, 1)."""
    m = re.match(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[.-]?(a|b|rc)(\d*))?", str(text).strip())
    if not m:
        return (0, 0, 0, 0, 0)
    major, minor, patch = (int(x or 0) for x in m.group(1, 2, 3))
    if m.group(4):
        return (major, minor, patch, 0, {"a": 0, "b": 100, "rc": 200}[m.group(4)] + int(m.group(5) or 0))
    return (major, minor, patch, 1, 0)


def is_newer(candidate: str, current: str = __version__) -> bool:
    return parse_version(candidate) > parse_version(current)


def relation(version: str, current: str = __version__) -> str:
    """How a release stands to this one: 'installed', 'newer' or 'earlier'."""
    if is_newer(version, current):
        return "newer"
    return "earlier" if is_newer(current, version) else "installed"


def latest_release(timeout: float = 8.0) -> Dict:
    """{'tag', 'version', 'notes', 'url'} of the newest published (non-draft, non-pre-release) release."""
    req = urllib.request.Request(f"{API}/releases/latest", headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"Condense/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    tag = str(data.get("tag_name") or "")
    if not tag:
        raise ValueError("no release found")
    return {"tag": tag, "version": tag.lstrip("v"), "notes": str(data.get("body") or "").strip(),
            "url": str(data.get("html_url") or RELEASES_PAGE)}


def releases(timeout: float = 8.0, limit: int = 30) -> List[Dict]:
    """The published releases, newest first: [{'tag', 'version', 'date', 'notes', 'url'}] (no drafts, no pre-releases)."""
    # (tests point CONDENSE_API at a folder, where releases/ is a folder too: the list is releases/index.json there)
    url = f"{API}/releases" + ("/index.json" if API.startswith("file:") else f"?per_page={int(limit)}")
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": f"Condense/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out = []
    for r in data if isinstance(data, list) else []:
        tag = str(r.get("tag_name") or "")
        if not tag or r.get("draft") or r.get("prerelease"):
            continue
        out.append({"tag": tag, "version": tag.lstrip("v"), "date": str(r.get("published_at") or "")[:10],
                    "notes": str(r.get("body") or "").strip(), "url": str(r.get("html_url") or RELEASES_PAGE)})
    out.sort(key=lambda r: parse_version(r["version"]), reverse=True)
    return out[:limit]


def _windows() -> bool:
    from condense.platform import IS_WINDOWS
    return IS_WINDOWS


def updater_path() -> Path:
    home = Path(os.environ.get("CONDENSE_HOME") or (Path.home() / ".condense"))
    return home / ("install.ps1" if _windows() else "install.sh")


def update_command(version: Optional[str] = None) -> Optional[List[str]]:
    """The command that updates this installation (to `version`, a tag like 'v0.41.4', or else the latest), or None
    if Condense was not installed with the one-line installer (e.g. a git checkout for development — then update with
    git pull and the platform installer)."""
    path = updater_path()
    if not path.is_file():
        return None
    if _windows():
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path), "-Update"]
        return cmd + (["-Version", version] if version else [])
    return ["bash", str(path), "--update"] + (["--version", version] if version else [])


def due(settings: Dict, now: Optional[float] = None) -> bool:
    """Is an automatic check due? (enabled, and the last one was more than a day ago)"""
    if not settings.get("update_auto_check", True):
        return False
    last = float(settings.get("update_last_check") or 0)
    return (now or time.time()) - last >= CHECK_INTERVAL


def run_update(on_line: Callable[[str], None], version: Optional[str] = None) -> int:
    """Run the updater (to `version`, or the latest), passing each output line to on_line. Returns its exit code
    (127: no updater)."""
    cmd = update_command(version)
    if cmd is None:
        return 127
    env = dict(os.environ, PYTHONUNBUFFERED="1", CONDENSE_UPDATING="1")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            text=True, errors="replace", env=env)
    assert proc.stdout is not None
    for line in proc.stdout:
        line = re.sub(r"\x1b\[[0-9;]*m", "", line.rstrip("\n"))  # drop terminal colour codes
        if line.strip():
            on_line(line)
    return proc.wait()
