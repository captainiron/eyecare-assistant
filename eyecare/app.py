"""Main application bootstrap and event wiring for 远眺 · 护眼助手."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from eyecare import APP_DISPLAY_NAME, APP_NAME
from eyecare.core.config import ConfigStore
from eyecare.core.messages import MessagePicker
from eyecare.core.scheduler import EyeCareScheduler, SchedulerEvent, SchedulerState
from eyecare.native.sound import play_soft_chime
from eyecare.native.win32_api import (
    SingleInstanceGuard,
    get_autostart_enabled,
    is_fullscreen_active,
    is_user_away,
    is_windows_dark_mode,
    set_autostart_enabled,
)
from eyecare.ui.dynamic_pill import DynamicPillWindow
from eyecare.ui.theme import load_bundled_fonts, resolve_palette
from eyecare.ui.tray_icon import EyeCareTrayIcon
from eyecare.ui.tray_panel import TrayPanelWindow


def _autostart_command() -> str:
    """Build a silent Windows Run-key launch command for source or frozen builds."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --silent'

    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else exe
    main_script = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{launcher}" "{main_script}" --silent'


class EyeCareController(QObject):
    """Coordinates scheduler state machine, Win32 sensors, pill overlay, and tray UI."""

    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self._app = app
        self._store = ConfigStore()
        self._config = self._store.load()

        # Reconcile autostart toggle with actual Windows Registry state
        self._config.autostart = get_autostart_enabled(APP_NAME)

        self._scheduler = EyeCareScheduler(self._config)
        self._messages = MessagePicker()
        self._system_dark = is_windows_dark_mode()
        self._palette = resolve_palette(self._config.theme_mode, self._system_dark)

        self._pill = DynamicPillWindow(palette=self._palette)
        self._panel = TrayPanelWindow(config=self._config, palette=self._palette)
        self._tray = EyeCareTrayIcon(parent=self)

        self._connect_signals()
        self._sync_ui()

        # 1-second scheduler heartbeat
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._on_second_tick)
        self._tick_timer.start()

        # Lightweight 3-second Windows theme watcher
        self._theme_timer = QTimer(self)
        self._theme_timer.setInterval(3000)
        self._theme_timer.timeout.connect(self._check_system_theme)
        self._theme_timer.start()

        self._tray.show()

    def _connect_signals(self) -> None:
        # Dynamic pill actions
        self._pill.snooze_requested.connect(self._on_snooze)
        self._pill.skip_requested.connect(self._on_skip)
        self._pill.pause_requested.connect(lambda: self._on_pause(60))

        # Tray icon actions
        self._tray.panel_toggle_requested.connect(self._toggle_panel)
        self._tray.panel_open_requested.connect(self._open_panel)
        self._tray.trigger_now_requested.connect(self._on_trigger_now)
        self._tray.snooze_requested.connect(self._on_snooze)
        self._tray.pause_toggle_requested.connect(self._on_pause_toggle)
        self._tray.dnd_toggled.connect(self._on_dnd_changed)
        self._tray.quit_requested.connect(self._on_quit)

        # Tray panel actions & settings
        self._panel.trigger_now_requested.connect(self._on_trigger_now)
        self._panel.pause_toggle_requested.connect(self._on_pause_toggle)
        self._panel.interval_changed.connect(self._on_interval_changed)
        self._panel.break_seconds_changed.connect(self._on_break_seconds_changed)
        self._panel.fullscreen_dnd_changed.connect(self._on_dnd_changed)
        self._panel.theme_mode_changed.connect(self._on_theme_mode_changed)
        self._panel.sound_enabled_changed.connect(self._on_sound_changed)
        self._panel.sound_preset_changed.connect(self._on_sound_preset_changed)
        self._panel.autostart_changed.connect(self._on_autostart_changed)
        self._panel.quit_requested.connect(self._on_quit)

    def show_initial_panel(self) -> None:
        self._panel.show_near_tray(self._tray.geometry())

    def trigger_demo_break(self) -> None:
        self._on_trigger_now()

    def _toggle_panel(self) -> None:
        self._sync_ui(force_panel=True)
        self._panel.toggle_near_tray(self._tray.geometry())

    def _open_panel(self) -> None:
        self._sync_ui(force_panel=True)
        self._panel.show_near_tray(self._tray.geometry())

    def _on_second_tick(self) -> None:
        today_str = date.today().isoformat()
        if self._config.stats_date != today_str:
            self._config.normalize(today_str)

        user_away = is_user_away()
        need_fullscreen_check = (
            self._config.fullscreen_dnd
            and not user_away
            and self._scheduler.state
            in (
                SchedulerState.WORKING,
                SchedulerState.SNOOZED,
                SchedulerState.DEFERRED_FULLSCREEN,
            )
        )
        fullscreen = is_fullscreen_active() if need_fullscreen_check else False
        events = self._scheduler.tick(is_fullscreen=fullscreen, is_user_away=user_away)
        self._handle_events(events)
        self._sync_ui()

    def _handle_events(self, events: list[SchedulerEvent]) -> None:
        snapshot = self._scheduler.snapshot()
        for event in events:
            if event == SchedulerEvent.BREAK_STARTED:
                msg = self._messages.next_message(
                    interval_minutes=self._config.interval_minutes,
                    break_seconds=self._config.break_seconds,
                )
                self._pill.show_break(
                    message=msg,
                    total_seconds=snapshot.break_total_seconds,
                    snooze_minutes=self._config.snooze_minutes,
                )
                if self._config.sound_enabled:
                    play_soft_chime(self._config.sound_preset)
            elif event == SchedulerEvent.BREAK_TICK:
                self._pill.update_countdown(
                    remaining_seconds=snapshot.break_remaining_seconds,
                    total_seconds=snapshot.break_total_seconds,
                )
            elif event == SchedulerEvent.BREAK_COMPLETED:
                self._store.record_break_completed(self._config, snapshot.break_total_seconds)
                self._pill.show_completed()
            elif event == SchedulerEvent.BREAK_DISMISSED:
                self._pill.dismiss()

    def _sync_ui(self, force_panel: bool = False) -> None:
        snapshot = self._scheduler.snapshot()
        self._tray.sync_state(snapshot, self._config)
        if force_panel or self._panel.isVisible():
            self._panel.sync_state(snapshot, self._config)

    def _on_trigger_now(self) -> None:
        events = self._scheduler.trigger_now()
        self._handle_events(events)
        self._sync_ui()

    def _on_snooze(self) -> None:
        events = self._scheduler.snooze(self._config.snooze_minutes)
        self._handle_events(events)
        self._sync_ui()

    def _on_skip(self) -> None:
        events = self._scheduler.skip_break()
        self._handle_events(events)
        self._sync_ui()

    def _on_pause(self, minutes: int | None) -> None:
        events = self._scheduler.pause(minutes=minutes)
        self._handle_events(events)
        self._sync_ui()

    def _on_pause_toggle(self) -> None:
        if self._scheduler.state == SchedulerState.PAUSED:
            events = self._scheduler.resume()
        else:
            events = self._scheduler.pause(minutes=60)
        self._handle_events(events)
        self._sync_ui()

    def _on_interval_changed(self, minutes: int) -> None:
        self._config.interval_minutes = minutes
        self._store.save(self._config)
        events = self._scheduler.update_config(self._config)
        self._handle_events(events)
        self._sync_ui()

    def _on_break_seconds_changed(self, seconds: int) -> None:
        self._config.break_seconds = seconds
        self._store.save(self._config)
        events = self._scheduler.update_config(self._config)
        self._handle_events(events)
        self._sync_ui()

    def _on_dnd_changed(self, enabled: bool) -> None:
        self._config.fullscreen_dnd = bool(enabled)
        self._store.save(self._config)
        events = self._scheduler.update_config(self._config)
        self._handle_events(events)
        self._sync_ui()

    def _on_theme_mode_changed(self, mode: str) -> None:
        self._config.theme_mode = mode
        self._store.save(self._config)
        self._apply_theme()

    def _on_sound_changed(self, enabled: bool) -> None:
        self._config.sound_enabled = bool(enabled)
        self._store.save(self._config)
        if self._config.sound_enabled:
            play_soft_chime(self._config.sound_preset)

    def _on_sound_preset_changed(self, preset: str) -> None:
        self._config.sound_preset = preset
        self._config.sound_enabled = True
        self._store.save(self._config)
        self._sync_ui()
        play_soft_chime(self._config.sound_preset)

    def _on_autostart_changed(self, enabled: bool) -> None:
        ok = set_autostart_enabled(APP_NAME, bool(enabled), _autostart_command())
        self._config.autostart = bool(enabled) if ok else get_autostart_enabled(APP_NAME)
        self._store.save(self._config)
        self._sync_ui()

    def _check_system_theme(self) -> None:
        if self._config.theme_mode != "auto":
            return
        dark = is_windows_dark_mode()
        if dark != self._system_dark:
            self._system_dark = dark
            self._apply_theme()

    def _apply_theme(self) -> None:
        self._palette = resolve_palette(self._config.theme_mode, self._system_dark)
        self._pill.set_palette(self._palette)
        self._panel.apply_palette(self._palette)
        self._sync_ui()

    def _on_quit(self) -> None:
        self._tick_timer.stop()
        self._theme_timer.stop()
        self._pill.hide()
        self._panel.hide()
        self._tray.hide()
        self._app.quit()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=APP_DISPLAY_NAME)
    parser.add_argument(
        "--silent",
        action="store_true",
        help="Start quietly in the system tray without opening the flyout panel.",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Immediately preview the top dynamic frosted pill on startup.",
    )
    return parser.parse_args(argv)


def run(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    guard = SingleInstanceGuard()
    if not guard.acquire():
        return 0

    try:
        app = QApplication(sys.argv)
        app.setApplicationName(APP_DISPLAY_NAME)
        app.setQuitOnLastWindowClosed(False)
        load_bundled_fonts()

        controller = EyeCareController(app)
        if args.demo:
            QTimer.singleShot(250, controller.trigger_demo_break)
        elif not args.silent:
            QTimer.singleShot(180, controller.show_initial_panel)

        return app.exec()
    finally:
        guard.release()
