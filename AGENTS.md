# AGENTS.md

给在 MyToolBox 仓库里工作的 AI 编码助手（以及新加入的开发者）的上下文和硬性约定。人类贡献者也建议先读一遍。

## 项目概览

- Windows 桌面托盘工具箱，插件化：亮度控制、资源管理器多标签、输入状态通知、SGuard 限速。
- 技术栈：Python 3.12、PySide6（Qt 6）、pywin32；PyInstaller onefile 打包。
- 目标系统：Windows 10（19045）。`explorer_tabs` 在 Windows 11 22621+ 会自动停用，因为系统自带标签。
- 程序没有主窗口，常驻托盘；入口 `main.py` 同时承担 Core 和 `--helper` 提权子进程两种角色。

## 常用命令

```powershell
# 源码运行
.\.venv\Scripts\python.exe main.py

# 全部单测（unittest，不是 pytest）
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 语法检查
.\.venv\Scripts\python.exe -m compileall -q core plugins tests tools

# 打包（先让用户从托盘退出 MyToolBox）
.\build.cmd                 # 双击/右键友好，结束会 pause
.\build.ps1                 # 终端里运行
```

- **不要在 MyToolBox 正在运行时打包**：`dist\MyToolBox.exe` 被占用，脚本会提示退出。
- `build.ps1` 会保留 `dist\config.json` 和日志，只清理 `build/` 和旧 exe。
- 构建功能开关在 `build_features.json`；默认不打包 `sguard_limiter`。不要直接改 spec 里的插件列表。

## 硬性约定

1. **编码**：Python/JSON/Markdown 用 UTF-8；`.ps1` 必须 UTF-8 **带 BOM**。Windows PowerShell 5.1 会把无 BOM 的中文注释按 ANSI 解析，导致语法错误、右键运行闪退。
2. **测试**：`tests/` 只放不依赖真实显示器、UAC、全局钩子或 UI 的纯逻辑测试（`unittest`）。手动 Mock/联调脚本放 `tools/`。
3. **不要擅自 kill 用户正在运行的 MyToolBox**：标签是资源管理器子窗口，kill 会关闭这些窗口。需要重启时先征得同意，或让用户从托盘退出。
4. **UI 线程**：Qt 操作、WinEvent 回调、`manager`/`frame` 的状态变更都在 UI 线程；不要让跨进程调用长时间阻塞 UI 线程（见 explorer_tabs 部分）。
5. **中文注释/文档字符串**保持现状；代码风格与周围一致，不引入新的格式化工具。
6. **配置**：`config.json` 是运行时生成（gitignore），不要提交；`build_features.json` 是构建配置，需要提交。

## 目录结构

- `main.py`：Core / `--helper` 入口。
- `core/`：配置、日志、托盘、插件管理、IPC、UI 调度。
- `plugins/`：每个插件一个包，`__init__.py` 导出 `PLUGIN`。
- `tests/`：unittest 纯逻辑测试。
- `tools/`：手动 Mock/联调脚本（不是自动化测试）。
- `openspec/`：变更提案、设计、规格；`.opencode/` 里是配套的 OpenSpec commands/skills。
- `MyToolBox.spec` / `build.ps1` / `build.cmd`：PyInstaller 打包。
- `audit_report.md`：历史审计快照（2026-11-29），状态可能已过时；以代码和最新提交为准。

## 插件约定

- 插件类继承 `plugins.base.Plugin`，声明 `name/display_name/description/category/needs_admin/default_config`。
- `plugins/<name>/__init__.py` 导出 `PLUGIN = XxxPlugin`；`PluginManager` 扫描并实例化。
- 生命周期：`on_load(config)` → `on_start()` → `on_stop()`；异常由宿主隔离。
- `needs_admin = True` 的插件通过 `--helper` 提权子进程 + 命名管道 IPC 运行；普通插件在 Core 进程内。
- 插件默认配置以类上的 `default_config` 为准；`core/config_manager.py` 里的 `_CONFIG["plugins"]` 是历史双源（审计 P1-1），修改前先确认测试和审计结论。

## explorer_tabs 关键不变量

- **一个标签 = 一个真实 `CabinetWClass` 窗口**，通过 `SetParent` 挂到 `content` 子窗口；不要擅自改成虚拟标签。
- 新窗口在 `EVENT_OBJECT_CREATE` 立即隐藏（异步 `SetWindowPos`），初始化后再接管；Ctrl+T 用 `ShellExecuteW(..., SW_HIDE)` 创建，Win+E 等外部窗口也走同一套隐藏逻辑。
- 跨进程 `SetWindowPos` 必须带 `SWP_ASYNCWINDOWPOS`；不要在 UI 线程做可能长时间阻塞的同步跨进程调用。
- `Shell.Application.Windows()` 不要在 UI 线程周期性调用；`SetParent` 之后它返回外框 HWND，`location_path` 拿不到子窗口路径（已知限制，`active_path` 可能停留在接管时路径）。
- 模态弹框（替换/权限/删除确认）的 owner 会被解析成外框，必须保持在外框上方；文件复制进度窗口 `OperationStatusWindow` 没有 owner、点击不激活，只在 `EVENT_SYSTEM_CAPTURESTART`（用户点击）时提到最前，不要强制常驻置顶。
- 键盘钩子 `WH_KEYBOARD_LL` 放在独立线程 + `GetMessage` 循环；不要在钩子回调里做长时间阻塞。
- UI 线程看门狗：超过 3 秒没心跳会把调用栈写进 `mytoolbox.log`；用户报卡顿时先看这个日志。
- `explorer_tabs` 在 Clover 运行或 Windows 11 22621+ 时自动停用；不要绕过这些检查。

## 构建与功能裁剪

`build_features.json` 决定打包哪些插件，默认不含 `sguard_limiter`：

```json
{
  "plugins": {
    "brightness_controller": true,
    "explorer_tabs": true,
    "input_state_notifier": true,
    "sguard_limiter": false
  }
}
```

- `build.ps1 -Features custom.json` 可换清单；spec 会按清单生成 `hiddenimports`/`excludes`，并把最终清单打进 exe。
- 需要 SGuard 时在清单里显式开启；默认构建不包含它。
- 打包后第一次运行会生成 `config.json` 和 `mytoolbox.log`。

## 验证与提交

- 改 Python 逻辑：`compileall` + `unittest` 必须通过（当前约 96 个用例）。
- 改 UI/Explorer 行为：需要实际打包运行验证；避免抢前台/切屏，重启前先征得同意。
- 提交信息用 Conventional Commits：`fix(scope): ...`、`feat: ...`、`docs: ...`，正文用中文说明原因和验证。
- 只提交相关文件；不要提交 `config.json`、日志、`dist/`、`build/`、`.venv/`、`.workbuddy/`。
- 推送直连 GitHub 失败时，可临时走本机代理：`git -c http.proxy=http://127.0.0.1:7890 push origin main`（端口以实际环境为准）。

## 已知遗留

- 审计报告里的 P0/P1/P2 是历史快照，部分已修（例如 P1-5、A-1/A-2、P0-1）；不要把报告状态直接当成当前任务，先看代码和最近提交。
- `openspec/changes/*/tasks.md` 还有未勾选的手动验证项。
- 根目录的临时分析笔记（如 `explorer-tabs-7z-move-progress-fix.md`）不是正式规格，不要当作约定。
