"""资源管理器多标签插件入口。"""

from core.logger import get_logger
from plugins.base import Plugin


class ExplorerTabsPlugin(Plugin):
    """给 Windows 资源管理器窗口加上标签页。

    不注入 DLL：用自己的窗口当外框，把原生资源管理器窗口改成无边框
    后贴进内容区，因此功能区、地址栏和所有 Shell 扩展都保持原样。
    """

    name = "explorer_tabs"
    display_name = "资源管理器多标签"
    description = (
        "把资源管理器窗口变成多标签：Ctrl+T 新建、Ctrl+W 关闭、"
        "Ctrl+Tab 切换；不注入 DLL，停用插件会自动还原窗口。"
        "与 Clover 不能同时运行。")
    category = "系统工具"
    needs_admin = False
    default_config = {
        "enabled": True,
        "adopt_existing": True,
        "shortcuts": True,
        "middle_click_close": True,
        "group_mode": "merge",
        "theme": "auto",
    }

    def __init__(self):
        """初始化插件状态。"""
        super().__init__()
        self._log = get_logger()
        self._config = {}
        self._manager = None

    def on_load(self, config):
        """保存配置；插件停用时顺便修复上次异常退出的窗口。

        Args:
            config: 该插件合并后的配置字典。
        """
        self._config = config
        if not config.get("enabled"):
            from plugins.explorer_tabs.manager import restore_leftovers
            restore_leftovers(self._log)

    def on_start(self):
        """创建并启动标签页管理器。"""
        from plugins.explorer_tabs.manager import ExplorerTabsManager

        if self._manager is not None:
            if self._manager.is_running:
                return
            # 上次因 Clover/Windows 版本检查自动停过，重新创建管理器
            self._manager = None
        self._manager = ExplorerTabsManager(self.app, self._config)
        self._manager.start()

    def on_stop(self):
        """停止管理器并还原所有被接管的窗口。"""
        if self._manager is None:
            return
        try:
            self._manager.stop()
        except Exception as error:
            self._log.error(f"停止资源管理器多标签失败: {error}")
        finally:
            self._manager = None

    def get_menu_items(self):
        """本插件只用主托盘菜单的启停项。"""
        return []
