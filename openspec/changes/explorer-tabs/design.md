## Context

Windows 10 的资源管理器窗口类是 `CabinetWClass`，每个文件夹窗口都是一个独立的顶层窗口（`WS_OVERLAPPEDWINDOW`），没有标签概念。用户希望"原来的资源管理器上多几个标签"，而不是换一个文件管理器。

技术约束：

- 只在 Windows 10 上提供功能（Windows 11 22621+ 已有原生标签页）
- 不注入 DLL、不 reparent、不改注册表，尽量不触碰 explorer.exe 内部
- 必须保留功能区、地址栏、导航窗格、视图状态和第三方 Shell 扩展
- 宿主是 PySide6 插件；插件可随时停用，停用后窗口要能恢复原样
- 不能和 Clover 同时接管窗口

## Goals / Non-Goals

**Goals:**

- 把原生资源管理器窗口变成标签页，内容仍是真正的资源管理器
- 标签切换、新建、关闭、循环切换和数字快捷键可用且不影响其他程序
- 移动、缩放、最大化、最小化外框时内容区一直对齐
- 停用插件、退出应用、进程被强杀三种情况下都能把窗口还原成带标题栏的普通窗口
- 检测到 Clover 或 Windows 11 时主动退让，不制造"两个工具抢窗口"的局面

**Non-Goals:**

- 不做新的文件管理器，不重写地址栏/功能区/文件列表
- 不支持 Windows 11 自带标签页的版本
- 不跨进程合并 Clover 的标签，不与 Clover 共存
- 不提供标签拖拽拆分/合并成新窗口（只支持标签栏内拖动排序）
- 不记忆每个标签的浏览历史或会话恢复

## Decisions

| 决策 | 选项 | 选择 |
|------|------|------|
| 接管方式 | 注入 DLL / `SetParent` / 无边框顶层窗口 + 自建外框 | **无边框顶层窗口 + 自建外框** — 不进入 explorer 进程，兼容性和可恢复性最好 |
| 外框实现 | 原生 Win32 自绘 / Qt Widgets | **Qt Widgets** — 复用宿主的 PySide6，标签栏、主题、菜单都是现成的 |
| 窗口发现 | 仅 WinEvent / 仅轮询 / 两者结合 | **WinEvent + 600 ms 轮询兜底** — 新窗口出现得快，轮询防漏 |
| 非活动标签 | `SW_HIDE` / 移到屏幕外 / 全部堆叠 | **移到屏幕外 (-32000, -32000)** — `SW_HIDE` 会让功能区停止绘制，堆叠则难以处理最小化 |
| 外框层级 | 设 owner / 反复 `HWND_TOP` / 相对插入 | **`SetWindowPos(frame, content)` 插到内容窗口正下方** — owner 会在宿主崩溃时连带销毁窗口，两次 `HWND_TOP` 会被系统调回原层级 |
| 快捷键 | `RegisterHotKey` / `WH_KEYBOARD_LL` | **低级键盘钩子**，仅当前台属于本插件时处理 — 组合键不需要独占，也能覆盖 Ctrl+Tab |
| 新建标签 | 直接复用当前窗口导航 / 新开窗口后接管 | **`explorer.exe /n,"<path>"` 新开窗口再接管** — 保留每个标签自己的历史记录 |
| 分组策略 | 所有窗口合成一组 / 一个新窗口一组 | **新窗口各自成组**，`Ctrl+T` 加到当前组 — 与 Clover 行为一致 |
| 状态保存 | 只存内存 / 落盘 | **落盘 JSON** — 进程被强杀后仍能修复窗口样式 |

### 接管流程

```
EVENT_OBJECT_SHOW（或 600ms 轮询）
  ↓
延迟 200ms：等资源管理器把窗口摆到最终位置（可能正在恢复最大化）
  ↓
is_candidate: CabinetWClass + 可见 + 非 WS_CHILD + 无 WS_EX_TOOLWINDOW
              + 无 owner + 未被 DWM cloak + 有标题 + 属于 explorer.exe
  ↓
snapshot: 记录 style / exstyle / owner / rect / was_zoomed
          （若状态文件里有同一 hwnd 的原始样式，以文件里的为准）
  ↓
去掉 WS_CAPTION / WS_THICKFRAME / WS_SYSMENU / WS_MINIMIZEBOX /
     WS_MAXIMIZEBOX / WS_MAXIMIZE，补 WS_CLIPSIBLINGS
扩展样式去掉 WS_EX_APPWINDOW，补 WS_EX_TOOLWINDOW
  ↓
有待建标签请求 → 加进对应外框；否则新建外框，place_around(rect, dpi)
```

`WS_EX_TOOLWINDOW` 让被接管的窗口不出现在任务栏和 Alt+Tab，每个标签组在任务栏里只占一个按钮（即外框）。

### 几何计算

所有位置都用物理像素，避免 Qt 逻辑像素和 Win32 混用：

- 内容区矩形：`content` 控件（`WA_NativeWindow`）的 `GetWindowRect` 屏幕坐标
- 外框客户区 = 内容区向上扩 `38 * dpi/96` 像素（标签栏高度）
- 外框窗口矩形 = `AdjustWindowRectExForDpi` 换算 + 限制在 `MonitorFromRect` 的工作区内
- 内容窗口按内容区矩形原样 `SetWindowPos`，因此功能区、地址栏的像素位置与原生完全一致

### 快捷键处理

```
WH_KEYBOARD_LL 回调（独立线程，带消息循环）
  ↓ Ctrl 按下、Alt 未按
map_shortcut(vk) → new_tab / close_tab / next_tab / prev_tab / select_N
  ↓ 前台窗口的根窗口 ∈ 本插件管理的窗口集合？
  ↓ 250ms 内同一按键视为自动重复，忽略
吞掉按键，并通过 app.schedule_ui 投递到 GUI 线程执行
```

前台判断放在吞键之前，因此浏览器、编辑器里的 `Ctrl+W`、`Ctrl+Tab` 完全不受影响。

### 层级与遮挡

内容窗口和标签外框是两个独立的顶层窗口，必须保证"内容在上、外框紧随其下"：

1. `SetWindowPos(content, HWND_TOP, ...)`
2. `SetWindowPos(frame, content, ...)`（以内容窗口为参照插入到它下面）

每 400 ms 的定时器会检查标签栏中间点的 `WindowFromPoint`：如果最上层窗口的根不是外框（被别的程序盖住，或最小化还原后层级丢了），就重新执行上面两步。检查失败时才动作，避免持续重排层级。

### 还原与异常恢复

- **停用插件**：`detach_all` 以当前内容区为基准，活动标签原样、其余按 28 px 级联，逐个恢复原始样式并重新最大化（如果接管前是最大化）
- **关闭最后一个标签**：外框随之关闭，剩余窗口正常关闭
- **进程被强杀**：接管快照实时写入 `explorer_tabs_state.json`
  - 下次启动时，状态文件里的窗口即使已经是"无边框 + 工具窗口"样式也会被重新接管，并用文件里的原始样式作为还原依据
  - 插件处于停用状态时，`on_load` 会直接修复这些残留窗口
  - 检测到 Clover 时跳过修复，以免破坏 Clover 的布局

## Risks / Trade-offs

| 风险 | 缓解措施 |
|------|----------|
| `SW_HIDE` 后资源管理器功能区停止绘制，切回标签一片空白 | 非活动标签改为移到屏幕外，窗口始终保持"已显示"状态（已实测验证） |
| 外框被其他程序压住，只剩内容区可见 | 相对插入 + 每 400 ms 检测标签栏是否被遮挡，被遮挡就复位层级 |
| 进程崩溃后窗口停留在无边框状态 | 状态文件落盘，启动时按原始样式修复；停用状态下启动也会修复 |
| 宿主退出时 explorer 窗口被连带销毁 | 不设置 owner，内容窗口是独立顶层窗口 |
| 全局键盘钩子被安全软件关注 | 不注入、不读写其他进程内存；只在组合键命中且前台属于本插件时吞键 |
| 多显示器 / 高 DPI 下位置错位 | 全程使用物理像素，`GetDpiForWindow` + `AdjustWindowRectExForDpi` + `MonitorFromRect` |
| 资源管理器自身重启（如更新、崩溃） | 窗口句柄失效 → 标签自动移除，最后一个标签消失时外框自动关闭 |
| 新窗口打开很慢（网络路径）导致接管超时 | 待建标签请求 6 秒内有效，超时后新窗口退化为独立标签组，不影响使用 |
| 用户同时装了 Clover | 启动时和运行中都会检测 `Clover_WidgetWin_0`，命中后记录日志并暂停插件 |
