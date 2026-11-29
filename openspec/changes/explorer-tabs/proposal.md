## Why

Windows 10 的资源管理器没有原生标签页，同时开几个文件夹就会在任务栏和 Alt+Tab 里堆一片窗口。现有的 Clover 靠注入 DLL 实现，已经停止维护，存在兼容性、稳定性和安全软件误报风险；一旦它和系统更新打架，用户很难自行排查。

MyToolBox 需要一个"不注入、可随时还原"的多标签能力：把原生资源管理器窗口原样嵌进自己的标签外框，功能区、地址栏、视图设置和所有 Shell 扩展都保持不变。

## What Changes

- 新增 `explorer_tabs` 插件：自建 Qt 标签外框，把原生 `CabinetWClass` 窗口去掉标题栏后用 `SetParent` 挂进内容区（子窗口超出父窗口客户区的部分被系统裁掉）
- 每个标签仍然是一个独立的 `explorer.exe` 窗口，不使用 reparent、不注入 DLL
- 标签操作：`Ctrl+T` 新建、`Ctrl+W` 关闭、`Ctrl+Tab` / `Ctrl+Shift+Tab` 循环、`Ctrl+1..8` 定位、`Ctrl+9` 最后一个；鼠标支持点击切换、中键关闭、双击标签栏空白新建、右键菜单
- 非活动标签不隐藏，而是挪到屏幕外：`SW_HIDE` 会让资源管理器功能区停止绘制，切回来只剩一片白
- 窗口发现使用 `EVENT_OBJECT_SHOW` + 600 ms 轮询兜底；新开的文件夹窗口默认并入最近使用的标签组（`group_mode: merge`），右键标签可「在新窗口中打开」拆成独立标签组
- 停用插件或退出应用时按 28 px 级联还原所有窗口；进程异常退出时靠状态文件在下次启动修复
- 冲突处理：检测到 Clover 正在运行就暂停并提示；Windows 11（build ≥ 22621）自带标签页时不启动

## Capabilities

### New Capabilities
- `explorer-tabs`: 原生资源管理器窗口的接管、标签切换、快捷键、窗口还原、异常恢复与环境冲突处理

### Modified Capabilities

None.

## Impact

- 新增插件目录 `plugins/explorer_tabs/`（10 个模块）与 `tests/test_explorer_tabs.py`（20 个纯逻辑用例）
- `core/config_manager.py` 增加 `explorer_tabs` 默认配置，默认启用
- `MyToolBox.spec` 增加插件各模块的 hiddenimports，保证打包后能被发现
- 新增运行时状态文件 `explorer_tabs_state.json`（已加入 `.gitignore`）
- 不注入 DLL、不改注册表、不改系统设置；只在插件启用时接管窗口
- 与 Clover 不能同时使用，需要用户二选一
