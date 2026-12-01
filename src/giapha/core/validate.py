"""Phát hiện lỗi dữ liệu thường gặp trong gia phả (chỉ cảnh báo, không tự sửa)."""

from __future__ import annotations

from ..i18n import tr

from collections import defaultdict
from dataclasses import dataclass

from ..dedupe.normalize import normalize_name
from .graph import birth_year, death_year, display_name
from .store import Snapshot

ERROR = "error"
WARNING = "warning"
INFO = "info"

MIN_PARENT_AGE = 12
MAX_LIFESPAN = 120


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str
    message: str
    person_ids: tuple[str, ...]


def _cycle_members(snap: Snapshot) -> set[str]:
    """Các người nằm trên hoặc phía dưới một vòng cha-con (không xếp thứ tự tô-pô được)."""
    indegree = {pid: 0 for pid in snap.persons}
    for _p, c in snap.parent_child:
        indegree[c] += 1
    queue = [pid for pid, d in indegree.items() if d == 0]
    removed = 0
    while queue:
        cur = queue.pop()
        removed += 1
        for child in snap.children(cur):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    return {pid for pid, d in indegree.items() if d > 0} if removed < len(indegree) else set()


def check(snap: Snapshot) -> list[Issue]:
    issues: list[Issue] = []
    name = lambda pid: display_name(snap.persons[pid])  # noqa: E731

    for pid in sorted(_cycle_members(snap)):
        issues.append(
            Issue("parent_cycle", ERROR, tr('{0}: quan hệ cha mẹ - con tạo thành vòng lặp', name(pid)), (pid,))
        )

    for pid, person in sorted(snap.persons.items()):
        b, d = birth_year(person), death_year(person)
        if b is not None and d is not None:
            if d < b:
                issues.append(
                    Issue("death_before_birth", ERROR, tr('{0}: năm mất ({1}) trước năm sinh ({2})', name(pid), d, b), (pid,))
                )
            elif d - b > MAX_LIFESPAN:
                issues.append(
                    Issue("lifespan_implausible", WARNING, tr('{0}: thọ {1} tuổi, có thể nhập sai năm', name(pid), d - b), (pid,))
                )
        if len(snap.parents(pid)) > 2:
            issues.append(
                Issue("many_parents", WARNING, tr('{0}: có {1} cha mẹ (con nuôi?)', name(pid), len(snap.parents(pid))), (pid,))
            )

    for parent, child in snap.parent_child:
        pb = birth_year(snap.persons[parent])
        pd = death_year(snap.persons[parent])
        cb = birth_year(snap.persons[child])
        if cb is None:
            continue
        pair = (parent, child)
        if pb is not None:
            if cb < pb:
                issues.append(
                    Issue("child_before_parent", ERROR,
                          tr('{0} ({1}) sinh trước cha/mẹ {2} ({3})', name(child), cb, name(parent), pb), pair)
                )
            elif cb - pb < MIN_PARENT_AGE:
                issues.append(
                    Issue("parent_too_young", WARNING,
                          tr('{0} ({1}) chỉ hơn con {2} ({3}) {4} tuổi', name(parent), pb, name(child), cb, cb - pb), pair)
                )
        if pd is not None and cb > pd + 1:
            issues.append(
                Issue("born_after_parent_death", WARNING,
                      tr('{0} ({1}) sinh sau khi cha/mẹ {2} mất ({3})', name(child), cb, name(parent), pd), pair)
            )

    groups: dict[tuple[str, int], list[str]] = defaultdict(list)
    for pid, person in snap.persons.items():
        b = birth_year(person)
        key = normalize_name(str(person.get("name") or ""))
        if b is not None and len(key.split()) >= 2:
            groups[(key, b)].append(pid)
    for (_key, b), pids in sorted(groups.items()):
        if len(pids) > 1:
            pids.sort()
            issues.append(
                Issue("duplicate_person", WARNING,
                      tr('Có thể trùng người: {0} (sinh {1}) xuất hiện {2} lần', name(pids[0]), b, len(pids)), tuple(pids))
            )

    issues.sort(key=lambda i: (i.severity != ERROR, i.code, i.message))
    return issues


def lacks_parents(snap: Snapshot, pid: str) -> bool:
    """Người chưa có cha/mẹ nào và chưa được xác nhận "đây là đời trên cùng"."""
    person = snap.persons.get(pid)
    return person is not None and not snap.parents(pid) and not person.get("top_confirmed")


def missing_ancestors(snap: Snapshot) -> list[Issue]:
    """Nhắc những người chưa có cha/mẹ để người nhập liệu thêm lên trên hoặc xác nhận đã hết.

    Chỉ là gợi ý (mức INFO), không tính vào check() vì nhiều người ở đỉnh nhánh là bình thường.
    """
    out = []
    for pid in sorted(snap.persons, key=lambda p: display_name(snap.persons[p])):
        if lacks_parents(snap, pid):
            spouses = snap.spouses_of(pid)
            married_in = any(snap.parents(s) for s in spouses)
            hint = tr("có thể là người về làm dâu/rể") if married_in else tr("có thể là tổ tiên trên cùng")
            out.append(Issue("missing_parents", INFO,
                             tr('{0}: chưa có cha/mẹ ({1})', display_name(snap.persons[pid]), hint), (pid,)))
    return out
