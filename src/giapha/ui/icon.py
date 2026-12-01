"""Biểu tượng ứng dụng (cửa sổ, thanh tác vụ, hộp thoại)."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def app_icon() -> QIcon:
    """Đọc từ tệp .ico (nhiều cỡ), nếu thiếu thì dùng PNG; thiếu cả hai trả về biểu tượng rỗng."""
    for name in ("app_icon.ico", "app_icon.png"):
        path = ASSETS / name
        if path.is_file():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    return QIcon()


def set_windows_app_id(app_id: str) -> None:
    """Để Windows hiện biểu tượng của ứng dụng (không phải của python.exe) trên thanh tác vụ."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:  # noqa: BLE001 - chỉ là trang trí, không được làm hỏng việc khởi động
        pass
