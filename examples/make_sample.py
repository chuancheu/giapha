"""Tạo phả hệ mẫu (21 người, 4 đời) để thử giao diện.

    python examples/make_sample.py mau.gpa
    python -m giapha mau.gpa
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from giapha.core.project import Project  # noqa: E402


def build(path: str) -> Project:
    proj = Project.create(path, "Họ Nguyễn - Nam Định (mẫu)")
    s = proj.store

    def person(name, sex=None, born=None, died=None, **extra):
        fields = {k: v for k, v in {"sex": sex, "birth_year": born, "death_year": died}.items() if v is not None}
        return s.add_person(name, **fields, **extra)

    to = person("Nguyễn Văn Tổ", "M", 1880, 1950, birth_place="Nam Định")
    ba = person("Trần Thị Bà", "F", 1885, 1960)
    s.link_spouses(to, ba)

    children = {}
    for key, name, sex, born, died in (
        ("ca", "Nguyễn Văn Cả", "M", 1905, 1975),
        ("hai", "Nguyễn Thị Hai", "F", 1908, 1978),
        ("ba", "Nguyễn Văn Ba", "M", 1911, 1981),
        ("tu", "Nguyễn Văn Tư", "M", 1915, None),
    ):
        children[key] = person(name, sex, born, died)
        s.link_parent_child(to, children[key])
        s.link_parent_child(ba, children[key])

    # Con cả có hai vợ.
    vo1, vo2 = person("Lê Thị Một", "F", 1907, 1980), person("Phạm Thị Hai", "F", 1912, 1990)
    s.link_spouses(children["ca"], vo1)
    s.link_spouses(children["ca"], vo2)
    for name, sex, born, mother in (
        ("Nguyễn Văn Đức", "M", 1930, vo1),
        ("Nguyễn Thị Hoa", "F", 1933, vo1),
        ("Nguyễn Văn Dũng", "M", 1938, vo2),
    ):
        kid = person(name, sex, born)
        s.link_parent_child(children["ca"], kid)
        s.link_parent_child(mother, kid)

    # Con gái lấy chồng ngoài họ.
    chong = person("Đặng Văn Chồng", "M", 1905, 1975)
    s.link_spouses(children["hai"], chong)
    chau = person("Đặng Thị Cháu", "F", 1935)
    s.link_parent_child(children["hai"], chau)
    s.link_parent_child(chong, chau)

    # Nhánh thứ ba: ba người con, người con đầu có vợ và hai con.
    vo3 = person("Hoàng Thị Vợ Ba", "F", 1914)
    s.link_spouses(children["ba"], vo3)
    first = None
    for name, sex, born in (("Nguyễn Văn Long", "M", 1940), ("Nguyễn Văn Hải", "M", 1943), ("Nguyễn Thị Lan", "F", 1946)):
        kid = person(name, sex, born)
        s.link_parent_child(children["ba"], kid)
        s.link_parent_child(vo3, kid)
        first = first or kid
    dau = person("Trần Thị Hằng Nga Thanh Thuý", "F", 1942)
    s.link_spouses(first, dau)
    for i, born in enumerate((1965, 1968), 1):
        grandkid = person(f"Nguyễn Văn Chắt {i}", "M", born)
        s.link_parent_child(first, grandkid)
        s.link_parent_child(dau, grandkid)

    s.link_parent_child(children["tu"], person("Nguyễn Văn Tư Con", "M", 1940))
    return proj


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "mau.gpa"
    build(target).close()
    print(f"Đã tạo {target}. Mở bằng:  python -m giapha {target}")
