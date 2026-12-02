"""与平台无关的纯逻辑，便于单元测试。

这里只放窗口样式位运算、Shell URL 解析和快捷键映射，不导入 Qt
或 Win32，测试可以直接引用。
"""

WS_CHILD = 0x40000000
WS_CLIPSIBLINGS = 0x04000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_MAXIMIZE = 0x01000000

WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_NOACTIVATE = 0x08000000

# 复制的进度窗口类名；移动/解压类操作可能由别的程序自己画窗口
PROGRESS_WINDOW_CLASS = "OperationStatusWindow"

# 窗口钩子事件号。``SetWinEventHook`` 的区间是闭区间，把 FOCUS/SELECTION
# 纳入后 HIDE/REORDER/DESTROY 也会一起送进来，必须显式分流。
EVENT_OBJECT_CREATE = 0x8000
EVENT_OBJECT_SHOW = 0x8002
EVENT_OBJECT_FOCUS = 0x8005
EVENT_OBJECT_SELECTION = 0x8006

WIN_EVENT_ACTIVATE = "activate"
WIN_EVENT_CREATE = "create"
WIN_EVENT_SHOW = "show"
WIN_EVENT_IGNORE = "ignore"

VK_TAB = 0x09
VK_T = 0x54
VK_W = 0x57

# 接管资源管理器窗口时需要去掉的非客户区样式
_BORDERLESS_DROP = (
    WS_CAPTION | WS_THICKFRAME | WS_SYSMENU
    | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_MAXIMIZE
)


def borderless_style(style):
    """返回去掉标题栏/边框后的窗口样式。

    Args:
        style: 原始 ``GWL_STYLE`` 值。

    Returns:
        新的样式值：去掉标题栏、边框和最大化相关位，补上
        ``WS_CLIPSIBLINGS``，其余位保持不变。
    """
    return (style & ~_BORDERLESS_DROP) | WS_CLIPSIBLINGS


def borderless_exstyle(exstyle):
    """返回适合做标签页内容的扩展样式。

    去掉任务栏按钮（``WS_EX_APPWINDOW``）并加上工具窗口位，避免被
    接管后的资源管理器窗口在 Alt+Tab 和任务栏里重复出现。

    Args:
        exstyle: 原始 ``GWL_EXSTYLE`` 值。

    Returns:
        新的扩展样式值。
    """
    return (exstyle & ~WS_EX_APPWINDOW) | WS_EX_TOOLWINDOW


def decode_location_url(url):
    """把 Shell 的 ``LocationURL`` 转成本地文件系统路径。

    只处理 ``file:`` 协议；``shell:``、``http:`` 等虚拟位置返回
    ``None``，调用方可以退回窗口标题。

    Args:
        url: 形如 ``file:///C:/Windows/`` 的 URL。

    Returns:
        本地路径（如 ``C:\\Windows``）；无法转换时返回 ``None``。
    """
    if not url:
        return None
    try:
        from urllib.parse import unquote, urlparse
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme.lower() != "file":
        return None

    path = unquote(parsed.path or "")
    if parsed.netloc:
        path = f"//{parsed.netloc}{path}"
    if len(path) > 2 and path[0] == "/" and path[2] == ":":
        path = path[1:]
    path = path.replace("/", "\\")
    if len(path) > 3:
        path = path.rstrip("\\")
    return path or None


def title_band(caption, frame, padded):
    """组合出资源管理器自绘标题/工具栏行的高度。

    去掉标题栏后，资源管理器会把「快速访问工具栏 + 窗口标题」画在客户区
    顶部，高度等于原来的非客户区上边距：标题高度 + 可调边框 + 内边距。
    只取 ``SM_CYCAPTION`` 会少算边框，残留一条几像素高的横条。

    Args:
        caption: ``SM_CYCAPTION``。
        frame: ``SM_CYSIZEFRAME``。
        padded: ``SM_CXPADDEDBORDER``。

    Returns:
        至少 1 像素的行高。
    """
    return max(1, int(caption) + int(frame) + int(padded))


def rect_matches(actual, expected, tolerance=1):
    """判断两个矩形是否在容差内相同。

    几何同步时用 1px 容差，避免 DPI 取整导致每 400ms 反复
    ``SetWindowPos``。

    Args:
        actual: 实际矩形 ``(x, y, width, height)``，可能为 ``None``。
        expected: 期望矩形。
        tolerance: 允许的单边误差（像素）。

    Returns:
        两个矩形都存在、长度一致且每个分量差值不超过 ``tolerance``。
    """
    if actual is None or expected is None:
        return False
    try:
        if len(actual) != len(expected):
            return False
        return all(
            abs(int(a) - int(b)) <= tolerance
            for a, b in zip(actual, expected))
    except (TypeError, ValueError):
        return False


# 暂时不显示的窗口会被挪到这个坐标（屏幕上不可见）
PARKED_COORDINATE = -30000


def is_parked(rect):
    """判断窗口矩形是否被挪到了屏幕外的停靠位置。

    隐藏待接管窗口、以及停放非活动标签时都会把窗口移到 -32000 附近。
    恢复时如果看到这个坐标，说明当前 rect 不是用户实际看到的位置，
    应该改用接管快照里记录的位置。

    Args:
        rect: ``(x, y, width, height)``，可能为 ``None``。

    Returns:
        左上角任一坐标小于等于 ``PARKED_COORDINATE`` 时返回 ``True``。
    """
    if not rect:
        return False
    try:
        return (int(rect[0]) <= PARKED_COORDINATE
                or int(rect[1]) <= PARKED_COORDINATE)
    except (TypeError, ValueError, IndexError):
        return False


def classify_win_event(event):
    """把窗口钩子事件分成需要处理的三类，其余一律忽略。

    ``SetWinEventHook`` 的区间是闭区间，把 FOCUS/SELECTION 纳入后，
    HIDE/REORDER/DESTROY 也会一起送进来。它们不能走 SHOW 的兜底逻辑，
    否则会把已经显示或正在销毁的窗口重新隐藏。

    Args:
        event: ``WinEventProc`` 收到的事件号。

    Returns:
        ``WIN_EVENT_ACTIVATE`` / ``WIN_EVENT_CREATE`` /
        ``WIN_EVENT_SHOW`` / ``WIN_EVENT_IGNORE`` 之一。
    """
    if event in (EVENT_OBJECT_FOCUS, EVENT_OBJECT_SELECTION):
        return WIN_EVENT_ACTIVATE
    if event == EVENT_OBJECT_CREATE:
        return WIN_EVENT_CREATE
    if event == EVENT_OBJECT_SHOW:
        return WIN_EVENT_SHOW
    return WIN_EVENT_IGNORE


def first_disabled(windows, enabled_of):
    """返回候选窗口里第一个处于禁用状态的句柄。

    资源管理器弹出真正的模态对话框时，会把它的 owner 窗口（标签窗口）
    禁用掉；而 7-Zip 这类程序在解压后移动文件时弹出的进度窗口虽然也拿
    资源管理器窗口当 owner，却不会禁用 owner。用这个差别把「真模态
    弹框」和「非模态进度窗口」区分开。

    Args:
        windows: 候选窗口句柄序列，0 或 ``None`` 会被跳过。
        enabled_of: 接收句柄、返回 ``bool`` 启用状态的回调。

    Returns:
        第一个被禁用的句柄；全部启用或都取不到状态时返回 ``0``。
    """
    for hwnd in windows:
        if not hwnd:
            continue
        try:
            if not enabled_of(hwnd):
                return int(hwnd)
        except Exception:
            continue
    return 0


def is_progress_window(class_name, style, exstyle, owner, owned_roots):
    """判断窗口是否是文件操作的进度窗口，点击时需要临时提到外框前面。

    分两类：

    - 复制的进度窗口 ``OperationStatusWindow``：没有 owner，带
      ``WS_EX_NOACTIVATE``，点击不会激活也不会自己抬升；
    - 其他程序（例如 7-Zip 解压后移动文件）自己画的进度窗口：同样带
      ``WS_EX_NOACTIVATE``，owner 是本次操作发起处的资源管理器窗口。

    第一类沿用原来的类名判断，不看 owner；第二类要求 owner 属于本插件
    接管的窗口，避免误抬别的程序的浮层。

    Args:
        class_name: 窗口类名。
        style: ``GWL_STYLE``。
        exstyle: ``GWL_EXSTYLE``。
        owner: owner 窗口句柄，没有 owner 时为 0。
        owned_roots: 本插件接管的外框与标签窗口句柄集合。

    Returns:
        是进度窗口时返回 ``True``。
    """
    if style & WS_CHILD:
        return False
    if class_name == PROGRESS_WINDOW_CLASS:
        return True
    if not exstyle & WS_EX_NOACTIVATE:
        return False
    return bool(owner) and owner in owned_roots


def clamp_rect(rect, work_area):
    """把矩形限制在可用工作区内。

    Args:
        rect: ``(x, y, width, height)``，物理像素。
        work_area: ``(left, top, right, bottom)``，物理像素。

    Returns:
        调整后的 ``(x, y, width, height)``；矩形比工作区大时先缩小。
    """
    x, y, width, height = rect
    left, top, right, bottom = work_area
    max_w, max_h = right - left, bottom - top
    width = max(1, min(width, max_w))
    height = max(1, min(height, max_h))
    x = max(left, min(x, right - width))
    y = max(top, min(y, bottom - height))
    return x, y, width, height


def map_shortcut(vk, ctrl, alt, shift):
    """把按键组合映射成标签页动作。

    仅识别带 Ctrl、不带 Alt 的组合，避免影响资源管理器自身的快捷键。

    Args:
        vk: 虚拟键码。
        ctrl: Ctrl 是否按下。
        alt: Alt 是否按下。
        shift: Shift 是否按下。

    Returns:
        动作名（``new_tab`` / ``close_tab`` / ``next_tab`` /
        ``prev_tab`` / ``select_1`` ... / ``select_last``），不匹配时
        返回 ``None``。
    """
    if not ctrl or alt:
        return None
    if vk == VK_T and not shift:
        return "new_tab"
    if vk == VK_W and not shift:
        return "close_tab"
    if vk == VK_TAB:
        return "prev_tab" if shift else "next_tab"
    if 0x31 <= vk <= 0x38 and not shift:
        return f"select_{vk - 0x30}"
    if vk == 0x39 and not shift:
        return "select_last"
    return None
