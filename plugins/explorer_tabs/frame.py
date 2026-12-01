"""承载资源管理器窗口的标签页外框。"""

from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QMenu, QTabBar, QToolButton, QVBoxLayout, QWidget,
)

import plugins.explorer_tabs.logic as logic
import plugins.explorer_tabs.theme as theme
import plugins.explorer_tabs.win32 as win32


@dataclass
class TabInfo:
    """一个标签页对应的资源管理器窗口。"""

    hwnd: int
    snapshot: win32.WindowSnapshot
    title: str
    path: object = None


class ExplorerTabBar(QTabBar):
    """补充双击空白新建、中键关闭两个交互。"""

    empty_double_clicked = Signal()
    tab_middle_clicked = Signal(int)
    tab_left_clicked = Signal(int)

    def mouseDoubleClickEvent(self, event):
        """双击标签栏空白处时请求新建标签页。"""
        if (event.button() == Qt.MouseButton.LeftButton
                and self.tabAt(event.position().toPoint()) < 0):
            self.empty_double_clicked.emit()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event):
        """只把左键点击当作切换标签；右键只弹菜单，不切走当前标签。"""
        if event.button() == Qt.MouseButton.LeftButton:
            index = self.tabAt(event.position().toPoint())
            if index >= 0:
                self.tab_left_clicked.emit(index)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        """中键点击标签时请求关闭。"""
        if event.button() == Qt.MouseButton.MiddleButton:
            index = self.tabAt(event.position().toPoint())
            if index >= 0:
                self.tab_middle_clicked.emit(index)
                return
        super().mouseReleaseEvent(event)


class TabsFrame(QWidget):
    """一个资源管理器窗口外框，内部按标签切换多个原生窗口。"""

    TAB_ROW_HEIGHT = 34
    # 暂不显示的标签窗口挪到这个坐标（屏幕上不可见，但仍处于显示状态）
    PARKED_X = -32000
    PARKED_Y = -32000

    def __init__(self, manager, config):
        """构建标签栏与内容区。

        Args:
            manager: ``ExplorerTabsManager``，提供 Shell 查询与图标缓存。
            config: 插件配置字典。
        """
        super().__init__(None, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        # 接管已有窗口时外框不能抢焦点，否则启动瞬间会把前台窗口切走
        self.setAttribute(
            Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowTitle("资源管理器")
        self.setMinimumSize(640, 420)

        self._manager = manager
        self._config = config
        self._windows = {}
        self._active = 0
        self._detaching = False
        self._closing = False
        self._focusing_dialog = False

        self._build_ui()
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

    def _build_ui(self):
        """创建标签栏、新建按钮和内容占位区。"""
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        row = QWidget(self)
        row.setObjectName("tabBarRow")
        row.setFixedHeight(self.TAB_ROW_HEIGHT)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(6, 2, 6, 0)
        row_layout.setSpacing(2)

        self.tabbar = ExplorerTabBar(row)
        self.tabbar.setMovable(True)
        # 用自定义关闭按钮，才能控制它和标签右边的距离；内置按钮
        # 的位置由系统样式固定，QSS 的 margin 不生效。
        self.tabbar.setTabsClosable(False)
        self.tabbar.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabbar.setUsesScrollButtons(True)
        self.tabbar.setExpanding(False)
        self.tabbar.setDrawBase(False)
        self.tabbar.setDocumentMode(True)
        self.tabbar.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)

        self.new_button = QToolButton(row)
        self.new_button.setObjectName("newTabButton")
        self.new_button.setText("+")
        self.new_button.setToolTip("新建标签页 (Ctrl+T)")
        self.new_button.setAutoRaise(True)
        self.new_button.setFixedSize(26, 26)

        row_layout.addWidget(self.tabbar, 1)
        row_layout.addWidget(self.new_button)

        self.content = QWidget(self)
        self.content.setObjectName("content")
        self.content.setAttribute(
            Qt.WidgetAttribute.WA_NativeWindow, True)
        self.content.setAutoFillBackground(True)

        root.addWidget(row)
        root.addWidget(self.content, 1)
        self.setStyleSheet(
            theme.stylesheet(self._config.get("theme", "auto")))
        # 系统字体放大后标签会变高；行高写死 38 会把标签底部裁掉，所以
        # 按标签栏实际需要的高度撑开，并把结果留给 place_around 用。
        # 空标签栏的 sizeHint 高度是 0，临时加一个空标签量出带样式和
        # 当前字体的真实标签高度，再移除。
        self.tabbar.ensurePolished()
        self.tabbar.addTab("")
        row_height = max(
            self.TAB_ROW_HEIGHT,
            self.tabbar.sizeHint().height()
            + row_layout.contentsMargins().top())
        self.tabbar.removeTab(0)
        row.setFixedHeight(row_height)
        self._row_height = row_height

        self.tabbar.tab_left_clicked.connect(self._on_tab_clicked)
        self.tabbar.tabCloseRequested.connect(self._on_close_requested)
        self.tabbar.empty_double_clicked.connect(
            lambda: self.new_tab())
        self.tabbar.tab_middle_clicked.connect(self._on_middle_clicked)
        self.tabbar.customContextMenuRequested.connect(
            self._on_context_menu)
        self.new_button.clicked.connect(lambda: self.new_tab())

    @property
    def active_hwnd(self):
        """当前标签页的窗口句柄。"""
        return self._active

    @property
    def active_path(self):
        """当前标签页的本地路径。"""
        info = self._windows.get(self._active)
        return info.path if info else None

    @property
    def window_hwnds(self):
        """本外框管理的所有窗口句柄。"""
        return set(self._windows)

    @property
    def is_closing(self):
        """外框是否正在关闭。"""
        return self._closing

    def snapshot_map(self):
        """返回本外框所有窗口的接管快照 ``{hwnd: snapshot}``。"""
        return {
            hwnd: info.snapshot for hwnd, info in self._windows.items()
        }

    def take_tab(self, hwnd):
        """从本外框摘下一个标签，但不关闭对应窗口。

        用于「在新窗口中打开」：窗口原样保留，只是换成独立外框承载。

        Args:
            hwnd: 要摘下的窗口句柄。

        Returns:
            被摘下的 ``TabInfo``；句柄不属于本外框时返回 ``None``。
        """
        info = self._windows.pop(hwnd, None)
        if info is None:
            return None
        # 先摘成顶层窗口，否则外框关闭时会连同子窗口一起销毁
        win32.detach_child(hwnd)
        index = self._index_of(hwnd)
        if index >= 0:
            self.tabbar.removeTab(index)
        if not self._windows:
            self.close()
            return info
        if hwnd == self._active:
            self._active = 0
            new_index = min(max(index, 0), self.tabbar.count() - 1)
            new_hwnd = self._hwnd_at(new_index)
            if new_hwnd:
                self._activate(new_hwnd)
        self._update_frame_title()
        return info

    def place_around(self, rect, dpi, offset=(0, 0)):
        """把外框套在资源管理器窗口外面。

        Args:
            rect: 资源管理器窗口的屏幕矩形。
            dpi: 该窗口所在显示器的 DPI。
            offset: 外框位置的额外偏移，用于拆分标签时与原来的外框错开。
        """
        hwnd = int(self.winId())
        scale = dpi / 96.0
        tab_height = int(round(self._row_height * scale))
        client = (
            rect[0], rect[1] - tab_height,
            rect[2], rect[3] + tab_height,
        )
        outer = win32.adjust_client_rect(
            client, win32.get_style(hwnd), win32.get_exstyle(hwnd), dpi)
        outer = (
            outer[0] + offset[0], outer[1] + offset[1],
            outer[2], outer[3],
        )
        outer = logic.clamp_rect(
            outer, win32.get_work_area_for_rect(outer))
        win32.set_window_pos(hwnd, outer)

    def add_tab(self, hwnd, snapshot, activate=True, focus=True):
        """把一个已接管的资源管理器窗口加为标签页。

        Args:
            hwnd: 资源管理器窗口句柄。
            snapshot: 接管前的 ``WindowSnapshot``。
            activate: 是否立刻切换到这个标签。
            focus: 切换后是否把焦点给资源管理器窗口。批量接管已有窗口
                时传 ``False``，避免启动瞬间抢走前台焦点。
        """
        title = win32.get_window_text(hwnd) or "资源管理器"
        path = self._manager.shell.location_path(hwnd)
        # 先挂进内容区；失败时直接抛出，避免留下指向顶层窗口的僵尸标签
        win32.embed_child(hwnd, int(self.content.winId()))
        self._windows[hwnd] = TabInfo(
            hwnd=hwnd, snapshot=snapshot, title=title, path=path)
        index = self.tabbar.addTab(title)
        self.tabbar.setTabData(index, hwnd)
        self.tabbar.setTabToolTip(index, path or title)
        close_button = QToolButton(self.tabbar)
        close_button.setObjectName("tabCloseButton")
        close_button.setText("×")
        close_button.setAutoRaise(True)
        close_button.setFixedSize(18, 18)
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.setToolTip("关闭标签页")
        close_button.clicked.connect(
            lambda _checked=False, value=hwnd: self.close_tab(value))
        self.tabbar.setTabButton(
            index, QTabBar.ButtonPosition.RightSide, close_button)
        if activate or not self._active:
            self._activate(hwnd, focus=focus)

    def new_tab(self):
        """请求在当前位置新建标签页。"""
        self._manager.request_new_tab(self)

    def close_tab(self, hwnd):
        """关闭指定标签页。"""
        if hwnd not in self._windows:
            return
        index = self._index_of(hwnd)
        next_hwnd = 0
        if hwnd == self._active and len(self._windows) > 1:
            next_hwnd = self._hwnd_at(
                (index + 1) % self.tabbar.count())
        if next_hwnd:
            self._activate(next_hwnd)
        else:
            self._park(hwnd)
        self._remove_tab(hwnd)
        if win32.is_window(hwnd):
            win32.post_close(hwnd)

    def activate_relative(self, delta):
        """相对当前标签切换，``delta`` 为 +1/-1。"""
        count = self.tabbar.count()
        if count < 2:
            return
        index = self._index_of(self._active)
        if index < 0:
            return
        hwnd = self._hwnd_at((index + delta) % count)
        if hwnd:
            self._activate(hwnd)

    def activate_nth(self, number):
        """激活第 ``number`` 个标签；9 表示最后一个。"""
        count = self.tabbar.count()
        if count == 0:
            return
        index = count - 1 if number >= 9 else number - 1
        if 0 <= index < count:
            hwnd = self._hwnd_at(index)
            if hwnd:
                self._activate(hwnd)

    def detach_all(self):
        """还原所有窗口并关闭外框（停用插件时调用）。

        逐个窗口隔离：一个窗口还原失败不能让其余窗口也留在无边框状态。
        """
        self._detaching = True
        self._timer.stop()
        try:
            base = self._content_rect()
            work = (
                win32.get_work_area_for_rect(base) if base
                else win32.get_work_area(int(self.winId())))
            items = sorted(
                self._windows.items(),
                key=lambda item: item[0] != self._active)
            for offset, (hwnd, info) in enumerate(items):
                if not win32.is_window(hwnd):
                    continue
                try:
                    if base is None:
                        rect = info.snapshot.rect
                    else:
                        rect = logic.clamp_rect(
                            (base[0] + offset * 28, base[1] + offset * 28,
                             base[2], base[3]), work)
                    win32.restore_window(info.snapshot, rect)
                except Exception as error:
                    self._manager.log.error(
                        f"还原窗口 {hwnd:#x} 失败: {error}")
        finally:
            self._windows.clear()
            self.close()

    def _activate(self, hwnd, focus=True):
        """切换当前标签，并显示对应的原生窗口。"""
        info = self._windows.get(hwnd)
        if info is None:
            return
        if hwnd != self._active:
            old = self._windows.get(self._active)
            if old and win32.is_window(old.hwnd):
                self._park(old.hwnd)
            self._active = hwnd
        index = self._index_of(hwnd)
        if index >= 0 and self.tabbar.currentIndex() != index:
            self.tabbar.setCurrentIndex(index)
        # 几何按「无标题栏」计算；窗口如果被资源管理器重新加回标题栏，
        # 内容会整体下移一个标题行，看起来和地址栏重叠。
        self._ensure_borderless(hwnd)
        self._sync_geometry(raise_top=True)
        if focus:
            if win32.is_window_enabled(hwnd):
                win32.focus_child(hwnd)
                self._manager.touch_frame(self)
            else:
                # 标签被模态弹框禁用了，焦点应该留在弹框上
                self._focus_owned_dialog()
        self._keep_owned_dialogs_above()
        self._update_frame_title()

    @staticmethod
    def _ensure_borderless(hwnd):
        """确保窗口没有标题栏，几何计算才能按无边框进行。"""
        if not win32.is_window(hwnd):
            return
        if not win32.get_style(hwnd) & win32.WS_CAPTION:
            return
        try:
            win32.apply_borderless_style(hwnd)
        except Exception:
            pass

    def _park(self, hwnd):
        """把暂时不显示的标签窗口移到内容区之外。

        子窗口超出父窗口客户区的部分会被系统裁掉，所以只要把它挪到内容区
        上方很远的位置即可；不要用 ``SW_HIDE``（会让功能区停止绘制）。

        Args:
            hwnd: 要挪走的资源管理器窗口。
        """
        size = win32.get_client_rect(hwnd) or (800, 600)
        win32.move_child(hwnd, (0, self.PARKED_Y, size[0], size[1]))

    def _sync_geometry(self, raise_top=False):
        """让当前标签的窗口贴住内容区，并让标题行露出内容区之外。"""
        if not self.isVisible() or self.isMinimized():
            return
        info = self._windows.get(self._active)
        if info is None or not win32.is_window(info.hwnd):
            return
        content = int(self.content.winId())
        client = win32.get_client_rect(content)
        origin = win32.get_client_screen_rect(content)
        if not client or not origin:
            return
        title = win32.caption_height(win32.get_dpi_for_window(content))
        expected = (
            origin[0], origin[1] - title,
            client[0], client[1] + title,
        )
        if raise_top:
            win32.raise_window(int(self.winId()))
            self._keep_owned_dialogs_above()
        if not logic.rect_matches(
                win32.get_window_rect(info.hwnd), expected):
            win32.move_child(
                info.hwnd, (0, -title, client[0], client[1] + title))

    def _content_rect(self):
        """返回内容区在屏幕上的矩形（物理像素）。"""
        rect = win32.get_window_rect(int(self.content.winId()))
        if not rect or rect[2] <= 1 or rect[3] <= 1:
            return None
        return rect

    def _owned_dialogs(self):
        """返回 owner 是本外框（或它的标签窗口）的可见资源管理器窗口。

        资源管理器弹模态框时会拿标签窗口当 owner；窗口被 ``SetParent``
        成子窗口后，Windows 会把 owner 解析成顶层外框，所以这里两个
        owner 都要检查。
        """
        frame = int(self.winId())
        own_pid = win32.get_pid(frame)
        owners = set(self._windows)
        owners.add(frame)
        dialogs = []
        for hwnd in win32.enum_windows():
            if hwnd in owners:
                continue
            try:
                if win32.get_owner(hwnd) not in owners:
                    continue
                if not win32.is_window_visible(hwnd):
                    continue
                if win32.is_iconic(hwnd) or win32.is_cloaked(hwnd):
                    continue
                if win32.get_pid(hwnd) == own_pid:
                    # 排除本进程自己的 Qt 菜单/弹窗
                    continue
            except Exception:
                continue
            dialogs.append(hwnd)
        return dialogs

    def _progress_windows(self):
        """返回资源管理器的文件操作进度窗口。

        这类窗口（``OperationStatusWindow``）通常没有 owner，也不会在
        点击时激活；外框一旦被抬到前面就会把它盖住，而且它自己没法再
        抢回层级。把它和自有弹框一起放在外框上面。
        """
        own_pid = win32.get_pid(int(self.winId()))
        result = []
        for hwnd in win32.enum_windows():
            try:
                if win32.get_class_name(hwnd) != "OperationStatusWindow":
                    continue
                if win32.get_pid(hwnd) == own_pid:
                    continue
                if not win32.is_window_visible(hwnd):
                    continue
                if win32.is_iconic(hwnd) or win32.is_cloaked(hwnd):
                    continue
            except Exception:
                continue
            result.append(hwnd)
        return result

    def _keep_progress_above(self):
        """外框盖住进度窗口时，把它压回进度窗口下面。

        只在「外框确实在进度窗口上面」时调整，避免把外框从下层拉上来
        或每 400ms 重复改 z-order。
        """
        frame = int(self.winId())
        progress = self._progress_windows()
        if not progress:
            return
        order = []
        hwnd = win32.user32.GetTopWindow(None)
        while hwnd:
            order.append(int(hwnd))
            hwnd = win32.user32.GetWindow(hwnd, 2)  # GW_HWNDNEXT
        try:
            frame_index = order.index(frame)
        except ValueError:
            return
        for target in progress:
            try:
                index = order.index(target)
            except ValueError:
                continue
            if frame_index < index:
                win32.place_below(frame, target)
                return

    def _keep_owned_dialogs_above(self):
        """把资源管理器弹框/进度窗口重新放回外框上方。

        外框被抬到最前后，资源管理器的弹框会藏到外框后面；而此时标签
        窗口已经被模态框禁用，看起来就像整个标签组卡死。文件复制进度
        窗口没有 owner、也不能通过点击激活，同样需要主动压回外框上面。
        """
        frame = int(self.winId())
        for dialog in self._owned_dialogs() + self._progress_windows():
            win32.place_below(frame, dialog)

    def _focus_owned_dialog(self):
        """把键盘焦点交给外框拥有的、最上层的可见弹框。"""
        if self._focusing_dialog:
            return
        dialogs = self._owned_dialogs()
        if not dialogs:
            return
        self._focusing_dialog = True
        try:
            win32.set_foreground(dialogs[0])
        finally:
            self._focusing_dialog = False

    def _on_tick(self):
        """定时同步标题、路径与几何位置。"""
        if self._detaching:
            return
        for hwnd in list(self._windows):
            if not win32.is_window(hwnd):
                self._remove_tab(hwnd)
        if not self._windows:
            return

        info = self._windows.get(self._active)
        if info is not None:
            title = win32.get_window_text(info.hwnd)
            if title and title != info.title:
                info.title = title
                index = self._index_of(info.hwnd)
                if index >= 0:
                    self.tabbar.setTabText(index, title)
                self._update_frame_title()

        info = self._windows.get(self._active)
        if info is not None:
            # 每次 tick 都检查一次标题栏样式：读取样式很便宜，但一旦窗口
            # 被加回 WS_CAPTION，几何就会整体错位一个标题行。
            self._ensure_borderless(info.hwnd)
        if win32.get_foreground_window() == int(self.winId()):
            self._manager.touch_frame(self)
            # 文件复制进度窗口没有 owner、点击也不会激活；外框在前台时
            # 定期检查它是否被外框盖住，盖住就压回外框上面
            self._keep_progress_above()
        self._sync_geometry()

    def _update_frame_title(self):
        """用当前标签的标题更新外框标题和图标。"""
        info = self._windows.get(self._active)
        if info is None:
            return
        self.setWindowTitle(f"{info.title} - MyToolBox")
        icon = self._manager.icon_for(info.path)
        if not icon.isNull():
            self.setWindowIcon(icon)

    def _remove_tab(self, hwnd):
        """从标签栏移除窗口，必要时关闭外框。"""
        self._windows.pop(hwnd, None)
        self._manager.on_tab_closed(hwnd)
        index = self._index_of(hwnd)
        if index >= 0:
            self.tabbar.removeTab(index)
        if not self._windows:
            self.close()
            return
        if hwnd == self._active:
            new_index = min(max(index, 0), self.tabbar.count() - 1)
            self._active = 0
            new_hwnd = self._hwnd_at(new_index)
            if new_hwnd:
                self._activate(new_hwnd)
        self._update_frame_title()

    def _on_tab_clicked(self, index):
        """用户点击标签时切换。"""
        hwnd = self._hwnd_at(index)
        if hwnd:
            self._activate(hwnd)

    def _on_close_requested(self, index):
        """点击标签关闭按钮。"""
        hwnd = self._hwnd_at(index)
        if hwnd:
            self.close_tab(hwnd)

    def _on_middle_clicked(self, index):
        """中键关闭标签（可配置）。"""
        if not self._config.get("middle_click_close", True):
            return
        hwnd = self._hwnd_at(index)
        if hwnd:
            self.close_tab(hwnd)

    def _on_context_menu(self, pos):
        """标签栏右键菜单。"""
        index = self.tabbar.tabAt(pos)
        menu = QMenu(self)
        new_action = menu.addAction("新建标签页")
        new_action.triggered.connect(lambda: self.new_tab())
        if index >= 0:
            close_action = menu.addAction("关闭标签页")
            close_action.triggered.connect(
                lambda: self._on_close_requested(index))
            others_action = menu.addAction("关闭其他标签页")
            others_action.triggered.connect(
                lambda: self._close_others(index))
            if self.tabbar.count() > 1:
                menu.addSeparator()
                detach_action = menu.addAction("在新窗口中打开")
                detach_action.triggered.connect(
                    lambda: self._detach(index))
        menu.exec(self.tabbar.mapToGlobal(pos))

    def _detach(self, index):
        """把指定标签拆成独立的标签组。"""
        hwnd = self._hwnd_at(index)
        if hwnd:
            self._manager.detach_tab(self, hwnd)

    def _close_others(self, index):
        """关闭除指定标签外的其他标签。"""
        keep = self._hwnd_at(index)
        if not keep:
            return
        for hwnd in list(self._windows):
            if hwnd != keep:
                self.close_tab(hwnd)

    def _index_of(self, hwnd):
        """返回窗口句柄对应的标签下标。"""
        for index in range(self.tabbar.count()):
            if self._hwnd_at(index) == hwnd:
                return index
        return -1

    def _hwnd_at(self, index):
        """返回指定下标的窗口句柄。"""
        if index < 0 or index >= self.tabbar.count():
            return 0
        try:
            return int(self.tabbar.tabData(index))
        except (TypeError, ValueError):
            return 0

    def showEvent(self, event):
        """显示后立即对齐窗口。"""
        super().showEvent(event)
        self._sync_geometry(raise_top=True)

    def moveEvent(self, event):
        """拖动外框时同步移动内容窗口。"""
        super().moveEvent(event)
        self._sync_geometry()

    def resizeEvent(self, event):
        """调整外框大小时同步内容窗口。"""
        super().resizeEvent(event)
        self._sync_geometry()

    def changeEvent(self, event):
        """处理激活、最小化与还原。"""
        if event.type() == QEvent.Type.WindowStateChange:
            info = self._windows.get(self._active)
            if info is not None and win32.is_window(info.hwnd):
                if self.isMinimized():
                    # 子窗口会随父窗口一起被裁掉/隐藏，不需要额外处理
                    pass
                else:
                    self._sync_geometry(raise_top=True)
        elif event.type() == QEvent.Type.ActivationChange:
            if self.isActiveWindow():
                self._manager.touch_frame(self)
                self._sync_geometry(raise_top=True)
                info = self._windows.get(self._active)
                if info is not None and not win32.is_window_enabled(info.hwnd):
                    self._focus_owned_dialog()
        super().changeEvent(event)

    def closeEvent(self, event):
        """关闭外框时一并关闭所有标签窗口。"""
        self._closing = True
        self._timer.stop()
        hwnds = set(self._windows)
        if not self._detaching:
            for hwnd in hwnds:
                if win32.is_window(hwnd):
                    win32.post_close(hwnd)
        self._windows.clear()
        self._manager.on_frame_closed(self, hwnds)
        event.accept()
