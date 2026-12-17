"""Windows 11 Quick-Settings-style Warm Frosted Glass Tray Control Panel."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import time
from typing import Any

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPixmapCache,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from eyecare.core.config import AppConfig
from eyecare.core.scheduler import SchedulerSnapshot, SchedulerState
from eyecare.native.sound import SOUND_PRESETS
from eyecare.native.win32_api import force_foreground_window, is_window_iconic
from eyecare.ui.glass_effect import capture_frosted_backdrop, paint_warm_glass_card
from eyecare.ui.theme import ThemePalette, WARM_LIGHT, ui_font


def _format_mmss(seconds: int) -> str:
    clamped = max(0, int(seconds))
    mins, secs = divmod(clamped, 60)
    return f"{mins:02d}:{secs:02d}"


def _format_today_summary(count: int, rest_seconds: int) -> str:
    if count <= 0:
        return "今日还没有远眺，记得温柔善待双眼"
    if rest_seconds >= 60:
        mins = rest_seconds // 60
        rem = rest_seconds % 60
        dur = f"{mins} 分 {rem} 秒" if rem else f"{mins} 分钟"
    else:
        dur = f"{rest_seconds} 秒"
    return f"今日已远眺 {count} 次 · 累计护眼 {dur}"


class WarmBrandBadge(QWidget):
    """Small warm sunlit eye/horizon emblem for the panel header."""

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self.setFixedSize(26, 26)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self._palette

        rect = QRectF(1.0, 1.0, 24.0, 24.0)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, pal.accent_warm)
        grad.setColorAt(1.0, pal.accent_sage)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, 8.0, 8.0)

        # Stylized gentle eye curve + warm pupil dot (consistent ivory mark across themes)
        fg = QColor(255, 253, 250)
        eye = QPainterPath()
        eye.moveTo(6.2, 13.0)
        eye.quadTo(13.0, 7.6, 19.8, 13.0)
        eye.quadTo(13.0, 18.4, 6.2, 13.0)
        pen = QPen(fg, 1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(eye)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        painter.drawEllipse(QPointF(13.0, 13.0), 2.3, 2.3)


class WarmToggleSwitch(QAbstractButton):
    """Win11-inspired smooth sliding pill toggle switch."""

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._offset = 0.0
        self.setCheckable(True)
        self.setFixedSize(40, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_val)
        self.toggled.connect(self._animate_to_state)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_checked_instant(self, checked: bool) -> None:
        target = bool(checked)
        if self.isChecked() == target and self._anim.state() != QVariantAnimation.State.Running:
            expected = 1.0 if target else 0.0
            if self._offset == expected:
                return
        self.blockSignals(True)
        self.setChecked(target)
        self._offset = 1.0 if target else 0.0
        self.blockSignals(False)
        self.update()

    def _animate_to_state(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def _on_anim_val(self, val: object) -> None:
        self._offset = float(val)
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self._palette

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = rect.height() * 0.5

        if self.isChecked():
            grad = QLinearGradient(rect.topLeft(), rect.topRight())
            grad.setColorAt(0.0, pal.accent_warm)
            grad.setColorAt(1.0, pal.accent_sage)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawRoundedRect(rect, radius, radius)
        else:
            painter.setPen(QPen(pal.chip_border, 1.0))
            painter.setBrush(pal.track_bg)
            painter.drawRoundedRect(rect, radius, radius)

        thumb_d = 16.0
        min_x = 3.0
        max_x = self.width() - thumb_d - 3.0
        tx = min_x + (max_x - min_x) * self._offset
        ty = (self.height() - thumb_d) * 0.5

        thumb_color = QColor(255, 253, 250) if (self.isChecked() or not pal.is_dark) else pal.text_primary
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(thumb_color)
        painter.drawEllipse(QRectF(tx, ty, thumb_d, thumb_d))


class WarmSegmentedControl(QWidget):
    """Frosted segmented pill selector for intervals, break durations, and theme."""

    value_changed = Signal(object)

    def __init__(
        self,
        options: list[tuple[Any, str]],
        palette: ThemePalette,
        parent: QWidget | None = None,
        emit_on_reclick: bool = False,
    ) -> None:
        super().__init__(parent)
        self._options = options
        self._palette = palette
        self._emit_on_reclick = emit_on_reclick
        self._current_value = options[0][0]
        self._hovered_index = -1
        self.setFixedHeight(28)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_value(self, value: Any) -> None:
        self._current_value = value
        self.update()

    def _segment_rect(self, index: int) -> QRectF:
        pad = 2.5
        inner_w = max(1.0, self.width() - pad * 2.0)
        seg_w = inner_w / max(1, len(self._options))
        return QRectF(pad + index * seg_w, pad, seg_w, self.height() - pad * 2.0)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position()
        hovered = -1
        for i in range(len(self._options)):
            if self._segment_rect(i).contains(pos):
                hovered = i
                break
        if hovered != self._hovered_index:
            self._hovered_index = hovered
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered_index = -1
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            for i, (opt_val, _) in enumerate(self._options):
                if self._segment_rect(i).contains(pos):
                    if opt_val != self._current_value or self._emit_on_reclick:
                        self._current_value = opt_val
                        self.update()
                        self.value_changed.emit(opt_val)
                    return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        pal = self._palette

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(pal.chip_border, 1.0))
        painter.setBrush(pal.track_bg)
        painter.drawRoundedRect(outer, 14.0, 14.0)

        font = ui_font(11, QFont.Weight.Medium)
        painter.setFont(font)

        for i, (opt_val, label) in enumerate(self._options):
            seg = self._segment_rect(i)
            is_active = opt_val == self._current_value
            is_hovered = i == self._hovered_index

            if is_active:
                painter.setPen(QPen(pal.chip_active_border, 1.0))
                painter.setBrush(pal.chip_active_bg)
                painter.drawRoundedRect(seg, 11.5, 11.5)
                painter.setPen(pal.chip_active_text)
            elif is_hovered:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pal.chip_hover)
                painter.drawRoundedRect(seg, 11.5, 11.5)
                painter.setPen(pal.text_primary)
            else:
                painter.setPen(pal.text_secondary)

            painter.drawText(seg, Qt.AlignmentFlag.AlignCenter, label)


class WarmStepperPill(QWidget):
    """Compact frosted `- value +` stepper supporting click, hold-repeat, and wheel."""

    value_changed = Signal(int)

    def __init__(
        self,
        minimum: int,
        maximum: int,
        step: int,
        suffix: str,
        palette: ThemePalette,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._min = minimum
        self._max = maximum
        self._step = max(1, step)
        self._suffix = suffix
        self._palette = palette
        self._value = minimum
        self._hovered_part: str | None = None  # "minus" | "plus" | None
        self._repeat_delta = 0

        self.setFixedSize(112, 26)
        self.setMouseTracking(True)
        self.setToolTip(f"点击 −/+ 或滚轮微调（{minimum}–{maximum}{suffix.strip()}）")

        self._repeat_delay = QTimer(self)
        self._repeat_delay.setSingleShot(True)
        self._repeat_delay.setInterval(360)
        self._repeat_delay.timeout.connect(self._start_repeating)

        self._repeat_tick = QTimer(self)
        self._repeat_tick.setInterval(85)
        self._repeat_tick.timeout.connect(self._on_repeat_tick)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_value(self, value: int) -> None:
        clamped = max(self._min, min(self._max, int(value)))
        if clamped != self._value:
            self._value = clamped
            self.update()

    def _minus_rect(self) -> QRectF:
        return QRectF(2.0, 2.0, 24.0, self.height() - 4.0)

    def _plus_rect(self) -> QRectF:
        return QRectF(self.width() - 26.0, 2.0, 24.0, self.height() - 4.0)

    def _nudge(self, delta: int) -> None:
        target = max(self._min, min(self._max, self._value + delta))
        if target != self._value:
            self._value = target
            self.update()
            self.value_changed.emit(self._value)

    def _start_repeating(self) -> None:
        if self._repeat_delta != 0:
            self._repeat_tick.start()

    def _on_repeat_tick(self) -> None:
        if self._repeat_delta != 0:
            self._nudge(self._repeat_delta)

    def _stop_repeat(self) -> None:
        self._repeat_delay.stop()
        self._repeat_tick.stop()
        self._repeat_delta = 0

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position()
        part: str | None = None
        if self._minus_rect().contains(pos):
            part = "minus"
        elif self._plus_rect().contains(pos):
            part = "plus"

        if part != self._hovered_part:
            self._hovered_part = part
            if part is not None:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.unsetCursor()
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered_part = None
        self.unsetCursor()
        self._stop_repeat()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._minus_rect().contains(pos):
                self._nudge(-self._step)
                self._repeat_delta = -self._step
                self._repeat_delay.start()
                event.accept()
                return
            if self._plus_rect().contains(pos):
                self._nudge(self._step)
                self._repeat_delta = self._step
                self._repeat_delay.start()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        self._stop_repeat()
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # type: ignore[override]
        delta_y = event.angleDelta().y()
        if delta_y > 0:
            self._nudge(self._step)
            event.accept()
        elif delta_y < 0:
            self._nudge(-self._step)
            event.accept()
        else:
            super().wheelEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        pal = self._palette

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(pal.chip_border, 1.0))
        painter.setBrush(pal.chip_bg)
        painter.drawRoundedRect(outer, 13.0, 13.0)

        minus_r = self._minus_rect()
        plus_r = self._plus_rect()
        can_minus = self._value > self._min
        can_plus = self._value < self._max

        for part_name, rect, enabled, symbol in (
            ("minus", minus_r, can_minus, "−"),
            ("plus", plus_r, can_plus, "+"),
        ):
            if enabled and self._hovered_part == part_name:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pal.chip_active_bg)
                painter.drawRoundedRect(rect, 11.0, 11.0)
                fg = pal.chip_active_text
            elif enabled:
                fg = pal.text_secondary
            else:
                fg = pal.text_muted

            painter.setFont(ui_font(13, QFont.Weight.Medium, numeric=True))
            painter.setPen(fg)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, symbol)

        val_rect = QRectF(minus_r.right(), 0.0, plus_r.left() - minus_r.right(), float(self.height()))
        painter.setFont(ui_font(11, QFont.Weight.DemiBold, numeric=True))
        painter.setPen(pal.text_primary)
        painter.drawText(val_rect, Qt.AlignmentFlag.AlignCenter, f"{self._value}{self._suffix}")


class WarmPillButton(QPushButton):
    """Soft rounded primary or frosted secondary action button."""

    def __init__(
        self,
        text: str,
        palette: ThemePalette,
        primary: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self._palette = palette
        self._primary = primary
        self._hovered = False
        self.setFixedHeight(32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        pal = self._palette

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = rect.height() * 0.5

        if self._primary:
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            c1 = pal.primary_btn_start.lighter(106) if self._hovered else pal.primary_btn_start
            c2 = pal.primary_btn_end.lighter(106) if self._hovered else pal.primary_btn_end
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawRoundedRect(rect, radius, radius)
            painter.setPen(pal.primary_btn_text)
        else:
            bg = pal.chip_hover if self._hovered else pal.chip_bg
            painter.setPen(QPen(pal.chip_border, 1.0))
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, radius, radius)
            painter.setPen(pal.text_primary if self._hovered else pal.text_secondary)

        painter.setFont(ui_font(12, QFont.Weight.Medium))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())


class CountdownRingWidget(QWidget):
    """Circular warm progress ring showing remaining time or active break state."""

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._progress = 0.0
        self._center_text = "10:00"
        self._sub_text = "下次远眺"
        self._accent_mode = "working"
        self.setFixedSize(72, 72)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_snapshot(self, snapshot: SchedulerSnapshot) -> None:
        st = snapshot.state
        if st in (SchedulerState.WORKING, SchedulerState.SNOOZED):
            total = max(1, snapshot.work_total_seconds)
            self._progress = max(0.0, min(1.0, 1.0 - snapshot.work_remaining_seconds / total))
            self._center_text = _format_mmss(snapshot.work_remaining_seconds)
            self._sub_text = "稍后提醒" if st == SchedulerState.SNOOZED else "下次远眺"
            self._accent_mode = "working"
        elif st == SchedulerState.BREAK_ACTIVE:
            total = max(1, snapshot.break_total_seconds)
            self._progress = max(0.0, min(1.0, 1.0 - snapshot.break_remaining_seconds / total))
            self._center_text = f"{snapshot.break_remaining_seconds}s"
            self._sub_text = "远眺中"
            self._accent_mode = "break"
        elif st == SchedulerState.BREAK_COMPLETED:
            self._progress = 1.0
            self._center_text = "完成"
            self._sub_text = "护眼达成"
            self._accent_mode = "break"
        elif st == SchedulerState.DEFERRED_FULLSCREEN:
            self._progress = 1.0
            self._center_text = "免打扰"
            self._sub_text = "全屏延后"
            self._accent_mode = "dnd"
        else:  # PAUSED
            self._progress = 0.0
            if snapshot.pause_remaining_seconds is not None:
                self._center_text = _format_mmss(snapshot.pause_remaining_seconds)
            else:
                self._center_text = "已暂停"
            self._sub_text = "暂停中"
            self._accent_mode = "paused"
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        pal = self._palette

        ring_rect = QRectF(6.0, 6.0, self.width() - 12.0, self.height() - 12.0)

        track_pen = QPen(pal.track_bg, 4.5)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(ring_rect)

        if self._progress > 0.005:
            grad = QLinearGradient(ring_rect.topLeft(), ring_rect.bottomRight())
            if self._accent_mode == "break":
                grad.setColorAt(0.0, pal.accent_sage_soft)
                grad.setColorAt(1.0, pal.accent_sage)
            elif self._accent_mode == "dnd":
                grad.setColorAt(0.0, pal.accent_warm)
                grad.setColorAt(1.0, pal.accent_warm_soft)
            else:
                grad.setColorAt(0.0, pal.accent_warm)
                grad.setColorAt(1.0, pal.accent_sage)

            arc_pen = QPen(grad, 4.5)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            painter.drawArc(ring_rect, 90 * 16, int(-self._progress * 360.0 * 16.0))

        is_numeric = ":" in self._center_text or self._center_text.endswith("s")
        painter.setFont(ui_font(14 if is_numeric else 12, QFont.Weight.DemiBold, numeric=is_numeric))
        painter.setPen(pal.text_primary)
        painter.drawText(QRectF(0, 18, self.width(), 22), Qt.AlignmentFlag.AlignCenter, self._center_text)

        painter.setFont(ui_font(9, QFont.Weight.Normal))
        painter.setPen(pal.text_muted)
        painter.drawText(QRectF(0, 39, self.width(), 16), Qt.AlignmentFlag.AlignCenter, self._sub_text)


class _GlassSectionCard(QFrame):
    """Subtle rounded frosted container grouping related controls inside the panel."""

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(QPen(self._palette.card_section_border, 1.0))
        painter.setBrush(self._palette.card_section_bg)
        painter.drawRoundedRect(rect, 12.0, 12.0)


class _DividerLine(QWidget):
    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self.setFixedHeight(1)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._palette.divider)


class TrayPanelWindow(QWidget):
    """Win11 tray-anchored Warm Frosted Glass control & quick settings flyout."""

    trigger_now_requested = Signal()
    pause_toggle_requested = Signal()
    interval_changed = Signal(int)
    break_seconds_changed = Signal(int)
    fullscreen_dnd_changed = Signal(bool)
    theme_mode_changed = Signal(str)
    sound_enabled_changed = Signal(bool)
    sound_preset_changed = Signal(str)
    autostart_changed = Signal(bool)
    quit_requested = Signal()
    hidden = Signal()

    CARD_W = 342
    CARD_H = 568
    SHADOW_MARGIN = 16

    def __init__(self, config: AppConfig, palette: ThemePalette = WARM_LIGHT) -> None:
        super().__init__(None)
        self._palette = palette
        self._backdrop: QPixmap | None = None
        self._last_hide_monotonic = 0.0
        self._last_show_monotonic = 0.0
        self._last_badge_key: tuple[SchedulerState, str] | None = None
        self._is_paused = False
        self._needs_native_recreate = False
        self._last_screen_key: tuple[str, float] | None = None
        self._dividers: list[_DividerLine] = []
        self._title_labels: list[QLabel] = []
        self._sub_labels: list[QLabel] = []

        self._minimize_collapse_timer = QTimer(self)
        self._minimize_collapse_timer.setSingleShot(True)
        self._minimize_collapse_timer.setInterval(0)
        self._minimize_collapse_timer.timeout.connect(self._collapse_from_minimize)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(self.CARD_W + self.SHADOW_MARGIN * 2, self.CARD_H + self.SHADOW_MARGIN * 2)

        self._build_ui(config)
        self.apply_palette(palette)

    def _build_ui(self, config: AppConfig) -> None:
        root = QVBoxLayout(self)
        m = self.SHADOW_MARGIN
        root.setContentsMargins(m + 18, m + 16, m + 18, m + 14)
        root.setSpacing(12)

        # 1. Header Row
        header = QHBoxLayout()
        header.setSpacing(9)
        self._brand_badge = WarmBrandBadge(self._palette)
        self._app_title = QLabel("远眺")
        self._app_title.setFont(ui_font(14, QFont.Weight.DemiBold))
        self._title_labels.append(self._app_title)

        self._status_badge = QLabel("守护中")
        self._status_badge.setFont(ui_font(11, QFont.Weight.Medium))
        self._status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status_badge.setFixedHeight(22)

        header.addWidget(self._brand_badge)
        header.addWidget(self._app_title)
        header.addStretch(1)
        header.addWidget(self._status_badge)
        root.addLayout(header)

        # 2. Hero Countdown & Quick Actions Card
        self._hero_card = _GlassSectionCard(self._palette)
        hero_layout = QHBoxLayout(self._hero_card)
        hero_layout.setContentsMargins(14, 12, 14, 12)
        hero_layout.setSpacing(14)

        self._ring = CountdownRingWidget(self._palette)
        hero_layout.addWidget(self._ring)

        hero_right = QVBoxLayout()
        hero_right.setSpacing(4)
        self._hero_headline = QLabel("专注工作中 · 柔和守护")
        self._hero_headline.setFont(ui_font(13, QFont.Weight.DemiBold))
        self._title_labels.append(self._hero_headline)

        self._today_label = QLabel(_format_today_summary(config.today_completed, config.today_rest_seconds))
        self._today_label.setFont(ui_font(11))
        self._today_label.setWordWrap(True)
        self._sub_labels.append(self._today_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.setContentsMargins(0, 6, 0, 0)
        self._btn_now = WarmPillButton("立即远眺", self._palette, primary=True)
        self._btn_now.clicked.connect(self._on_trigger_now_clicked)
        self._btn_pause = WarmPillButton("暂停 1 小时", self._palette, primary=False)
        self._btn_pause.clicked.connect(self.pause_toggle_requested.emit)
        btn_row.addWidget(self._btn_now, 1)
        btn_row.addWidget(self._btn_pause, 1)

        hero_right.addWidget(self._hero_headline)
        hero_right.addWidget(self._today_label)
        hero_right.addLayout(btn_row)
        hero_layout.addLayout(hero_right, 1)
        root.addWidget(self._hero_card)

        # 3. Settings Section Card
        self._settings_card = _GlassSectionCard(self._palette)
        settings_layout = QVBoxLayout(self._settings_card)
        settings_layout.setContentsMargins(14, 12, 14, 12)
        settings_layout.setSpacing(10)

        # Interval quick presets
        self._interval_seg = WarmSegmentedControl(
            [(5, "5分"), (10, "10分"), (20, "20分"), (30, "30分"), (45, "45分")],
            self._palette,
        )
        self._interval_seg.set_value(config.interval_minutes)
        self._interval_seg.value_changed.connect(lambda v: self.interval_changed.emit(int(v)))
        settings_layout.addLayout(self._make_preset_block("提醒间隔", self._interval_seg))

        # Break duration quick presets
        self._break_seg = WarmSegmentedControl(
            [(10, "10秒"), (20, "20秒"), (30, "30秒"), (45, "45秒"), (60, "60秒")],
            self._palette,
        )
        self._break_seg.set_value(config.break_seconds)
        self._break_seg.value_changed.connect(lambda v: self.break_seconds_changed.emit(int(v)))
        settings_layout.addLayout(self._make_preset_block("远眺时长", self._break_seg))

        # Theme mode segmented control
        self._theme_seg = WarmSegmentedControl(
            [("auto", "跟随系统"), ("light", "浅色"), ("dark", "深色")],
            self._palette,
        )
        self._theme_seg.set_value(config.theme_mode)
        self._theme_seg.value_changed.connect(lambda v: self.theme_mode_changed.emit(str(v)))
        settings_layout.addLayout(self._make_control_row("外观主题", self._theme_seg))

        div1 = _DividerLine(self._palette)
        self._dividers.append(div1)
        settings_layout.addWidget(div1)

        # Fullscreen DND toggle
        self._dnd_toggle = WarmToggleSwitch(self._palette)
        self._dnd_toggle.set_checked_instant(config.fullscreen_dnd)
        self._dnd_toggle.toggled.connect(self.fullscreen_dnd_changed.emit)
        settings_layout.addLayout(
            self._make_toggle_row(
                "全屏自动免打扰",
                "PPT 演示、全屏视频或游戏时自动延后",
                self._dnd_toggle,
            )
        )

        div2 = _DividerLine(self._palette)
        self._dividers.append(div2)
        settings_layout.addWidget(div2)

        # Optional soft chime toggle + 4 auditionable sound presets
        self._sound_toggle = WarmToggleSwitch(self._palette)
        self._sound_toggle.set_checked_instant(config.sound_enabled)
        self._sound_toggle.toggled.connect(self.sound_enabled_changed.emit)
        self._sound_preset_seg = WarmSegmentedControl(
            list(SOUND_PRESETS),
            self._palette,
            emit_on_reclick=True,
        )
        self._sound_preset_seg.set_value(config.sound_preset)
        self._sound_preset_seg.value_changed.connect(lambda v: self.sound_preset_changed.emit(str(v)))

        sound_block = QVBoxLayout()
        sound_block.setSpacing(6)
        sound_block.addLayout(
            self._make_toggle_row(
                "轻柔暖音提示",
                "点击下方音色即可试听并切换",
                self._sound_toggle,
            )
        )
        sound_block.addWidget(self._sound_preset_seg)
        settings_layout.addLayout(sound_block)

        div3 = _DividerLine(self._palette)
        self._dividers.append(div3)
        settings_layout.addWidget(div3)

        # Optional autostart toggle
        self._autostart_toggle = WarmToggleSwitch(self._palette)
        self._autostart_toggle.set_checked_instant(config.autostart)
        self._autostart_toggle.toggled.connect(self.autostart_changed.emit)
        settings_layout.addLayout(
            self._make_toggle_row(
                "开机自动启动",
                "随 Windows 登录静默常驻右下角托盘",
                self._autostart_toggle,
            )
        )

        root.addWidget(self._settings_card, 1)

        # 4. Footer Row
        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 2, 0)
        footer.setSpacing(8)
        self._footer_hint = QLabel(f"每 {config.interval_minutes} 分钟远眺 {config.break_seconds} 秒")
        self._footer_hint.setFont(ui_font(11))
        self._footer_hint.setFixedHeight(22)
        self._footer_hint.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self._sub_labels.append(self._footer_hint)

        self._quit_btn = QPushButton("退出助手")
        self._quit_btn.setFlat(True)
        self._quit_btn.setFixedHeight(22)
        self._quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._quit_btn.setFont(ui_font(11))
        self._quit_btn.clicked.connect(self.quit_requested.emit)

        footer.addWidget(self._footer_hint, 0, Qt.AlignmentFlag.AlignVCenter)
        footer.addStretch(1)
        footer.addWidget(self._quit_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(footer)

    def _make_preset_block(
        self,
        title: str,
        presets: WarmSegmentedControl,
    ) -> QVBoxLayout:
        block = QVBoxLayout()
        block.setSpacing(5)
        lbl = QLabel(title)
        lbl.setFont(ui_font(12, QFont.Weight.Medium))
        self._title_labels.append(lbl)
        block.addWidget(lbl)
        block.addWidget(presets)
        return block

    def _make_control_row(self, title: str, control: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        lbl = QLabel(title)
        lbl.setFont(ui_font(12, QFont.Weight.Medium))
        lbl.setFixedWidth(64)
        self._title_labels.append(lbl)
        row.addWidget(lbl)
        row.addWidget(control, 1)
        return row

    def _make_toggle_row(
        self,
        title: str,
        subtitle: str,
        toggle: WarmToggleSwitch,
    ) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        t_lbl = QLabel(title)
        t_lbl.setFont(ui_font(12, QFont.Weight.Medium))
        s_lbl = QLabel(subtitle)
        s_lbl.setFont(ui_font(10))
        self._title_labels.append(t_lbl)
        self._sub_labels.append(s_lbl)
        text_col.addWidget(t_lbl)
        text_col.addWidget(s_lbl)
        row.addLayout(text_col, 1)
        row.addWidget(toggle, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _on_trigger_now_clicked(self) -> None:
        self.hide()
        self._last_hide_monotonic = time.monotonic()
        self.trigger_now_requested.emit()

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._brand_badge.set_palette(palette)
        self._hero_card.set_palette(palette)
        self._settings_card.set_palette(palette)
        self._ring.set_palette(palette)
        self._btn_now.set_palette(palette)
        self._btn_pause.set_palette(palette)
        self._interval_seg.set_palette(palette)
        self._break_seg.set_palette(palette)
        self._theme_seg.set_palette(palette)
        self._dnd_toggle.set_palette(palette)
        self._sound_toggle.set_palette(palette)
        self._sound_preset_seg.set_palette(palette)
        self._autostart_toggle.set_palette(palette)
        for div in self._dividers:
            div.set_palette(palette)

        p_hex = palette.text_primary.name()
        s_hex = palette.text_secondary.name()
        m_hex = palette.text_muted.name()
        for lbl in self._title_labels:
            lbl.setStyleSheet(f"color: {p_hex}; background: transparent;")
        for lbl in self._sub_labels:
            lbl.setStyleSheet(f"color: {s_hex}; background: transparent;")

        self._quit_btn.setStyleSheet(
            f"QPushButton {{ color: {m_hex}; background: transparent; border: none; padding: 0px 2px; margin: 0px; }}"
            f"QPushButton:hover {{ color: {p_hex}; }}"
        )
        current_state = self._last_badge_key[0] if self._last_badge_key else SchedulerState.WORKING
        self._refresh_status_badge_style(current_state)
        self.update()

    def _refresh_status_badge_style(self, state: SchedulerState) -> None:
        pal = self._palette
        key = (state, pal.name)
        if key == self._last_badge_key:
            return
        self._last_badge_key = key

        if state == SchedulerState.DEFERRED_FULLSCREEN:
            bg, fg, text = pal.badge_dnd_bg, pal.badge_dnd_text, "全屏免打扰"
        elif state == SchedulerState.PAUSED:
            bg, fg, text = pal.badge_paused_bg, pal.badge_paused_text, "已暂停"
        elif state in (SchedulerState.BREAK_ACTIVE, SchedulerState.BREAK_COMPLETED):
            bg, fg, text = pal.badge_working_bg, pal.badge_working_text, "远眺中"
        elif state == SchedulerState.SNOOZED:
            bg, fg, text = pal.badge_dnd_bg, pal.badge_dnd_text, "稍后提醒"
        else:
            bg, fg, text = pal.badge_working_bg, pal.badge_working_text, "守护中"

        self._status_badge.setText(text)
        self._status_badge.setStyleSheet(
            f"background-color: rgba({bg.red()},{bg.green()},{bg.blue()},{bg.alpha()});"
            f"color: {fg.name()}; border-radius: 11px; padding: 0 10px;"
        )

    def sync_state(self, snapshot: SchedulerSnapshot, config: AppConfig) -> None:
        self._ring.set_snapshot(snapshot)
        self._refresh_status_badge_style(snapshot.state)
        self._today_label.setText(_format_today_summary(config.today_completed, config.today_rest_seconds))
        self._footer_hint.setText(f"每 {config.interval_minutes} 分钟远眺 {config.break_seconds} 秒")

        self._is_paused = snapshot.state == SchedulerState.PAUSED
        self._btn_pause.setText("恢复守护" if self._is_paused else "暂停 1 小时")

        if snapshot.state == SchedulerState.DEFERRED_FULLSCREEN:
            self._hero_headline.setText("全屏免打扰 · 退出后提醒")
        elif snapshot.state == SchedulerState.PAUSED:
            self._hero_headline.setText("提醒已暂停 · 随时恢复")
        elif snapshot.state == SchedulerState.BREAK_ACTIVE:
            self._hero_headline.setText("请向远处眺望，放松双眼")
        elif snapshot.state == SchedulerState.BREAK_COMPLETED:
            self._hero_headline.setText("远眺完成 · 双眼已放松")
        elif snapshot.state == SchedulerState.SNOOZED:
            self._hero_headline.setText("已暂缓 · 稍后温柔提醒")
        else:
            self._hero_headline.setText("专注工作中 · 柔和守护")

        self._interval_seg.set_value(config.interval_minutes)
        self._break_seg.set_value(config.break_seconds)
        self._theme_seg.set_value(config.theme_mode)
        self._dnd_toggle.set_checked_instant(config.fullscreen_dnd)
        self._sound_toggle.set_checked_instant(config.sound_enabled)
        self._sound_preset_seg.set_value(config.sound_preset)
        self._autostart_toggle.set_checked_instant(config.autostart)

    def set_preview_backdrop(self, backdrop: QPixmap | None) -> None:
        """Allow offscreen render checks to supply a synthetic backdrop."""
        self._backdrop = backdrop
        self.update()

    def toggle_near_tray(self, tray_rect: QRect | None = None) -> None:
        is_minimized = self.isMinimized() or (
            self.internalWinId() != 0 and is_window_iconic(int(self.internalWinId()))
        )
        if self.isVisible() and not is_minimized:
            self.hide()
            self._last_hide_monotonic = time.monotonic()
            return
        # Guard against clicking the tray icon right after WindowDeactivate closed it
        if not is_minimized and time.monotonic() - self._last_hide_monotonic < 0.25:
            return
        self.show_near_tray(tray_rect)

    def _rebuild_native_window(self, target_screen=None) -> None:
        """Rebuild the top-level native HWND cleanly for the target monitor & DPI.

        On Windows 10/11 + Qt6, minimizing or moving a hidden frameless
        WA_TranslucentBackground (WS_EX_LAYERED) Tool window across monitors with
        different DPI scaling can desynchronize its QBackingStore and hit-test
        coordinates. Rebuilding the native handle before showing guarantees crisp
        rendering and accurate clicks at the target screen's exact DPR.
        """
        self._needs_native_recreate = False
        self.hide()
        self.setWindowState(Qt.WindowState.WindowNoState)
        if sys.platform == "win32" and self.internalWinId():
            self.destroy(True, False)
        full_w = self.CARD_W + self.SHADOW_MARGIN * 2
        full_h = self.CARD_H + self.SHADOW_MARGIN * 2
        self.setFixedSize(full_w, full_h)
        self.resize(full_w, full_h)
        if target_screen is not None:
            self.winId()
            if self.windowHandle() is not None:
                self.windowHandle().setScreen(target_screen)

    def _resolve_tray_screen(self, tray_rect: QRect | None):
        """Always anchor the tray flyout to the monitor hosting the system tray."""
        if tray_rect is not None and not tray_rect.isEmpty():
            tray_screen = QGuiApplication.screenAt(tray_rect.center())
            if tray_screen is not None:
                return tray_screen
        return QGuiApplication.primaryScreen() or QGuiApplication.screenAt(QCursor.pos())

    def show_near_tray(self, tray_rect: QRect | None = None) -> None:
        self._minimize_collapse_timer.stop()
        screen = self._resolve_tray_screen(tray_rect)
        screen_key = (
            (screen.name(), round(float(screen.devicePixelRatio() or 1.0), 3))
            if screen is not None
            else None
        )
        win_id = int(self.internalWinId()) if self.internalWinId() else 0
        was_iconic = bool(win_id and is_window_iconic(win_id))
        screen_changed = (
            self._last_screen_key is not None
            and screen_key is not None
            and screen_key != self._last_screen_key
        )
        if self._needs_native_recreate or self.isMinimized() or was_iconic or screen_changed:
            self._rebuild_native_window(target_screen=screen)
        elif screen is not None and self.windowHandle() is not None:
            self.windowHandle().setScreen(screen)
        if screen_key is not None:
            self._last_screen_key = screen_key

        was_visible = self.isVisible() and not self.isMinimized()
        if screen is not None:
            avail = screen.availableGeometry()
            # Always dock cleanly at the bottom-right corner above the taskbar,
            # matching native Windows Quick Settings / notification flyouts.
            target_x = avail.right() - self.width() + self.SHADOW_MARGIN - 12
            target_y = avail.bottom() - self.height() + self.SHADOW_MARGIN - 10

            min_x = avail.left() - self.SHADOW_MARGIN + 8
            max_x = avail.right() - self.width() + self.SHADOW_MARGIN - 8
            min_y = avail.top() - self.SHADOW_MARGIN + 8
            max_y = avail.bottom() - self.height() + self.SHADOW_MARGIN - 8
            pos = QPoint(
                max(min_x, min(max_x, target_x)),
                max(min_y, min(max_y, target_y)),
            )
            self.move(pos)
            if not was_visible:
                self._backdrop = capture_frosted_backdrop(
                    screen,
                    QRect(pos.x(), pos.y(), self.width(), self.height()),
                    blur_radius=20.0,
                )

        # Always clear any Windows minimize state (e.g. Win+D / Show Desktop) before showing
        grabber = QWidget.mouseGrabber()
        if grabber is not None:
            grabber.releaseMouse()
        self._last_show_monotonic = time.monotonic()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.setEnabled(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.showNormal()
        self.raise_()
        force_foreground_window(int(self.winId()))
        self.activateWindow()
        if self.windowHandle() is not None:
            self.windowHandle().requestActivate()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.update()

    def _collapse_from_minimize(self) -> None:
        win_id = int(self.internalWinId()) if self.internalWinId() else 0
        if not self.isMinimized() and not (win_id and is_window_iconic(win_id)):
            return
        self._needs_native_recreate = True
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.hide()
        self._last_hide_monotonic = 0.0

    def nativeEvent(self, eventType, message):  # type: ignore[override]
        if sys.platform == "win32" and eventType in (b"windows_generic_MSG", "windows_generic_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                # WM_SYSCOMMAND (0x0112) + SC_MINIMIZE (0xF020): hide cleanly instead of minimizing
                if msg.message == 0x0112 and (msg.wParam & 0xFFF0) == 0xF020:
                    self._needs_native_recreate = False
                    self.hide()
                    self._last_hide_monotonic = 0.0
                    return True, 0
                # WM_SIZE (0x0005) + SIZE_MINIMIZED (1): Win+D / ShowWindow(SW_MINIMIZE) bypassed SC_MINIMIZE
                if msg.message == 0x0005 and msg.wParam == 1:
                    self._needs_native_recreate = True
                    self._minimize_collapse_timer.start()
                # WM_DPICHANGED (0x02E0): schedule clean layered HWND rebuild on next show
                if msg.message == 0x02E0:
                    self._needs_native_recreate = True
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    def changeEvent(self, event: QEvent) -> None:  # type: ignore[override]
        ev_type = event.type()
        if ev_type == QEvent.Type.WindowStateChange and self.isMinimized():
            # Defer collapse to next event-loop tick so showMinimized()/WM_SIZE finishes first
            self._minimize_collapse_timer.start()
            super().changeEvent(event)
            return

        if ev_type == QEvent.Type.ActivationChange and not self.isActiveWindow():
            # Ignore transient focus handoffs right after opening from taskbar / QMenu
            within_show_grace = time.monotonic() - self._last_show_monotonic < 0.25
            if self.isVisible() and not within_show_grace and QApplication.activePopupWidget() is None:
                self.hide()
                self._last_hide_monotonic = time.monotonic()
        super().changeEvent(event)

    def hideEvent(self, event) -> None:  # type: ignore[override]
        self._backdrop = None
        QPixmapCache.clear()
        self.hidden.emit()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        card_rect = QRectF(
            self.SHADOW_MARGIN,
            self.SHADOW_MARGIN,
            self.CARD_W,
            self.CARD_H,
        )
        paint_warm_glass_card(
            painter=painter,
            card_rect=card_rect,
            radius=16.0,
            palette=self._palette,
            backdrop=self._backdrop,
            backdrop_origin=QPointF(0.0, 0.0),
            shadow_layers=5,
        )
