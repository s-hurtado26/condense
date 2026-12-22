# Condense — Agent & Contributor Instructions

Condense is a local-only video, audio, transcription, and qualitative coding workstation built with Python and Tkinter. Everything runs on the user's machine; recordings and transcripts never leave the computer.

## Ground Rules

- **No participant data, ever:** never put real names, recordings, or transcripts in code, tests, screenshots, issues, or commit messages. Use invented names (e.g. Robin, Sam, Kim) and synthetic media.
- **Backwards compatibility:** keep `*.transcript.json` and `condense-project.json` backwards compatible (or bump `SCHEMA_VERSION` with a migration).
- **One topic per PR** and add a short entry to `CHANGELOG.md`.

## Code Layout

```text
src/condense/
  core/       TranscriptDocument, projects, coding, retrieval, exports, renaming, markers (no GUI, no GPU)
  media/      ffmpeg/ffprobe wrapper (ff.py), compression, trimming, LosslessCut, subtitles
  asr/        Whisper + diarization runner (_runner_body.py assembled by runner.py), chunking, persistent worker
  pipeline/   Background worker executing Compress → Extract audio → Transcribe tasks
  platform/   OS integration: detect.py, mac.py, linux.py, windows.py, icon.py (shared SVG/PNG/ICO)
  gui/        Tkinter app: app.py + 6 main components (queue_panel, project_panel,
              editor/{segments,navigation,review_marks}, coding_tab/{codebook_panel,coding_stripes},
              coding_timeline/{timeline_geom,timeline_draw}, video/{video_stage,video_sources})
              + standalone dialog controllers (command_palette, markers_ui, storage_ui, subtitles_ui,
              maxqda_copy, video_export_ui) + 7 colour palettes in theme.py
```

## Architectural Invariants (Enforced by `tests/test_structure.py`)

Follow these patterns whenever adding or modifying code — CI enforces them with AST tests:

- **One file chooser:** use `gui/file_dialogs.py` (`_ask_open_filename`, `_ask_save_filename`, `_ask_directory`), never `tkinter.filedialog` directly.
- **One ffmpeg wrapper:** build all `ffmpeg` / `ffprobe` commands through `media/ff.py`.
- **One window helper:** create dialogs via `_dialog()` in `gui/dialogs.py` (not raw `tk.Toplevel`).
- **One message helper:** use `_confirm`, `_inform`, `_warn`, `_report_error` in `gui/dialogs.py` (not raw `tkinter.messagebox`).
- **One popup menu:** use `PopupMenu` (`gui/popup.py`) with `popup_below` / `popup_at_pointer` (not raw `tk.Menu` popups).
- **One video frame reader:** use `gui/video_decoder.py`.
- **One app icon:** update `src/condense/platform/icon.py` — macOS `.icns`, Linux `.svg`, Windows `.ico`, and runtime `iconphoto()` all share it.
- **Portable paths:** store study media paths relative to `out_dir` with POSIX `/` separators via `TranscriptDocument._encode_media_path` so syncing a project folder between macOS, Linux, and Windows preserves video links.

## Development & Cross-Platform Testing (macOS & Linux)

```bash
# First-time setup (Python 3.12 recommended to match CI)
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# Fast structural & unit checks
.venv/bin/pytest -q tests/test_structure.py tests/test_media_portability.py tests/test_settings_visibility.py

# Full test suite (requires ffmpeg; no GPU or real recordings needed)
.venv/bin/pytest -q

# Test the Linux platform layer from macOS (or macOS layer from Linux)
CONDENSE_PLATFORM=linux .venv/bin/pytest -q tests/test_structure.py tests/test_settings_visibility.py

# On headless Linux, run real-Tk tests with xvfb:
xvfb-run -a -s "-screen 0 1600x1000x24" .venv/bin/pytest -q
```
