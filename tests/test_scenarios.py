"""Runs each end-to-end scenario in its own process with a fake Tk, generated media and fake Whisper/HandBrake/
Keychain tools, so the whole app (worker + GUI logic) is tested without a display, a GPU or real recordings.

The scenarios share nothing (each has its own copy of the media and its own HOME), so they run side by side: the
first one to be tested starts all those selected, as many at a time as there are processors, and each test waits for
its own. One after another they took ~70 s."""
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

TESTS = Path(__file__).parent
ROOT = TESTS.parent
SCENARIOS = sorted((TESTS / "scenarios").glob("scenario_*.py"))


# On Windows only the scenarios that need no shell-script stand-ins run (the rest use #!/bin/sh fakes).
WINDOWS_OK = {"scenario_windows"}


def _runs_here(script: Path) -> bool:
    return os.name != "nt" or script.stem in WINDOWS_OK


def _run(script: Path, pristine_media: Path, tmp: Path):
    media = tmp / "media"
    shutil.copytree(pristine_media, media)
    home = tmp / "home"
    home.mkdir()
    # Scenarios test the macOS layer unless they set CONDENSE_PLATFORM themselves (scenario_linux does).
    # XDG_* are cleared so the Linux layer uses the temporary HOME.
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_") and k != "CONDENSE_WHISPER_PYTHON"}
    env.update(CONDENSE_TEST_MEDIA=str(media), CONDENSE_FAKES=str(TESTS / "fakes"), CONDENSE_TESTS=str(TESTS),
               PYTHONPATH=os.pathsep.join([str(ROOT / "src"), str(TESTS)]), HOME=str(home), CONDENSE_PLATFORM="mac")
    env["USERPROFILE"] = str(home)  # Path.home() on Windows
    for var in ("APPDATA", "LOCALAPPDATA"):
        env.pop(var, None)
    env["PYTHONUTF8"] = "1"  # scenarios print ✓; a Windows console code page cannot
    res = subprocess.run([sys.executable, str(script)], cwd=str(media), env=env, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=900)
    return res.returncode, res.stdout + res.stderr


@pytest.fixture(scope="module")
def scenario_runs(request, pristine_media, tmp_path_factory):
    """{script: future of (return code, output)} for every scenario selected in this session, started at once."""
    selected = [item.callspec.params["script"] for item in request.session.items
                if getattr(item, "originalname", "") == "test_scenario" and hasattr(item, "callspec")]
    selected = [s for s in selected if _runs_here(s)]
    pool = ThreadPoolExecutor(max_workers=max(1, min(len(selected), os.cpu_count() or 2)))
    runs = {s: pool.submit(_run, s, pristine_media, tmp_path_factory.mktemp(s.stem)) for s in selected}
    yield runs
    pool.shutdown(wait=True, cancel_futures=True)


@pytest.mark.parametrize("script", SCENARIOS, ids=lambda p: p.stem.replace("scenario_", ""))
def test_scenario(script, scenario_runs):
    if not _runs_here(script):
        pytest.skip("uses shell-script stand-ins")
    code, out = scenario_runs[script].result()
    assert code == 0, out[-5000:]
    assert "ALL TESTS PASSED" in out or "✓" in out, out[-5000:]
