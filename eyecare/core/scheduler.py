"""Pure-Python deterministic state machine for eye-care scheduling."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from eyecare.core.config import AppConfig


class SchedulerState(Enum):
    WORKING = "working"
    DEFERRED_FULLSCREEN = "deferred_fullscreen"
    BREAK_ACTIVE = "break_active"
    BREAK_COMPLETED = "break_completed"
    SNOOZED = "snoozed"
    PAUSED = "paused"


class SchedulerEvent(Enum):
    BREAK_STARTED = "break_started"
    BREAK_TICK = "break_tick"
    BREAK_COMPLETED = "break_completed"
    BREAK_DISMISSED = "break_dismissed"
    FULLSCREEN_DEFERRED = "fullscreen_deferred"
    STATE_CHANGED = "state_changed"


@dataclass(frozen=True)
class SchedulerSnapshot:
    """Immutable view of scheduler state for UI rendering."""

    state: SchedulerState
    work_remaining_seconds: int
    work_total_seconds: int
    break_remaining_seconds: int
    break_total_seconds: int
    pause_remaining_seconds: int | None
    fullscreen_grace_seconds: int
    is_fullscreen_now: bool


class EyeCareScheduler:
    """Drives 10-minute work cycles, 20-second gaze breaks, and fullscreen DND."""

    FULLSCREEN_EXIT_GRACE_SECONDS = 15
    COMPLETE_BANNER_SECONDS = 2

    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._state = SchedulerState.WORKING
        self._work_total = config.interval_minutes * 60
        self._work_remaining = self._work_total
        self._break_total = config.break_seconds
        self._break_remaining = 0
        self._complete_remaining = 0
        self._pause_remaining: int | None = None
        self._saved_work_remaining: int | None = None
        self._fullscreen_grace_remaining = self.FULLSCREEN_EXIT_GRACE_SECONDS
        self._last_is_fullscreen = False
        self._away_seconds = 0

    @property
    def state(self) -> SchedulerState:
        return self._state

    def snapshot(self) -> SchedulerSnapshot:
        return SchedulerSnapshot(
            state=self._state,
            work_remaining_seconds=max(0, self._work_remaining),
            work_total_seconds=max(1, self._work_total),
            break_remaining_seconds=max(0, self._break_remaining),
            break_total_seconds=max(1, self._break_total),
            pause_remaining_seconds=self._pause_remaining,
            fullscreen_grace_seconds=max(0, self._fullscreen_grace_remaining),
            is_fullscreen_now=self._last_is_fullscreen,
        )

    def _start_break(self) -> list[SchedulerEvent]:
        self._state = SchedulerState.BREAK_ACTIVE
        self._break_total = self._config.break_seconds
        self._break_remaining = self._break_total
        self._pause_remaining = None
        self._saved_work_remaining = None
        return [SchedulerEvent.STATE_CHANGED, SchedulerEvent.BREAK_STARTED]

    def _reset_work_cycle(self) -> None:
        self._work_total = self._config.interval_minutes * 60
        self._work_remaining = self._work_total
        self._state = SchedulerState.WORKING

    def _enter_break_or_defer(self, is_fullscreen: bool) -> list[SchedulerEvent]:
        if self._config.fullscreen_dnd and is_fullscreen:
            self._state = SchedulerState.DEFERRED_FULLSCREEN
            self._fullscreen_grace_remaining = self.FULLSCREEN_EXIT_GRACE_SECONDS
            return [SchedulerEvent.STATE_CHANGED, SchedulerEvent.FULLSCREEN_DEFERRED]
        return self._start_break()

    def tick(self, is_fullscreen: bool = False, is_user_away: bool = False) -> list[SchedulerEvent]:
        """Advance scheduler by exactly one second."""
        self._last_is_fullscreen = bool(is_fullscreen) and not bool(is_user_away)

        if is_user_away:
            self._away_seconds += 1
            if self._state in (SchedulerState.BREAK_ACTIVE, SchedulerState.BREAK_COMPLETED):
                self._break_remaining = 0
                self._reset_work_cycle()
                return [SchedulerEvent.STATE_CHANGED, SchedulerEvent.BREAK_DISMISSED]
            if self._state in (
                SchedulerState.WORKING,
                SchedulerState.SNOOZED,
                SchedulerState.DEFERRED_FULLSCREEN,
            ):
                if self._away_seconds >= self._config.break_seconds:
                    changed = (
                        self._state != SchedulerState.WORKING
                        or self._work_remaining != self._config.interval_minutes * 60
                    )
                    self._reset_work_cycle()
                    return [SchedulerEvent.STATE_CHANGED] if changed else []
                return []
        else:
            self._away_seconds = 0

        if self._state == SchedulerState.WORKING:
            self._work_remaining -= 1
            if self._work_remaining <= 0:
                self._work_remaining = 0
                return self._enter_break_or_defer(is_fullscreen)
            return []

        if self._state == SchedulerState.SNOOZED:
            self._work_remaining -= 1
            if self._work_remaining <= 0:
                self._work_remaining = 0
                return self._enter_break_or_defer(is_fullscreen)
            return []

        if self._state == SchedulerState.DEFERRED_FULLSCREEN:
            if not self._config.fullscreen_dnd:
                return self._start_break()
            if is_fullscreen:
                self._fullscreen_grace_remaining = self.FULLSCREEN_EXIT_GRACE_SECONDS
                return []
            self._fullscreen_grace_remaining -= 1
            if self._fullscreen_grace_remaining <= 0:
                return self._start_break()
            return []

        if self._state == SchedulerState.BREAK_ACTIVE:
            self._break_remaining -= 1
            if self._break_remaining <= 0:
                self._break_remaining = 0
                self._state = SchedulerState.BREAK_COMPLETED
                self._complete_remaining = self.COMPLETE_BANNER_SECONDS
                return [SchedulerEvent.STATE_CHANGED, SchedulerEvent.BREAK_COMPLETED]
            return [SchedulerEvent.BREAK_TICK]

        if self._state == SchedulerState.BREAK_COMPLETED:
            self._complete_remaining -= 1
            if self._complete_remaining <= 0:
                self._reset_work_cycle()
                return [SchedulerEvent.STATE_CHANGED, SchedulerEvent.BREAK_DISMISSED]
            return []

        if self._state == SchedulerState.PAUSED:
            if self._pause_remaining is not None:
                self._pause_remaining -= 1
                if self._pause_remaining <= 0:
                    return self.resume()
            return []

        return []

    def trigger_now(self) -> list[SchedulerEvent]:
        """Start a gaze break immediately regardless of remaining work time."""
        return self._start_break()

    def snooze(self, minutes: int | None = None) -> list[SchedulerEvent]:
        """Defer the current or upcoming break by `minutes` (default config snooze)."""
        snooze_mins = self._config.snooze_minutes if minutes is None else max(1, int(minutes))
        was_overlay = self._state in (
            SchedulerState.BREAK_ACTIVE,
            SchedulerState.BREAK_COMPLETED,
        )
        self._state = SchedulerState.SNOOZED
        self._work_total = snooze_mins * 60
        self._work_remaining = self._work_total
        self._break_remaining = 0
        self._pause_remaining = None
        events = [SchedulerEvent.STATE_CHANGED]
        if was_overlay:
            events.append(SchedulerEvent.BREAK_DISMISSED)
        return events

    def skip_break(self) -> list[SchedulerEvent]:
        """Skip the current break and begin a fresh work interval."""
        was_overlay = self._state in (
            SchedulerState.BREAK_ACTIVE,
            SchedulerState.BREAK_COMPLETED,
        )
        self._break_remaining = 0
        self._reset_work_cycle()
        events = [SchedulerEvent.STATE_CHANGED]
        if was_overlay:
            events.append(SchedulerEvent.BREAK_DISMISSED)
        return events

    def pause(self, minutes: int | None = None) -> list[SchedulerEvent]:
        """Pause reminders for `minutes`, or indefinitely if `minutes is None`."""
        was_overlay = self._state in (
            SchedulerState.BREAK_ACTIVE,
            SchedulerState.BREAK_COMPLETED,
        )
        if self._state in (SchedulerState.WORKING, SchedulerState.SNOOZED):
            self._saved_work_remaining = max(1, self._work_remaining)
        else:
            self._saved_work_remaining = self._config.interval_minutes * 60

        self._state = SchedulerState.PAUSED
        self._pause_remaining = None if minutes is None else max(1, int(minutes)) * 60
        self._break_remaining = 0
        events = [SchedulerEvent.STATE_CHANGED]
        if was_overlay:
            events.append(SchedulerEvent.BREAK_DISMISSED)
        return events

    def resume(self) -> list[SchedulerEvent]:
        """Resume reminders from a paused state."""
        if self._state != SchedulerState.PAUSED:
            return []
        self._work_total = self._config.interval_minutes * 60
        restored = self._saved_work_remaining or self._work_total
        self._work_remaining = min(restored, self._work_total)
        self._pause_remaining = None
        self._saved_work_remaining = None
        self._state = SchedulerState.WORKING
        return [SchedulerEvent.STATE_CHANGED]

    def update_config(self, config: AppConfig) -> list[SchedulerEvent]:
        """Apply updated user preferences without jolting the current session."""
        self._config = config
        new_work_total = config.interval_minutes * 60
        events: list[SchedulerEvent] = []

        if self._state == SchedulerState.WORKING:
            self._work_total = new_work_total
            if self._work_remaining > new_work_total:
                self._work_remaining = new_work_total
            events.append(SchedulerEvent.STATE_CHANGED)
        elif self._state == SchedulerState.DEFERRED_FULLSCREEN and not config.fullscreen_dnd:
            return self._start_break()
        else:
            events.append(SchedulerEvent.STATE_CHANGED)

        return events
