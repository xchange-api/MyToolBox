"""资源管理器多标签插件包。

``PLUGIN`` 采用按需导入：只引用 ``logic`` 做单元测试时不会拉起 Qt 和
Win32 依赖，插件管理器访问 ``PLUGIN`` 时才会真正导入插件类。
"""


def __getattr__(name):
    """按需返回插件类。

    Args:
        name: 模块属性名。

    Returns:
        ``PLUGIN`` 对应的插件类。

    Raises:
        AttributeError: 请求的不是 ``PLUGIN``。
    """
    if name == "PLUGIN":
        from plugins.explorer_tabs.plugin import ExplorerTabsPlugin
        return ExplorerTabsPlugin
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
