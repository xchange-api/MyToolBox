"""资源管理器窗口的 Win32 操作封装。

只覆盖本插件需要的窗口枚举、样式修改、定位与进程判断。所有调用
都在当前线程同步执行，窗口句柄统一用 ``int`` 表示。
"""

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass

import plugins.explorer_tabs.logic as logic

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

GWL_STYLE = -16
GWL_EXSTYLE = -20
GWL_HWNDPARENT = -8

WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_CAPTION = logic.WS_CAPTION
WS_EX_TOOLWINDOW = logic.WS_EX_TOOLWINDOW

SW_HIDE = 0
SW_SHOWNORMAL = 1
SW_SHOWMINIMIZED = 2
SW_SHOWMAXIMIZED = 3
SW_SHOWNOACTIVATE = 4
SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_NOOWNERZORDER = 0x0200
# 跨进程调用时不要等待目标线程处理，避免 Explorer 忙时卡住 UI 线程
SWP_ASYNCWINDOWPOS = 0x4000

HWND_TOP = 0
GW_OWNER = 4
GW_HWNDPREV = 3
GA_ROOT = 2
MONITOR_DEFAULTTONEAREST = 2
WM_CLOSE = 0x0010
DWMWA_CLOAKED = 14
SM_CYCAPTION = 4
SM_CYSIZEFRAME = 32
SM_CXPADDEDBORDER = 92
WS_CHILD = 0x40000000
WS_POPUP = 0x80000000
WS_THICKFRAME = logic.WS_THICKFRAME

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
WinEventProc = ctypes.WINFUNCTYPE(
    None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
    wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

if ctypes.sizeof(ctypes.c_void_p) == 8:
    _get_long = user32.GetWindowLongPtrW
    _set_long = user32.SetWindowLongPtrW
    _long_ptr = ctypes.c_ssize_t
else:
    _get_long = user32.GetWindowLongW
    _set_long = user32.SetWindowLongW
    _long_ptr = ctypes.c_long

_get_long.argtypes = [wintypes.HWND, ctypes.c_int]
_get_long.restype = _long_ptr
_set_long.argtypes = [wintypes.HWND, ctypes.c_int, _long_ptr]
_set_long.restype = _long_ptr

user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
user32.SwitchToThisWindow.restype = None
user32.GetForegroundWindow.restype = wintypes.HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
user32.SetParent.restype = wintypes.HWND
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.SetFocus.argtypes = [wintypes.HWND]
user32.SetFocus.restype = wintypes.HWND
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.MonitorFromRect.argtypes = [
    ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
user32.MonitorFromRect.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.SetWinEventHook.argtypes = [
    wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE,
    WinEventProc, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
]
user32.SetWinEventHook.restype = wintypes.HANDLE
user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
user32.UnhookWinEvent.restype = wintypes.BOOL

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
user32.PostThreadMessageW.argtypes = [
    wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
]

dwmapi.DwmGetWindowAttribute.argtypes = [
    wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

shell32.ShellExecuteW.argtypes = [
    wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
    wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int,
]
shell32.ShellExecuteW.restype = ctypes.c_ssize_t

try:
    _get_dpi_for_window = user32.GetDpiForWindow
    _get_dpi_for_window.argtypes = [wintypes.HWND]
    _get_dpi_for_window.restype = wintypes.UINT
except AttributeError:  # pragma: no cover - 仅旧系统会走到
    _get_dpi_for_window = None

user32.AdjustWindowRectEx.argtypes = [
    ctypes.POINTER(wintypes.RECT), wintypes.DWORD, wintypes.BOOL,
    wintypes.DWORD,
]
user32.AdjustWindowRectEx.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

try:
    _adjust_for_dpi = user32.AdjustWindowRectExForDpi
    _adjust_for_dpi.argtypes = [
        ctypes.POINTER(wintypes.RECT), wintypes.DWORD, wintypes.BOOL,
        wintypes.DWORD, wintypes.UINT,
    ]
    _adjust_for_dpi.restype = wintypes.BOOL
except AttributeError:  # pragma: no cover
    _adjust_for_dpi = None


class MONITORINFO(ctypes.Structure):
    """``GetMonitorInfoW`` 需要的结构体。"""

    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


@dataclass
class WindowSnapshot:
    """接管前的窗口状态，用于停用插件时还原。"""

    hwnd: int
    style: int
    exstyle: int
    owner: int
    rect: tuple
    was_zoomed: bool

    def to_dict(self):
        """转成可 JSON 序列化的字典，用于崩溃后修复窗口。"""
        return {
            "hwnd": int(self.hwnd),
            "style": int(self.style),
            "exstyle": int(self.exstyle),
            "owner": int(self.owner),
            "rect": [int(value) for value in self.rect],
            "was_zoomed": bool(self.was_zoomed),
        }

    @classmethod
    def from_dict(cls, data):
        """从 ``to_dict`` 的结果还原；字段不合法时返回 ``None``。"""
        try:
            rect = data["rect"]
            if len(rect) != 4:
                return None
            return cls(
                hwnd=int(data["hwnd"]),
                style=int(data["style"]),
                exstyle=int(data["exstyle"]),
                owner=int(data.get("owner", 0)),
                rect=tuple(int(value) for value in rect),
                was_zoomed=bool(data.get("was_zoomed", False)),
            )
        except (KeyError, TypeError, ValueError):
            return None


def enum_windows():
    """枚举所有顶层窗口。

    Returns:
        窗口句柄列表（``int``）。
    """
    result = []

    def _callback(hwnd, _lparam):
        result.append(int(hwnd))
        return True

    callback = WNDENUMPROC(_callback)
    user32.EnumWindows(callback, 0)
    return result


def get_class_name(hwnd):
    """返回窗口类名。"""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def get_window_text(hwnd):
    """返回窗口标题；读取失败时返回空串。"""
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def get_style(hwnd):
    """返回 ``GWL_STYLE``。"""
    return _get_long(hwnd, GWL_STYLE) & 0xFFFFFFFF


def get_exstyle(hwnd):
    """返回 ``GWL_EXSTYLE``。"""
    return _get_long(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF


def set_style(hwnd, style):
    """设置 ``GWL_STYLE``。"""
    _set_long(hwnd, GWL_STYLE, style)


def set_exstyle(hwnd, exstyle):
    """设置 ``GWL_EXSTYLE``。"""
    _set_long(hwnd, GWL_EXSTYLE, exstyle)


def get_owner(hwnd):
    """返回窗口 owner（顶层窗口没有 owner 时为 0）。"""
    return int(user32.GetWindow(hwnd, GW_OWNER) or 0)


def get_root(hwnd):
    """返回窗口所属的顶层窗口。"""
    return int(user32.GetAncestor(hwnd, GA_ROOT) or 0)


def is_window(hwnd):
    """窗口是否仍然存在。"""
    return bool(user32.IsWindow(hwnd))


def is_window_visible(hwnd):
    """窗口是否可见。"""
    return bool(user32.IsWindowVisible(hwnd))


def is_window_enabled(hwnd):
    """窗口是否处于启用状态。

    资源管理器弹出模态对话框时会禁用对应的标签窗口，可以用它判断
    当前标签是不是被某个弹框挡住了。
    """
    return bool(user32.IsWindowEnabled(hwnd))


def is_zoomed(hwnd):
    """窗口是否处于最大化状态。"""
    return bool(user32.IsZoomed(hwnd))


def is_iconic(hwnd):
    """窗口是否处于最小化状态。"""
    return bool(user32.IsIconic(hwnd))


def get_foreground_window():
    """返回前台窗口句柄。"""
    return int(user32.GetForegroundWindow() or 0)


def window_from_point(x, y):
    """返回屏幕坐标处最上层的窗口。

    Args:
        x: 屏幕 X 坐标（物理像素）。
        y: 屏幕 Y 坐标（物理像素）。

    Returns:
        该位置上最上层的窗口句柄；没有时返回 0。
    """
    return int(user32.WindowFromPoint(wintypes.POINT(int(x), int(y))) or 0)


def get_window_rect(hwnd):
    """返回窗口的屏幕矩形 ``(x, y, width, height)``，物理像素。"""
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def get_client_rect(hwnd):
    """返回客户区尺寸 ``(width, height)``，物理像素。"""
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.right - rect.left, rect.bottom - rect.top


def get_client_screen_rect(hwnd):
    """返回客户区在屏幕上的矩形 ``(x, y, width, height)``。"""
    origin = wintypes.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    size = get_client_rect(hwnd)
    if size is None or size[0] <= 0 or size[1] <= 0:
        return None
    return origin.x, origin.y, size[0], size[1]


def caption_height(dpi):
    """返回该 DPI 下资源管理器标题/工具栏行的高度。

    去掉标题栏后，资源管理器会把快速访问工具栏和窗口标题画在客户区
    顶部；接管时整行挪到外框之外，所以需要这个高度。

    这一行的高度等于原窗口的非客户区上边距，即
    ``SM_CYCAPTION + SM_CYSIZEFRAME + SM_CXPADDEDBORDER``。只取
    ``SM_CYCAPTION`` 会少算边框，残留一条 8px 左右的横条（在地址栏
    上方看起来像多出一层界面）。这里直接用
    ``AdjustWindowRectExForDpi`` 换算，和 ``adjust_client_rect`` 保持
    同一套取整规则。

    Args:
        dpi: 目标显示器 DPI。

    Returns:
        标题行高度（物理像素）。
    """
    dpi = int(dpi or 96)
    rect = wintypes.RECT(0, 0, 0, 0)
    style = WS_CAPTION | WS_THICKFRAME
    try:
        if _adjust_for_dpi is not None:
            ok = _adjust_for_dpi(ctypes.byref(rect), style, False, 0, dpi)
        else:  # pragma: no cover - 仅旧系统会走到
            ok = user32.AdjustWindowRectEx(
                ctypes.byref(rect), style, False, 0)
        if ok:
            return max(1, -int(rect.top))
    except Exception:
        pass
    try:  # pragma: no cover - 换算失败时的兜底
        return logic.title_band(
            user32.GetSystemMetrics(SM_CYCAPTION),
            user32.GetSystemMetrics(SM_CYSIZEFRAME),
            user32.GetSystemMetrics(SM_CXPADDEDBORDER))
    except Exception:
        return 23


def get_visible_client_rect(hwnd):
    """返回客户区去掉顶部标题行后的可见矩形。

    Returns:
        ``(x, y, width, height)``；取不到时返回 ``None``。
    """
    rect = get_client_screen_rect(hwnd)
    if rect is None:
        return None
    title = caption_height(get_dpi_for_window(hwnd))
    return (rect[0], rect[1] + title, rect[2], max(1, rect[3] - title))


def get_dpi_for_window(hwnd):
    """返回窗口所在显示器的 DPI，取不到时按 96 处理。"""
    if _get_dpi_for_window is None:
        return 96
    try:
        return int(_get_dpi_for_window(hwnd)) or 96
    except Exception:
        return 96


def _monitor_work_area(monitor):
    """读取显示器工作区，失败时退回主显示器常见尺寸。"""
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return 0, 0, 1920, 1080
    work = info.rcWork
    return work.left, work.top, work.right, work.bottom


def get_work_area(hwnd):
    """返回窗口所在显示器的工作区 ``(left, top, right, bottom)``。"""
    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    return _monitor_work_area(monitor)


def get_work_area_for_rect(rect):
    """返回指定屏幕矩形所在显示器的工作区。

    Args:
        rect: ``(x, y, width, height)``，物理像素。

    Returns:
        ``(left, top, right, bottom)``；取不到时退回主显示器。
    """
    x, y, width, height = rect
    target = wintypes.RECT(x, y, x + max(1, width), y + max(1, height))
    monitor = user32.MonitorFromRect(
        ctypes.byref(target), MONITOR_DEFAULTTONEAREST)
    return _monitor_work_area(monitor)


def adjust_client_rect(client_rect, style, exstyle, dpi):
    """把期望的客户区矩形换算成窗口外框矩形。

    Args:
        client_rect: ``(x, y, width, height)``。
        style: 窗口样式。
        exstyle: 扩展样式。
        dpi: 目标显示器 DPI。

    Returns:
        外框矩形 ``(x, y, width, height)``；换算失败时原样返回。
    """
    x, y, width, height = client_rect
    rect = wintypes.RECT(0, 0, width, height)
    if _adjust_for_dpi is not None:
        ok = _adjust_for_dpi(
            ctypes.byref(rect), style, False, exstyle, dpi)
    else:  # pragma: no cover
        ok = user32.AdjustWindowRectEx(
            ctypes.byref(rect), style, False, exstyle)
    if not ok:
        return client_rect
    return (
        x + rect.left,
        y + rect.top,
        rect.right - rect.left,
        rect.bottom - rect.top,
    )


def set_window_pos(hwnd, rect):
    """把窗口移动到指定外框矩形（不改变层级、不激活）。"""
    x, y, width, height = rect
    user32.SetWindowPos(
        hwnd, None, x, y, width, height,
        SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS)


def get_parent(hwnd):
    """返回父窗口句柄（顶层窗口返回 0）。"""
    return int(user32.GetParent(hwnd) or 0)


def embed_child(hwnd, parent_hwnd):
    """把资源管理器窗口挂成标签内容区的子窗口。

    子窗口超出父窗口客户区的部分会被系统直接裁掉，因此把整个窗口往上
    挪一个标题行的高度后，多出来的「快速访问工具栏 + 窗口标题」就落在
    标签栏后面，不会出现在内容区里。

    Args:
        hwnd: 资源管理器窗口。
        parent_hwnd: 标签外框内容区的窗口句柄。
    """
    style = get_style(hwnd)
    exstyle = get_exstyle(hwnd)
    set_style(hwnd, (logic.borderless_style(style) & ~WS_POPUP) | WS_CHILD)
    set_exstyle(hwnd, logic.borderless_exstyle(exstyle))
    user32.SetParent(hwnd, parent_hwnd)
    # SetParent 返回 NULL 既可能是「原来没有父窗口」也可能是失败，
    # 用 GetParent 确认；失败时必须还原样式，否则窗口会留在顶层和
    # 外框重叠，看起来像两个资源管理器叠在一起。
    if get_parent(hwnd) != int(parent_hwnd):
        set_style(hwnd, style)
        set_exstyle(hwnd, exstyle)
        raise RuntimeError("无法把资源管理器窗口挂到标签外框")


def detach_child(hwnd):
    """把子窗口恢复成顶层窗口，用于还原或拆分标签。"""
    if not get_parent(hwnd):
        return
    rect = get_window_rect(hwnd)
    style = get_style(hwnd)
    set_style(hwnd, (style & ~WS_CHILD) | WS_POPUP)
    user32.SetParent(hwnd, None)
    if rect:
        user32.SetWindowPos(
            hwnd, None, rect[0], rect[1], rect[2], rect[3],
            SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)


def move_child(hwnd, rect):
    """按父窗口客户区坐标摆放子窗口。"""
    x, y, width, height = rect
    user32.SetWindowPos(
        hwnd, None, x, y, width, height,
        SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
        | SWP_SHOWWINDOW | SWP_ASYNCWINDOWPOS)


def focus_child(hwnd):
    """把键盘焦点交给子窗口。

    子窗口属于另一个进程，必须临时附加到它的线程才能 ``SetFocus``。

    Args:
        hwnd: 资源管理器子窗口。
    """
    root = get_root(hwnd)
    if root:
        set_foreground(root)
    thread = user32.GetWindowThreadProcessId(hwnd, None)
    current = kernel32.GetCurrentThreadId()
    if not thread or thread == current:
        return
    if not user32.AttachThreadInput(current, thread, True):
        return
    try:
        user32.SetFocus(hwnd)
    except Exception:
        pass
    finally:
        user32.AttachThreadInput(current, thread, False)


def move_window(hwnd, rect, show=True, raise_top=False):
    """移动并可选显示窗口。

    Args:
        hwnd: 目标窗口。
        rect: ``(x, y, width, height)``。
        show: 是否顺带显示窗口。
        raise_top: 是否把窗口提到最前（不激活）。
    """
    x, y, width, height = rect
    flags = SWP_NOACTIVATE
    if not raise_top:
        flags |= SWP_NOZORDER
    if show:
        flags |= SWP_SHOWWINDOW
    user32.SetWindowPos(
        hwnd, HWND_TOP if raise_top else None,
        x, y, width, height, flags)


def raise_window(hwnd):
    """把窗口提到最前，但不激活。"""
    user32.SetWindowPos(
        hwnd, HWND_TOP, 0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER)


def raise_window_async(hwnd):
    """把窗口提到最前，但不激活、不等待目标线程。"""
    user32.SetWindowPos(
        hwnd, HWND_TOP, 0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        | SWP_NOOWNERZORDER | SWP_ASYNCWINDOWPOS)


def place_below(hwnd, above):
    """把 ``hwnd`` 放到 ``above`` 窗口的正下方。

    用于让标签外框紧贴在内容窗口下面：内容窗口置顶后，外框插到它下面，
    这样两者都会压在其他程序前面。直接对两个窗口各调用一次
    ``HWND_TOP`` 会被系统调回原层级，因此必须用相对插入。

    Args:
        hwnd: 要移动的窗口。
        above: 紧挨在它上方的窗口。
    """
    if not is_window(above):
        return
    user32.SetWindowPos(
        hwnd, above, 0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER)


def show_window(hwnd, command):
    """包装 ``ShowWindow``。"""
    user32.ShowWindow(hwnd, command)


def hide_window(hwnd):
    """异步隐藏窗口，不等待目标线程处理。

    跨进程的 ``SetWindowPos`` 默认会等目标线程处理完；Explorer 初始化
    新窗口时可能正忙，同步隐藏会把我们自己的 UI 线程卡住。这里用
    ``SWP_ASYNCWINDOWPOS`` 把请求投递过去即可。
    """
    user32.SetWindowPos(
        hwnd, None, 0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
        | SWP_HIDEWINDOW | SWP_ASYNCWINDOWPOS)


def hide_and_park(hwnd):
    """把刚出现的新窗口立刻隐藏并挪出屏幕。

    新建标签页的流程是先让资源管理器创建一个真正的窗口、再接管进来；
    如果不处理，这个窗口会带着标题栏在桌面上停留几百毫秒。隐藏之后
    窗口仍然可以正常初始化，接管时由 ``move_child`` 的
    ``SWP_SHOWWINDOW`` 重新显示。

    Args:
        hwnd: 刚收到 ``EVENT_OBJECT_SHOW`` 的资源管理器窗口。
    """
    # 先异步隐藏，避免同步 ShowWindow 阻塞 UI 线程
    hide_window(hwnd)
    if is_zoomed(hwnd):
        # 最大化窗口会忽略 SetWindowPos 的位置，去掉最大化位后再挪走；
        # 这一步只在最大化时执行
        set_style(hwnd, get_style(hwnd) & ~logic.WS_MAXIMIZE)
    user32.SetWindowPos(
        hwnd, None, -32000, -32000, 0, 0,
        SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS)


def _force_foreground(hwnd):
    """临时附加到当前前台线程的输入队列，绕过前台锁定。

    Windows 只允许「拥有输入焦点」的进程调用 ``SetForegroundWindow``。
    本插件是独立进程，钩子收到快捷键后切窗口会被拒绝，这里按常见做法
    短暂附加输入队列再设置，随后立刻解除附加。

    Args:
        hwnd: 目标窗口。
    """
    foreground = get_foreground_window()
    if not foreground:
        return
    current = kernel32.GetCurrentThreadId()
    foreground_thread = user32.GetWindowThreadProcessId(foreground, None)
    if not foreground_thread or foreground_thread == current:
        return
    if not user32.AttachThreadInput(current, foreground_thread, True):
        return
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass
    finally:
        user32.AttachThreadInput(current, foreground_thread, False)


def set_foreground(hwnd):
    """把窗口切到前台。

    依次尝试 ``SetForegroundWindow``、附加输入队列和
    ``SwitchToThisWindow``，这样关闭标签页后焦点能落到新标签的资源
    管理器窗口上，而不是飘到别的程序。

    Args:
        hwnd: 目标窗口。

    Returns:
        调用后该窗口是否成为前台窗口。
    """
    if not is_window(hwnd):
        return False
    if get_foreground_window() == hwnd:
        return True
    try:
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass
    if get_foreground_window() == hwnd:
        return True
    _force_foreground(hwnd)
    if get_foreground_window() == hwnd:
        return True
    try:
        user32.SwitchToThisWindow(hwnd, False)
    except Exception:
        return False
    return get_foreground_window() == hwnd


def post_close(hwnd):
    """向窗口投递 ``WM_CLOSE``。"""
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def get_pid(hwnd):
    """返回窗口所属进程 ID。"""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def is_explorer_process(pid):
    """判断进程是否 ``explorer.exe``。"""
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if not kernel32.QueryFullProcessImageNameW(
                handle, 0, buf, ctypes.byref(size)):
            return False
        return os.path.basename(buf.value).lower() == "explorer.exe"
    finally:
        kernel32.CloseHandle(handle)


def is_cloaked(hwnd):
    """判断窗口是否被 DWM 隐藏（UWP 的常见状态）。"""
    value = wintypes.DWORD(0)
    try:
        result = dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_CLOAKED,
            ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        return False
    return result == 0 and value.value != 0


def is_candidate(hwnd):
    """判断窗口是否是一个可接管的资源管理器文件夹窗口。"""
    if not is_window_visible(hwnd):
        return False
    if get_class_name(hwnd) != "CabinetWClass":
        return False
    if get_style(hwnd) & WS_CHILD:
        return False
    if get_exstyle(hwnd) & WS_EX_TOOLWINDOW:
        return False
    if get_owner(hwnd):
        return False
    if is_cloaked(hwnd):
        return False
    if not get_window_text(hwnd).strip():
        return False
    return is_explorer_process(get_pid(hwnd))


def is_clover_running():
    """检测 Clover 是否正在运行（它的外框窗口类是固定值）。"""
    for hwnd in enum_windows():
        if get_class_name(hwnd) == "Clover_WidgetWin_0":
            return True
    return False


def snapshot(hwnd):
    """记录窗口当前状态。"""
    return WindowSnapshot(
        hwnd=hwnd,
        style=get_style(hwnd),
        exstyle=get_exstyle(hwnd),
        owner=get_owner(hwnd),
        rect=get_window_rect(hwnd) or (0, 0, 800, 600),
        was_zoomed=is_zoomed(hwnd),
    )


def apply_borderless_style(hwnd):
    """把当前窗口样式改成无标题栏的工具窗口。

    Args:
        hwnd: 资源管理器窗口句柄。

    Raises:
        RuntimeError: 样式修改未生效（通常是权限不足）。
    """
    set_style(hwnd, logic.borderless_style(get_style(hwnd)))
    set_exstyle(hwnd, logic.borderless_exstyle(get_exstyle(hwnd)))
    user32.SetWindowPos(
        hwnd, None, 0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER
        | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_ASYNCWINDOWPOS)
    if get_style(hwnd) & WS_CAPTION:
        raise RuntimeError("无法修改资源管理器窗口样式")


def make_borderless(snap):
    """把资源管理器窗口变成无标题栏、无边框的工具窗口。

    Args:
        snap: ``snapshot()`` 的返回值。
    """
    # 隐藏中的待接管窗口不要 SW_RESTORE：它会把窗口重新显示出来，
    # 在桌面上闪一下。隐藏窗口直接改样式即可，接管后由 move_child
    # 的 SWP_SHOWWINDOW 显示。
    if snap.was_zoomed and is_window_visible(snap.hwnd):
        user32.ShowWindow(snap.hwnd, SW_RESTORE)
    apply_borderless_style(snap.hwnd)


def restore_window(snap, client_rect=None):
    """还原被接管的窗口。

    Args:
        snap: 接管时记录的 ``WindowSnapshot``。
        client_rect: 期望的客户区屏幕矩形；为空时用接管时的窗口位置。
            传入当前内容区矩形可以让窗口停在用户看到的位置。
    """
    if not is_window(snap.hwnd):
        return
    detach_child(snap.hwnd)
    set_style(snap.hwnd, snap.style & ~logic.WS_MAXIMIZE)
    set_exstyle(snap.hwnd, snap.exstyle)
    if client_rect is None:
        target = snap.rect
    else:
        dpi = get_dpi_for_window(snap.hwnd)
        target = adjust_client_rect(
            client_rect, snap.style & ~logic.WS_MAXIMIZE,
            snap.exstyle, dpi)
    user32.SetWindowPos(
        snap.hwnd, None, target[0], target[1], target[2], target[3],
        SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW)
    if snap.was_zoomed:
        user32.ShowWindow(snap.hwnd, SW_SHOWMAXIMIZED)
    else:
        user32.ShowWindow(snap.hwnd, SW_SHOWNOACTIVATE)


def open_explorer_window(target, hidden=False):
    """用系统资源管理器打开一个新窗口。

    Args:
        target: 本地路径或 ``shell:`` 虚拟位置。
        hidden: 传 ``True`` 时让资源管理器把窗口创建成隐藏状态。新建
            标签页用它来避免窗口先在桌面上闪一下。

    Returns:
        是否成功发起。
    """
    target = (target or "C:\\").replace('"', "")
    args = f'/n,"{target}"'
    show = SW_HIDE if hidden else SW_SHOWNORMAL
    result = shell32.ShellExecuteW(
        None, "open", "explorer.exe", args, None, show)
    return int(result) > 32
