"""资源管理器多标签的核心调度。

负责发现新的文件夹窗口、把它们装进 ``TabsFrame``、处理快捷键，并在
插件停用时还原窗口。
"""

import sys
import threading
import time
import traceback
from dataclasses import dataclass

from PySide6.QtCore import QFileInfo, QObject, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QStyle

from core import get_app_dir
from core.logger import get_logger
from plugins.explorer_tabs import logic, state, win32
from plugins.explorer_tabs.frame import TabsFrame
from plugins.explorer_tabs.shortcuts import KeyboardHook
from plugins.explorer_tabs.shell import ShellWindows

EVENT_SYSTEM_CAPTURESTART = 0x0008
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
OBJID_WINDOW = 0
SCAN_INTERVAL_MS = 600
CLOVER_CHECK_MS = 5000
PENDING_TIMEOUT = 6.0
# 发现新窗口后延迟一小会儿再接管，等资源管理器把窗口摆到最终位置
ADOPT_DELAY_MS = 200
# UI 线程超过这个时间没心跳就记录调用栈，方便定位卡顿
WATCHDOG_TIMEOUT = 3.0


@dataclass
class _PendingTab:
    """一次「新建标签页」请求，等待新窗口出现后接管。"""

    frame: TabsFrame
    deadline: float


@dataclass
class _Handoff:
    """一个已被临时藏起来、等待接管的新窗口。"""

    snapshot: win32.WindowSnapshot
    client_rect: object = None


def restore_leftovers(log):
    """还原上次异常退出后残留的无边框资源管理器窗口。

    只在插件处于停用状态时调用：插件仍启用时启动后会重新接管窗口，
    先还原再接管会多一次闪烁。

    Args:
        log: 日志对象。

    Returns:
        实际还原的窗口数量。
    """
    path = state.state_path(get_app_dir())
    entries = state.load(path)
    if not entries:
        return 0
    if win32.is_clover_running():
        # Clover 可能已经接管了这些窗口，贸然修改样式会打乱它的布局；
        # 保留状态文件，等 Clover 退出后还能再修
        log.info("检测到 Clover，暂不还原残留窗口")
        return 0

    restored = 0
    for item in entries:
        snap = win32.WindowSnapshot.from_dict(item)
        if snap is None or not win32.is_window(snap.hwnd):
            continue
        if not snap.style & win32.WS_CAPTION:
            continue
        if win32.get_style(snap.hwnd) & win32.WS_CAPTION:
            continue
        try:
            win32.restore_window(snap)
            restored += 1
        except Exception as error:
            log.debug(f"还原残留窗口 {snap.hwnd:#x} 失败: {error}")
    state.clear(path)
    if restored:
        log.info(f"已还原 {restored} 个残留的资源管理器窗口")
    return restored


class ExplorerTabsManager(QObject):
    """管理所有标签页外框与全局钩子。"""

    def __init__(self, app, config):
        """保存宿主引用与配置。

        Args:
            app: ``MyToolBoxApp``，提供 ``schedule_ui``。
            config: 插件配置字典。
        """
        super().__init__(app)
        self._app = app
        self._config = config
        self._log = get_logger()
        self._frames = []
        self._recent_frame = None
        self._managed = set()
        self._pending = []
        self._handoff = {}
        self._hidden_pending = set()
        self._adopting = None
        self._activating_managed = False
        self._owned_roots = set()
        self._shell = ShellWindows()
        self._icon_provider = None
        self._icon_cache = {}
        self._default_icon = None
        self._blocked = False
        self._running = False
        self._state_path = state.state_path(get_app_dir())
        self._originals = {}
        self._hook = None
        self._hook_proc = None
        self._capture_hook = None
        self._capture_proc = None
        self._adopt_queue = set()
        self._keyboard = None
        self._scan_timer = None
        self._clover_timer = None
        self._beat_timer = None
        self._watchdog = None
        self._watchdog_stop = threading.Event()
        self._ui_thread = 0
        self._heartbeat = 0.0

    @property
    def log(self):
        """插件日志对象。"""
        return self._log

    @property
    def shell(self):
        """Shell COM 查询器。"""
        return self._shell

    @property
    def is_running(self):
        """是否正在接管窗口。"""
        return self._running

    def icon_for(self, path):
        """按路径返回标签页图标，结果按路径缓存。

        Args:
            path: 本地路径；``None`` 时返回默认文件夹图标。
        """
        if self._default_icon is None:
            style = QApplication.instance().style()
            self._default_icon = style.standardIcon(
                QStyle.StandardPixmap.SP_DirIcon)
        if not path:
            return self._default_icon
        if path in self._icon_cache:
            return self._icon_cache[path]
        if self._icon_provider is None:
            from PySide6.QtWidgets import QFileIconProvider
            self._icon_provider = QFileIconProvider()
        started = time.perf_counter()
        try:
            icon = self._icon_provider.icon(QFileInfo(path))
        except Exception:
            icon = QIcon()
        elapsed = time.perf_counter() - started
        if elapsed > 0.2:
            self._log.warning(
                f"加载标签图标耗时 {elapsed * 1000:.0f}ms: {path}")
        if icon.isNull():
            icon = self._default_icon
        self._icon_cache[path] = icon
        return icon

    def start(self):
        """启动发现逻辑、WinEvent 钩子和快捷键钩子。"""
        if self._running:
            return
        if sys.platform != "win32":
            return
        if sys.getwindowsversion().build >= 22621:
            self._log.warning(
                "当前 Windows 已自带资源管理器标签页，多标签插件不启动")
            self._blocked = True
            return
        if win32.is_clover_running():
            self._log.warning(
                "检测到 Clover 正在运行，多标签插件暂停；"
                "请退出并卸载 Clover 后重新启用本插件")
            self._blocked = True
            return

        self._running = True
        self._originals = self._load_originals()
        self._install_hook()
        self._start_watchdog()
        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(SCAN_INTERVAL_MS)
        self._scan_timer.timeout.connect(self._scan)
        self._scan_timer.start()
        self._clover_timer = QTimer(self)
        self._clover_timer.setInterval(CLOVER_CHECK_MS)
        self._clover_timer.timeout.connect(self._check_clover)
        self._clover_timer.start()

        if self._config.get("shortcuts", True):
            self._keyboard = KeyboardHook(
                self._is_our_foreground, self._dispatch_shortcut)
            self._keyboard.start()

        if self._config.get("adopt_existing", True):
            QTimer.singleShot(0, self._scan)
        self._log.info("资源管理器多标签已启动")

    def stop(self):
        """停止所有钩子并还原被接管的窗口。

        每个外框单独隔离：一个外框还原失败不能阻断其余外框，也不能
        让状态文件被提前清掉。
        """
        if not self._running:
            return
        self._running = False
        self._stop_watchdog()
        try:
            for timer in (self._scan_timer, self._clover_timer):
                if timer is not None:
                    timer.stop()
                    timer.deleteLater()
            self._scan_timer = None
            self._clover_timer = None
            self._uninstall_hook()
            if self._keyboard is not None:
                self._keyboard.stop()
                self._keyboard = None
        except Exception as error:
            self._log.error(f"停止多标签钩子失败: {error}")
        restored_all = True
        # 还没接管的新窗口已经被藏起来了，停用前必须先放回原位
        for hwnd, handoff in list(self._handoff.items()):
            try:
                win32.restore_window(handoff.snapshot)
            except Exception as error:
                restored_all = False
                self._log.error(
                    f"还原待接管窗口 {hwnd:#x} 失败: {error}")
        self._handoff.clear()
        # 按隐藏方式创建、还没接管的窗口对用户不可见，直接关掉
        for hwnd in list(self._hidden_pending):
            try:
                win32.post_close(hwnd)
            except Exception:
                pass
        self._hidden_pending.clear()
        try:
            for frame in list(self._frames):
                try:
                    frame.detach_all()
                except Exception as error:
                    restored_all = False
                    self._log.error(
                        f"还原标签组失败，窗口可能残留: {error}")
        finally:
            self._frames.clear()
            self._managed.clear()
            self._pending.clear()
            self._owned_roots = set()
            self._recent_frame = None
            self._originals = {}
            if restored_all:
                state.clear(self._state_path)
            else:
                self._log.warning(
                    "部分窗口未能还原，保留状态文件供下次启动修复")
            self._log.info("资源管理器多标签已停止")

    def _start_watchdog(self):
        """启动 UI 线程看门狗。

        Qt 的定时器、钩子回调和所有界面操作都在 UI 线程上；只要有一个
        跨进程调用卡住，整个外框就会变成「(未响应)」。看门狗在独立线程
        里检查心跳，超过阈值时把 UI 线程的调用栈写进日志，方便定位。
        """
        self._ui_thread = threading.get_ident()
        self._heartbeat = time.monotonic()
        self._watchdog_stop.clear()
        self._watchdog = threading.Thread(
            target=self._watchdog_loop,
            name="explorer-tabs-watchdog",
            daemon=True)
        self._watchdog.start()
        self._beat_timer = QTimer(self)
        self._beat_timer.setInterval(500)
        self._beat_timer.timeout.connect(self._beat)
        self._beat_timer.start()

    def _stop_watchdog(self):
        """停止看门狗。"""
        self._watchdog_stop.set()
        if self._beat_timer is not None:
            self._beat_timer.stop()
            self._beat_timer.deleteLater()
            self._beat_timer = None
        if self._watchdog is not None:
            self._watchdog.join(timeout=1.0)
            self._watchdog = None

    def _beat(self):
        """UI 线程心跳。"""
        self._heartbeat = time.monotonic()

    def _watchdog_loop(self):
        """后台检查 UI 线程是否长时间没有处理消息。"""
        warned = False
        while not self._watchdog_stop.wait(1.0):
            stale = time.monotonic() - self._heartbeat
            if stale < WATCHDOG_TIMEOUT:
                warned = False
                continue
            if warned:
                continue
            frame = sys._current_frames().get(self._ui_thread)
            stack = (
                "".join(traceback.format_stack(frame))
                if frame is not None else "<拿不到调用栈>")
            self._log.warning(
                f"UI 线程已阻塞 {stale:.1f}s，当前调用栈:\n{stack}")
            warned = True

    def request_new_tab(self, frame):
        """为指定外框新建一个标签页。

        Args:
            frame: 发起请求的 ``TabsFrame``。
        """
        if not self._running:
            return
        target = self._new_tab_target(frame)
        self._pending.append(
            _PendingTab(frame, time.monotonic() + PENDING_TIMEOUT))
        if not self._shell.open_new_window(target, hidden=True):
            self._pending.pop()
            self._log.warning("新建标签页失败：无法启动资源管理器窗口")

    def _new_tab_target(self, frame):
        """决定新标签页打开的位置。

        优先沿用当前标签的本地路径；虚拟位置只在 ``shell:`` 协议下
        直接传给资源管理器，其余情况退回 C 盘，避免打开失败。
        """
        path = frame.active_path
        if path:
            return path
        url = self._shell.location_url(frame.active_hwnd)
        if url and url.lower().startswith("shell:"):
            return url
        return "C:\\"

    def on_frame_closed(self, frame, hwnds):
        """外框关闭后清理引用。

        Args:
            frame: 已关闭的外框。
            hwnds: 该外框曾管理的窗口句柄集合。
        """
        if frame in self._frames:
            self._frames.remove(frame)
        if self._recent_frame is frame:
            self._recent_frame = None
        self._managed.difference_update(hwnds)
        self._refresh_roots()
        self._save_state()

    def touch_frame(self, frame):
        """记录最近使用的标签组，新窗口默认并进这一组。

        Args:
            frame: 刚被用户使用的标签外框。
        """
        if frame in self._frames:
            self._recent_frame = frame

    def _should_merge(self):
        """新窗口是否并入现有标签组。"""
        return self._config.get("group_mode", "merge") != "separate"

    def _merge_target(self):
        """返回新窗口应该并入的标签组。

        Returns:
            最近使用且未在关闭中的外框；没有可用外框时返回 ``None``。
        """
        frame = self._recent_frame
        if (frame is not None and frame in self._frames
                and not frame.is_closing):
            return frame
        for candidate in reversed(self._frames):
            if not candidate.is_closing:
                return candidate
        return None

    def detach_tab(self, frame, hwnd):
        """把标签拆成独立的标签组，窗口本身不关闭。

        Args:
            frame: 当前承载该标签的外框。
            hwnd: 要拆分的资源管理器窗口。
        """
        if not self._running or hwnd not in frame.window_hwnds:
            return
        info = frame.take_tab(hwnd)
        if info is None:
            return
        rect = win32.get_visible_client_rect(hwnd) or info.snapshot.rect
        dpi = win32.get_dpi_for_window(hwnd)
        new_frame = TabsFrame(self, self._config)
        new_frame.show()
        new_frame.place_around(rect, dpi, offset=(28, 28))
        self._frames.append(new_frame)
        new_frame.add_tab(hwnd, info.snapshot, focus=True)
        self._managed.add(hwnd)
        self._recent_frame = new_frame
        self._refresh_roots()
        self._save_state()
        self._log.info(f"标签 {hwnd:#x} 已拆分为独立标签组")

    def on_tab_closed(self, hwnd):
        """单个标签页关闭后清理接管记录。

        Args:
            hwnd: 已关闭的资源管理器窗口句柄。
        """
        self._managed.discard(hwnd)
        self._refresh_roots()
        self._save_state()

    def _load_originals(self):
        """读取上次异常退出时留下的接管快照。

        Returns:
            ``{hwnd: WindowSnapshot}``；没有记录或文件损坏时为空字典。
        """
        originals = {}
        for item in state.load(self._state_path):
            snap = win32.WindowSnapshot.from_dict(item)
            if snap is not None:
                originals[snap.hwnd] = snap
        return originals

    def _save_state(self):
        """把当前所有接管快照写到磁盘，供崩溃后修复窗口使用。"""
        merged = {}
        # 已被藏起来、还没接管的窗口也要记录：隐藏期间崩溃时，下次
        # 启动才能靠状态文件把它找回来并还原
        for handoff in self._handoff.values():
            merged[handoff.snapshot.hwnd] = handoff.snapshot
        for frame in self._frames:
            merged.update(frame.snapshot_map())
        started = time.perf_counter()
        ok = state.save(self._state_path, merged.values())
        elapsed = time.perf_counter() - started
        if elapsed > 0.2:
            self._log.warning(
                f"写入接管状态文件耗时 {elapsed * 1000:.0f}ms")
        if not ok:
            self._log.debug("写入接管状态文件失败，崩溃后可能无法自动修复窗口")

    def _install_hook(self):
        """安装窗口创建/显示钩子，尽快接管新窗口。"""
        self._hook_proc = win32.WinEventProc(self._on_win_event)
        # FOCUS / SELECTION 用来发现「浏览器里定位文件」这类外部操作：
        # 资源管理器会复用已经接管的窗口，而不是新建窗口，此时只有
        # 焦点/选中项变化，没有新的 CabinetWClass 可以接管。
        self._hook = win32.user32.SetWinEventHook(
            logic.EVENT_OBJECT_CREATE, logic.EVENT_OBJECT_SELECTION, None,
            self._hook_proc, 0, 0,
            WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        # 文件复制进度窗口是 WS_EX_NOACTIVATE，点击不会激活/抬升；
        # 单独监听鼠标捕获（按下按钮）来把它提到前面。
        self._capture_proc = win32.WinEventProc(self._on_capture_event)
        self._capture_hook = win32.user32.SetWinEventHook(
            EVENT_SYSTEM_CAPTURESTART, EVENT_SYSTEM_CAPTURESTART, None,
            self._capture_proc, 0, 0,
            WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)

    def _uninstall_hook(self):
        """卸载 WinEvent 钩子。"""
        for hook_attr in ("_hook", "_capture_hook"):
            hook = getattr(self, hook_attr)
            if hook:
                win32.user32.UnhookWinEvent(hook)
                setattr(self, hook_attr, None)
        self._hook_proc = None
        self._capture_proc = None

    def _on_capture_event(self, hook, event, hwnd, id_object, id_child,
                          thread_id, event_time):
        """用户点击文件操作进度窗口时，把它提到外框前面。

        这类窗口带 ``WS_EX_NOACTIVATE``：点击不会激活，也不会自己抬升，
        被外框（或别的程序）压住后就一直藏在后面。只在用户真正点击它时
        提一次，其他时候保持正常的前后层级，用户可以把外框点到前面把它
        压到后台。

        两类都会处理：

        - 复制的进度窗口 ``OperationStatusWindow``，没有 owner；
        - 其他程序画的进度窗口（例如 7-Zip 解压后移动文件），owner 是
          本次操作发起处的资源管理器窗口。
        """
        if not self._running:
            return
        root = win32.get_root(hwnd)
        if not root:
            return
        try:
            if not win32.is_window_visible(root):
                return
            if not logic.is_progress_window(
                    win32.get_class_name(root), win32.get_style(root),
                    win32.get_exstyle(root), win32.get_owner(root),
                    self._owned_roots):
                return
        except Exception:
            return
        win32.raise_window_async(root)

    def _on_win_event(self, hook, event, hwnd, id_object, id_child,
                      thread_id, event_time):
        """窗口创建/显示/焦点事件：接管新窗口或切到被复用的标签。"""
        hwnd = int(hwnd)
        kind = logic.classify_win_event(event)
        if kind == logic.WIN_EVENT_ACTIVATE:
            # 已经接管的窗口被外部程序（例如浏览器的「在文件夹中显示」）
            # 复用时，不会再创建新窗口，只能靠焦点/选中项变化把它切到前面。
            self._activate_managed(hwnd)
            return
        if kind == logic.WIN_EVENT_IGNORE:
            # HIDE/REORDER/DESTROY 也在钩子区间内，不能走下面的 SHOW 逻辑，
            # 否则会把已经显示或正在销毁的窗口重新藏起来。
            return
        if id_object != OBJID_WINDOW or id_child != 0:
            return
        if win32.get_class_name(hwnd) != "CabinetWClass":
            return
        if hwnd in self._managed:
            return
        if kind == logic.WIN_EVENT_CREATE:
            # Win+E、双击文件夹、Ctrl+T 都会先创建一个真正的新窗口。
            # 创建时就把它藏起来，接管后再放进标签内容区，桌面上就
            # 不会弹出带标题栏的完整窗口。
            if self._is_new_window_candidate(hwnd):
                self._watch_new_window(hwnd)
            return
        # kind == WIN_EVENT_SHOW：资源管理器可能在创建之后（甚至在隐藏
        # 之后）再次 ShowWindow，这里兜底重新藏一次。
        if hwnd == self._adopting:
            # 接管过程中 COM 调用会泵消息，SHOW 事件可能重入；建标签
            # 请求已经被取走，不能再走 _hide_for_handoff，否则会用停靠
            # 坐标覆盖快照。已经成为子窗口后也不能隐藏内容区。
            if not win32.get_style(hwnd) & win32.WS_CHILD:
                win32.hide_and_park(hwnd)
        elif (hwnd in self._handoff or hwnd in self._hidden_pending
                or self._has_live_pending()):
            self._hide_for_handoff(hwnd)
        elif self._is_new_window_candidate(hwnd):
            self._hide_for_handoff(hwnd)
            self._adopt_queue.add(hwnd)
            QTimer.singleShot(0, self._drain_adopt_queue)

    def _is_new_window_candidate(self, hwnd):
        """判断新出现的窗口是否应该接管（创建时标题可能还是空的）。"""
        if win32.get_class_name(hwnd) != "CabinetWClass":
            return False
        if win32.get_style(hwnd) & win32.WS_CHILD:
            return False
        if win32.get_exstyle(hwnd) & win32.WS_EX_TOOLWINDOW:
            return False
        if win32.get_owner(hwnd):
            return False
        return win32.is_explorer_process(win32.get_pid(hwnd))

    def _watch_new_window(self, hwnd):
        """把刚创建的新窗口先藏起来，稍后再接管。

        创建时窗口可能还没显示，也可能已经被资源管理器显示了；先
        ``SW_HIDE`` 可以阻止它出现在桌面上。快照和隐藏位置留到
        ``_try_adopt`` 时再记录，那时窗口已经初始化完成，矩形才准确。

        Args:
            hwnd: 刚创建的资源管理器窗口。
        """
        if hwnd in self._hidden_pending:
            return
        self._hidden_pending.add(hwnd)
        try:
            win32.hide_window(hwnd)
        except Exception as error:
            self._log.debug(f"隐藏新窗口 {hwnd:#x} 失败: {error}")
        QTimer.singleShot(
            ADOPT_DELAY_MS, lambda h=hwnd: self._try_adopt(h, 3, True))

    def _has_live_pending(self):
        """是否有还没超时、且外框仍然存在的新标签请求。"""
        now = time.monotonic()
        return any(
            item.deadline > now and item.frame in self._frames
            for item in self._pending)

    def _hide_for_handoff(self, hwnd):
        """在接管前把新窗口藏到屏幕外。

        第一次调用会记录窗口的原始快照（接管失败时还原用），并把快照
        写进状态文件，这样即使进程在隐藏期间崩溃，下次启动也能把它找
        回来。之后的重复 SHOW（例如资源管理器又把它最大化）只重新藏
        一次。

        Args:
            hwnd: 刚显示出来的资源管理器窗口。
        """
        handoff = self._handoff.get(hwnd)
        if handoff is None:
            try:
                snapshot = win32.snapshot(hwnd)
                client_rect = win32.get_visible_client_rect(hwnd)
            except Exception as error:
                self._log.debug(
                    f"记录待接管窗口 {hwnd:#x} 状态失败: {error}")
                return
            if client_rect and (client_rect[2] <= 1 or client_rect[3] <= 1):
                # 窗口刚出现时可能还没布局，这种矩形不能拿来摆外框
                client_rect = None
            self._handoff[hwnd] = _Handoff(snapshot, client_rect)
            try:
                win32.set_exstyle(
                    hwnd,
                    win32.get_exstyle(hwnd) | win32.WS_EX_TOOLWINDOW)
            except Exception:
                pass
        try:
            win32.hide_and_park(hwnd)
        except Exception as error:
            self._log.debug(f"隐藏待接管窗口 {hwnd:#x} 失败: {error}")
            return
        if handoff is None:
            # 隐藏后再落盘：窗口已经不可见，写文件慢一点也不会造成闪烁；
            # 万一在写盘前崩溃，下次启动的兜底扫描还能接管它
            self._save_state()

    def _drain_adopt_queue(self):
        """处理 WinEvent 收集到的待接管窗口。

        ``EVENT_OBJECT_SHOW`` 触发时窗口往往还没摆到最终位置（比如资源
        管理器正在恢复最大化状态），等一小会儿再接管，记录的原始矩形
        和最大化状态才准确。待接管窗口此时已经被藏起来，这段延迟用户
        看不到。
        """
        if not self._running:
            return
        while self._adopt_queue:
            hwnd = self._adopt_queue.pop()
            QTimer.singleShot(
                ADOPT_DELAY_MS, lambda h=hwnd: self._try_adopt(h, 3, True))

    def _try_adopt(self, hwnd, retries, new_window=False):
        """尝试接管窗口；窗口还没准备好时短暂重试。"""
        if not self._running or self._blocked:
            return
        if hwnd in self._managed or hwnd == self._adopting:
            return
        if hwnd in self._hidden_pending:
            # 创建时就藏起来的新窗口：它可能不会收到 SHOW，直接接管
            self._hidden_pending.discard(hwnd)
            if win32.is_window(hwnd):
                self._hide_for_handoff(hwnd)
                self._adopt(hwnd, new_window)
            return
        if hwnd in self._handoff:
            # 藏起来的窗口不再满足 is_candidate 的可见性检查，但它就是
            # 我们等待的资源管理器窗口，直接接管
            if win32.is_window(hwnd):
                self._hide_for_handoff(hwnd)
                self._adopt(hwnd, new_window)
            else:
                self._handoff.pop(hwnd, None)
            return
        if self._is_adoptable(hwnd):
            self._adopt(hwnd, new_window)
        elif retries > 0:
            QTimer.singleShot(
                120, lambda: self._try_adopt(hwnd, retries - 1, new_window))

    def _scan(self):
        """兜底扫描，防止漏掉 WinEvent。"""
        if not self._running or self._blocked:
            return
        for hwnd in win32.enum_windows():
            if (hwnd in self._managed or hwnd in self._handoff
                    or hwnd in self._hidden_pending):
                continue
            if self._is_hidden_candidate(hwnd):
                # CREATE 事件漏掉时，隐藏窗口也能靠扫描找回来
                self._hidden_pending.add(hwnd)
                self._try_adopt(hwnd, 0)
                continue
            if self._is_adoptable(hwnd):
                self._try_adopt(hwnd, 0)

    def _is_hidden_candidate(self, hwnd):
        """判断隐藏窗口是否是我们藏起来的资源管理器新窗口。"""
        if win32.is_window_visible(hwnd):
            return False
        if win32.get_class_name(hwnd) != "CabinetWClass":
            return False
        if win32.get_style(hwnd) & win32.WS_CHILD:
            return False
        if win32.get_owner(hwnd):
            return False
        return win32.is_explorer_process(win32.get_pid(hwnd))

    def _is_adoptable(self, hwnd):
        """判断窗口是否应该被接管。

        除了普通的文件夹窗口，上次异常退出留下的无边框窗口（样式里已经
        带着 ``WS_EX_TOOLWINDOW``）也要接管回来：状态文件里有它的原始
        样式，接管后停用插件才能真正还原。
        """
        if hwnd in self._originals:
            return (
                win32.is_window(hwnd)
                and win32.get_class_name(hwnd) == "CabinetWClass"
                and win32.is_explorer_process(win32.get_pid(hwnd)))
        return win32.is_candidate(hwnd)

    def _adopt(self, hwnd, new_window=False):
        """接管一个资源管理器窗口。

        Args:
            hwnd: 资源管理器窗口句柄。
            new_window: 是否是用户刚打开的新窗口。是的话切换后把焦点
                给标签，让 Win+E 这类操作感觉像打开了一个新标签。
        """
        snap = None
        created = None
        pending = None
        handoff = self._handoff.pop(hwnd, None)
        self._adopting = hwnd
        try:
            source = (
                handoff.snapshot if handoff is not None
                else win32.snapshot(hwnd))
            snap = self._with_original(hwnd, source)
            win32.make_borderless(snap)
            if handoff is not None and handoff.client_rect:
                # 隐藏前记录的客户区最准，隐藏后资源管理器可能不再布局
                rect = handoff.client_rect
            elif logic.is_parked(win32.get_window_rect(hwnd)):
                # 上次在隐藏阶段崩溃，窗口还停在屏幕外；SetWindowPos 现在是
                # 异步的，直接拿原始矩形，避免读到停靠坐标
                win32.set_window_pos(hwnd, snap.rect)
                rect = snap.rect
            else:
                rect = win32.get_visible_client_rect(hwnd) or snap.rect
            dpi = win32.get_dpi_for_window(hwnd)
            pending = self._pop_pending()
            frame = pending.frame if pending is not None else None
            if frame is None and self._should_merge():
                frame = self._merge_target()
            if frame is None:
                frame = TabsFrame(self, self._config)
                frame.show()
                frame.place_around(rect, dpi)
                self._frames.append(frame)
                created = frame
            frame.add_tab(
                hwnd, snap, focus=pending is not None or new_window)
            self._recent_frame = frame
            self._managed.add(hwnd)
            self._refresh_roots()
            self._save_state()
            self._log.info(f"已接管资源管理器窗口 {hwnd:#x}")
        except Exception as error:
            self._log.error(f"接管窗口 {hwnd:#x} 失败: {error}")
            if created is not None and not created.window_hwnds:
                created.close()
            if snap is not None:
                try:
                    win32.restore_window(snap)
                except Exception:
                    pass
        finally:
            self._adopting = None

    def _with_original(self, hwnd, snap):
        """修正「上次异常退出」时丢失的原始样式。

        如果磁盘上记录过这个窗口还是带标题栏的，而现在它已经是无边框，
        说明是上次没来得及还原；此时沿用磁盘上的原始样式，保证以后停用
        插件能真正把窗口还原回带标题栏的样子。

        Args:
            hwnd: 窗口句柄。
            snap: 刚刚抓取的当前状态。

        Returns:
            用于还原的 ``WindowSnapshot``。
        """
        original = self._originals.get(hwnd)
        if original is None:
            return snap
        if logic.is_parked(snap.rect):
            # 上次在隐藏阶段崩溃：当前 rect 是屏幕外的停靠坐标，
            # 用它还原会把窗口留在看不见的地方
            return win32.WindowSnapshot(
                hwnd=hwnd,
                style=original.style,
                exstyle=original.exstyle,
                owner=original.owner,
                rect=original.rect,
                was_zoomed=original.was_zoomed,
            )
        if not original.style & win32.WS_CAPTION:
            return snap
        if snap.style & win32.WS_CAPTION:
            return snap
        return win32.WindowSnapshot(
            hwnd=hwnd,
            style=original.style,
            exstyle=original.exstyle,
            owner=original.owner,
            rect=snap.rect,
            was_zoomed=snap.was_zoomed,
        )

    def _pop_pending(self):
        """取出一个未过期的建标签请求。"""
        now = time.monotonic()
        self._pending = [
            item for item in self._pending if item.deadline > now]
        for index, item in enumerate(self._pending):
            if item.frame in self._frames:
                return self._pending.pop(index)
        return None

    def _dispatch_shortcut(self, action):
        """从钩子线程把动作投递到 UI 线程。"""
        self._app.schedule_ui(
            lambda: self._handle_shortcut(action))

    def _handle_shortcut(self, action):
        """在 UI 线程执行标签页动作。"""
        frame = self._frame_for_foreground()
        if frame is None:
            return
        if action == "new_tab":
            frame.new_tab()
        elif action == "close_tab":
            frame.close_tab(frame.active_hwnd)
        elif action == "next_tab":
            frame.activate_relative(1)
        elif action == "prev_tab":
            frame.activate_relative(-1)
        elif action.startswith("select_"):
            token = action.split("_", 1)[1]
            frame.activate_nth(
                9 if token == "last" else int(token))

    def _is_our_foreground(self):
        """前台窗口是否属于本插件（在钩子线程调用）。"""
        foreground = win32.get_foreground_window()
        if not foreground:
            return False
        return win32.get_root(foreground) in self._owned_roots

    def _frame_for_foreground(self):
        """返回前台窗口所属的外框。"""
        foreground = win32.get_foreground_window()
        if not foreground:
            return None
        root = win32.get_root(foreground)
        for frame in self._frames:
            if int(frame.winId()) == root or root in frame.window_hwnds:
                return frame
        return None

    def _activate_managed(self, hwnd):
        """把已接管窗口所在的标签切到前面。

        浏览器「在文件夹中显示」之类的操作会复用已经存在的资源管理器
        窗口，而不是创建新窗口。窗口被挂成子窗口后，资源管理器对它的
        ``SetForegroundWindow`` 会失败，所以只能在焦点/选中项变化时
        主动切换标签并把外框提到前台。

        Args:
            hwnd: 收到事件的窗口，可能是资源管理器内部的子控件。
        """
        if not self._running or self._activating_managed:
            return
        if self._adopting is not None:
            # 接管过程中的焦点事件不能反过来再切标签
            return
        target = self._managed_ancestor(hwnd)
        if not target:
            return
        frame = self._frame_for_hwnd(target)
        if frame is None or frame.is_closing:
            return
        if (frame.active_hwnd == target
                and win32.get_foreground_window() == int(frame.winId())):
            # 用户本来就在这个标签上，避免每次点击文件都重复切换
            return
        self._activating_managed = True
        try:
            if frame.activate_tab(target):
                self._recent_frame = frame
        finally:
            self._activating_managed = False

    def _managed_ancestor(self, hwnd):
        """从任意子窗口向上找到本插件接管的资源管理器窗口。

        Args:
            hwnd: 事件对应的窗口句柄。

        Returns:
            最近的已接管窗口句柄；不属于本插件时返回 ``0``。
        """
        current = int(hwnd)
        for _ in range(32):
            if current in self._managed:
                return current
            parent = win32.get_parent(current)
            if not parent:
                break
            current = parent
        return 0

    def _frame_for_hwnd(self, hwnd):
        """返回承载指定资源管理器窗口的外框。"""
        for frame in self._frames:
            if hwnd in frame.window_hwnds:
                return frame
        return None

    def _refresh_roots(self):
        """刷新供钩子线程读取的窗口集合。"""
        roots = set()
        for frame in self._frames:
            if frame.isVisible():
                roots.add(int(frame.winId()))
                roots.update(frame.window_hwnds)
        self._owned_roots = roots

    def _check_clover(self):
        """运行中检测到 Clover 时自动停用，避免两个工具互相抢窗口。"""
        if win32.is_clover_running():
            self._log.warning(
                "检测到 Clover 启动，多标签插件自动停止以避免冲突")
            self.stop()
