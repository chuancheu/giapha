"""Bảng chỉnh sửa thông tin một người và danh sách quan hệ."""

from __future__ import annotations

from ..i18n import tr

from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap, QRegularExpressionValidator
from PySide6.QtCore import QRegularExpression
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.graph import display_name, life_span_text
from .photo import pixmap_of
from ..core.store import Snapshot

KIND_PARENT, KIND_SPOUSE, KIND_CHILD = "parent", "spouse", "child"

SEX_CHOICES = [(tr("Không rõ"), None), (tr("Nam"), "M"), (tr("Nữ"), "F")]

# (khóa trường, nhãn, loại, gợi ý)
FIELDS: list[tuple[str, str, str, str]] = [
    ("name", tr("Họ và tên"), "text", tr("Ví dụ: Nguyễn Văn An")),
    ("other_names", tr("Tên húy / tự / hiệu"), "text", ""),
    ("sex", tr("Giới tính"), "sex", ""),
    ("birth_year", tr("Năm sinh"), "year", "1950"),
    ("birth_date", tr("Ngày sinh"), "text", tr("dd/mm/yyyy (nếu biết)")),
    ("birth_place", tr("Nơi sinh"), "text", tr("Xã/huyện, tỉnh")),
    ("death_year", tr("Năm mất"), "year", ""),
    ("death_date", tr("Ngày mất"), "text", tr("dd/mm/yyyy (nếu biết)")),
    ("death_lunar", tr("Ngày giỗ (âm lịch)"), "text", tr("Ví dụ: 15/7")),
    ("death_place", tr("Nơi mất / an táng"), "text", ""),
    ("generation", tr("Đời thứ"), "int", "1, 2, 3..."),
    ("branch", tr("Chi / nhánh"), "text", ""),
    ("note", tr("Ghi chú"), "note", ""),
]
_YEARISH = QRegularExpression(r"^\d{0,4}$")
_INTISH = QRegularExpression(r"^\d{0,3}$")


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


class _RelativeBox(QGroupBox):
    """Danh sách người thân cùng nút thêm mới / liên kết / gỡ."""

    def __init__(self, title: str, kind: str, editor: "PersonEditor") -> None:
        super().__init__(title)
        self.kind = kind
        self.list = QListWidget()
        self.list.setMaximumHeight(92)
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.btn_new = QPushButton(tr("Thêm mới"))
        self.btn_link = QPushButton(tr("Liên kết…"))
        self.btn_note = QPushButton(tr("Ghi chú…"))
        self.btn_note.setToolTip(tr("Ghi chú cho quan hệ này, ví dụ: vợ cả, con nuôi, đã ly hôn"))
        self.btn_unlink = QPushButton(tr("Gỡ"))
        row = QHBoxLayout()
        for b in (self.btn_new, self.btn_link, self.btn_note, self.btn_unlink):
            row.addWidget(b)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.addWidget(self.list)
        layout.addLayout(row)
        self.btn_new.clicked.connect(lambda: editor.addNewRequested.emit(kind))
        self.btn_link.clicked.connect(lambda: editor.linkRequested.emit(kind))
        self.btn_unlink.clicked.connect(self._unlink)
        self.btn_note.clicked.connect(self._note)
        self.list.itemDoubleClicked.connect(lambda it: editor.jumpRequested.emit(it.data(Qt.ItemDataRole.UserRole)))
        self._editor = editor

    def _unlink(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self._editor.unlinkRequested.emit(self.kind, item.data(Qt.ItemDataRole.UserRole))

    def _note(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self._editor.relationNoteRequested.emit(self.kind, item.data(Qt.ItemDataRole.UserRole))

    def fill(self, snap: Snapshot, pids: list[str], note_of: Callable[[str], str | None]) -> None:
        self.list.clear()
        for pid in pids:
            person = snap.persons[pid]
            span = life_span_text(person)
            note = note_of(pid)
            item = QListWidgetItem(
                display_name(person) + (f"  ({span})" if span else "") + (f"  —  {note}" if note else "")
            )
            item.setData(Qt.ItemDataRole.UserRole, pid)
            if note:
                item.setToolTip(tr('Quan hệ: {0}', note))
            self.list.addItem(item)


class _PhotoLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class PersonEditor(QScrollArea):
    saveRequested = Signal(dict)
    addNewRequested = Signal(str)
    linkRequested = Signal(str)
    unlinkRequested = Signal(str, str)
    relationNoteRequested = Signal(str, str)
    topConfirmedToggled = Signal(bool)
    photoChooseRequested = Signal()
    photoClearRequested = Signal()
    photoViewRequested = Signal()
    jumpRequested = Signal(str)
    mergeRequested = Signal()
    deleteRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self._person: dict[str, Any] = {}
        self._pid: str | None = None
        self._loading = False
        self._read_only = False
        self.has_photo = False

        body = QWidget()
        self.setWidget(body)
        root = QVBoxLayout(body)
        root.setContentsMargins(10, 10, 10, 10)

        self.header = QLabel(tr("Chưa chọn ai"))
        self.header.setWordWrap(True)
        self.header.setStyleSheet("font-weight: 600; font-size: 15px;")
        root.addWidget(self.header)

        photo_row = QHBoxLayout()
        self.photo = _PhotoLabel(tr("Chưa có ảnh"))
        self.photo.setFixedSize(96, 96)
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo.setStyleSheet("border: 1px solid #b9b5aa; border-radius: 8px; background: #ebe9e3; color: #6b675d;")
        self.photo.clicked.connect(self.photoViewRequested)
        photo_col = QVBoxLayout()
        self.btn_photo = QPushButton(tr("Chọn ảnh…"))
        self.btn_photo_clear = QPushButton(tr("Xóa ảnh"))
        photo_col.addWidget(self.btn_photo)
        photo_col.addWidget(self.btn_photo_clear)
        photo_col.addStretch(1)
        photo_row.addWidget(self.photo)
        photo_row.addLayout(photo_col)
        photo_row.addStretch(1)
        root.addLayout(photo_row)
        self.btn_photo.clicked.connect(self.photoChooseRequested)
        self.btn_photo_clear.clicked.connect(self.photoClearRequested)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.widgets: dict[str, QWidget] = {}
        for key, label, kind, hint in FIELDS:
            if kind == "sex":
                w: QWidget = QComboBox()
                for text, _value in SEX_CHOICES:
                    w.addItem(text)
                w.currentIndexChanged.connect(self._changed)
            elif kind == "note":
                w = QPlainTextEdit()
                w.setPlaceholderText(tr("Tiểu sử, ghi chú…"))
                w.setMaximumHeight(90)
                w.textChanged.connect(self._changed)
            else:
                w = QLineEdit()
                w.setPlaceholderText(hint)
                if kind == "year":
                    w.setValidator(QRegularExpressionValidator(_YEARISH, w))
                elif kind == "int":
                    w.setValidator(QRegularExpressionValidator(_INTISH, w))
                w.textChanged.connect(self._changed)
                w.returnPressed.connect(self.save)
            self.widgets[key] = w
            form.addRow(label, w)
        root.addLayout(form)

        buttons = QHBoxLayout()
        self.btn_save = QPushButton(tr("Lưu thay đổi"))
        self.btn_save.setDefault(True)
        self.btn_revert = QPushButton(tr("Hoàn lại"))
        buttons.addWidget(self.btn_save)
        buttons.addWidget(self.btn_revert)
        root.addLayout(buttons)
        self.btn_save.clicked.connect(self.save)
        self.btn_revert.clicked.connect(self.revert)

        self.boxes = {
            KIND_PARENT: _RelativeBox(tr("Cha / mẹ"), KIND_PARENT, self),
            KIND_SPOUSE: _RelativeBox(tr("Vợ / chồng"), KIND_SPOUSE, self),
            KIND_CHILD: _RelativeBox(tr("Con"), KIND_CHILD, self),
        }
        for box in self.boxes.values():
            root.addWidget(box)
        self.chk_top = QCheckBox(tr("Đã xác nhận: đây là đời trên cùng\n(không còn cha/mẹ nào bị sót)"))
        self.chk_top.setToolTip(tr("Tick nếu người này thật sự là người xa nhất đã biết, để ứng dụng không nhắc thêm cha/mẹ nữa"))
        self.chk_top.toggled.connect(self._top_toggled)
        root.addWidget(self.chk_top)

        danger = QHBoxLayout()
        self.btn_merge = QPushButton(tr("Gộp với người khác…"))
        self.btn_delete = QPushButton(tr("Xóa người này"))
        danger.addWidget(self.btn_merge)
        danger.addWidget(self.btn_delete)
        root.addLayout(danger)
        root.addStretch(1)
        self.btn_merge.clicked.connect(self.mergeRequested)
        self.btn_delete.clicked.connect(self.deleteRequested)
        self.set_person(None, None, Snapshot(), read_only=False)

    # ------------------------------------------------------------------ đọc/ghi form
    def _value_of(self, key: str) -> Any:
        w = self.widgets[key]
        kind = next(k for fk, _l, k, _h in FIELDS if fk == key)
        if kind == "sex":
            return SEX_CHOICES[w.currentIndex()][1]
        if kind == "note":
            text = w.toPlainText().strip()
        else:
            text = w.text().strip()
        if kind in ("year", "int"):
            return int(text) if text else None
        return text or None

    def collect_changes(self) -> dict[str, Any]:
        if self._pid is None:
            return {}
        changes: dict[str, Any] = {}
        for key, *_rest in FIELDS:
            new, old = self._value_of(key), self._person.get(key)
            if _empty(old):
                old = None
            if new != old:
                changes[key] = new
        return changes

    def is_dirty(self) -> bool:
        return bool(self.collect_changes())

    def _show_photo(self, photo: Any) -> None:
        pix = pixmap_of(photo) if isinstance(photo, str) and photo else None
        if pix is None or pix.isNull():
            self.photo.setPixmap(QPixmap())
            self.photo.setText(tr("Chưa có ảnh"))
            self.photo.setCursor(Qt.CursorShape.ArrowCursor)
            self.has_photo = False
            return
        self.photo.setText("")
        self.photo.setPixmap(pix.scaled(94, 94, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.photo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.photo.setToolTip(tr("Bấm để xem ảnh lớn"))
        self.has_photo = True

    def _top_toggled(self, checked: bool) -> None:
        if not self._loading:
            self.topConfirmedToggled.emit(checked)

    def _changed(self, *_args: object) -> None:
        if self._loading:
            return
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        dirty = self.is_dirty() and not self._read_only
        self.btn_save.setEnabled(dirty)
        self.btn_revert.setEnabled(dirty)

    def save(self) -> bool:
        """Gửi thay đổi lên cửa sổ chính. Trả về True nếu có gì để lưu."""
        changes = self.collect_changes()
        if not changes or self._read_only:
            return False
        self.saveRequested.emit(changes)
        return True

    def revert(self) -> None:
        self._load_fields()
        self._refresh_buttons()

    def _load_fields(self) -> None:
        self._loading = True
        try:
            for key, _label, kind, _hint in FIELDS:
                w, value = self.widgets[key], self._person.get(key)
                if kind == "sex":
                    index = next((i for i, (_t, v) in enumerate(SEX_CHOICES) if v == value), 0)
                    w.setCurrentIndex(index)
                elif kind == "note":
                    w.setPlainText("" if _empty(value) else str(value))
                else:
                    w.setText("" if _empty(value) else str(value))
        finally:
            self._loading = False

    # ------------------------------------------------------------------ hiển thị một người
    @property
    def person_id(self) -> str | None:
        return self._pid

    def set_person(self, pid: str | None, person: dict[str, Any] | None, snap: Snapshot, *, read_only: bool) -> None:
        self._pid = pid
        self._person = dict(person or {})
        self._read_only = read_only
        has = pid is not None and person is not None
        if has:
            span = life_span_text(self._person)
            self.header.setText(display_name(self._person) + (f"\n{span}" if span else ""))
        else:
            self.header.setText(tr("Chưa chọn ai"))
        self._load_fields()
        self._show_photo(self._person.get("photo") if has else None)
        self.btn_photo.setEnabled(has and not read_only)
        self.btn_photo_clear.setEnabled(has and not read_only and bool(self._person.get("photo")))
        self._loading = True
        self.chk_top.setChecked(bool(self._person.get("top_confirmed")))
        self._loading = False
        self.chk_top.setEnabled(has and not read_only)
        self.chk_top.setVisible(has and not snap.parents(pid))
        for key, w in self.widgets.items():
            w.setEnabled(has and not read_only)
        if has:
            self.boxes[KIND_PARENT].fill(snap, snap.parents(pid), lambda q: snap.parent_child_note(q, pid))
            self.boxes[KIND_SPOUSE].fill(snap, snap.spouses_of(pid), lambda s: snap.spouse_note(pid, s))
            self.boxes[KIND_CHILD].fill(snap, snap.children(pid), lambda c: snap.parent_child_note(pid, c))
        else:
            for box in self.boxes.values():
                box.list.clear()
        for box in self.boxes.values():
            box.setEnabled(has)
            for b in (box.btn_new, box.btn_link, box.btn_note, box.btn_unlink):
                b.setEnabled(has and not read_only)
        self.btn_merge.setEnabled(has and not read_only)
        self.btn_delete.setEnabled(has and not read_only)
        self._refresh_buttons()
