"""Offscreen PySide6 smoke tests verifying UI rendering across themes and states."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from eyecare.core.config import AppConfig
from eyecare.core.scheduler import EyeCareScheduler, SchedulerState
from eyecare.ui.dynamic_pill import DynamicPillWindow
from eyecare.ui.theme import WARM_DARK, WARM_LIGHT, bundled_fonts_dir, load_bundled_fonts, ui_font
from eyecare.ui.tray_icon import render_tray_icon
from eyecare.ui.tray_panel import TrayPanelWindow


class UiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_bundled_noto_sans_sc_loads_and_maps_weights_safely(self) -> None:
        fonts_dir = bundled_fonts_dir()
        for name in (
            "NotoSansSC-Subset-Regular.ttf",
            "NotoSansSC-Subset-Medium.ttf",
            "NotoSansSC-Subset-Bold.ttf",
        ):
            self.assertTrue((fonts_dir / name).exists(), f"missing subset font {name}")
        family = load_bundled_fonts()
        self.assertEqual(family, "Noto Sans SC")

        f_med = ui_font(13, QFont.Weight.Medium)
        self.assertEqual(f_med.family(), "Noto Sans SC")
        self.assertEqual(f_med.weight(), QFont.Weight.Medium)

        f_demi = ui_font(14, QFont.Weight.DemiBold)
        self.assertEqual(f_demi.family(), "Noto Sans SC")
        self.assertEqual(f_demi.weight(), QFont.Weight.Bold)

    def test_dynamic_pill_renders_all_states_and_themes(self) -> None:
        for palette in (WARM_LIGHT, WARM_DARK):
            pill = DynamicPillWindow(palette=palette)
            for mode, morph, prog in (
                ("active", 0.0, 0.25),
                ("active", 1.0, 0.65),
                ("completed", 0.0, 1.0),
            ):
                pill.set_preview_state(mode=mode, morph=morph, progress=prog, remaining_seconds=12)
                pm = pill.grab()
                self.assertFalse(pm.isNull())
                self.assertEqual(pm.width(), pill.width())
                self.assertEqual(pm.height(), pill.height())

    def test_tray_panel_renders_light_and_dark(self) -> None:
        cfg = AppConfig(interval_minutes=12, break_seconds=35, today_completed=5, today_rest_seconds=100)
        sched = EyeCareScheduler(cfg)
        for palette in (WARM_LIGHT, WARM_DARK):
            panel = TrayPanelWindow(config=cfg, palette=palette)
            panel.sync_state(sched.snapshot(), cfg)
            pm = panel.grab()
            self.assertFalse(pm.isNull())
            self.assertEqual(pm.width(), panel.width())
            self.assertEqual(pm.height(), panel.height())
            # Ensure panel height comfortably fits all labels without vertical text overlap
            panel.show()
            self.app.processEvents()
            self.assertGreaterEqual(panel.height(), panel.minimumSizeHint().height())
            for lbl in (*panel._title_labels, *panel._sub_labels):
                self.assertGreaterEqual(
                    lbl.height(),
                    lbl.sizeHint().height(),
                    f"Label vertically squeezed: {lbl.text()!r}",
                )
            panel.hide()

    def test_tray_panel_restores_and_remains_clickable_after_minimize(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        cfg = AppConfig()
        panel = TrayPanelWindow(config=cfg, palette=WARM_LIGHT)
        fired: list[str] = []
        panel.pause_toggle_requested.connect(lambda: fired.append("pause"))

        panel.show_near_tray()
        self.app.processEvents()
        panel.showMinimized()
        self.app.processEvents()
        self.assertFalse(panel.isVisible())
        self.assertFalse(panel.isMinimized())

        panel.toggle_near_tray()
        self.app.processEvents()
        self.assertTrue(panel.isVisible())
        self.assertFalse(panel.isMinimized())
        QTest.mouseClick(panel._btn_pause, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(fired, ["pause"])
        panel.hide()

    def test_tray_icon_renders_all_states(self) -> None:
        for st in SchedulerState:
            icon = render_tray_icon(st)
            self.assertFalse(icon.isNull())
            pm = icon.pixmap(32, 32)
            self.assertFalse(pm.isNull())

    def test_break_completed_headline_and_palette_preserves_status_badge(self) -> None:
        cfg = AppConfig(interval_minutes=1, break_seconds=5)
        sched = EyeCareScheduler(cfg)
        sched.trigger_now()
        for _ in range(5):
            sched.tick()
        self.assertEqual(sched.state, SchedulerState.BREAK_COMPLETED)

        panel = TrayPanelWindow(config=cfg, palette=WARM_LIGHT)
        panel.sync_state(sched.snapshot(), cfg)
        self.assertIn("远眺完成", panel._hero_headline.text())

        sched.pause(minutes=60)
        panel.sync_state(sched.snapshot(), cfg)
        self.assertEqual(panel._status_badge.text(), "已暂停")
        panel.apply_palette(WARM_DARK)
        self.assertEqual(panel._status_badge.text(), "已暂停")

    def test_windows_release_backdrop_on_hide(self) -> None:
        from PySide6.QtGui import QPixmap

        cfg = AppConfig()
        panel = TrayPanelWindow(config=cfg, palette=WARM_LIGHT)
        panel_hidden: list[bool] = []
        panel.hidden.connect(lambda: panel_hidden.append(True))
        panel.set_preview_backdrop(QPixmap(32, 32))
        panel.show()
        self.app.processEvents()
        self.assertIsNotNone(panel._backdrop)
        panel.hide()
        self.app.processEvents()
        self.assertIsNone(panel._backdrop)
        self.assertTrue(panel_hidden)

        pill = DynamicPillWindow(palette=WARM_LIGHT)
        pill_hidden: list[bool] = []
        pill.hidden.connect(lambda: pill_hidden.append(True))
        pill.set_preview_state(backdrop=QPixmap(32, 32))
        pill.show()
        self.app.processEvents()
        self.assertIsNotNone(pill._backdrop)
        pill.hide()
        self.app.processEvents()
        self.assertIsNone(pill._backdrop)
        self.assertTrue(pill_hidden)


if __name__ == "__main__":
    unittest.main()
