"""Persisted GUI settings."""
import json
import os
import shutil
from typing import Dict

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
        try:
            shutil.copytree(LEGACY_APP_SUPPORT_DIR, APP_SUPPORT_DIR)
        except Exception:
            pass

    @classmethod
    def load(cls) -> Dict:
        cls._migrate()
        try:
            data = json.loads(cls.PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
        if not isinstance(data, dict):
            return {}
        for key in cls.RETIRED:
            data.pop(key, None)
        return data

    @classmethod
    def save(cls, data: Dict) -> None:
        try:
            cls.PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = cls.PATH.with_name(cls.PATH.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, cls.PATH)
        except Exception:
            pass
