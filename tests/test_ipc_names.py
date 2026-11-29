# -*- coding: utf-8 -*-
"""IPC 管道/停止事件命名规则的单元测试。"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.ipc_server import make_pipe_name, make_stop_event_name


class IpcNameTest(unittest.TestCase):
    """Core 和 helper 必须拼出完全一致的名称。"""

    def test_pipe_name(self):
        """管道名包含插件名和 Core PID。"""
        self.assertEqual(
            make_pipe_name("sguard_limiter", 123),
            r"\\.\pipe\MyToolBox\sguard_limiter_123")

    def test_stop_event_name(self):
        """停止事件名只带一个命名空间分隔符。"""
        self.assertEqual(
            make_stop_event_name("sguard_limiter", 123),
            r"Local\MyToolBox_Stop_sguard_limiter_123")

    def test_stop_event_name_uses_current_pid(self):
        """不传 PID 时使用当前进程 PID。"""
        self.assertIn(str(os.getpid()), make_stop_event_name("demo"))


if __name__ == "__main__":
    unittest.main()
