"""Persistent local JSON storage for game records, settings, and run checkpoints."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def default_save_path() -> Path:
    """Return a writable per-user JSON save file path."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "TrustIssues" / "save_data.json"


class LocalStorage:
    """Lightweight JSON key-value store backed by a single file on disk."""

    def __init__(self, file_path: Path | None = None, persist: bool = True) -> None:
        self.file_path = file_path or default_save_path()
        self.persist = persist
        self._data: dict[str, Any] = {}
        if self.persist:
            self._load()

    def _load(self) -> None:
        if not self.file_path.exists():
            return
        try:
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = raw
        except (OSError, ValueError):
            self._data = {}

    def _flush(self) -> None:
        if not self.persist:
            return
        try:
            self.file_path.parent.mkdir(parents=True, exist_ok=True)
            self.file_path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        except OSError:
            pass

    def get_value(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set_value(self, key: str, value: Any) -> None:
        self._data[key] = value
        self._flush()

    def delete_key(self, key: str) -> None:
        if key in self._data:
            del self._data[key]
            self._flush()

    def clear(self) -> None:
        self._data.clear()
        self._flush()
