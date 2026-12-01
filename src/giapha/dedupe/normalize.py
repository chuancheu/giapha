"""Chuẩn hóa tên, địa danh, năm sinh để so khớp giữa các phả hệ."""

from __future__ import annotations

import re
import unicodedata
from typing import Mapping

_NON_ALNUM = re.compile(r"[^a-z0-9\s]")
_WS = re.compile(r"\s+")
_YEAR = re.compile(r"(?<!\d)(1\d{3}|20\d{2})(?!\d)")
_PLACE_PREFIX = re.compile(r"^(tinh|thanh pho|tp)\s+")

# Danh xưng đứng đầu tên; chỉ bỏ khi tên còn đủ dài để không cắt nhầm tên riêng (vd. "Ba").
_TITLES = frozenset({"cu", "ong", "ba"})
_MIN_TOKENS_TO_STRIP_TITLE = 4


def strip_diacritics(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def normalize_text(text: str) -> str:
    text = strip_diacritics(text).lower()
    text = _NON_ALNUM.sub(" ", text)
    return _WS.sub(" ", text).strip()


def name_tokens(text: str) -> list[str]:
    tokens = normalize_text(text).split()
    if len(tokens) >= _MIN_TOKENS_TO_STRIP_TITLE and tokens[0] in _TITLES:
        tokens = tokens[1:]
    return tokens


def normalize_name(text: str) -> str:
    return " ".join(name_tokens(text))


def normalize_place(text: str, aliases: Mapping[str, str] | None = None) -> str:
    """Lấy thành phần cuối của địa chỉ (tỉnh/thành) đã chuẩn hóa.

    `aliases` ánh xạ tên đã chuẩn hóa cũ -> mới, để khớp địa danh trước và sau
    khi sáp nhập đơn vị hành chính.
    """
    parts = [normalize_text(p) for p in re.split(r"[,;/]", text or "")]
    parts = [p for p in parts if p]
    if not parts:
        return ""
    last = _PLACE_PREFIX.sub("", parts[-1])
    if aliases:
        last = aliases.get(last, last)
    return last


def extract_year(*values: object) -> int | None:
    """Lấy năm đầu tiên tìm được từ các giá trị (năm, hoặc ngày ở dạng bất kỳ)."""
    for value in values:
        if value is None:
            continue
        match = _YEAR.search(str(value))
        if match:
            return int(match.group(1))
    return None
