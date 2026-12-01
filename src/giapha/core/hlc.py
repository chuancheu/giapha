"""Đồng hồ lai (Hybrid Logical Clock - HLC).

Mỗi thao tác chỉnh sửa mang một dấu thời gian HLC. Dấu thời gian này:
- luôn tăng dần trên từng máy, kể cả khi đồng hồ hệ thống bị chỉnh lùi;
- sau khi nhận thao tác từ máy khác, mọi thao tác mới của máy này đều lớn hơn nó;
- so sánh được dưới dạng chuỗi (độ rộng cố định) nên SQLite sắp xếp trực tiếp.

Thao tác có dấu thời gian quá xa tương lai bị từ chối: nếu không, một máy sai
đồng hồ (hoặc kẻ phá hoại) có thể "đè" vĩnh viễn mọi chỉnh sửa về sau.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

DEFAULT_MAX_DRIFT_MS = 24 * 3600 * 1000  # cho phép lệch tối đa 1 ngày so với đồng hồ máy
MAX_COUNTER = 99_999


class ClockDriftError(ValueError):
    """Dấu thời gian từ xa vượt quá giới hạn lệch cho phép."""


@dataclass(frozen=True, order=True)
class Stamp:
    wall: int  # mili giây
    counter: int
    node: str

    def encode(self) -> str:
        if not 0 <= self.counter <= MAX_COUNTER:
            raise OverflowError("bộ đếm HLC vượt giới hạn")
        return f"{self.wall:013d}-{self.counter:05d}-{self.node}"

    @classmethod
    def decode(cls, text: str) -> "Stamp":
        try:
            wall, counter, node = text.split("-", 2)
            if len(wall) != 13 or len(counter) != 5 or not wall.isdigit() or not counter.isdigit():
                raise ValueError
            if not node or not node.isalnum() or len(node) > 32:
                raise ValueError
            return cls(int(wall), int(counter), node)
        except (ValueError, AttributeError) as exc:
            raise ValueError(f"stamp không hợp lệ: {text!r}") from exc


def _system_clock_ms() -> int:
    return time.time_ns() // 1_000_000


class HLC:
    def __init__(
        self,
        node: str,
        *,
        clock: Callable[[], int] | None = None,
        max_drift_ms: int = DEFAULT_MAX_DRIFT_MS,
    ) -> None:
        if not node or not node.isalnum():
            raise ValueError("node phải là chuỗi chữ-số không rỗng")
        self.node = node
        self.max_drift_ms = max_drift_ms
        self._clock = clock or _system_clock_ms
        self._wall = 0
        self._counter = 0

    def _now(self) -> int:
        return int(self._clock())

    def tick(self) -> Stamp:
        """Sinh dấu thời gian cho một thao tác cục bộ."""
        now = self._now()
        if now > self._wall:
            self._wall, self._counter = now, 0
        else:
            self._counter += 1
        stamp = Stamp(self._wall, self._counter, self.node)
        stamp.encode()  # kiểm tra tràn bộ đếm
        return stamp

    def check(self, remote: Stamp) -> None:
        if remote.wall - self._now() > self.max_drift_ms:
            raise ClockDriftError(
                f"dấu thời gian từ xa vượt tương lai quá {self.max_drift_ms} ms: {remote.encode()}"
            )

    def observe(self, remote: Stamp) -> None:
        """Ghi nhận dấu thời gian nhận từ máy khác (đã kiểm tra độ lệch)."""
        self.check(remote)
        self.restore(remote)

    def restore(self, stamp: Stamp) -> None:
        """Nâng trạng thái nội bộ lên ít nhất bằng `stamp` (không kiểm tra độ lệch)."""
        if (stamp.wall, stamp.counter) > (self._wall, self._counter):
            self._wall, self._counter = stamp.wall, stamp.counter
