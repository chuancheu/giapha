"""Đa ngôn ngữ nhẹ: tiếng Việt là ngôn ngữ gốc, có bản dịch tiếng Anh và tiếng Trung giản thể.

    tr("Văn bản tiếng Việt")            -> bản dịch theo ngôn ngữ hiện tại (không có thì giữ tiếng Việt)
    tr("Xin chào {0}, {1} tuổi", a, b)  -> có tham số: dịch rồi mới .format(a, b)

Khóa tra cứu chính là câu tiếng Việt gốc. Ngôn ngữ được chọn trước khi dựng giao diện
(biến môi trường GIAPHA_LANG, hoặc set_language()), và đổi ngôn ngữ cần khởi động lại ứng dụng.
"""

from __future__ import annotations

import os
from importlib import import_module

LANGUAGES: dict[str, str] = {"vi": "Tiếng Việt", "en": "English", "zh": "中文（简体）"}
DEFAULT = "vi"

_current = DEFAULT
_catalog: dict[str, str] = {}


def normalize(code: str | None) -> str:
    """'en_US' -> 'en', 'zh-CN' -> 'zh'; mã lạ -> tiếng Việt."""
    base = (code or "").replace("-", "_").split("_")[0].lower()
    return base if base in LANGUAGES else DEFAULT


def set_language(code: str | None) -> str:
    global _current, _catalog
    _current = normalize(code)
    _catalog = {} if _current == DEFAULT else dict(import_module(f"giapha.locales.{_current}").CATALOG)
    return _current


def tr_in(code: str, text: str, *args: object) -> str:
    """Dịch sang một ngôn ngữ cụ thể (không đổi ngôn ngữ hiện tại), dùng cho thông báo "đã đổi ngôn ngữ"."""
    code = normalize(code)
    cat = {} if code == DEFAULT else import_module(f"giapha.locales.{code}").CATALOG
    out = cat.get(text, text)
    return out.format(*args) if args else out


def language() -> str:
    return _current


def tr(text: str, *args: object) -> str:
    out = _catalog.get(text, text)
    return out.format(*args) if args else out


def system_language(default: str = "en") -> str:
    """Ngôn ngữ hệ điều hành nếu được hỗ trợ, ngược lại `default`."""
    try:
        from PySide6.QtCore import QLocale

        code = QLocale.system().name().split("_")[0].lower()
    except Exception:  # noqa: BLE001
        code = (os.environ.get("LANG") or "").split("_")[0].lower()
    return code if code in LANGUAGES else default


if os.environ.get("GIAPHA_LANG"):
    set_language(os.environ["GIAPHA_LANG"])
