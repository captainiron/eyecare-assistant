"""Unit tests for the deterministic EyeCareScheduler state machine."""

import unittest

from eyecare.core.config import AppConfig
from eyecare.core.scheduler import EyeCareScheduler, SchedulerEvent, SchedulerState


class SchedulerTests(unittest.TestCase):
    def _make_config(self, interval: int = 1, break_secs: int = 5, dnd: bool = True) -> AppConfig:
        return AppConfig(
            interval_minutes=interval,
            break_seconds=break_secs,
            snooze_minutes=2,
            fullscreen_dnd=dnd,
        )

    def test_normal_work_break_complete_cycle(self) -> None:
        cfg = self._make_config(interval=1, break_secs=5)
        sched = EyeCareScheduler(cfg)
        self.assertEqual(sched.state, SchedulerState.WORKING)

        # 59 ticks stay in WORKING
        for _ in range(59):
            self.assertEqual(sched.tick(is_fullscreen=False), [])
        self.assertEqual(sched.snapshot().work_remaining_seconds, 1)

        # 60th tick starts break
        events = sched.tick(is_fullscreen=False)
        self.assertIn(SchedulerEvent.BREAK_STARTED, events)
        self.assertEqual(sched.state, SchedulerState.BREAK_ACTIVE)
        self.assertEqual(sched.snapshot().break_remaining_seconds, 5)

        # 4 ticks emit BREAK_TICK
        for expected in (4, 3, 2, 1):
            ev = sched.tick()
            self.assertEqual(ev, [SchedulerEvent.BREAK_TICK])
            self.assertEqual(sched.snapshot().break_remaining_seconds, expected)

        # 5th tick completes break
        ev = sched.tick()
        self.assertIn(SchedulerEvent.BREAK_COMPLETED, ev)
        self.assertEqual(sched.state, SchedulerState.BREAK_COMPLETED)

        # Completion banner holds 2 seconds then dismisses & resets work cycle
        self.assertEqual(sched.tick(), [])
        ev = sched.tick()
        self.assertIn(SchedulerEvent.BREAK_DISMISSED, ev)
        self.assertEqual(sched.state, SchedulerState.WORKING)
        self.assertEqual(sched.snapshot().work_remaining_seconds, 60)

    def test_fullscreen_dnd_defers_and_applies_exit_grace(self) -> None:
        cfg = self._make_config(interval=1, break_secs=5, dnd=True)
        sched = EyeCareScheduler(cfg)

        for _ in range(59):
            sched.tick(is_fullscreen=True)
        ev = sched.tick(is_fullscreen=True)
        self.assertIn(SchedulerEvent.FULLSCREEN_DEFERRED, ev)
        self.assertEqual(sched.state, SchedulerState.DEFERRED_FULLSCREEN)

        # Stays silently deferred while fullscreen persists
        for _ in range(30):
            self.assertEqual(sched.tick(is_fullscreen=True), [])
        self.assertEqual(sched.state, SchedulerState.DEFERRED_FULLSCREEN)

        # Exit fullscreen for 10 seconds, then re-enter -> grace resets
        for _ in range(10):
            self.assertEqual(sched.tick(is_fullscreen=False), [])
        self.assertEqual(sched.state, SchedulerState.DEFERRED_FULLSCREEN)
        sched.tick(is_fullscreen=True)
        self.assertEqual(sched.snapshot().fullscreen_grace_seconds, sched.FULLSCREEN_EXIT_GRACE_SECONDS)

        # Stay out of fullscreen for full 15s grace -> gently triggers break
        for _ in range(sched.FULLSCREEN_EXIT_GRACE_SECONDS - 1):
            self.assertEqual(sched.tick(is_fullscreen=False), [])
        ev = sched.tick(is_fullscreen=False)
        self.assertIn(SchedulerEvent.BREAK_STARTED, ev)
        self.assertEqual(sched.state, SchedulerState.BREAK_ACTIVE)

    def test_snooze_and_skip(self) -> None:
        cfg = self._make_config(interval=1, break_secs=5)
        sched = EyeCareScheduler(cfg)

        sched.trigger_now()
        self.assertEqual(sched.state, SchedulerState.BREAK_ACTIVE)

        ev = sched.snooze(2)
        self.assertIn(SchedulerEvent.BREAK_DISMISSED, ev)
        self.assertEqual(sched.state, SchedulerState.SNOOZED)
        self.assertEqual(sched.snapshot().work_remaining_seconds, 120)

        for _ in range(119):
            sched.tick(is_fullscreen=False)
        ev = sched.tick(is_fullscreen=False)
        self.assertIn(SchedulerEvent.BREAK_STARTED, ev)

        ev = sched.skip_break()
        self.assertIn(SchedulerEvent.BREAK_DISMISSED, ev)
        self.assertEqual(sched.state, SchedulerState.WORKING)
        self.assertEqual(sched.snapshot().work_remaining_seconds, 60)

    def test_timed_pause_auto_resumes_and_preserves_remaining_time(self) -> None:
        cfg = self._make_config(interval=10, break_secs=20)
        sched = EyeCareScheduler(cfg)
        for _ in range(100):
            sched.tick()
        self.assertEqual(sched.snapshot().work_remaining_seconds, 500)

        sched.pause(minutes=1)
        self.assertEqual(sched.state, SchedulerState.PAUSED)
        for _ in range(59):
            self.assertEqual(sched.tick(), [])
        ev = sched.tick()
        self.assertIn(SchedulerEvent.STATE_CHANGED, ev)
        self.assertEqual(sched.state, SchedulerState.WORKING)
        self.assertEqual(sched.snapshot().work_remaining_seconds, 500)

    def test_update_config_clamps_work_remaining_and_releases_dnd(self) -> None:
        cfg = self._make_config(interval=20, break_secs=20, dnd=True)
        sched = EyeCareScheduler(cfg)
        self.assertEqual(sched.snapshot().work_remaining_seconds, 1200)

        cfg.interval_minutes = 5
        sched.update_config(cfg)
        self.assertEqual(sched.snapshot().work_remaining_seconds, 300)

        # Enter deferred fullscreen, then turn off fullscreen_dnd -> starts immediately
        for _ in range(300):
            sched.tick(is_fullscreen=True)
        self.assertEqual(sched.state, SchedulerState.DEFERRED_FULLSCREEN)
        cfg.fullscreen_dnd = False
        ev = sched.update_config(cfg)
        self.assertIn(SchedulerEvent.BREAK_STARTED, ev)
        self.assertEqual(sched.state, SchedulerState.BREAK_ACTIVE)

    def test_user_away_pauses_and_resets_cycle_after_break_duration(self) -> None:
        cfg = self._make_config(interval=1, break_secs=5, dnd=True)
        sched = EyeCareScheduler(cfg)

        # Work for 40 seconds (20s left)
        for _ in range(40):
            sched.tick()
        self.assertEqual(sched.snapshot().work_remaining_seconds, 20)

        # User locks screen for 3 seconds (< break_secs): countdown pauses without triggering break
        for _ in range(3):
            self.assertEqual(sched.tick(is_user_away=True), [])
        self.assertEqual(sched.state, SchedulerState.WORKING)
        self.assertEqual(sched.snapshot().work_remaining_seconds, 20)

        # Stay away for 2 more seconds (total 5s == break_secs): resets to fresh work cycle
        self.assertEqual(sched.tick(is_user_away=True), [])
        ev = sched.tick(is_user_away=True)
        self.assertIn(SchedulerEvent.STATE_CHANGED, ev)
        self.assertEqual(sched.state, SchedulerState.WORKING)
        self.assertEqual(sched.snapshot().work_remaining_seconds, 60)

        # Returning from lock screen does NOT trigger an immediate break
        self.assertEqual(sched.tick(is_user_away=False), [])
        self.assertEqual(sched.state, SchedulerState.WORKING)
        self.assertEqual(sched.snapshot().work_remaining_seconds, 59)


if __name__ == "__main__":
    unittest.main()
