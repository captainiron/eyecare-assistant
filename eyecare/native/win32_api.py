"""Windows 11 native utilities via ctypes (zero external dependencies)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
import sys

IS_WINDOWS = sys.platform == "win32"

# Window styles and extended styles
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

# SetWindowPos & ShowWindow flags
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SW_RESTORE = 9
SW_SHOW = 5
HWND_TOPMOST = ctypes.c_void_p(-1)

# Monitor & DWM constants
MONITOR_DEFAULTTONEAREST = 0x00000002
DWMWA_EXTENDED_FRAME_BOUNDS = 9

# SHQueryUserNotificationState values
QUNS_NOT_PRESENT = 1
QUNS_BUSY = 2
QUNS_RUNNING_D3D_FULL_SCREEN = 3
QUNS_PRESENTATION_MODE = 4
_DEFINITE_FULLSCREEN_QUNS = {
    QUNS_RUNNING_D3D_FULL_SCREEN,
    QUNS_PRESENTATION_MODE,
}

# Desktop & taskbar shell window classes that must never trigger fullscreen DND
_IGNORED_SHELL_CLASSES = frozenset(
    {
        "Progman",
        "WorkerW",
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "NotifyIconOverflowWindow",
        "TopLevelWindowForOverflowXamlIsland",
    }
)

ERROR_ALREADY_EXISTS = 183


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def evaluate_fullscreen_geometry(
    win_rect: Rect,
    mon_rect: Rect,
    work_rect: Rect,
    style: int,
    class_name: str,
    tolerance: int = 2,
) -> bool:
    """Pure geometry + style heuristic distinguishing fullscreen apps from maximized apps.

    - Desktop/shell windows (Progman, WorkerW, taskbar) always return False.
    - When the taskbar is visible (work_rect is smaller than mon_rect), a normal
      maximized window fits inside work_rect and never covers mon_rect; covering
      all 4 edges of mon_rect reliably indicates fullscreen video, PPT, or a game.
    - When the taskbar is auto-hidden (work_rect ~= mon_rect), normal maximized
      desktop windows retain WS_CAPTION + WS_THICKFRAME, whereas fullscreen apps
      drop caption/border styles.
    """
    if class_name in _IGNORED_SHELL_CLASSES:
        return False
    if win_rect.width <= 0 or win_rect.height <= 0:
        return False
    if mon_rect.width <= 0 or mon_rect.height <= 0:
        return False

    covers_monitor = (
        win_rect.left <= mon_rect.left + tolerance
        and win_rect.top <= mon_rect.top + tolerance
        and win_rect.right >= mon_rect.right - tolerance
        and win_rect.bottom >= mon_rect.bottom - tolerance
    )
    if not covers_monitor:
        return False

    taskbar_auto_hidden = (
        abs(work_rect.left - mon_rect.left) <= 4
        and abs(work_rect.top - mon_rect.top) <= 4
        and abs(work_rect.right - mon_rect.right) <= 4
        and abs(work_rect.bottom - mon_rect.bottom) <= 4
    )
    if not taskbar_auto_hidden:
        return True

    has_standard_caption = (style & WS_CAPTION) == WS_CAPTION
    has_resizable_frame = bool(style & WS_THICKFRAME)
    return not (has_standard_caption and has_resizable_frame)


_WIN32_APIS_CONFIGURED = False
_USER32: ctypes.WinDLL | None = None
_KERNEL32: ctypes.WinDLL | None = None
_SHELL32: ctypes.WinDLL | None = None
_DWMAPI: ctypes.WinDLL | None = None


def _ensure_win32_apis() -> tuple[ctypes.WinDLL, ctypes.WinDLL, ctypes.WinDLL, ctypes.WinDLL]:
    """Lazily load Win32 DLLs with explicit 64-bit safe argtypes/restype declarations."""
    global _WIN32_APIS_CONFIGURED, _USER32, _KERNEL32, _SHELL32, _DWMAPI
    if not _WIN32_APIS_CONFIGURED:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND

        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL

        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL

        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL

        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD

        user32.AttachThreadInput.argtypes = [
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.BOOL,
        ]
        user32.AttachThreadInput.restype = wintypes.BOOL

        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL

        user32.BringWindowToTop.argtypes = [wintypes.HWND]
        user32.BringWindowToTop.restype = wintypes.BOOL

        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL

        user32.SetActiveWindow.argtypes = [wintypes.HWND]
        user32.SetActiveWindow.restype = wintypes.HWND

        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int

        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL

        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HMONITOR

        user32.GetMonitorInfoW.argtypes = [
            wintypes.HMONITOR,
            ctypes.POINTER(_MONITORINFO),
        ]
        user32.GetMonitorInfoW.restype = wintypes.BOOL

        if ctypes.sizeof(ctypes.c_void_p) == 8:
            user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            user32.SetWindowLongPtrW.argtypes = [
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_ssize_t,
            ]
            user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        else:
            user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongW.restype = ctypes.c_long
            user32.SetWindowLongW.argtypes = [
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_long,
            ]
            user32.SetWindowLongW.restype = ctypes.c_long

        kernel32.GetCurrentThreadId.argtypes = []
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD

        kernel32.CreateMutexW.argtypes = [
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        kernel32.CreateMutexW.restype = wintypes.HANDLE

        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE

        kernel32.SetProcessWorkingSetSize.argtypes = [
            wintypes.HANDLE,
            ctypes.c_size_t,
            ctypes.c_size_t,
        ]
        kernel32.SetProcessWorkingSetSize.restype = wintypes.BOOL

        shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
        shell32.SHQueryUserNotificationState.restype = ctypes.c_long

        dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

        _USER32, _KERNEL32, _SHELL32, _DWMAPI = user32, kernel32, shell32, dwmapi
        _WIN32_APIS_CONFIGURED = True

    return _USER32, _KERNEL32, _SHELL32, _DWMAPI  # type: ignore[return-value]


def _get_window_long_ptr(hwnd: int, index: int) -> int:
    user32, _, _, _ = _ensure_win32_apis()
    fn = user32.GetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.GetWindowLongW
    return int(fn(wintypes.HWND(hwnd), index))


def _set_window_long_ptr(hwnd: int, index: int, value: int) -> int:
    user32, _, _, _ = _ensure_win32_apis()
    fn = user32.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.SetWindowLongW
    return int(fn(wintypes.HWND(hwnd), index, value))


def apply_no_activate_style(hwnd: int) -> bool:
    """Apply WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST to a native HWND.

    Prevents the floating top pill from ever stealing keyboard focus when shown
    or clicked, and keeps it hidden from the taskbar and Alt+Tab switcher.
    """
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        user32, _, _, _ = _ensure_win32_apis()
        ex_style = _get_window_long_ptr(hwnd, GWL_EXSTYLE)
        desired = ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
        if desired != ex_style:
            _set_window_long_ptr(hwnd, GWL_EXSTYLE, desired)

        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        return True
    except Exception:
        return False


def trim_process_working_set() -> bool:
    """Hint Windows to trim idle cold pages from this process's working set."""
    if not IS_WINDOWS:
        return False
    try:
        _, kernel32, _, _ = _ensure_win32_apis()
        hproc = kernel32.GetCurrentProcess()
        return bool(
            kernel32.SetProcessWorkingSetSize(
                hproc,
                ctypes.c_size_t(-1),
                ctypes.c_size_t(-1),
            )
        )
    except Exception:
        return False


def is_window_iconic(hwnd: int) -> bool:
    """Return True if the native Win32 HWND is currently in iconic/minimized state."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        user32, _, _, _ = _ensure_win32_apis()
        return bool(user32.IsIconic(wintypes.HWND(hwnd)))
    except Exception:
        return False


def force_foreground_window(hwnd: int) -> bool:
    """Reliably restore and foreground a tray flyout window on Windows 10/11.

    First attempts standard SetForegroundWindow() (which Windows allows natively
    after a tray icon click). Only falls back to AttachThreadInput() if Windows'
    foreground lock actually blocked activation, avoiding input-queue side effects
    with Shell_TrayWnd during tray clicks.
    """
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        user32, kernel32, _, _ = _ensure_win32_apis()
        target = wintypes.HWND(hwnd)

        if user32.IsIconic(target):
            user32.ShowWindow(target, SW_RESTORE)

        user32.SetWindowPos(
            target,
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
        )
        user32.BringWindowToTop(target)
        user32.SetForegroundWindow(target)

        fg_hwnd = user32.GetForegroundWindow()
        if fg_hwnd and int(fg_hwnd) == int(hwnd):
            return True

        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = 0
        attached = False

        if fg_hwnd and int(fg_hwnd) != int(hwnd):
            fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None)
            if fg_tid and fg_tid != cur_tid:
                attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))

        try:
            user32.BringWindowToTop(target)
            user32.SetForegroundWindow(target)
            user32.SetActiveWindow(target)
        finally:
            if attached and fg_tid:
                user32.AttachThreadInput(fg_tid, cur_tid, False)
        return True
    except Exception:
        return False


def _query_user_notification_state() -> int | None:
    if not IS_WINDOWS:
        return None
    try:
        _, _, shell32, _ = _ensure_win32_apis()
        state = ctypes.c_int(0)
        hr = shell32.SHQueryUserNotificationState(ctypes.byref(state))
        if hr == 0:
            return int(state.value)
    except Exception:
        pass
    return None


def is_user_away() -> bool:
    """Return True when the screen is locked, screensaver is active, or session is inactive."""
    return _query_user_notification_state() == QUNS_NOT_PRESENT


def _get_visible_window_rect(hwnd: int) -> Rect | None:
    user32, _, _, dwmapi = _ensure_win32_apis()
    rect = _RECT()
    try:
        hr = dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd),
            wintypes.DWORD(DWMWA_EXTENDED_FRAME_BOUNDS),
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if hr == 0:
            return Rect(rect.left, rect.top, rect.right, rect.bottom)
    except Exception:
        pass

    if user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
        return Rect(rect.left, rect.top, rect.right, rect.bottom)
    return None


def is_fullscreen_active(own_pid: int | None = None) -> bool:
    """Return True if a fullscreen video, presentation, or game is currently active."""
    if not IS_WINDOWS:
        return False

    quns = _query_user_notification_state()
    if quns == QUNS_NOT_PRESENT:
        return False
    if quns in _DEFINITE_FULLSCREEN_QUNS:
        return True

    try:
        user32, _, _, _ = _ensure_win32_apis()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return quns == QUNS_BUSY
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return False

        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        current_pid = os.getpid() if own_pid is None else own_pid
        if pid.value == current_pid:
            return False

        class_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buf, 256)
        class_name = class_buf.value

        win_rect = _get_visible_window_rect(hwnd)
        if win_rect is None:
            return quns == QUNS_BUSY

        monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not monitor:
            return quns == QUNS_BUSY

        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return quns == QUNS_BUSY

        mon_rect = Rect(
            info.rcMonitor.left,
            info.rcMonitor.top,
            info.rcMonitor.right,
            info.rcMonitor.bottom,
        )
        work_rect = Rect(
            info.rcWork.left,
            info.rcWork.top,
            info.rcWork.right,
            info.rcWork.bottom,
        )
        style = _get_window_long_ptr(hwnd, GWL_STYLE)
        return evaluate_fullscreen_geometry(
            win_rect=win_rect,
            mon_rect=mon_rect,
            work_rect=work_rect,
            style=style,
            class_name=class_name,
        )
    except Exception:
        return quns == QUNS_BUSY


def get_foreground_monitor_rect() -> Rect | None:
    """Return the physical monitor Rect hosting the active foreground window."""
    if not IS_WINDOWS:
        return None
    try:
        user32, _, _, _ = _ensure_win32_apis()
        hwnd = user32.GetForegroundWindow()
        if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return None
        monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not monitor:
            return None
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        return Rect(
            info.rcMonitor.left,
            info.rcMonitor.top,
            info.rcMonitor.right,
            info.rcMonitor.bottom,
        )
    except Exception:
        return None


def get_foreground_window_center() -> tuple[int, int] | None:
    """Return physical screen (x, y) center of the active foreground window, if any."""
    if not IS_WINDOWS:
        return None
    try:
        user32, _, _, _ = _ensure_win32_apis()
        hwnd = user32.GetForegroundWindow()
        if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return None
        rect = _RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        if rect.right <= rect.left or rect.bottom <= rect.top:
            return None
        return ((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
    except Exception:
        return None


def is_windows_dark_mode() -> bool:
    """Return True if Windows 11 app theme is set to Dark Mode."""
    if not IS_WINDOWS:
        return False
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except Exception:
        return False


def get_autostart_enabled(app_name: str) -> bool:
    """Check whether a per-user HKCU Run entry exists for `app_name`."""
    if not IS_WINDOWS:
        return False
    try:
        import winreg

        run_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_path) as key:
            winreg.QueryValueEx(key, app_name)
            return True
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_autostart_enabled(app_name: str, enabled: bool, command: str) -> bool:
    """Enable or disable per-user Windows login autostart via HKCU Run key."""
    if not IS_WINDOWS:
        return False
    try:
        import winreg

        run_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            run_path,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


class SingleInstanceGuard:
    """Prevent launching duplicate tray instances via a Win32 named mutex."""

    def __init__(self, name: str = "Local\\EyeCareAssistant_SingleInstance_v1") -> None:
        self._name = name
        self._handle: int | None = None
        self._already_running = False

    def acquire(self) -> bool:
        """Return True if this process owns the singleton lock, False if already running."""
        if not IS_WINDOWS:
            return True
        try:
            _, kernel32, _, _ = _ensure_win32_apis()
            ctypes.set_last_error(0)
            handle = kernel32.CreateMutexW(None, False, self._name)
            last_err = ctypes.get_last_error()
            if not handle:
                return True
            if last_err == ERROR_ALREADY_EXISTS:
                self._already_running = True
                kernel32.CloseHandle(wintypes.HANDLE(handle))
                return False
            self._handle = int(handle)
            return True
        except Exception:
            return True

    def release(self) -> None:
        if IS_WINDOWS and self._handle:
            try:
                _, kernel32, _, _ = _ensure_win32_apis()
                kernel32.CloseHandle(wintypes.HANDLE(self._handle))
            except Exception:
                pass
            self._handle = None
