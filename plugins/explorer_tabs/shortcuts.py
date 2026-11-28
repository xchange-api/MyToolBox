"""全局低级键盘钩子，用于在资源管理器窗口里拦截标签页快捷键。"""

import ctypes
import threading
import time
from ctypes import wintypes

import plugins.explorer_tabs.logic as logic
import plugins.explorer_tabs.win32 as win32

WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_QUIT = 0x0012
LLKHF_ALTDOWN = 0x20
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12

user32 = win32.user32
kernel32 = win32.kernel32

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(
    LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD,
]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.CallNextHookEx.argtypes = [
    wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
]
user32.CallNextHookEx.restype = LRESULT
user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG), wintypes.HWND,
    wintypes.UINT, wintypes.UINT,
]
user32.GetMessageW.restype = ctypes.c_int
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short


class KBDLLHOOKSTRUCT(ctypes.Structure):
    """低级键盘钩子的回调参数。"""

    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KeyboardHook:
    """在独立线程里安装 ``WH_KEYBOARD_LL``。

    只有当前台窗口属于本插件接管的对象时才处理按键，其他场景（包括
    游戏）直接放行，不产生额外影响。
    """

    def __init__(self, is_target, on_action):
        """保存回调。

        Args:
            is_target: 无参可调用对象，判断前台窗口是否归本插件管理。
            on_action: 收到标签页动作时调用，参数为动作名。
        """
        self._is_target = is_target
        self._on_action = on_action
        self._thread = None
        self._tid = 0
        self._hook = None
        self._proc = None
        self._last_vk = 0
        self._last_time = 0.0

    def start(self):
        """启动钩子线程；重复调用无副作用。"""
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="explorer-tabs-hotkeys", daemon=True)
        self._thread.start()

    def stop(self):
        """向钩子线程投递 ``WM_QUIT`` 并等待退出。"""
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self._tid = 0

    def _run(self):
        """线程入口：安装钩子并跑消息循环。"""
        self._tid = int(kernel32.GetCurrentThreadId())
        self._proc = HOOKPROC(self._callback)
        self._hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._proc, None, 0)
        if not self._hook:
            self._tid = 0
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnhookWindowsHookEx(self._hook)
        self._hook = None

    def _callback(self, n_code, w_param, l_param):
        """低级键盘钩子回调。"""
        try:
            if n_code == HC_ACTION and w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                info = ctypes.cast(
                    l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                ctrl = bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
                shift = bool(user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)
                alt = bool(info.flags & LLKHF_ALTDOWN) or bool(
                    user32.GetAsyncKeyState(VK_MENU) & 0x8000)
                action = logic.map_shortcut(info.vkCode, ctrl, alt, shift)
                if action and self._is_target() and not self._is_repeat(
                        info.vkCode):
                    self._on_action(action)
                    return 1
        except Exception:
            pass
        return user32.CallNextHookEx(self._hook, n_code, w_param, l_param)

    def _is_repeat(self, vk):
        """过滤按键自动重复，避免长按一次新建多个标签页。"""
        now = time.monotonic()
        if vk == self._last_vk and now - self._last_time < 0.25:
            self._last_time = now
            return True
        self._last_vk = vk
        self._last_time = now
        return False
