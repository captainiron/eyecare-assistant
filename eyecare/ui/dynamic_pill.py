"""Top-center non-intrusive Windows 11 Warm Frosted Glass Dynamic Pill."""

from __future__ import annotations

from dataclasses import dataclass
import math
import sys
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPixmapCache,
    QScreen,
)
from PySide6.QtWidgets import QWidget

from eyecare.core.messages import WarmMessage
from eyecare.native.win32_api import (
    apply_no_activate_style,
    get_foreground_monitor_rect,
    get_foreground_window_center,
)
from eyecare.ui.glass_effect import capture_frosted_backdrop, paint_warm_glass_card
from eyecare.ui.theme import ThemePalette, WARM_LIGHT, lerp_color, ui_font


@dataclass(frozen=True)
class _PillAction:
    action_id: str
    label: str
    rect: QRectF


def _ease_out_cubic(t: float) -> float:
    c = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - c) ** 3


def _ease_in_out_cubic(t: float) -> float:
    c = max(0.0, min(1.0, t))
    if c < 0.5:
        return 4.0 * c * c * c
    return 1.0 - ((-2.0 * c + 2.0) ** 3) / 2.0


class DynamicPillWindow(QWidget):
    """Floating top-center frosted capsule that never steals keyboard focus."""

    snooze_requested = Signal()
    skip_requested = Signal()
    pause_requested = Signal()
    hidden = Signal()

    CANVAS_W = 424
    CANVAS_H = 156
    TOP_REST_Y = 20
    COMPACT_W = 338.0
    COMPACT_H = 48.0
    EXPANDED_W = 384.0
    EXPANDED_H = 114.0
    COMPLETED_W = 264.0
    COMPLETED_H = 48.0

    def __init__(self, palette: ThemePalette = WARM_LIGHT) -> None:
        super().__init__(None)
        self._palette = palette
        self._backdrop: QPixmap | None = None
        self._message = WarmMessage(
            title="十分钟到啦，向远处眺望一会儿吧",
            subtitle="望向 6 米外窗景，轻轻眨眼放松双眼",
            complete_text="远眺完成，眼睛歇好啦",
        )
        self._snooze_minutes = 5

        # Visual state
        self._mode = "active"  # "active" | "completed"
        self._remaining_seconds = 20
        self._total_seconds = 20
        self._started_monotonic = time.monotonic()
        self._completed_monotonic = time.monotonic()
        self._smooth_progress = 0.0

        # Animation state (driven at 60fps ONLY while visible)
        self._visibility = 0.0
        self._target_visibility = 0.0
        self._morph_t = 0.0
        self._target_morph = 0.0
        self._width_current = self.COMPACT_W
        self._height_current = self.COMPACT_H
        self._hovered_action: str | None = None
        self._pointer_inside_pill = False
        self._action_buttons: list[_PillAction] = []
        self._last_tick_time = time.monotonic()
        self._last_screen_key: tuple[str, float] | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setFixedSize(self.CANVAS_W, self.CANVAS_H)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._on_anim_frame)

        self._collapse_delay_timer = QTimer(self)
        self._collapse_delay_timer.setSingleShot(True)
        self._collapse_delay_timer.setInterval(260)
        self._collapse_delay_timer.timeout.connect(self._collapse_if_outside)

    def set_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        if self.isVisible():
            self.update()

    def set_snooze_minutes(self, minutes: int) -> None:
        self._snooze_minutes = max(1, int(minutes))
        if self.isVisible():
            self.update()

    def _pick_target_screen(self) -> QScreen | None:
        screens = QGuiApplication.screens()

        # 1. Prefer exact physical monitor match via Win32 MonitorFromWindow
        mon_rect = get_foreground_monitor_rect()
        if mon_rect is not None:
            for screen in screens:
                geo = screen.geometry()
                dpr = screen.devicePixelRatio() or 1.0
                phys_w = round(geo.width() * dpr)
                phys_h = round(geo.height() * dpr)
                # Qt6 on Windows keeps screen.geometry().topLeft() in native virtual coords
                if (
                    abs(geo.x() - mon_rect.left) <= 2
                    and abs(geo.y() - mon_rect.top) <= 2
                    and abs(phys_w - mon_rect.width) <= 2
                    and abs(phys_h - mon_rect.height) <= 2
                ):
                    return screen

        # 2. Fallback: match foreground window center against physical rects first
        fg_center = get_foreground_window_center()
        if fg_center is not None:
            for screen in screens:
                geo = screen.geometry()
                dpr = screen.devicePixelRatio() or 1.0
                phys = QRect(
                    geo.x(),
                    geo.y(),
                    round(geo.width() * dpr),
                    round(geo.height() * dpr),
                )
                if phys.contains(fg_center[0], fg_center[1]):
                    return screen
            for screen in screens:
                if screen.geometry().contains(fg_center[0], fg_center[1]):
                    return screen

        cursor_screen = QGuiApplication.screenAt(QCursor.pos())
        return cursor_screen or QGuiApplication.primaryScreen()

    def _position_and_capture_backdrop(self) -> None:
        screen = self._pick_target_screen()
        if screen is None:
            return
        screen_key = (screen.name(), round(float(screen.devicePixelRatio() or 1.0), 3))
        if (
            not self.isVisible()
            and self._last_screen_key is not None
            and screen_key != self._last_screen_key
            and sys.platform == "win32"
            and self.internalWinId()
        ):
            self.destroy(True, False)
            self.setFixedSize(self.CANVAS_W, self.CANVAS_H)
            self.resize(self.CANVAS_W, self.CANVAS_H)
        if not self.isVisible():
            self.winId()
            if self.windowHandle() is not None:
                self.windowHandle().setScreen(screen)
        self._last_screen_key = screen_key

        avail = screen.availableGeometry()
        win_x = avail.x() + (avail.width() - self.CANVAS_W) // 2
        win_y = avail.y() + 12 - self.TOP_REST_Y
        self.move(win_x, win_y)

        # Capture crisp frosted desktop backdrop while window is hidden
        if not self.isVisible():
            capture_rect = QRect(win_x, win_y, self.CANVAS_W, self.CANVAS_H)
            self._backdrop = capture_frosted_backdrop(screen, capture_rect, blur_radius=18.0)

    def show_break(
        self,
        message: WarmMessage,
        total_seconds: int,
        snooze_minutes: int = 5,
    ) -> None:
        """Glide the top dynamic pill into view and begin smooth 20s gaze progress."""
        self._message = message
        self._total_seconds = max(1, int(total_seconds))
        self._remaining_seconds = self._total_seconds
        self._snooze_minutes = max(1, int(snooze_minutes))
        self._mode = "active"
        self._started_monotonic = time.monotonic()
        self._smooth_progress = 0.0
        self._morph_t = 0.0
        self._target_morph = 0.0
        self._width_current = self.COMPACT_W
        self._height_current = self.COMPACT_H
        self._hovered_action = None
        self._pointer_inside_pill = False
        self._collapse_delay_timer.stop()

        self._position_and_capture_backdrop()
        self._target_visibility = 1.0
        self._last_tick_time = time.monotonic()

        if not self.isVisible():
            self._visibility = 0.0
            self.show()
            apply_no_activate_style(int(self.winId()))

        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def update_countdown(self, remaining_seconds: int, total_seconds: int) -> None:
        self._remaining_seconds = max(0, int(remaining_seconds))
        self._total_seconds = max(1, int(total_seconds))
        if self.isVisible():
            self.update()

    def show_completed(self) -> None:
        """Transition smoothly into the gentle sage completion pill."""
        self._mode = "completed"
        self._remaining_seconds = 0
        self._smooth_progress = 1.0
        self._target_morph = 0.0
        self._hovered_action = None
        self._completed_monotonic = time.monotonic()
        self._collapse_delay_timer.stop()
        self.unsetCursor()
        if self.isVisible() and not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def dismiss(self) -> None:
        """Gracefully slide upward and fade out, then stop the 60fps animation timer."""
        self._collapse_delay_timer.stop()
        self._target_visibility = 0.0
        self._target_morph = 0.0
        self._hovered_action = None
        self.unsetCursor()
        if self.isVisible() and not self._anim_timer.isActive():
            self._last_tick_time = time.monotonic()
            self._anim_timer.start()

    def _completed_pill_width(self) -> float:
        text_w = QFontMetrics(ui_font(13, QFont.Weight.Medium)).horizontalAdvance(
            self._message.complete_text
        )
        return float(max(216, min(296, text_w + 74)))

    def set_preview_state(
        self,
        mode: str = "active",
        morph: float = 0.0,
        progress: float = 0.35,
        remaining_seconds: int = 13,
        message: WarmMessage | None = None,
        backdrop: QPixmap | None = None,
    ) -> None:
        """Deterministic helper for offscreen UI visual rendering tests."""
        self._anim_timer.stop()
        self._mode = mode
        self._visibility = 1.0
        self._target_visibility = 1.0
        self._morph_t = max(0.0, min(1.0, morph))
        self._target_morph = self._morph_t
        self._smooth_progress = max(0.0, min(1.0, progress))
        self._remaining_seconds = remaining_seconds
        if message is not None:
            self._message = message
        if backdrop is not None:
            self._backdrop = backdrop
        if mode == "completed":
            self._width_current = self._completed_pill_width()
            self._height_current = self.COMPLETED_H
        else:
            e = _ease_in_out_cubic(self._morph_t)
            self._width_current = self.COMPACT_W + (self.EXPANDED_W - self.COMPACT_W) * e
            self._height_current = self.COMPACT_H + (self.EXPANDED_H - self.COMPACT_H) * e
        self.update()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        apply_no_activate_style(int(self.winId()))

    def hideEvent(self, event) -> None:  # type: ignore[override]
        self._backdrop = None
        QPixmapCache.clear()
        self.hidden.emit()
        super().hideEvent(event)

    def _current_pill_rect(self) -> QRectF:
        eased_vis = _ease_out_cubic(self._visibility)
        slide_y = -(1.0 - eased_vis) * 24.0
        x = (self.CANVAS_W - self._width_current) * 0.5
        y = self.TOP_REST_Y + slide_y
        return QRectF(x, y, self._width_current, self._height_current)

    def _collapse_if_outside(self) -> None:
        if not self._pointer_inside_pill:
            self._target_morph = 0.0
            self._hovered_action = None
            self.unsetCursor()

    def _on_anim_frame(self) -> None:
        now = time.monotonic()
        dt = min(0.05, max(0.001, now - self._last_tick_time))
        self._last_tick_time = now

        # 1. Visibility slide/fade
        vis_speed = 3.4 if self._target_visibility > self._visibility else 4.2
        if self._visibility < self._target_visibility:
            self._visibility = min(self._target_visibility, self._visibility + dt * vis_speed)
        elif self._visibility > self._target_visibility:
            self._visibility = max(self._target_visibility, self._visibility - dt * vis_speed)

        if self._target_visibility <= 0.0 and self._visibility <= 0.005:
            self._visibility = 0.0
            self._anim_timer.stop()
            self.hide()
            return

        # 2. Hover morph
        morph_speed = 5.4
        if self._morph_t < self._target_morph:
            self._morph_t = min(self._target_morph, self._morph_t + dt * morph_speed)
        elif self._morph_t > self._target_morph:
            self._morph_t = max(self._target_morph, self._morph_t - dt * morph_speed)

        # 3. Target capsule size interpolation
        if self._mode == "completed":
            target_w = self._completed_pill_width()
            target_h = self.COMPLETED_H
        else:
            e = _ease_in_out_cubic(self._morph_t)
            target_w = self.COMPACT_W + (self.EXPANDED_W - self.COMPACT_W) * e
            target_h = self.COMPACT_H + (self.EXPANDED_H - self.COMPACT_H) * e

        lerp_factor = min(1.0, dt * 14.0)
        self._width_current += (target_w - self._width_current) * lerp_factor
        self._height_current += (target_h - self._height_current) * lerp_factor

        # 4. Liquid-smooth 60fps progress interpolation aligned with real seconds
        if self._mode == "active":
            elapsed = max(0.0, now - self._started_monotonic)
            continuous = min(1.0, elapsed / max(1.0, float(self._total_seconds)))
            discrete_floor = max(
                0.0,
                (self._total_seconds - self._remaining_seconds) / max(1.0, float(self._total_seconds)),
            )
            target_prog = min(1.0, max(discrete_floor, min(continuous, discrete_floor + 1.0 / self._total_seconds)))
            self._smooth_progress += (target_prog - self._smooth_progress) * min(1.0, dt * 8.0)
        else:
            self._smooth_progress = 1.0

        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position()
        pill_rect = self._current_pill_rect()
        inside = pill_rect.contains(pos)
        self._pointer_inside_pill = inside

        if self._mode == "active" and self._target_visibility > 0.5:
            if inside:
                self._collapse_delay_timer.stop()
                self._target_morph = 1.0
            else:
                if self._target_morph > 0.0 and not self._collapse_delay_timer.isActive():
                    self._collapse_delay_timer.start()

        hovered: str | None = None
        if self._mode == "active" and self._morph_t > 0.55:
            for btn in self._action_buttons:
                if btn.rect.contains(pos):
                    hovered = btn.action_id
                    break

        if hovered != self._hovered_action:
            self._hovered_action = hovered
            if hovered is not None:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.unsetCursor()
            self.update()

        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._pointer_inside_pill = False
        self._hovered_action = None
        self.unsetCursor()
        if self._mode == "active" and self._target_morph > 0.0:
            self._collapse_delay_timer.start()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and self._mode == "active":
            pos = event.position()
            for btn in self._action_buttons:
                if btn.rect.contains(pos):
                    if btn.action_id == "snooze":
                        self.snooze_requested.emit()
                    elif btn.action_id == "skip":
                        self.skip_requested.emit()
                    elif btn.action_id == "pause":
                        self.pause_requested.emit()
                    event.accept()
                    return
        event.accept()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        if self._visibility <= 0.005:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        eased_vis = _ease_out_cubic(self._visibility)
        painter.setOpacity(eased_vis)

        pill_rect = self._current_pill_rect()
        radius = min(24.0, pill_rect.height() * 0.5)

        paint_warm_glass_card(
            painter=painter,
            card_rect=pill_rect,
            radius=radius,
            palette=self._palette,
            backdrop=self._backdrop,
            backdrop_origin=QPointF(0.0, 0.0),
            shadow_layers=5,
        )

        # Clip content cleanly inside the morphing pill
        content_clip = QPainterPath()
        content_clip.addRoundedRect(pill_rect.adjusted(1.0, 1.0, -1.0, -1.0), radius - 1.0, radius - 1.0)
        painter.setClipPath(content_clip)

        if self._mode == "completed":
            self._paint_completed_content(painter, pill_rect)
        else:
            self._paint_active_content(painter, pill_rect)

    def _paint_active_content(self, painter: QPainter, pill_rect: QRectF) -> None:
        pal = self._palette
        progress = self._smooth_progress
        accent = lerp_color(pal.accent_warm, pal.accent_sage, progress)
        breath = 0.5 + 0.5 * math.sin((time.monotonic() - self._started_monotonic) * math.pi * 0.55)

        # 1. Left Breathing Halo Orb + Circular Progress Ring
        orb_cx = pill_rect.left() + 26.0
        orb_cy = pill_rect.top() + 24.0

        aura_r = 11.5 + breath * 3.8
        aura_color = QColor(accent.red(), accent.green(), accent.blue(), int(32 + breath * 36))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(aura_color)
        painter.drawEllipse(QPointF(orb_cx, orb_cy), aura_r, aura_r)

        ring_r = 10.5
        ring_rect = QRectF(orb_cx - ring_r, orb_cy - ring_r, ring_r * 2.0, ring_r * 2.0)
        track_pen = QPen(pal.track_bg, 2.3)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(ring_rect)

        arc_pen = QPen(accent, 2.5)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        span_angle = int(-max(0.03, progress) * 360.0 * 16.0)
        painter.drawArc(ring_rect, 90 * 16, span_angle)

        core_r = 3.8 + breath * 1.4
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(orb_cx, orb_cy), core_r, core_r)

        # 2. Right Countdown Pill Badge
        badge_w = 42.0
        badge_h = 24.0
        badge_rect = QRectF(
            pill_rect.right() - badge_w - 13.0,
            pill_rect.top() + 12.0,
            badge_w,
            badge_h,
        )
        badge_bg = QColor(accent.red(), accent.green(), accent.blue(), 30 if not pal.is_dark else 38)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(badge_bg)
        painter.drawRoundedRect(badge_rect, 12.0, 12.0)

        painter.setFont(ui_font(12, QFont.Weight.DemiBold, numeric=True))
        painter.setPen(accent if pal.is_dark else lerp_color(QColor(186, 98, 36), QColor(58, 122, 80), progress))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, f"{self._remaining_seconds}s")

        # 3. Title text
        title_left = pill_rect.left() + 48.0
        title_right = badge_rect.left() - 10.0
        title_rect = QRectF(title_left, pill_rect.top(), max(60.0, title_right - title_left), 48.0)
        title_font = ui_font(13, QFont.Weight.Medium)
        painter.setFont(title_font)
        painter.setPen(pal.text_primary)
        elided_title = QFontMetrics(title_font).elidedText(
            self._message.title,
            Qt.TextElideMode.ElideRight,
            int(title_rect.width()),
        )
        painter.drawText(
            title_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided_title,
        )

        # 4. Hover-expanded details (subtitle, linear progress, glass action chips)
        self._action_buttons = []
        if self._morph_t > 0.14:
            detail_alpha = max(0.0, min(1.0, (self._morph_t - 0.14) / 0.86))
            painter.save()
            painter.setOpacity(painter.opacity() * detail_alpha)

            sub_rect = QRectF(
                title_left,
                pill_rect.top() + 42.0,
                pill_rect.right() - title_left - 16.0,
                18.0,
            )
            sub_font = ui_font(11, QFont.Weight.Normal)
            painter.setFont(sub_font)
            painter.setPen(pal.text_secondary)
            elided_sub = QFontMetrics(sub_font).elidedText(
                self._message.subtitle,
                Qt.TextElideMode.ElideRight,
                int(sub_rect.width()),
            )
            painter.drawText(
                sub_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                elided_sub,
            )

            # Slim warm-to-sage progress bar
            bar_rect = QRectF(
                pill_rect.left() + 18.0,
                pill_rect.top() + 65.0,
                pill_rect.width() - 36.0,
                3.2,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(pal.track_bg)
            painter.drawRoundedRect(bar_rect, 1.6, 1.6)

            fill_w = max(6.0, bar_rect.width() * progress)
            fill_rect = QRectF(bar_rect.left(), bar_rect.top(), fill_w, bar_rect.height())
            bar_grad = QLinearGradient(bar_rect.topLeft(), bar_rect.topRight())
            bar_grad.setColorAt(0.0, pal.accent_warm)
            bar_grad.setColorAt(1.0, pal.accent_sage)
            painter.setBrush(bar_grad)
            painter.drawRoundedRect(fill_rect, 1.6, 1.6)

            # Three subtle glass action pills
            labels = [
                ("snooze", f"稍后 {self._snooze_minutes} 分钟"),
                ("skip", "跳过本次"),
                ("pause", "暂停 1 小时"),
            ]
            btn_top = pill_rect.top() + 76.0
            btn_h = 26.0
            gap = 8.0
            total_inner_w = pill_rect.width() - 36.0
            btn_w = (total_inner_w - gap * (len(labels) - 1)) / len(labels)
            btn_font = ui_font(11, QFont.Weight.Medium)
            painter.setFont(btn_font)

            for idx, (action_id, label) in enumerate(labels):
                bx = pill_rect.left() + 18.0 + idx * (btn_w + gap)
                b_rect = QRectF(bx, btn_top, btn_w, btn_h)
                self._action_buttons.append(_PillAction(action_id, label, b_rect))

                is_hovered = self._hovered_action == action_id
                if is_hovered and action_id == "snooze":
                    bg = pal.chip_active_bg
                    border = pal.chip_active_border
                    fg = pal.chip_active_text
                elif is_hovered:
                    bg = pal.chip_hover
                    border = pal.chip_border
                    fg = pal.text_primary
                else:
                    bg = pal.chip_bg
                    border = pal.chip_border
                    fg = pal.text_secondary

                painter.setPen(QPen(border, 1.0))
                painter.setBrush(bg)
                painter.drawRoundedRect(b_rect, 13.0, 13.0)
                painter.setPen(fg)
                painter.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, label)

            painter.restore()

    def _paint_completed_content(self, painter: QPainter, pill_rect: QRectF) -> None:
        pal = self._palette
        self._action_buttons = []
        elapsed = max(0.0, time.monotonic() - self._completed_monotonic)
        ripple = min(1.0, elapsed / 0.9)

        cx = pill_rect.left() + 26.0
        cy = pill_rect.top() + 24.0

        # Soft botanical sage expanding halo
        halo_r = 11.0 + ripple * 6.5
        halo_alpha = int((1.0 - ripple) * 76)
        if halo_alpha > 2:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(pal.accent_sage.red(), pal.accent_sage.green(), pal.accent_sage.blue(), halo_alpha))
            painter.drawEllipse(QPointF(cx, cy), halo_r, halo_r)

        # Solid sage circle + crisp custom-drawn rounded checkmark
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pal.accent_sage)
        painter.drawEllipse(QPointF(cx, cy), 10.5, 10.5)

        check_path = QPainterPath()
        check_path.moveTo(cx - 4.4, cy + 0.2)
        check_path.lineTo(cx - 1.2, cy + 3.4)
        check_path.lineTo(cx + 4.8, cy - 3.2)
        check_color = QColor(30, 38, 32) if pal.is_dark else QColor(255, 253, 250)
        check_pen = QPen(check_color, 2.2)
        check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(check_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(check_path)

        text_rect = QRectF(
            pill_rect.left() + 46.0,
            pill_rect.top(),
            pill_rect.width() - 62.0,
            pill_rect.height(),
        )
        painter.setFont(ui_font(13, QFont.Weight.Medium))
        painter.setPen(pal.text_primary)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._message.complete_text,
        )
