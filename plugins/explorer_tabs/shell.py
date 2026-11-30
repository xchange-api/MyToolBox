"""Shell COM 查询：窗口对应的路径、打开新窗口。"""

import win32com.client

import plugins.explorer_tabs.logic as logic
import plugins.explorer_tabs.win32 as win32


class ShellWindows:
    """封装 ``Shell.Application.Windows()`` 的常用查询。"""

    def __init__(self):
        self._app = None

    def _ensure(self):
        """惰性创建 Shell.Application 对象。"""
        if self._app is None:
            self._app = win32com.client.Dispatch("Shell.Application")
        return self._app

    def find(self, hwnd):
        """按窗口句柄查找对应的 Shell 窗口对象。

        Args:
            hwnd: 资源管理器窗口句柄。

        Returns:
            匹配的 COM 窗口对象；找不到或 COM 调用失败时返回 ``None``。
        """
        try:
            for window in self._ensure().Windows():
                try:
                    if int(window.HWND) == int(hwnd):
                        return window
                except Exception:
                    continue
        except Exception:
            self._app = None
        return None

    def location_url(self, hwnd):
        """返回窗口当前的 ``LocationURL``。"""
        window = self.find(hwnd)
        if window is None:
            return None
        try:
            return window.LocationURL or None
        except Exception:
            return None

    def location_path(self, hwnd):
        """返回窗口当前目录的本地路径；虚拟位置返回 ``None``。"""
        return logic.decode_location_url(self.location_url(hwnd))

    def open_new_window(self, target, hidden=False):
        """在目标位置打开一个新的资源管理器窗口。

        Args:
            target: 本地路径或 ``shell:`` 虚拟位置；为空时打开 C 盘。
            hidden: 是否让资源管理器把窗口创建成隐藏状态。新建标签时
                传 ``True``，窗口就不会在桌面上闪一下，接管后再显示。

        Returns:
            是否成功发起。
        """
        return win32.open_explorer_window(target, hidden=hidden)
