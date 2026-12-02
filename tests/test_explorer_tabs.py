"""资源管理器多标签插件的纯逻辑测试。

只覆盖不依赖 Qt 的部分：URL 解析、样式位运算、快捷键映射，
以及接管快照的序列化，不会创建窗口或改系统状态。
"""

import os
import tempfile
import unittest

from plugins.explorer_tabs import logic, state, win32


class DecodeLocationUrlTest(unittest.TestCase):
    """``LocationURL`` 到本地路径的转换。"""

    def test_drive_path(self):
        """普通盘符路径去掉开头的斜杠和末尾分隔符。"""
        self.assertEqual(
            logic.decode_location_url("file:///C:/Windows/"),
            "C:\\Windows")

    def test_drive_root(self):
        """盘符根目录保留反斜杠。"""
        self.assertEqual(
            logic.decode_location_url("file:///C:/"), "C:\\")

    def test_unc_path(self):
        """UNC 路径转成双反斜杠形式。"""
        self.assertEqual(
            logic.decode_location_url("file://server/share/folder"),
            "\\\\server\\share\\folder")

    def test_percent_encoded(self):
        """URL 编码的中文路径要还原。"""
        self.assertEqual(
            logic.decode_location_url(
                "file:///D:/%E4%B8%AD%E6%96%87/%E6%96%87%E4%BB%B6"),
            "D:\\中文\\文件")

    def test_virtual_location(self):
        """虚拟位置不返回路径。"""
        self.assertIsNone(
            logic.decode_location_url("shell:MyComputerFolder"))
        self.assertIsNone(logic.decode_location_url("https://example.com"))
        self.assertIsNone(logic.decode_location_url(""))


class StyleTest(unittest.TestCase):
    """无边框样式位运算。"""

    def test_borderless_style_strips_caption_and_frame(self):
        """标题栏、边框和最大化位被清掉，可见位保留。"""
        original = (
            logic.WS_CAPTION | logic.WS_THICKFRAME | logic.WS_SYSMENU
            | logic.WS_MINIMIZEBOX | logic.WS_MAXIMIZEBOX
            | logic.WS_MAXIMIZE | 0x10000000)
        result = logic.borderless_style(original)
        self.assertFalse(result & logic.WS_CAPTION)
        self.assertFalse(result & logic.WS_THICKFRAME)
        self.assertFalse(result & logic.WS_MAXIMIZE)
        self.assertTrue(result & 0x10000000)
        self.assertTrue(result & logic.WS_CLIPSIBLINGS)

    def test_borderless_exstyle_becomes_tool_window(self):
        """去掉任务栏按钮位，加上工具窗口位。"""
        result = logic.borderless_exstyle(logic.WS_EX_APPWINDOW)
        self.assertFalse(result & logic.WS_EX_APPWINDOW)
        self.assertTrue(result & logic.WS_EX_TOOLWINDOW)


class TitleBandTest(unittest.TestCase):
    """资源管理器自绘标题/工具栏行的高度。"""

    def test_combines_caption_frame_and_padding(self):
        """96 DPI 下标题 23 + 边框 4 + 内边距 4 = 31。"""
        self.assertEqual(logic.title_band(23, 4, 4), 31)

    def test_scales_with_dpi(self):
        """高 DPI 下三项一起变大。"""
        self.assertEqual(logic.title_band(34, 5, 6), 45)

    def test_never_returns_zero(self):
        """取不到度量时至少返回 1 像素。"""
        self.assertEqual(logic.title_band(0, 0, 0), 1)


class ClampRectTest(unittest.TestCase):
    """工作区限制。"""

    def test_rect_inside_work_area_is_unchanged(self):
        """完全在工作区内的矩形原样返回。"""
        self.assertEqual(
            logic.clamp_rect((100, 100, 400, 300), (0, 0, 1920, 1080)),
            (100, 100, 400, 300))

    def test_rect_is_moved_back_inside(self):
        """超出右下角的矩形被推回工作区。"""
        self.assertEqual(
            logic.clamp_rect((1800, 1000, 400, 300), (0, 0, 1920, 1080)),
            (1520, 780, 400, 300))

    def test_rect_larger_than_work_area_is_shrunk(self):
        """比工作区还大的矩形先缩小。"""
        self.assertEqual(
            logic.clamp_rect((0, 0, 3000, 2000), (0, 0, 1920, 1080)),
            (0, 0, 1920, 1080))


class RectMatchesTest(unittest.TestCase):
    """几何同步的 1px 容差。"""

    def test_exact_and_one_pixel_are_matched(self):
        """完全相同或只差 1px 都算对齐。"""
        self.assertTrue(logic.rect_matches((1, 2, 3, 4), (1, 2, 3, 4)))
        self.assertTrue(logic.rect_matches((1, 2, 3, 4), (2, 2, 3, 4)))

    def test_two_pixels_are_not_matched(self):
        """差 2px 就要重新摆放。"""
        self.assertFalse(logic.rect_matches((1, 2, 3, 4), (3, 2, 3, 4)))

    def test_missing_or_malformed_rect(self):
        """``None`` 或长度不一致时返回 False。"""
        self.assertFalse(logic.rect_matches(None, (1, 2, 3, 4)))
        self.assertFalse(logic.rect_matches((1, 2, 3), (1, 2, 3, 4)))


class IsParkedTest(unittest.TestCase):
    """识别被挪到屏幕外的窗口。"""

    def test_parked_coordinates(self):
        """左上角小于等于停靠坐标时视为已停靠。"""
        self.assertTrue(logic.is_parked((-32000, -32000, 800, 600)))
        self.assertTrue(
            logic.is_parked((logic.PARKED_COORDINATE, 100, 800, 600)))
        self.assertTrue(
            logic.is_parked((100, logic.PARKED_COORDINATE, 800, 600)))

    def test_normal_and_missing_rect(self):
        """正常位置、``None`` 和异常数据都不算停靠。"""
        self.assertFalse(logic.is_parked((100, 100, 800, 600)))
        self.assertFalse(logic.is_parked((-100, 100, 800, 600)))
        self.assertFalse(logic.is_parked(None))
        self.assertFalse(logic.is_parked((1, 2)))
        self.assertFalse(logic.is_parked(("x", 0, 1, 1)))


class ShortcutTest(unittest.TestCase):
    """快捷键映射。"""

    def test_new_and_close_tab(self):
        """Ctrl+T / Ctrl+W 对应新建和关闭。"""
        self.assertEqual(
            logic.map_shortcut(0x54, True, False, False), "new_tab")
        self.assertEqual(
            logic.map_shortcut(0x57, True, False, False), "close_tab")

    def test_tab_switch(self):
        """Ctrl+Tab 向后，Ctrl+Shift+Tab 向前。"""
        self.assertEqual(
            logic.map_shortcut(0x09, True, False, False), "next_tab")
        self.assertEqual(
            logic.map_shortcut(0x09, True, False, True), "prev_tab")

    def test_number_selection(self):
        """Ctrl+1..8 选中对应标签，Ctrl+9 选中最后一个。"""
        self.assertEqual(
            logic.map_shortcut(0x31, True, False, False), "select_1")
        self.assertEqual(
            logic.map_shortcut(0x38, True, False, False), "select_8")
        self.assertEqual(
            logic.map_shortcut(0x39, True, False, False), "select_last")

    def test_other_combinations_are_ignored(self):
        """没有 Ctrl、带 Alt 或无关按键一律放行。"""
        self.assertIsNone(logic.map_shortcut(0x54, False, False, False))
        self.assertIsNone(logic.map_shortcut(0x54, True, True, False))
        self.assertIsNone(logic.map_shortcut(0x41, True, False, False))


class SnapshotSerializationTest(unittest.TestCase):
    """接管快照的字典往返，用于崩溃后修复窗口。"""

    def _snapshot(self):
        return win32.WindowSnapshot(
            hwnd=0x1234, style=0x00CF0000, exstyle=0x00000100,
            owner=0, rect=(10, 20, 800, 600), was_zoomed=False)

    def test_roundtrip(self):
        """``to_dict`` 的结果能被 ``from_dict`` 原样还原。"""
        snap = self._snapshot()
        self.assertEqual(
            win32.WindowSnapshot.from_dict(snap.to_dict()), snap)

    def test_invalid_dict_returns_none(self):
        """字段缺失或长度不对时不抛异常，返回 ``None``。"""
        self.assertIsNone(win32.WindowSnapshot.from_dict({}))
        self.assertIsNone(win32.WindowSnapshot.from_dict({
            "hwnd": 1, "style": 1, "exstyle": 1, "rect": [1, 2],
        }))


class StateFileTest(unittest.TestCase):
    """状态文件的读写、损坏容错与清理。"""

    def test_missing_file_loads_empty(self):
        """文件不存在时返回空列表，不抛异常。"""
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(state.load(state.state_path(tmp)), [])

    def test_save_and_load_roundtrip(self):
        """写入后能按原样读回，清理后重新变为空。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = state.state_path(tmp)
            snap = win32.WindowSnapshot(
                hwnd=0x4321, style=0x00CF0000, exstyle=0,
                owner=0, rect=(1, 2, 300, 200), was_zoomed=True)
            self.assertTrue(state.save(path, [snap]))
            items = state.load(path)
            self.assertEqual(len(items), 1)
            self.assertEqual(
                win32.WindowSnapshot.from_dict(items[0]), snap)
            self.assertTrue(state.clear(path))
            self.assertEqual(state.load(path), [])

    def test_corrupt_file_loads_empty(self):
        """内容不是合法 JSON 时返回空列表。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = state.state_path(tmp)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("not json")
            self.assertEqual(state.load(path), [])

    def test_unwritable_path_returns_false(self):
        """目录不存在时保存失败但只返回 ``False``。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "missing", "state.json")
            self.assertFalse(state.save(path, []))


class ClassifyWinEventTest(unittest.TestCase):
    """窗口钩子事件分流，HIDE/REORDER 不能走 SHOW 逻辑。"""

    def test_focus_and_selection_activate(self):
        """焦点/选中项变化用来切换被外部复用的标签。"""
        for event in (logic.EVENT_OBJECT_FOCUS, logic.EVENT_OBJECT_SELECTION):
            self.assertEqual(
                logic.classify_win_event(event), logic.WIN_EVENT_ACTIVATE)

    def test_create_and_show(self):
        """创建和显示事件分别走接管和兜底隐藏。"""
        self.assertEqual(
            logic.classify_win_event(logic.EVENT_OBJECT_CREATE),
            logic.WIN_EVENT_CREATE)
        self.assertEqual(
            logic.classify_win_event(logic.EVENT_OBJECT_SHOW),
            logic.WIN_EVENT_SHOW)

    def test_hide_reorder_destroy_are_ignored(self):
        """HIDE/REORDER/DESTROY 在钩子区间内，但必须忽略。"""
        for event in (0x8001, 0x8003, 0x8004):
            self.assertEqual(
                logic.classify_win_event(event), logic.WIN_EVENT_IGNORE)


class FirstDisabledTest(unittest.TestCase):
    """判断 owner 是否被模态弹框禁用。"""

    def test_all_enabled_returns_zero(self):
        """全部启用说明只是非模态进度窗口。"""
        self.assertEqual(
            logic.first_disabled([1, 2], lambda hwnd: True), 0)

    def test_returns_first_disabled(self):
        """返回第一个被禁用的句柄。"""
        disabled = {2}
        self.assertEqual(
            logic.first_disabled([1, 2, 3], lambda h: h not in disabled), 2)

    def test_skips_missing_and_failing_windows(self):
        """0/None 和查询抛异常的句柄都跳过，不影响后面的判断。"""
        def enabled_of(hwnd):
            if hwnd == 1:
                raise OSError("窗口已销毁")
            return False
        self.assertEqual(logic.first_disabled([0, None, 1, 2], enabled_of), 2)

    def test_empty_list(self):
        """没有候选窗口时返回 0。"""
        self.assertEqual(logic.first_disabled([], lambda hwnd: False), 0)


class ProgressWindowTest(unittest.TestCase):
    """识别文件操作进度窗口（点击时提到外框前面）。"""

    def test_copy_progress_window(self):
        """复制的进度窗口没有 owner，靠类名识别。"""
        self.assertTrue(logic.is_progress_window(
            logic.PROGRESS_WINDOW_CLASS, 0, logic.WS_EX_NOACTIVATE,
            0, set()))

    def test_copy_progress_window_without_noactivate(self):
        """类名识别不依赖扩展样式，保持原行为。"""
        self.assertTrue(logic.is_progress_window(
            logic.PROGRESS_WINDOW_CLASS, 0, 0, 0, set()))

    def test_third_party_progress_window_owned_by_tab(self):
        """7-Zip 的移动进度窗口靠 owner 识别。"""
        self.assertTrue(logic.is_progress_window(
            "7zStatusWindow", 0, logic.WS_EX_NOACTIVATE, 0x1234, {0x1234}))

    def test_third_party_window_without_owned_owner(self):
        """owner 不是接管窗口时不动它。"""
        self.assertFalse(logic.is_progress_window(
            "7zStatusWindow", 0, logic.WS_EX_NOACTIVATE, 0x5678, {0x1234}))

    def test_normal_window_is_ignored(self):
        """没有 WS_EX_NOACTIVATE 的普通窗口交给系统自己抬升。"""
        self.assertFalse(logic.is_progress_window(
            "7zStatusWindow", 0, 0, 0x1234, {0x1234}))

    def test_child_window_is_ignored(self):
        """子窗口跟随父窗口，不需要单独处理。"""
        self.assertFalse(logic.is_progress_window(
            logic.PROGRESS_WINDOW_CLASS, logic.WS_CHILD,
            logic.WS_EX_NOACTIVATE, 0, set()))


if __name__ == "__main__":
    unittest.main()
