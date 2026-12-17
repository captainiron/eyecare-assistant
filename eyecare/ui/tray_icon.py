"""High-DPI dynamically painted Windows 11 system tray icon and context menu."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from eyecare import APP_DISPLAY_NAME
from eyecare.core.config import AppConfig
from eyecare.core.scheduler import SchedulerSnapshot, SchedulerState


def render_tray_icon(state: SchedulerState, dark_taskbar: bool = True) -> QIcon:
    """Paint a crisp multi-resolution warm ring + eye icon for the Windows tray."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        s = float(size)
        pad = s * 0.10
        outer = QRectF(pad, pad, s - pad * 2.0, s - pad * 2.0)

        if state == SchedulerState.PAUSED:
            c1, c2 = QColor(156, 146, 138), QColor(126, 118, 112)
        elif state in (SchedulerState.BREAK_ACTIVE, SchedulerState.BREAK_COMPLETED):
            c1, c2 = QColor(122, 196, 146), QColor(86, 162, 112)
        elif state == SchedulerState.DEFERRED_FULLSCREEN:
            c1, c2 = QColor(242, 174, 102), QColor(220, 140, 74)
        else:
            c1, c2 = QColor(242, 164, 98), QColor(108, 176, 130)

        grad = QLinearGradient(outer.topLeft(), outer.bottomRight())
        grad.setColorAt(0.0, c1)
        grad.setColorAt(1.0, c2)

        # Soft circular backdrop badge
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawEllipse(outer)

        # Crisp warm eye silhouette inside
        fg = QColor(255, 253, 250) if dark_taskbar else QColor(255, 252, 248)
        eye = QPainterPath()
        eye.moveTo(s * 0.24, s * 0.50)
        eye.quadTo(s * 0.50, s * 0.28, s * 0.76, s * 0.50)
        eye.quadTo(s * 0.50, s * 0.72, s * 0.24, s * 0.50)

        pen = QPen(fg, max(1.3, s * 0.075))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(eye)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        painter.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.095, s * 0.095)

        # Small status dot for fullscreen DND or paused
        if state == SchedulerState.DEFERRED_FULLSCREEN:
            dot_r = s * 0.14
            painter.setBrush(QColor(255, 244, 224))
            painter.drawEllipse(QPointF(s * 0.80, s * 0.22), dot_r, dot_r)

        painter.end()
        icon.addPixmap(pm)
    return icon


class EyeCareTrayIcon(QSystemTrayIcon):
    """System tray icon managing left-click flyout toggle and right-click quick menu."""

    panel_toggle_requested = Signal()
    panel_open_requested = Signal()
    trigger_now_requested = Signal()
    snooze_requested = Signal()
    pause_toggle_requested = Signal()
    dnd_toggled = Signal(bool)
    quit_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._last_state: SchedulerState | None = None
        self.setIcon(render_tray_icon(SchedulerState.WORKING))
        self.setToolTip(APP_DISPLAY_NAME)

        self._menu = QMenu()
        self._act_open = QAction("打开护眼面板", self._menu)
        # Defer slightly so QMenu fully tears down its popup mouse grab before showing the panel
        self._act_open.triggered.connect(
            lambda: QTimer.singleShot(30, self.panel_open_requested.emit)
        )

        self._act_now = QAction("立即远眺 (20秒)", self._menu)
        self._act_now.triggered.connect(self.trigger_now_requested.emit)

        self._act_snooze = QAction("稍后 5 分钟", self._menu)
        self._act_snooze.triggered.connect(self.snooze_requested.emit)

        self._act_pause = QAction("暂停 1 小时", self._menu)
        self._act_pause.triggered.connect(self.pause_toggle_requested.emit)

        self._act_dnd = QAction("全屏自动免打扰", self._menu)
        self._act_dnd.setCheckable(True)
        self._act_dnd.setChecked(True)
        self._act_dnd.triggered.connect(self.dnd_toggled.emit)

        self._act_quit = QAction("退出护眼助手", self._menu)
        self._act_quit.triggered.connect(self.quit_requested.emit)

        self._menu.addAction(self._act_open)
        self._menu.addSeparator()
        self._menu.addAction(self._act_now)
        self._menu.addAction(self._act_snooze)
        self._menu.addAction(self._act_pause)
        self._menu.addSeparator()
        self._menu.addAction(self._act_dnd)
        self._menu.addSeparator()
        self._menu.addAction(self._act_quit)

        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            # Defer to next tick so Shell_TrayWnd finishes its click cycle before panel activation
            QTimer.singleShot(0, self.panel_toggle_requested.emit)

    def sync_state(self, snapshot: SchedulerSnapshot, config: AppConfig) -> None:
        if snapshot.state != self._last_state:
            self._last_state = snapshot.state
            self.setIcon(render_tray_icon(snapshot.state))

        self._act_now.setText(f"立即远眺 ({config.break_seconds}秒)")
        self._act_snooze.setText(f"稍后 {config.snooze_minutes} 分钟")
        self._act_pause.setText("恢复守护" if snapshot.state == SchedulerState.PAUSED else "暂停 1 小时")
        self._act_dnd.blockSignals(True)
        self._act_dnd.setChecked(config.fullscreen_dnd)
        self._act_dnd.blockSignals(False)

        if snapshot.state == SchedulerState.DEFERRED_FULLSCREEN:
            status_line = "全屏免打扰中 · 退出全屏后温和提醒"
        elif snapshot.state == SchedulerState.PAUSED:
            status_line = "提醒已暂停"
        elif snapshot.state == SchedulerState.BREAK_ACTIVE:
            status_line = f"正在远眺放松 · 剩余 {snapshot.break_remaining_seconds} 秒"
        elif snapshot.state == SchedulerState.BREAK_COMPLETED:
            status_line = "远眺完成 · 双眼已放松"
        else:
            mins, secs = divmod(snapshot.work_remaining_seconds, 60)
            status_line = f"距离下次远眺 {mins:02d}:{secs:02d}"

        tooltip = f"{APP_DISPLAY_NAME}\n{status_line}\n今日已远眺 {config.today_completed} 次"
        self.setToolTip(tooltip)
