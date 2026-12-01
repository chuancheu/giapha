"""Hoàn tác / làm lại (undo/redo) dựng trên oplog.

Hoàn tác KHÔNG xóa thao tác cũ. Nó ghi thêm các thao tác mới đặt lại giá trị
trước đó, nên mọi máy khác đồng bộ được như mọi chỉnh sửa bình thường.

Một "nhóm" (group) là một hành động của người dùng (vd. "thêm con" = tạo người
+ nối quan hệ). Với mỗi mục tiêu bị đụng tới (một trường của một người, một
quan hệ, một ghi chú quan hệ, một lần gộp người) nhóm nhớ giá trị TRƯỚC và SAU.

Khi hoàn tác: nếu giá trị hiện tại của mục tiêu vẫn bằng giá trị SAU thì đặt về
giá trị TRƯỚC; nếu đã khác (người khác vừa sửa mục tiêu đó) thì BỎ QUA mục tiêu
này, tránh đè lên thay đổi của họ. Hoàn tác tạo ra một nhóm mới để "làm lại".

Hoàn tác chỉ áp dụng cho các thay đổi đã ghi trong phiên làm việc hiện tại
(bộ nhớ, không lưu xuống đĩa).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MAX_UNDO = 100

# Mục tiêu: ("f", person_id, field) | ("r", rel, a, b) | ("n", rel, a, b) | ("a", loser)
Target = tuple[str, ...]


@dataclass
class Group:
    label: str
    # target -> [trước, sau]; giữ thứ tự thêm vào
    entries: dict[Target, list[Any]] = field(default_factory=dict)
    created: set[str] = field(default_factory=set)  # người được tạo mới trong nhóm

    def record(self, target: Target, before: Any, after: Any) -> None:
        if target in self.entries:
            self.entries[target][1] = after
        else:
            self.entries[target] = [before, after]

    def empty(self) -> bool:
        return not self.entries


@dataclass(frozen=True)
class UndoResult:
    label: str
    applied: int    # số mục tiêu đã đặt lại
    skipped: int    # số mục tiêu bỏ qua vì đã bị người khác sửa tiếp

    @property
    def ok(self) -> bool:
        return self.applied > 0 or self.skipped == 0
