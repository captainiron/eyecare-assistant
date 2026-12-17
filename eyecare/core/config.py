"""Application configuration and daily eye-care statistics persistence."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
import json
import os
from pathlib import Path
from typing import Callable

from eyecare.native.sound import DEFAULT_SOUND_PRESET, VALID_SOUND_PRESETS

VALID_THEMES = ("auto", "light", "dark")


def _clamp_int(value: object, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


@dataclass
class AppConfig:
    """User preferences and gentle daily statistics."""

    interval_minutes: int = 10
    break_seconds: int = 20
    snooze_minutes: int = 5
    fullscreen_dnd: bool = True
    theme_mode: str = "auto"  # "auto" | "light" | "dark"
    sound_enabled: bool = False
    sound_preset: str = DEFAULT_SOUND_PRESET
    autostart: bool = False
    stats_date: str = ""
    today_completed: int = 0
    today_rest_seconds: int = 0

    def normalize(self, today_str: str) -> "AppConfig":
        """Sanitize ranges and roll over daily stats on a new calendar day."""
        self.interval_minutes = _clamp_int(self.interval_minutes, 10, 1, 120)
        self.break_seconds = _clamp_int(self.break_seconds, 20, 5, 120)
        self.snooze_minutes = _clamp_int(self.snooze_minutes, 5, 1, 30)
        self.fullscreen_dnd = bool(self.fullscreen_dnd)
        if self.theme_mode not in VALID_THEMES:
            self.theme_mode = "auto"
        self.sound_enabled = bool(self.sound_enabled)
        if self.sound_preset not in VALID_SOUND_PRESETS:
            self.sound_preset = DEFAULT_SOUND_PRESET
        self.autostart = bool(self.autostart)
        self.today_completed = _clamp_int(self.today_completed, 0, 0, 9999)
        self.today_rest_seconds = _clamp_int(self.today_rest_seconds, 0, 0, 86400)

        if self.stats_date != today_str:
            self.stats_date = today_str
            self.today_completed = 0
            self.today_rest_seconds = 0
        return self


def default_config_path() -> Path:
    """Return the standard per-user Windows AppData configuration path."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "EyeCareAssistant" / "config.json"
    return Path.home() / ".eyecare_assistant" / "config.json"


class ConfigStore:
    """JSON file store with graceful recovery and atomic saves."""

    def __init__(
        self,
        path: Path | None = None,
        today_fn: Callable[[], date] | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else default_config_path()
        self._today_fn = today_fn or date.today

    def _today_str(self) -> str:
        return self._today_fn().isoformat()

    def load(self) -> AppConfig:
        today_str = self._today_str()
        try:
            exists = self.path.exists()
        except OSError:
            return AppConfig().normalize(today_str)
        if not exists:
            return AppConfig().normalize(today_str)

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppConfig().normalize(today_str)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return AppConfig().normalize(today_str)

        known_fields = set(AppConfig.__dataclass_fields__.keys())
        filtered = {k: v for k, v in raw.items() if k in known_fields}
        try:
            cfg = AppConfig(**filtered)
        except TypeError:
            cfg = AppConfig()
        return cfg.normalize(today_str)

    def save(self, config: AppConfig) -> None:
        config.normalize(self._today_str())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".json.tmp")
        payload = json.dumps(asdict(config), ensure_ascii=False, indent=2)
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, self.path)

    def record_break_completed(self, config: AppConfig, duration_seconds: int) -> AppConfig:
        config.normalize(self._today_str())
        config.today_completed += 1
        config.today_rest_seconds += max(0, int(duration_seconds))
        self.save(config)
        return config
