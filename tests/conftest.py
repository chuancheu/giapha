import gc
import os
import sys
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


@pytest.fixture(scope="session", autouse=True)
def cleanup_qt_objects():
    """Dọn dẹp các đối tượng Qt đúng thứ tự trước khi tiến trình Python kết thúc."""
    yield
    gc.collect()


def pytest_sessionfinish(session, exitstatus):
    """Thoát an toàn sau khi toàn bộ test chạy xong để tránh lỗi Segmentation fault của Qt."""
    if exitstatus == 0:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
