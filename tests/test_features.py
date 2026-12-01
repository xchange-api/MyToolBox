"""构建功能清单测试（``build_features.json``）。"""

import json
import os
import tempfile
import unittest

from core import features


class FeaturesTest(unittest.TestCase):
    """构建时插件开关的读取与默认值。"""

    def test_missing_file_uses_defaults(self):
        """清单不存在时按默认值：sguard_limiter 关闭，其余开启。"""
        path = os.path.join(tempfile.gettempdir(), "no_such_features.json")
        flags = features.load_flags(path)
        self.assertTrue(flags["brightness_controller"])
        self.assertTrue(flags["explorer_tabs"])
        self.assertTrue(flags["input_state_notifier"])
        self.assertFalse(flags["sguard_limiter"])

    def test_file_overrides_and_keeps_defaults(self):
        """文件里的值优先，未出现的插件仍用默认开关。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "build_features.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(
                    {"plugins": {
                        "sguard_limiter": True,
                        "explorer_tabs": False,
                    }},
                    handle,
                )
            flags = features.load_flags(path)
            self.assertTrue(flags["sguard_limiter"])
            self.assertFalse(flags["explorer_tabs"])
            self.assertTrue(flags["brightness_controller"])

    def test_enabled_plugins_returns_only_enabled(self):
        """enabled_plugins 只返回标记为 true 的插件。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "build_features.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('{"plugins": {"sguard_limiter": false}}')
            enabled = features.enabled_plugins(path)
            self.assertNotIn("sguard_limiter", enabled)
            self.assertIn("explorer_tabs", enabled)

    def test_corrupt_file_falls_back_to_defaults(self):
        """JSON 损坏时不影响启动，回退到默认开关。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "build_features.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("not json")
            flags = features.load_flags(path)
            self.assertFalse(flags["sguard_limiter"])
            self.assertTrue(flags["explorer_tabs"])


if __name__ == "__main__":
    unittest.main()
