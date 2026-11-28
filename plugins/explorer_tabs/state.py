"""接管状态的持久化文件。

接管窗口前会把原始样式记录在内存里，停用插件时用来还原。如果进程
被强制结束（崩溃、任务管理器结束进程），这些记录会丢失，窗口就会
一直停在没有标题栏的状态。把记录同时写到磁盘，下次启动时就能修复。

这里只做 JSON 读写，不导入 Qt 或 Win32，方便单元测试。
"""

import json
import os

STATE_FILE_NAME = "explorer_tabs_state.json"


def state_path(app_dir):
    """返回状态文件的完整路径。

    Args:
        app_dir: 应用根目录（与 config.json 同级）。

    Returns:
        状态文件路径。
    """
    return os.path.join(app_dir, STATE_FILE_NAME)


def save(path, snapshots):
    """把接管快照写入磁盘。

    Args:
        path: 状态文件路径。
        snapshots: 可迭代的 ``WindowSnapshot``，需要提供 ``to_dict()``。

    Returns:
        是否写入成功。目录不可写时返回 ``False``，调用方无需中断流程。
    """
    try:
        payload = {
            "version": 1,
            "windows": [snap.to_dict() for snap in snapshots],
        }
        temp = f"{path}.tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        os.replace(temp, path)
        return True
    except (OSError, TypeError, ValueError, AttributeError):
        return False


def load(path):
    """读取磁盘上的接管快照。

    Args:
        path: 状态文件路径。

    Returns:
        字典列表；文件不存在、损坏或格式不符时返回空列表。
    """
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return []
    if not isinstance(payload, dict):
        return []
    windows = payload.get("windows")
    if not isinstance(windows, list):
        return []
    return [item for item in windows if isinstance(item, dict)]


def clear(path):
    """删除状态文件。

    Args:
        path: 状态文件路径。

    Returns:
        是否已不存在（删除成功或本来就没有）。
    """
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False
