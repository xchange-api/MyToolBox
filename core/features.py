"""构建时启用的插件清单。

``build_features.json`` 决定打包时包含哪些插件；默认不包含
``sguard_limiter``。源码运行时读取同一份文件，文件缺失或格式错误时
回退到 ``DEFAULT_PLUGINS``。

打包流程（``build.ps1`` / ``MyToolBox.spec``）也读这份清单，只把启用
的插件模块写进 PyInstaller 的 hiddenimports，并把禁用的插件加入
excludes，避免它们进入最终 exe。
"""

import json
import os
import sys

# 构建默认值：除 sguard_limiter 外全部启用
DEFAULT_PLUGINS = {
    "brightness_controller": True,
    "explorer_tabs": True,
    "input_state_notifier": True,
    "sguard_limiter": False,
}


def _default_path():
    """返回 ``build_features.json`` 的默认位置。"""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        return os.path.join(base, "build_features.json")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "build_features.json")


def load_flags(path=None):
    """读取插件启用标记。

    Args:
        path: 清单路径；省略时使用打包目录/项目根目录下的
            ``build_features.json``。

    Returns:
        ``{插件名: bool}``；清单缺失或损坏时返回默认标记。
    """
    flags = dict(DEFAULT_PLUGINS)
    try:
        with open(path or _default_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return flags

    plugins = data.get("plugins") if isinstance(data, dict) else None
    if isinstance(plugins, dict):
        for name, enabled in plugins.items():
            flags[str(name)] = bool(enabled)
    return flags


def enabled_plugins(path=None):
    """返回构建时启用的插件名集合。"""
    return {name for name, enabled in load_flags(path).items() if enabled}
