# MyToolBox

Windows 托盘工具箱：一个常驻托盘的小程序，按插件提供亮度控制、资源管理器多标签、输入状态提示等能力。插件可以独立启停，大部分在普通权限下运行，需要管理员权限的插件通过 UAC 拉起独立的 helper 子进程。

## 功能

| 插件 | 默认 | 管理员 | 说明 |
| --- | --- | --- | --- |
| `brightness_controller` 亮度控制 | 开启 | 否 | 外接屏 DDC/CI + 笔记本内置屏 WMI 调亮度。点击托盘图标选择显示器；`Ctrl+Alt+↑/↓` 调节鼠标所在显示器；可选关机时软关显示器 |
| `explorer_tabs` 资源管理器多标签 | 开启 | 否 | 给 Windows 10 资源管理器加标签：`Ctrl+T` 新建、`Ctrl+W` 关闭、`Ctrl+Tab` 切换、中键关闭；不注入 DLL，停用插件会还原窗口 |
| `input_state_notifier` 输入状态通知 | 开启 | 否 | CapsLock / NumLock / 输入法状态变化时在右下角显示 Toast |
| `sguard_limiter` SGuard 限速 | 关闭 | 是 | 检测 `SGuard64.exe` 并限制其 CPU / 线程 / IO 优先级；在独立提权 helper 中运行，默认不参与构建 |

程序没有主窗口。启动后常驻托盘，右键托盘图标可以启停单个插件、切换开机自启、退出。

## 环境要求

- Windows 10（`explorer_tabs` 依赖 Windows 10 的资源管理器窗口结构；Windows 11 22621+ 自带标签，插件会自动停用）
- Python 3.12（从源码运行时）
- 依赖见 `requirements.txt`：PySide6、pywin32

## 快速开始

### 使用打包版

双击 `dist\MyToolBox.exe` 即可。首次运行会在 exe 同级目录生成 `config.json` 和 `mytoolbox.log`。

### 从源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

## 配置

`config.json` 位于程序目录（源码运行时为项目根目录），首次运行自动生成，格式为 UTF-8 JSON，顶层分为 `general` 和 `plugins` 两段：

```json
{
  "general": {
    "autostart": false,
    "log_level": "info"
  },
  "plugins": {
    "brightness_controller": {
      "enabled": true,
      "power_off_on_shutdown": false
    },
    "explorer_tabs": {
      "enabled": true,
      "adopt_existing": true,
      "shortcuts": true,
      "middle_click_close": true,
      "group_mode": "merge",
      "theme": "auto"
    }
  }
}
```

- 文件中给出的值优先于内置默认值，未出现的键自动补默认值。
- 插件启停可以通过托盘菜单即时切换；其余配置修改后需要重启应用。
- 日志写入程序目录的 `mytoolbox.log`。

## 项目结构

```
main.py             入口：Core 模式 / --helper 提权子进程模式
core/               应用框架：配置、日志、托盘、插件管理、IPC
plugins/            插件实现（每个插件一个目录）
tests/              单元测试（unittest）
tools/              开发辅助脚本（Mock、联调工具）
openspec/           变更提案、设计与规格文档
build.ps1           PyInstaller 打包脚本
build.cmd           打包入口（双击 / 右键运行，结束暂停）
MyToolBox.spec      PyInstaller 配置
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试只覆盖不依赖真实硬件、UAC 和全局钩子的纯逻辑部分，因此可以在没有显示器和管理员权限的环境中运行。

## 打包

```powershell
.\build.cmd          # 双击 / 右键运行都可以，结束时会停留
.\build.ps1          # 在终端里运行
.\dist\MyToolBox.exe
```

- 构建前请先从托盘退出 MyToolBox，否则 `dist\MyToolBox.exe` 被占用；脚本会给出提示并退出。
- `build.ps1` 会清理 `build/` 和旧 exe，但保留 `dist\config.json` 与日志。
- 第一次构建后如果没有 `dist\config.json`，可以从项目根目录复制一份：

```powershell
Copy-Item config.json dist\config.json
```

`MyToolBox.spec` 会打成 PyInstaller onefile。`sguard_limiter` 的 helper 与主程序是同一个 exe，通过 `--helper` 参数区分角色。

### 构建时功能选择

`build_features.json` 决定打包时包含哪些插件，默认不包含 `sguard_limiter`：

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

```powershell
.\build.ps1                          # 使用默认的 build_features.json
.\build.ps1 -Features custom.json    # 使用另一份构建清单
```

未出现在文件里的插件沿用默认开关。构建脚本会把清单里的禁用插件加入 PyInstaller 的 `excludes`，只把启用的插件模块打进 exe；运行时 `PluginManager` 也会按同一份清单跳过未启用的插件。

## 开发工具

- `tools\mock_brightness_flyout.py`：不连接真实显示器，模拟 6 台外接屏 + 1 台 WMI 内置屏，用来调亮度浮窗的布局和交互。

```powershell
.\.venv\Scripts\python.exe tools\mock_brightness_flyout.py
.\.venv\Scripts\python.exe tools\mock_brightness_flyout.py --selftest
```

## 已知限制

- `explorer_tabs` 采用「一个标签 = 一个真实资源管理器窗口」的模型，接管后部分 Shell 扩展/系统对话框的 z-order 需要额外处理；请勿与 Clover 同时运行，检测到 Clover 会自动停用。
- 亮度控制依赖显示器的 DDC/CI 支持，部分显示器或转接器可能不支持写亮度。
- `sguard_limiter` 需要管理员权限，且可能与反作弊/安全软件冲突，默认关闭。
- 全局键盘钩子和 WinEvent 钩子只处理本程序关心的窗口/按键，不会注入其他进程。
