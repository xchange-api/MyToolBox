"""``--helper`` 模式入口：以管理员身份运行 SGuard 限速逻辑。

Core 通过 UAC 拉起本进程，本进程连回命名管道后启动限速循环，并把
状态与心跳上报给 Core，收到 ``stop`` 指令后退出。
"""

import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes

import win32con
import win32event

from core.ipc_client import IpcClient
from core.ipc_server import make_stop_event_name
from plugins.sguard_limiter.limiter import SGuardLimiterCore


def _watch_core(core_pid):
    """Core 进程退出时结束自己，避免提权 helper 变成孤儿。"""
    if not core_pid:
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    SYNCHRONIZE = 0x00100000
    try:
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, int(core_pid))
        if not handle:
            return
        kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        kernel32.CloseHandle(handle)
        os._exit(0)
    except Exception:
        pass


def run_helper(core_pid):
    """作为提权子进程运行，直到收到停止指令。

    Args:
        core_pid: 父 Core 进程 PID，用于拼接命名管道名。

    Note:
        配置在此处硬编码，未从 Core 下发的 config.json 读取，因此用户
        修改 ``cpu_percent`` 等参数不会生效（审计报告 P1-3）。
    """
    plugin_name = "sguard_limiter"

    # Core 一旦退出（包括崩溃），helper 必须跟着退出，否则会留下一个
    # 管理员权限的孤儿进程。
    threading.Thread(
        target=_watch_core, args=(core_pid,), daemon=True).start()

    client = IpcClient(plugin_name, core_pid)
    if not client.connect(timeout=10):
        sys.exit(1)

    config = {"cpu_percent": 5, "monitor_interval": 10.0, "reapply_interval": 30.0}

    limiter = SGuardLimiterCore(config)

    # Core 停止插件时除了发管道消息，还会 SetEvent。这条通道不依赖
    # 管道是否连上，专门用来处理“stop 消息发不出去”的情况。
    stop_event = None
    try:
        stop_event = win32event.OpenEvent(
            win32con.SYNCHRONIZE, False,
            make_stop_event_name(plugin_name, core_pid))
    except Exception:
        stop_event = None

    def _watch_stop():
        if stop_event is None:
            return
        win32event.WaitForSingleObject(stop_event, 0xFFFFFFFF)
        try:
            limiter.stop()
        finally:
            os._exit(0)

    threading.Thread(target=_watch_stop, daemon=True).start()

    def on_status(status):
        """限速器每次扫描后把状态转给 Core。"""
        client.send_status(status)

    limiter.set_status_callback(on_status)

    def on_msg(msg):
        """收到 Core 指令时的处理；当前只支持 stop。"""
        if msg.get("action") == "stop":
            limiter.stop()
            os._exit(0)

    client.start_reader(on_msg, on_disconnect=lambda: os._exit(0))

    def heartbeat_loop():
        """每 5 秒发一次心跳（Core 侧目前尚未消费）。"""
        while True:
            time.sleep(5)
            client.send_heartbeat()

    threading.Thread(target=heartbeat_loop, daemon=True).start()

    limiter.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        limiter.stop()
        client.close()
