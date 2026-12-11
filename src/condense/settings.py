"""Persisted GUI settings."""
import json
import os
import shutil
from typing import Dict

from condense.core.log import log, logged
from condense.platform import APP_SUPPORT_DIR, LEGACY_APP_SUPPORT_DIR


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
            return {}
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
            return {}
        for key in cls.RETIRED:
            data.pop(key, None)
        return data

    @classmethod
    def save(cls, data: Dict) -> None:
        with logged("Saving the settings"):
            cls.PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = cls.PATH.with_name(cls.PATH.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, cls.PATH)
