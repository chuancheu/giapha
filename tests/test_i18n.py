import ast
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import giapha
from giapha import i18n
from giapha.locales import en, zh
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
VIET = re.compile(r"[ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.I)
PLACEHOLDER = re.compile(r"\{[^{}]*\}")
EXTRA_KEYS = {giapha.APP_TITLE, giapha.FREE_NOTICE, giapha.LICENSE_NOTICE, "Đã lưu ngôn ngữ. Hãy đóng và mở lại ứng dụng để áp dụng."}


def used_keys() -> set[str]:
    keys = set(EXTRA_KEYS)
    for path in glob.glob(str(ROOT / "src/giapha/**/*.py"), recursive=True):
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                keys.add(node.args[0].value)
    return keys


@pytest.fixture(autouse=True)
def restore_language():
    before = i18n.language()
    yield
    i18n.set_language(before)


@pytest.mark.parametrize("module", [en, zh], ids=["en", "zh"])
def test_catalog_covers_every_string_and_nothing_stale(module):
    catalog, keys = module.CATALOG, used_keys()
    assert keys - set(catalog) == set(), "thiếu bản dịch"
    assert set(catalog) - keys == set(), "bản dịch thừa (chuỗi gốc đã đổi hoặc bị xóa)"


@pytest.mark.parametrize("module", [en, zh], ids=["en", "zh"])
def test_translations_keep_placeholders_and_are_not_vietnamese(module):
    for key, value in module.CATALOG.items():
        assert value.strip(), key
        assert sorted(PLACEHOLDER.findall(key)) == sorted(PLACEHOLDER.findall(value)), (key, value)
        assert key.startswith(" ") == value.startswith(" ") or module is zh, key
        if value != "Phan Huỳnh Long":
            assert not VIET.search(value), (key, value)     # không để sót tiếng Việt trong bản dịch


def test_chinese_translations_contain_chinese_text():
    for key, value in zh.CATALOG.items():
        assert re.search(r"[一-鿿]", value) or not VIET.search(key), (key, value)


def test_tr_lookup_fallback_and_formatting():
    i18n.set_language("vi")
    assert i18n.tr("Lưu") == "Lưu" and i18n.tr("Xin chào {0}", "A") == "Xin chào A"
    i18n.set_language("en")
    assert i18n.tr("Lưu") == "Save"
    assert i18n.tr("Lần đồng bộ gần nhất: {0}", "10:00") == "Last synced: 10:00"
    assert i18n.tr("câu chưa có bản dịch") == "câu chưa có bản dịch"          # không có thì giữ tiếng Việt
    i18n.set_language("zh")
    assert i18n.tr("Lưu") == "保存"
    assert i18n.tr("{0} / {1} người", 3, 5) == "3 / 5 人"
    assert i18n.tr_in("en", "Đóng") == "Close" and i18n.language() == "zh"


def test_language_codes_are_normalized():
    assert i18n.normalize("en_US") == "en" and i18n.normalize("zh-CN") == "zh" and i18n.normalize("zh_TW") == "zh"
    assert i18n.normalize("fr") == "vi" and i18n.normalize(None) == "vi" and i18n.normalize("") == "vi"
    assert i18n.set_language("xx") == "vi" and i18n.language() == "vi"


def probe(lang: str) -> dict:
    env = {**os.environ, "GIAPHA_LANG": lang, "QT_QPA_PLATFORM": "offscreen"}
    out = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", str(ROOT / "tests/_i18n_probe.py")],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        cwd=ROOT,
    )
    assert out.returncode == 0, out.stderr[-1500:]
    return json.loads(out.stdout)


ALLOWED_VIET = {"Ngôn ngữ / Language / 语言", "Tiếng Việt"}


@pytest.mark.parametrize("lang,file_menu,title", [
    ("en", "&File", "Family Tree Builder"),
    ("zh", "文件(&F)", "家谱创建软件"),
])
def test_whole_ui_is_translated(lang, file_menu, title):
    d = probe(lang)
    assert file_menu in d["menus"] and d["title"].endswith(title) and d["about"][0].endswith(title)
    leftovers = []
    for text in d["widgets"] + d["issues"] + [d["status"]] + [m for pair in d.get("confirm", []) for m in pair]:
        words = [w for w in re.split(r"\n", text) if VIET.search(w)]
        for line in words:
            if line in ALLOWED_VIET or "Phan Huỳnh Long" in line or re.search(r"Nguyễn|Trần", line):
                continue                    # tên người trong dữ liệu / tên tác giả / tên ngôn ngữ
            leftovers.append(line)
    assert leftovers == [], leftovers
    assert "MIỄN PHÍ" not in json.dumps(d, ensure_ascii=False) and ("FREE" in d["about"][1] or "免费" in d["about"][1])
    assert "kudenkudo" in d["about"][1] and "chuancheu" in d["about"][1] and "Phan Huỳnh Long" in d["about"][1]


def test_vietnamese_stays_the_default_in_a_clean_process():
    d = probe("vi")
    assert "&Tệp" in d["menus"] and d["title"].endswith("Phần mềm tạo lập gia phả")
