import pytest

from giapha.core import TreeStore


class FakeClock:
    """Đồng hồ giả: mỗi lần đọc tăng `step` mili giây (step=0 là đồng hồ đứng)."""

    def __init__(self, start: int = 1_700_000_000_000, step: int = 1) -> None:
        self.now = start
        self.step = step

    def __call__(self) -> int:
        self.now += self.step
        return self.now


def sync(a: TreeStore, b: TreeStore) -> None:
    """Đồng bộ hai chiều giữa hai máy."""
    from_a = a.ops_missing(b.op_ids())
    from_b = b.ops_missing(a.op_ids())
    b.merge_ops(from_a)
    a.merge_ops(from_b)


@pytest.fixture
def fake_clock():
    return FakeClock
