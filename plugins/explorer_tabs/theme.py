"""标签栏的浅色/深色样式。"""

import winreg

_LIGHT_QSS = """
#tabBarRow {
    background: #f3f3f3;
    border-bottom: 1px solid #d8d8d8;
}
#content {
    background: #ffffff;
}
QTabBar {
    background: transparent;
}
QTabBar::tab {
    background: #e7e7e7;
    color: #1f1f1f;
    border: 1px solid #cfcfcf;
    border-bottom: none;
    padding: 5px 10px;
    margin: 2px 2px 0 2px;
    min-width: 90px;
    max-width: 220px;
}
QTabBar::tab:hover {
    background: #efefef;
}
QTabBar::tab:selected {
    background: #ffffff;
    color: #000000;
}
QToolButton#tabCloseButton {
    background: transparent;
    border: none;
    color: #666666;
    font-size: 14px;
    padding-right: 2px;
}
QToolButton#tabCloseButton:hover {
    background: #d0d0d0;
    border-radius: 2px;
    color: #000000;
}
QToolButton#newTabButton {
    background: transparent;
    border: none;
    border-radius: 4px;
    color: #333333;
    font-size: 18px;
    font-weight: bold;
}
QToolButton#newTabButton:hover {
    background: #e0e0e0;
}
QToolButton#newTabButton:pressed {
    background: #d0d0d0;
}
"""

_DARK_QSS = """
#tabBarRow {
    background: #202020;
    border-bottom: 1px solid #3a3a3a;
}
#content {
    background: #1f1f1f;
}
QTabBar {
    background: transparent;
}
QTabBar::tab {
    background: #2c2c2c;
    color: #e6e6e6;
    border: 1px solid #3d3d3d;
    border-bottom: none;
    padding: 5px 10px;
    margin: 2px 2px 0 2px;
    min-width: 90px;
    max-width: 220px;
}
QTabBar::tab:hover {
    background: #363636;
}
QTabBar::tab:selected {
    background: #1f1f1f;
    color: #ffffff;
}
QToolButton#tabCloseButton {
    background: transparent;
    border: none;
    color: #a8a8a8;
    font-size: 14px;
    padding-right: 2px;
}
QToolButton#tabCloseButton:hover {
    background: #4a4a4a;
    border-radius: 2px;
    color: #ffffff;
}
QToolButton#newTabButton {
    background: transparent;
    border: none;
    border-radius: 4px;
    color: #e6e6e6;
    font-size: 18px;
    font-weight: bold;
}
QToolButton#newTabButton:hover {
    background: #3a3a3a;
}
QToolButton#newTabButton:pressed {
    background: #4a4a4a;
}
"""


def is_dark_mode():
    """读取系统「应用使用浅色主题」设置。

    Returns:
        深色模式返回 ``True``；读不到时按浅色处理。
    """
    try:
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion"
                r"\Themes\Personalize") as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except OSError:
        return False


def stylesheet(mode="auto"):
    """返回标签栏样式表。

    Args:
        mode: ``auto`` / ``light`` / ``dark``。

    Returns:
        对应模式的 QSS 字符串。
    """
    if mode == "dark":
        return _DARK_QSS
    if mode == "light":
        return _LIGHT_QSS
    return _DARK_QSS if is_dark_mode() else _LIGHT_QSS
