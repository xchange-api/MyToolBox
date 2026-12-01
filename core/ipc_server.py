"""命名管道 IPC 服务端（Core 侧）。

Core 进程为每个需要提权的插件创建一条命名管道，等待 ``--helper``
子进程以管理员身份启动后连上来。消息格式为 JSON-line：每条消息是
一行 UTF-8 JSON，以 ``\\n`` 结尾。

协议约定见 ``openspec/changes/unify-toolbox/specs/ipc-transport/spec.md``。
"""

import ctypes
import json
import os
import threading
from ctypes import wintypes

import pywintypes
import win32api
import win32file
import win32pipe
import win32security

from core.logger import get_logger

PIPE_PREFIX = r"\\.\pipe\MyToolBox"
STOP_EVENT_PREFIX = r"Local\MyToolBox_Stop"
# 以下三个常量目前未被任何代码引用：心跳超时检测尚未实现，
# 参见审计报告 P1-6。
HEARTBEAT_TIMEOUT = 15.0
HEARTBEAT_INTERVAL = 5.0
CONNECT_TIMEOUT = 10.0
PIPE_BUFFER = 4096
ERROR_PIPE_CONNECTED = 535
ERROR_OPERATION_ABORTED = 995


def make_pipe_name(plugin_name, core_pid=None):
    """拼出带 Core PID 的管道全名，避免同机多实例互相冲突。

    Args:
        plugin_name: 插件名，作为管道名的一段。
        core_pid: Core 进程 PID，缺省取当前进程。

    Returns:
        形如 ``\\\\.\\pipe\\MyToolBox\\sguard_limiter_1234`` 的完整路径。
    """
    pid = core_pid or os.getpid()
    return f"{PIPE_PREFIX}\\{plugin_name}_{pid}"


def make_stop_event_name(plugin_name, core_pid=None):
    """拼出 helper 停止事件名。

    Core 在拉起 helper 前创建这个手动重置事件；停止插件时 ``SetEvent``。
    helper 在独立线程里等它，不依赖管道是否已经连上，因此不会因为
    “stop 消息发不出去”而变成孤儿进程。

    Args:
        plugin_name: 插件名。
        core_pid: Core 进程 PID，缺省取当前进程。

    Returns:
        形如 ``Local\\MyToolBox_Stop_sguard_limiter_1234`` 的事件名。
    """
    pid = core_pid or os.getpid()
    return f"{STOP_EVENT_PREFIX}_{plugin_name}_{pid}"


def _create_pipe_security():
    """构造只允许当前用户读写的安全描述符。

    Returns:
        已设置 DACL 的 ``SECURITY_ATTRIBUTES``，用于 ``CreateNamedPipe``。
    """
    sd = win32security.SECURITY_ATTRIBUTES()
    sd.bInheritHandle = False
    user_sid = win32security.GetTokenInformation(
        win32security.OpenProcessToken(
            win32api.GetCurrentProcess(), win32security.TOKEN_QUERY),
        win32security.TokenUser,
    )[0]
    acl = win32security.ACL()
    acl.AddAccessAllowedAce(
        win32security.ACL_REVISION,
        win32file.GENERIC_READ | win32file.GENERIC_WRITE,
        user_sid,
    )
    sd.SetSecurityDescriptorDacl(1, acl, 0)
    return sd


def _error_code(error):
    """从 ``pywintypes.error`` 里取 Win32 错误码。"""
    code = getattr(error, "winerror", None)
    if code is None and error.args:
        code = error.args[0]
    return code


def _cancel_synchronous_io(thread):
    """中断监听线程里阻塞的 ``ConnectNamedPipe`` / ``ReadFile``。

    ``DisconnectNamedPipe`` 不能从其他线程对正在 ``ConnectNamedPipe``
    的句柄调用，否则两个线程会互锁（审计报告 P0-1）。这里改为让目标
    线程自己的同步 I/O 返回，句柄由它自己关闭。

    Args:
        thread: 监听线程；为空、已结束或拿不到线程 ID 时直接返回。
    """
    if thread is None or not thread.is_alive():
        return
    thread_id = thread.ident
    if not thread_id:
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenThread.argtypes = [
        wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenThread.restype = wintypes.HANDLE
    kernel32.CancelSynchronousIo.argtypes = [wintypes.HANDLE]
    kernel32.CancelSynchronousIo.restype = wintypes.BOOL
    handle = kernel32.OpenThread(0x0001, False, int(thread_id))  # THREAD_TERMINATE
    if not handle:
        return
    try:
        kernel32.CancelSynchronousIo(handle)
    except Exception:
        pass
    finally:
        kernel32.CloseHandle(handle)


class _Session:
    """一条插件管道的监听会话。"""

    def __init__(self, plugin_name, pipe_name):
        self.plugin_name = plugin_name
        self.pipe_name = pipe_name
        self.stop_event = threading.Event()
        self.thread = None
        self.handle = None


class IpcServer:
    """管理若干条命名管道，每条对应一个提权插件。"""

    def __init__(self):
        self._log = get_logger()
        self._sessions = {}
        self._lock = threading.Lock()
        self._on_message_callback = None

    def listen(self, plugin_name):
        """为指定插件启动一条监听线程（幂等）。

        如果该插件已经有存活的监听线程，直接返回；不再像旧实现那样
        在调用方线程清理对方正在使用的管道句柄。句柄只由创建它的监听
        线程关闭，避免 ``DisconnectNamedPipe`` 与 ``ConnectNamedPipe``
        跨线程互锁（审计报告 P0-1）。
        """
        with self._lock:
            session = self._sessions.get(plugin_name)
            old_thread = None
            if session is not None and session.thread is not None:
                if session.thread.is_alive():
                    if not session.stop_event.is_set():
                        return
                    # 旧监听正在退出：等它把句柄关掉再重建
                    old_thread = session.thread
                    self._sessions.pop(plugin_name, None)
                else:
                    self._sessions.pop(plugin_name, None)
        if old_thread is not None:
            old_thread.join(timeout=1.0)

        with self._lock:
            if plugin_name in self._sessions:
                return
            session = _Session(plugin_name, make_pipe_name(plugin_name))
            thread = threading.Thread(
                target=self._listen_loop,
                args=(session,),
                name=f"ipc-{plugin_name}",
                daemon=True)
            session.thread = thread
            self._sessions[plugin_name] = session
        self._log.info(f"IPC 监听: {session.pipe_name}")
        thread.start()

    def _listen_loop(self, session):
        """创建管道实例、等待客户端连接，然后进入读取循环。"""
        handle = None
        try:
            sa = _create_pipe_security()
            handle = win32pipe.CreateNamedPipe(
                session.pipe_name,
                win32pipe.PIPE_ACCESS_DUPLEX,
                win32pipe.PIPE_TYPE_MESSAGE
                | win32pipe.PIPE_READMODE_MESSAGE
                | win32pipe.PIPE_WAIT,
                1, PIPE_BUFFER, PIPE_BUFFER, 0, sa,
            )
            with self._lock:
                session.handle = handle

            if session.stop_event.is_set():
                return
            try:
                win32pipe.ConnectNamedPipe(handle, None)
            except pywintypes.error as error:
                code = _error_code(error)
                if code == ERROR_PIPE_CONNECTED:
                    pass
                elif (session.stop_event.is_set()
                      or code == ERROR_OPERATION_ABORTED):
                    return
                else:
                    raise

            self._log.info(f"IPC 客户端已连接: {session.plugin_name}")
            self._read_loop(session, handle)
        except Exception as error:
            if not session.stop_event.is_set():
                self._log.error(
                    f"IPC 监听异常 ({session.plugin_name}): {error}")
        finally:
            with self._lock:
                if session.handle == handle:
                    session.handle = None
                if self._sessions.get(session.plugin_name) is session:
                    self._sessions.pop(session.plugin_name, None)
            if handle:
                try:
                    win32pipe.DisconnectNamedPipe(handle)
                except Exception:
                    pass
                try:
                    win32file.CloseHandle(handle)
                except Exception:
                    pass

    def _read_loop(self, session, handle):
        """循环读取字节流，按换行切分出完整消息。

        读取可能返回半条消息（消息模式下一次 ReadFile 也可能只拿到部分
        数据），因此用 ``buf`` 累积后再切分。
        """
        buf = b""
        while not session.stop_event.is_set():
            try:
                hr, data = win32file.ReadFile(handle, PIPE_BUFFER)
                if hr == 0 and data:
                    buf += data
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        line = line.strip()
                        if line:
                            self._on_message(session.plugin_name, line)
                elif hr == 234:
                    # ERROR_MORE_DATA：本条消息还没读完，继续累积
                    if data:
                        buf += data
                    continue
                else:
                    break
            except pywintypes.error:
                break
        self._on_disconnect(session.plugin_name)

    def _on_message(self, plugin_name, raw):
        """把一行字节解析成 JSON 后交给回调，解析失败静默丢弃。"""
        try:
            msg = json.loads(raw)
            if self._on_message_callback:
                self._on_message_callback(plugin_name, msg)
        except json.JSONDecodeError:
            pass

    def _on_disconnect(self, plugin_name):
        """客户端断开时的钩子，当前只记录日志。

        Note:
            helper 异常退出后这里不会清理应用层的运行状态，菜单会继续
            显示「运行中」（审计报告 P1-6）。
        """
        self._log.info(f"IPC 客户端断开: {plugin_name}")

    def send(self, plugin_name, msg):
        """向指定插件的 helper 发送一条 JSON 消息。

        管道不存在（helper 尚未连上）时静默返回，调用方无法得知消息
        被丢弃。
        """
        with self._lock:
            session = self._sessions.get(plugin_name)
            handle = session.handle if session is not None else None
        if not handle:
            return
        try:
            data = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
            win32file.WriteFile(handle, data)
        except Exception as e:
            self._log.error(f"IPC 发送失败 ({plugin_name}): {e}")

    def stop(self, plugin_name):
        """停止指定插件的监听。

        只设置停止标志并中断监听线程里阻塞的同步 I/O；管道句柄由监听
        线程自己在 ``finally`` 里关闭，不会出现跨线程互锁。
        """
        with self._lock:
            session = self._sessions.get(plugin_name)
        if session is None:
            return
        session.stop_event.set()
        _cancel_synchronous_io(session.thread)

    def stop_all(self):
        """停止全部监听，用于应用退出。"""
        for plugin_name in list(self._sessions):
            self.stop(plugin_name)

    def set_message_callback(self, cb):
        """注册消息回调，签名为 ``cb(plugin_name, msg_dict)``。"""
        self._on_message_callback = cb
