# -*- mode: python ; coding: utf-8 -*-

import json
import os

SPEC_DIR = os.path.abspath(SPECPATH)
FEATURES_PATH = os.environ.get("MYTOOLBOX_FEATURES") or os.path.join(
    SPEC_DIR, "build_features.json")
FEATURES_PATH = os.path.abspath(FEATURES_PATH)

# 与 core/features.py 保持一致；构建配置缺失时按这份默认值打包
DEFAULT_PLUGINS = {
    "brightness_controller": True,
    "explorer_tabs": True,
    "input_state_notifier": True,
    "sguard_limiter": False,
}

PLUGIN_MODULES = {
    "brightness_controller": [
        "plugins.brightness_controller",
        "plugins.brightness_controller.plugin",
        "plugins.brightness_controller.flyout",
        "plugins.brightness_controller.ddcci",
        "plugins.brightness_controller.wmi_brightness",
        "plugins.brightness_controller.shutdown_hook",
    ],
    "explorer_tabs": [
        "plugins.explorer_tabs",
        "plugins.explorer_tabs.plugin",
        "plugins.explorer_tabs.manager",
        "plugins.explorer_tabs.frame",
        "plugins.explorer_tabs.logic",
        "plugins.explorer_tabs.shell",
        "plugins.explorer_tabs.shortcuts",
        "plugins.explorer_tabs.state",
        "plugins.explorer_tabs.theme",
        "plugins.explorer_tabs.win32",
    ],
    "input_state_notifier": [
        "plugins.input_state_notifier",
        "plugins.input_state_notifier.plugin",
        "plugins.input_state_notifier.notifier",
        "plugins.input_state_notifier.popup",
    ],
    "sguard_limiter": [
        "plugins.sguard_limiter",
        "plugins.sguard_limiter.plugin",
        "plugins.sguard_limiter.plugin_helper",
        "plugins.sguard_limiter.limiter",
    ],
}

flags = dict(DEFAULT_PLUGINS)
try:
    with open(FEATURES_PATH, encoding="utf-8") as handle:
        data = json.load(handle)
    plugins = data.get("plugins", {}) if isinstance(data, dict) else {}
    if isinstance(plugins, dict):
        for name, enabled in plugins.items():
            flags[str(name)] = bool(enabled)
except (OSError, ValueError, TypeError):
    pass

enabled_plugins = [name for name, enabled in flags.items() if enabled]
disabled_plugins = [name for name in PLUGIN_MODULES if name not in enabled_plugins]

plugin_hidden = [
    module
    for name in enabled_plugins
    for module in PLUGIN_MODULES.get(name, [])
]
plugin_excludes = [
    module
    for name in disabled_plugins
    for module in PLUGIN_MODULES[name]
]

datas = [
    ('plugins/brightness_controller/assets/fluent.ico',
     'plugins/brightness_controller/assets'),
]
# 把合并后的开关写成固定文件名，运行时 core/features.py 只认
# build_features.json；这样 -Features custom.json 也能正确生效。
try:
    work_dir = globals().get("WORKPATH") or os.path.join(SPEC_DIR, "build")
    os.makedirs(work_dir, exist_ok=True)
    effective_path = os.path.join(work_dir, "build_features.json")
    with open(effective_path, "w", encoding="utf-8") as handle:
        json.dump({"plugins": flags}, handle, ensure_ascii=False, indent=2)
    datas.append((effective_path, '.'))
except OSError:
    pass

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[
        'core', 'core.app', 'core.config_manager', 'core.features',
        'core.logger', 'core.plugin_manager', 'core.tray_manager',
        'core.ui_dispatcher', 'core.ipc_server', 'core.ipc_client',
        'plugins', 'plugins.base',
        'win32com', 'win32com.client', 'pythoncom',
        'PySide6.QtCore', 'PySide6.QtGui', 'PySide6.QtWidgets',
    ] + plugin_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineWidgets',
        'PySide6.QtWebEngineQuick',
        'PySide6.QtWebChannel',
        'PySide6.QtWebSockets',
        'PySide6.QtQuick',
        'PySide6.QtQuickWidgets',
        'PySide6.QtQuick3D',
        'PySide6.QtQml',
        'PySide6.Qt3DCore',
        'PySide6.Qt3DRender',
        'PySide6.Qt3DInput',
        'PySide6.Qt3DLogic',
        'PySide6.Qt3DAnimation',
        'PySide6.Qt3DExtras',
        'PySide6.QtMultimedia',
        'PySide6.QtMultimediaWidgets',
        'PySide6.QtCharts',
        'PySide6.QtDataVisualization',
        'PySide6.QtGraphs',
        'PySide6.QtPdf',
        'PySide6.QtPdfWidgets',
        'PySide6.QtSql',
        'PySide6.QtTest',
        'PySide6.QtDesigner',
        'PySide6.QtHelp',
        'PySide6.QtBluetooth',
        'PySide6.QtNfc',
        'PySide6.QtPositioning',
        'PySide6.QtLocation',
        'PySide6.QtSerialPort',
        'PySide6.QtSerialBus',
        'PySide6.QtSensors',
        'PySide6.QtSpatialAudio',
        'PySide6.QtTextToSpeech',
        'PySide6.QtScxml',
        'PySide6.QtStateMachine',
        'PySide6.QtRemoteObjects',
        'PySide6.QtHttpServer',
    ] + plugin_excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='MyToolBox',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
