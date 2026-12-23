"""Persisted GUI settings: every key, its default, its type and what it is (KEYS), read through Settings.get —
the defaults live here, not at each place a setting is read."""
import copy
import json
import os
import shutil
from typing import Any, Dict, NamedTuple, Optional

from condense.core.log import log, logged
from condense.platform import APP_SUPPORT_DIR, LEGACY_APP_SUPPORT_DIR


class Setting(NamedTuple):
    default: Any
    kind: type  # what a stored value must be (an int will do for a float); None is always allowed
    what: str


KEYS: Dict[str, Setting] = {
    # ----- the window
    "geometry": Setting(None, str, "the main window's size and place (not saved while full screen)"),
    "ui_scale": Setting(1.0, float, "View ▸ Larger / Smaller Text"),
    "transcript_scale": Setting(1.0, float, "the transcript's own text size, on top of ui_scale"),
    "sash_fraction": Setting(0.36, float, "the tasks & project panel's share of the window's width"),
    "side_collapsed": Setting(None, bool, "the tasks & project panel folded away (⌘B)"),
    "timeline_height": Setting(170, int, "the timeline's height in pixels, as dragged"),
    "tx_mode": Setting(None, str, "the Transcript tab's mode when last closed: \"edit\" or \"code\""),
    "appearance": Setting("dark", str, "the window's colour theme: \"dark\" or \"light\""),
    "markers": Setting(None, list, "custom transcription markers: [[label, text, key], …]"),
    "vars": Setting(None, dict, "the Settings tab's and the toolbars' choices, by name (their defaults: each variable's)"),
    # ----- where things were
    "last_add_dir": Setting(None, str, "the folder videos were last added from"),
    "last_transcript_dir": Setting(None, str, "the folder a transcript was last opened from"),
    "search_dir": Setting(None, str, "Search All Transcripts: the folder last searched"),
    "project_dir": Setting(None, str, "the open project's folder"),
    "recent_projects": Setting(None, list, "the last 8 projects' folders"),
    "positions": Setting(None, dict, "each transcript's place when it was closed: {path: {pos, seg}}"),
    "reopen_after_restart": Setting("", str, "the transcript to open again after a restart (Memory ▸ Restart)"),
    # ----- player and video
    "skip_step": Setting(10, int, "⟲ / ⟳ step in seconds (Playback ▸ Step)"),
    "video_layout": Setting(None, str, "the video area's layout (\"big\" when none)"),
    "video_beside": Setting(None, dict, "each transcript's video shown beside the big one: {path: video id}"),
    "video_reference": Setting(None, dict, "each transcript's reference picture: {path: picture}"),
    "video_subtitles": Setting(False, bool, "subtitles on the video"),
    "video_popout_geometry": Setting("1280x800", str, "the popped-out video window's size and place"),
    # ----- Code mode and the timeline
    "timeline_codes": Setting(None, dict, "the codes chosen for the timeline's lanes: {project: [code ids]}"),
    "timeline_views": Setting(None, dict, "each transcript's timeline zoom: {path: [view, zoom]}"),
    "timeline_folded": Setting(None, list, "the timeline's folded rows"),
    "pp_arrange": Setting(0, int, "the project panel's arrangement (0: by folder, 1: by day)"),
    "pp_folded": Setting(None, list, "the project panel's folded groups"),
    # ----- Export ▾ ▸ Report…
    "report_include": Setting(None, list, "what goes in: comment, memo, coding, picture, episode"),
    "report_layout": Setting(None, str, "the layout (\"entries\" when none)"),
    "report_codes": Setting(None, list, "the codes ticked"),
    "report_subcodes": Setting(True, bool, "with their subcodes"),
    "report_order": Setting(None, str, "the transcripts' order: \"project\" or reversed"),
    "report_picture_files": Setting(False, bool, "Word: the pictures also full size, in a folder"),
    "report_all_videos": Setting(False, bool, "screenshots from every video of the session"),
    "report_photos": Setting(True, bool, "the photos placed in each entry's stretch"),
    "report_context": Setting(True, bool, "the timeline around each entry"),
    "report_filmstrip": Setting(0, int, "frames in the filmstrip (0: none)"),
    "comment_report_frames": Setting(2, int, "screenshots per entry"),
    "comment_report_passage": Setting(None, str, "the transcript of the stretch (\"short\" when none)"),
    "comment_report_pseudonyms": Setting(True, bool, "with pseudonyms"),
    "comment_report_sheet": Setting(True, bool, "also a spreadsheet beside the Word file"),
    "commentary_minutes": Setting(5, int, "the blocks' length in minutes"),
    "commentary_per_sheet": Setting(False, bool, "the blocks: a sheet per transcript"),
    "timeline_slot": Setting(300, int, "the overview's column length in seconds"),
    "timeline_comments": Setting(False, bool, "the overview: rows of comments"),
    # ----- other exports and windows
    "episode_mode": Setting("exact", str, "Export clip: exact or fast"),
    "episode_dirs": Setting(None, dict, "Export clip: the folder last used for each type of episode"),
    "trim_mode": Setting("exact", str, "Export trimmed: exact or fast"),
    "trim_save_llc": Setting(False, bool, "Export trimmed: also a LosslessCut project"),
    "subtitle_mode": Setting("track", str, "Video with subtitles: a track or burnt in"),
    "subtitle_speakers": Setting(True, bool, "Video with subtitles: with speakers' names"),
    "video_export_kind": Setting(None, str, "Export ▾ ▸ Video…: the kind last chosen"),
    "maxqda_copy_height": Setting(720, int, "Copy for MAXQDA: the picture's height"),
    "qdpx_include_memos": Setting(True, bool, "REFI-QDA export: include memos and comments"),
    "qdpx_pseudonyms": Setting(True, bool, "REFI-QDA export: apply project pseudonyms when defined"),
    "storage_keep": Setting("3", str, "Storage: the backups kept per transcript"),
    "translate_model": Setting(None, str, "Re-transcribe passage: the translation model"),
    # ----- updates
    "update_auto_check": Setting(True, bool, "check for updates automatically"),
    "update_last_check": Setting(None, float, "when updates were last checked (seconds since 1970)"),
    "update_skip_version": Setting(None, str, "a version not to be offered again"),
}
# keys made from a name: the prefix stands for them all
PREFIXES: Dict[str, Setting] = {
    "code_confidence": Setting(False, bool, "Code mode shows the words' confidence colours, as Edit mode does (Show ▾)"),
    "cd_show_": Setting(True, bool, "Code mode's Show ▾: episodes, codes, comments (cd_show_episodes …)"),
}


def declared(key: str) -> Optional[Setting]:
    """The key's entry in KEYS (or PREFIXES); None for a key nobody declared."""
    if key in KEYS:
        return KEYS[key]
    return next((s for p, s in PREFIXES.items() if key.startswith(p)), None)


def fits(setting: Setting, value) -> bool:
    if value is None:
        return True
    if setting.kind is float:
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, setting.kind)


class Settings(dict):
    """The settings as loaded: get(key) gives the declared default when the key isn't set (a copy, for a list or a
    dict). A default passed to get() still wins, for a key nobody declared."""

    def get(self, key, *default):
        if default or key in self:
            return super().get(key, *default)
        s = declared(key)
        return copy.copy(s.default) if s is not None else None


class SettingsStore:
    """GUI settings persisted between launches (never the Hugging Face token)."""

    PATH = APP_SUPPORT_DIR / "settings.json"
    # Keys of dialogs that are gone (0.42: the old comment report and commentary dialogs): dropped when read.
    RETIRED = ("comment_report_include", "commentary_include", "commentary_frames")

    @classmethod
    def _migrate(cls) -> None:
        """Carry settings and the task queue over from the app's previous name (Silicon Video Pipeline)."""
        if APP_SUPPORT_DIR.exists() or not LEGACY_APP_SUPPORT_DIR.exists():
            return
        with logged("Carrying the settings over from Silicon Video Pipeline"):
            shutil.copytree(LEGACY_APP_SUPPORT_DIR, APP_SUPPORT_DIR)

    @classmethod
    def load(cls) -> Dict:
        cls._migrate()
        try:
            data = json.loads(cls.PATH.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Settings()
        except (OSError, ValueError) as exc:
            data, why = None, exc
        else:
            why = "not a set of settings"
        if not isinstance(data, dict):
            # (the defaults now — but the file is kept: the next save would otherwise write over it for good)
            kept = cls.PATH.with_name(cls.PATH.name + ".broken")
            with logged("Keeping a copy of the settings file that could not be read"):
                shutil.copy2(cls.PATH, kept)
            log.warning("The settings could not be read (%s); starting from the defaults. The old file is kept as %s.",
                        why, kept)
            return Settings()
        for key in cls.RETIRED:
            data.pop(key, None)
        for key in [k for k, v in data.items() if declared(k) is not None and not fits(declared(k), v)]:
            log.warning("The setting %s was %r, not a %s: its default instead.", key, data[key], declared(key).kind.__name__)
            data.pop(key)
        return Settings(data)

    @classmethod
    def save(cls, data: Dict) -> None:
        with logged("Saving the settings"):
            cls.PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = cls.PATH.with_name(cls.PATH.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, cls.PATH)
