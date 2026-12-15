"""Unit tests for configuration persistence and daily stats rollover."""

from datetime import date
from pathlib import Path
import tempfile
import unittest

from eyecare.core.config import AppConfig, ConfigStore


class ConfigStoreTests(unittest.TestCase):
    def test_defaults_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(Path(tmp) / "config.json", today_fn=lambda: date(2026, 12, 15))
            cfg = store.load()
            self.assertEqual(cfg.interval_minutes, 10)
            self.assertEqual(cfg.break_seconds, 20)
            self.assertEqual(cfg.snooze_minutes, 5)
            self.assertTrue(cfg.fullscreen_dnd)
            self.assertEqual(cfg.theme_mode, "auto")
            self.assertFalse(cfg.sound_enabled)
            self.assertFalse(cfg.autostart)
            self.assertEqual(cfg.stats_date, "2026-12-15")
            self.assertEqual(cfg.today_completed, 0)

    def test_save_reload_and_clamping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "config.json"
            store = ConfigStore(path, today_fn=lambda: date(2026, 12, 15))
            cfg = AppConfig(
                interval_minutes=999,
                break_seconds=1,
                snooze_minutes=0,
                theme_mode="invalid",
                fullscreen_dnd=False,
            )
            store.save(cfg)
            loaded = store.load()
            self.assertEqual(loaded.interval_minutes, 120)
            self.assertEqual(loaded.break_seconds, 5)
            self.assertEqual(loaded.snooze_minutes, 1)
            self.assertEqual(loaded.theme_mode, "auto")
            self.assertFalse(loaded.fullscreen_dnd)

    def test_corrupted_json_falls_back_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("{corrupt json", encoding="utf-8")
            store = ConfigStore(path, today_fn=lambda: date(2026, 12, 15))
            cfg = store.load()
            self.assertEqual(cfg.interval_minutes, 10)
            self.assertEqual(cfg.stats_date, "2026-12-15")

    def test_daily_stats_increment_and_midnight_rollover(self) -> None:
        current_day = [date(2026, 12, 15)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            store = ConfigStore(path, today_fn=lambda: current_day[0])
            cfg = store.load()
            store.record_break_completed(cfg, 20)
            store.record_break_completed(cfg, 20)

            reloaded = store.load()
            self.assertEqual(reloaded.today_completed, 2)
            self.assertEqual(reloaded.today_rest_seconds, 40)

            # Advance to next day -> stats reset automatically
            current_day[0] = date(2026, 12, 16)
            next_day = store.load()
            self.assertEqual(next_day.stats_date, "2026-12-16")
            self.assertEqual(next_day.today_completed, 0)
            self.assertEqual(next_day.today_rest_seconds, 0)


if __name__ == "__main__":
    unittest.main()
