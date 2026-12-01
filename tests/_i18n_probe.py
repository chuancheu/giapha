"""Chạy trong tiến trình riêng với GIAPHA_LANG=<mã>: dựng giao diện và in ra mọi văn bản người dùng thấy."""
import json
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.stdout.reconfigure(encoding="utf-8")

from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QGroupBox, QLabel, QMessageBox, QPushButton, QWidget  # noqa: E402
app = QApplication([])
from PySide6.QtGui import QAction  # noqa: E402
from giapha.core.validate import check, missing_ancestors  # noqa: E402
from giapha.ui import dialogs  # noqa: E402
from giapha.ui.main_window import MainWindow  # noqa: E402
from giapha.ui.person_editor import KIND_CHILD, KIND_PARENT  # noqa: E402

dialogs.KeyDialog.exec = lambda self: QDialog.DialogCode.Accepted
about = {}
QMessageBox.about = staticmethod(lambda parent, title, text: about.update(title=title, text=text))
w = MainWindow(None)
texts = {"empty_title": w.windowTitle()}
w._info = lambda t, m: texts.setdefault("info", []).append((t, m))
w._warn = lambda t, m: texts.setdefault("warn", []).append((t, m))
w._confirm = lambda t, m: texts.setdefault("confirm", []).append((t, m)) or True
w.show()
w.create_project(os.path.join(tempfile.mkdtemp(), "t.gpa"), "T")
a = w.add_person("Nguyễn Văn A", "M", 1900)
c = w.add_relative(KIND_CHILD, a, "Nguyễn Văn C", "F", 1930)
b = w.add_person("Trần Thị B", "F", 1902)
w.link_existing(KIND_PARENT, c, b)                 # hỏi nối vợ/chồng
w.set_relation_note("sp", a, b, "x")
w.select_person(a)
w.act_show_about()


def collect(root: QWidget, bag: list[str]) -> None:
    for act in root.findChildren(QAction):
        bag += [act.text(), act.toolTip()]
    for cls in (QPushButton, QLabel, QGroupBox, QCheckBox):
        for wd in root.findChildren(cls):
            bag.append(wd.text() if hasattr(wd, "text") else wd.title())
            bag.append(wd.toolTip())
    for wd in root.findChildren(QWidget):
        if hasattr(wd, "placeholderText"):
            bag.append(wd.placeholderText())


bag: list[str] = []
collect(w, bag)
dlgs = [
    dialogs.KeyDialog(w, key_text="K-AAAA", view_key_text="V-BBBB", can_write=True),
    dialogs.JoinDialog(w),
    dialogs.SyncSettingsDialog(w, "http://x.example", False, "", True),
    dialogs.IssuesDialog(w, check(w.snap) + missing_ancestors(w.snap)),
    dialogs.QuickPersonDialog(w, "T", link_label="L", link_choices=[("x", "id")], default_link="id"),
    dialogs.PersonPickerDialog(w, "T", w.snap, hint="h"),
    dialogs.RelationNoteDialog(w, "T", "D", dialogs.SPOUSE_NOTE_SUGGESTIONS, ""),
]
for d in dlgs:
    collect(d, bag)
    bag.append(d.windowTitle())
texts["widgets"] = [t for t in bag if t]
texts["issues"] = [i.message for i in check(w.snap) + missing_ancestors(w.snap)]
texts["menus"] = [m.title() for m in w.menuBar().findChildren(type(w.menuBar().addMenu("x")))]
texts["title"] = w.windowTitle()
texts["status"] = w.status_label.text()
texts["about"] = [about["title"], about["text"]]
print(json.dumps(texts, ensure_ascii=False))
