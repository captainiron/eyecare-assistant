"""Unit tests for Win32 fullscreen detection heuristics and soft chime synthesis."""

from pathlib import Path
import tempfile
import unittest
import wave

from eyecare.native.sound import VALID_SOUND_PRESETS, _synthesize_preset
from eyecare.native.win32_api import (
    IS_WINDOWS,
    Rect,
    SingleInstanceGuard,
    WS_CAPTION,
    WS_THICKFRAME,
    evaluate_fullscreen_geometry,
    trim_process_working_set,
)


class Win32FullscreenHeuristicsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mon = Rect(0, 0, 1920, 1080)
        self.work_with_taskbar = Rect(0, 0, 1920, 1032)
        self.work_autohide = Rect(0, 0, 1920, 1080)

    def test_normal_windowed_app_is_not_fullscreen(self) -> None:
        win = Rect(100, 100, 1400, 900)
        self.assertFalse(
            evaluate_fullscreen_geometry(
                win, self.mon, self.work_with_taskbar, WS_CAPTION | WS_THICKFRAME, "Chrome_WidgetWin_1"
            )
        )

    def test_maximized_app_with_visible_taskbar_is_not_fullscreen(self) -> None:
        win = Rect(0, 0, 1920, 1032)
        self.assertFalse(
            evaluate_fullscreen_geometry(
                win, self.mon, self.work_with_taskbar, WS_CAPTION | WS_THICKFRAME, "Chrome_WidgetWin_1"
            )
        )

    def test_fullscreen_video_or_ppt_covering_monitor_is_fullscreen(self) -> None:
        win = Rect(0, 0, 1920, 1080)
        self.assertTrue(
            evaluate_fullscreen_geometry(
                win, self.mon, self.work_with_taskbar, 0, "screenClass"
            )
        )

    def test_desktop_shell_classes_never_trigger_fullscreen(self) -> None:
        win = Rect(0, 0, 1920, 1080)
        for cls in ("Progman", "WorkerW", "Shell_TrayWnd"):
            self.assertFalse(
                evaluate_fullscreen_geometry(win, self.mon, self.work_with_taskbar, 0, cls)
            )

    def test_autohide_taskbar_distinguishes_maximized_vs_borderless_fullscreen(self) -> None:
        win = Rect(0, 0, 1920, 1080)
        # Normal maximized app keeps WS_CAPTION & WS_THICKFRAME -> NOT fullscreen
        self.assertFalse(
            evaluate_fullscreen_geometry(
                win, self.mon, self.work_autohide, WS_CAPTION | WS_THICKFRAME, "Chrome_WidgetWin_1"
            )
        )
        # Borderless fullscreen game or F11 video drops WS_CAPTION -> IS fullscreen
        self.assertTrue(
            evaluate_fullscreen_geometry(
                win, self.mon, self.work_autohide, 0, "Chrome_WidgetWin_1"
            )
        )

    def test_all_soft_chime_presets_synthesize_cleanly(self) -> None:
        import struct

        with tempfile.TemporaryDirectory() as tmp:
            for preset in VALID_SOUND_PRESETS:
                wav_path = Path(tmp) / f"{preset}.wav"
                _synthesize_preset(preset, wav_path)
                self.assertTrue(wav_path.exists())
                with wave.open(str(wav_path), "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 1)
                    self.assertEqual(wf.getframerate(), 22050)
                    n_frames = wf.getnframes()
                    self.assertGreater(n_frames, 20000)
                    samples = struct.unpack(f"<{n_frames}h", wf.readframes(n_frames))
                    peak = max(abs(s) for s in samples)
                    # Whisper-soft peak volume (< 13% full scale) and click-free ends
                    self.assertGreater(peak, 600, f"preset {preset} too quiet")
                    self.assertLess(peak, int(32767 * 0.13), f"preset {preset} too loud")
                    self.assertLess(abs(samples[0]), 20)
                    self.assertLess(abs(samples[-1]), 20)

    def test_single_instance_guard_blocks_duplicate_mutex(self) -> None:
        if not IS_WINDOWS:
            self.skipTest("Win32 mutex test requires Windows")
        import uuid

        mutex_name = f"Local\\EyeCareAssistant_Test_{uuid.uuid4().hex}"
        first = SingleInstanceGuard(name=mutex_name)
        second = SingleInstanceGuard(name=mutex_name)
        try:
            self.assertTrue(first.acquire())
            self.assertFalse(second.acquire())
        finally:
            second.release()
            first.release()

    def test_trim_process_working_set_succeeds(self) -> None:
        if not IS_WINDOWS:
            self.skipTest("Win32 working set trim requires Windows")
        self.assertTrue(trim_process_working_set())


if __name__ == "__main__":
    unittest.main()
