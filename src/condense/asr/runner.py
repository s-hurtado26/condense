"""Builds the standalone Whisper runner script from `_runner_body.py` and `chunking.py`."""
import os
import re
from pathlib import Path

_HERE = Path(__file__).parent


def _assemble_whisper_runner() -> str:
    """Splice `chunking.py` into `_runner_body.py` so external Whisper venvs can run without installing condense."""
    body = (_HERE / "_runner_body.py").read_text(encoding="utf-8")
    chunking = (_HERE / "chunking.py").read_text(encoding="utf-8")
    return re.sub(
        r"#@CHUNKING_IMPORT_START@.*?#@CHUNKING_IMPORT_END@",
        lambda _m: chunking,
        body,
        count=1,
        flags=re.DOTALL,
    )


WHISPER_RUNNER = _assemble_whisper_runner()


def runner_command(python: str, temp_dir) -> list:
    """[python, ...] that runs WHISPER_RUNNER. Normally `python -c <script>`; on Windows the script goes into a
    file in temp_dir, because the command line there is limited to 32 767 characters (the script is ~15 000)."""
    if os.name == "nt":
        path = Path(temp_dir) / "condense_whisper_runner.py"
        path.write_text(WHISPER_RUNNER, encoding="utf-8")
        return [python, str(path)]
    return [python, "-c", WHISPER_RUNNER]


# Messages from libraries that look like errors but are harmless; they are kept out of the Console.
HARMLESS_OUTPUT = (
    # The libdrm bundled with ROCm builds of PyTorch looks for AMD's table of GPU product names under /opt/amdgpu
    # (where AMD's driver packages put it; Ubuntu has it in /usr/share/libdrm). Only the card's marketing name is
    # affected, never the computation.
    "amdgpu.ids: No such file or directory",
)


def is_harmless_output(line: str) -> bool:
    return any(marker in line for marker in HARMLESS_OUTPUT)
