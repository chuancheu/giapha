"""Các hộp thoại: thêm nhanh một người, chọn người, xem key, danh sách lỗi dữ liệu."""

from __future__ import annotations

from ..i18n import tr

from typing import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase, QGuiApplication, QRegularExpressionValidator
from PySide6.QtCore import QRegularExpression
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core import keyshare
from ..crypto.keys import KIND_FULL, KIND_VIEW, AccessKey
from ..core.graph import display_name, life_span_text, sort_key
from ..core.store import Snapshot
from ..core.validate import ERROR, INFO, Issue
from ..dedupe.normalize import normalize_text
from .person_editor import SEX_CHOICES

ROLE_PID = Qt.ItemDataRole.UserRole

SPOUSE_NOTE_SUGGESTIONS = [tr("Vợ"), tr("Chồng"), tr("Vợ cả"), tr("Vợ hai"), tr("Vợ ba"), tr("Vợ lẽ"), tr("Đã ly hôn"), tr("Ly thân")]
PARENT_CHILD_NOTE_SUGGESTIONS = [tr("Con đẻ"), tr("Con nuôi"), tr("Con riêng"), tr("Con ngoài giá thú"), tr("Con thừa tự (nối dõi)")]


def person_label(person: dict) -> str:
    span = life_span_text(person)
    return display_name(person) + (f"  ({span})" if span else "")


class QuickPersonDialog(QDialog):
    """Nhập nhanh họ tên, giới tính, năm sinh; tùy chọn liên kết thêm với một người có sẵn."""

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        *,
        name: str = "",
        sex: str | None = None,
        link_label: str | None = None,
        link_choices: Iterable[tuple[str, str]] = (),
        default_link: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(380)
        form = QFormLayout()
        self.name = QLineEdit(name)
        self.name.setPlaceholderText(tr("Họ và tên"))
        self.sex = QComboBox()
        for text, _v in SEX_CHOICES:
            self.sex.addItem(text)
        self.sex.setCurrentIndex(next((i for i, (_t, v) in enumerate(SEX_CHOICES) if v == sex), 0))
        self.birth_year = QLineEdit()
        self.birth_year.setPlaceholderText(tr("Năm sinh (nếu biết)"))
        self.birth_year.setValidator(QRegularExpressionValidator(QRegularExpression(r"^\d{0,4}$"), self))
        form.addRow(tr("Họ và tên"), self.name)
        form.addRow(tr("Giới tính"), self.sex)
        form.addRow(tr("Năm sinh"), self.birth_year)

        self.link: QComboBox | None = None
        self.link_check: QCheckBox | None = None
        choices = list(link_choices)
        if link_label and choices:
            self.link_check = QCheckBox(link_label)
            self.link = QComboBox()
            for label, pid in choices:
                self.link.addItem(label, pid)
            if default_link is not None:
                self.link.setCurrentIndex(max(0, self.link.findData(default_link)))
            self.link_check.setChecked(default_link is not None)
            self.link.setEnabled(self.link_check.isChecked())
            self.link_check.toggled.connect(self.link.setEnabled)
            form.addRow(self.link_check, self.link)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Thêm"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Hủy"))
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        self.error = QLabel("")
        self.error.setStyleSheet("color: #b3261e;")
        layout.addWidget(self.error)
        layout.addWidget(buttons)
        self.name.setFocus()
        self.name.setCursorPosition(len(self.name.text()))

    def _accept(self) -> None:
        if not self.name.text().strip():
            self.error.setText(tr("Vui lòng nhập họ tên."))
            return
        self.accept()

    def values(self) -> dict:
        year = self.birth_year.text().strip()
        link = None
        if self.link is not None and self.link_check is not None and self.link_check.isChecked():
            link = self.link.currentData()
        return {
            "name": self.name.text().strip(),
            "sex": SEX_CHOICES[self.sex.currentIndex()][1],
            "birth_year": int(year) if year else None,
            "link": link,
        }


class PersonPickerDialog(QDialog):
    """Chọn một người từ danh sách, tìm không phân biệt dấu."""

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        snap: Snapshot,
        *,
        exclude: Iterable[str] = (),
        only: Iterable[str] | None = None,
        hint: str = "",
        persons: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(420, 460)
        source = persons if persons is not None else snap.persons
        skip = set(exclude)
        allowed = set(only) if only is not None else None
        self._rows: list[tuple[str, str, str]] = []  # (pid, nhãn, chuỗi tìm kiếm)
        for pid in sorted(source, key=lambda p: sort_key(source[p], p)):
            if pid in skip or (allowed is not None and pid not in allowed):
                continue
            p = source[pid]
            self._rows.append((pid, person_label(p), normalize_text(f"{p.get('name') or ''} {p.get('other_names') or ''}")))

        layout = QVBoxLayout(self)
        if hint:
            label = QLabel(hint)
            label.setWordWrap(True)
            layout.addWidget(label)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Tìm theo tên (gõ không dấu cũng được)"))
        self.search.setClearButtonEnabled(True)
        self.list = QListWidget()
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Chọn"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Hủy"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.search.textChanged.connect(self._filter)
        self.list.itemDoubleClicked.connect(lambda _i: self.accept())
        self.list.currentItemChanged.connect(lambda cur, _prev: self.ok.setEnabled(cur is not None))
        self._filter("")
        self.search.setFocus()

    def _filter(self, text: str) -> None:
        tokens = normalize_text(text).split()
        self.list.clear()
        for pid, label, haystack in self._rows:
            if all(t in haystack for t in tokens):
                item = QListWidgetItem(label)
                item.setData(ROLE_PID, pid)
                self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        self.ok.setEnabled(self.list.count() > 0)

    def selected_id(self) -> str | None:
        item = self.list.currentItem()
        return item.data(ROLE_PID) if item is not None else None


class RelationNoteDialog(QDialog):
    """Ghi chú cho một quan hệ (ví dụ "vợ cả", "con nuôi"): chọn gợi ý hoặc tự gõ."""

    def __init__(self, parent: QWidget | None, title: str, description: str,
                 suggestions: list[str], current: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        label = QLabel(description)
        label.setWordWrap(True)
        layout.addWidget(label)
        self.combo = QComboBox()
        self.combo.setEditable(True)
        self.combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.combo.addItems(suggestions)
        edit = self.combo.lineEdit()
        edit.setMaxLength(200)
        edit.setPlaceholderText(tr("Chọn gợi ý hoặc tự gõ ghi chú"))
        self.combo.setCurrentText(current)
        layout.addWidget(self.combo)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Lưu"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Hủy"))
        self.btn_clear = buttons.addButton(tr("Xóa ghi chú"), QDialogButtonBox.ButtonRole.DestructiveRole)
        self.btn_clear.setEnabled(bool(current))
        self.btn_clear.clicked.connect(self._clear)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        edit.selectAll()
        self.combo.setFocus()

    def _clear(self) -> None:
        self.combo.setCurrentText("")
        self.accept()

    def note(self) -> str:
        return self.combo.currentText().strip()


class KeyDialog(QDialog):
    def __init__(self, parent: QWidget | None, *, key_text: str, view_key_text: str, can_write: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Key của phả hệ"))
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)

        def add_block(title: str, text: str, note: str) -> None:
            layout.addWidget(QLabel(f"<b>{title}</b>"))
            note_label = QLabel(note)
            note_label.setWordWrap(True)
            layout.addWidget(note_label)
            box = QPlainTextEdit(text)
            box.setReadOnly(True)
            box.setFont(mono)
            box.setMaximumHeight(60)
            layout.addWidget(box)
            row = QHBoxLayout()
            btn = QPushButton(tr("Sao chép"))
            btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(text))
            row.addStretch(1)
            row.addWidget(btn)
            layout.addLayout(row)

        if can_write:
            add_block(
                tr("Key chỉnh sửa"),
                key_text,
                tr("Ai có key này đều xem và sửa được phả hệ. Chỉ gửi cho người trong họ mà bạn tin tưởng, "
                "và hãy cất một bản dự phòng: mất key thì không thể khôi phục dữ liệu đã đồng bộ."),
            )
        add_block(
            tr("Key chỉ xem"),
            view_key_text,
            tr("Dùng cho người chỉ cần đọc: xem được toàn bộ phả hệ nhưng không thể sửa."),
        )
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr("Đóng"))
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        buttons.clicked.connect(lambda _b: self.accept())
        layout.addWidget(buttons)


class JoinDialog(QDialog):
    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Tham gia phả hệ bằng key"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        note = QLabel(
            tr("Dán key do người tạo phả hệ gửi cho bạn. Sau khi tham gia, dùng “Nhập gói đồng bộ” "
            "để lấy dữ liệu về máy.")
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        self.key = QLineEdit()
        self.key.setPlaceholderText("K1234-ABCDE-…")
        self.title = QLineEdit(tr("Gia phả"))
        form.addRow("Key", self.key)
        form.addRow(tr("Tên phả hệ"), self.title)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Tiếp tục"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Hủy"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class IssuesDialog(QDialog):
    personRequested = Signal(str)

    def __init__(self, parent: QWidget | None, issues: list[Issue], title: str = tr("Kiểm tra dữ liệu")) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(560, 380)
        layout = QVBoxLayout(self)
        errors = sum(1 for i in issues if i.severity == ERROR)
        hints = sum(1 for i in issues if i.severity == INFO)
        if hints == len(issues):
            summary = tr('Có {0} người chưa có cha/mẹ. Nếu còn thiếu, hãy thêm cha/mẹ; nếu đã là đời trên cùng thì xác nhận để không nhắc nữa. ', hints)
        else:
            summary = tr('Phát hiện {0} vấn đề ({1} lỗi, {2} cảnh báo). ', len(issues), errors, len(issues) - errors - hints)
        layout.addWidget(QLabel(summary + tr("Bấm đúp một dòng để chuyển tới người liên quan.")))
        self.list = QListWidget()
        for issue in issues:
            tag = tr("Lỗi") if issue.severity == ERROR else (tr("Gợi ý") if issue.severity == INFO else tr("Cảnh báo"))
            item = QListWidgetItem(f"[{tag}] {issue.message}")
            item.setData(ROLE_PID, issue.person_ids[0])
            self.list.addItem(item)
        self.list.itemDoubleClicked.connect(lambda it: self.personRequested.emit(it.data(ROLE_PID)))
        layout.addWidget(self.list, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr("Đóng"))
        buttons.clicked.connect(lambda _b: self.accept())
        layout.addWidget(buttons)


class PhotoDialog(QDialog):
    """Xem ảnh chân dung ở cỡ lớn."""

    def __init__(self, parent: QWidget | None, title: str, photo: str) -> None:
        super().__init__(parent)
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtGui import QPixmap  # noqa: F401
        from .photo import pixmap_of
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        label = QLabel()
        label.setAlignment(_Qt.AlignmentFlag.AlignCenter)
        label.setPixmap(pixmap_of(photo))
        layout.addWidget(label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr("Đóng"))
        buttons.clicked.connect(lambda _b: self.accept())
        layout.addWidget(buttons)


class SyncSettingsDialog(QDialog):
    """Bật/tắt đồng bộ qua máy chủ. Mặc định tắt; chỉ dùng khi người dùng muốn."""

    def __init__(self, parent: QWidget | None, url: str, auto: bool, last: str, can_write: bool) -> None:
        super().__init__(parent)
        from ..core.sync import HttpClient, SyncError, is_insecure, normalize_url
        self._HttpClient, self._SyncError, self._is_insecure, self._normalize = HttpClient, SyncError, is_insecure, normalize_url
        self.setWindowTitle(tr("Đồng bộ qua máy chủ (tùy chọn)"))
        self.setMinimumWidth(520)
        self.disable_requested = False
        layout = QVBoxLayout(self)
        intro = QLabel(
            tr("Đồng bộ là <b>tùy chọn</b>: bạn vẫn có thể dùng hoàn toàn trên máy hoặc chia sẻ bằng gói .gpsync.<br>"
            "Khi bật, ứng dụng chỉ gửi lên máy chủ các khối <b>đã mã hóa bằng key phả hệ</b>. Máy chủ không đọc được "
            "nội dung, không cần tài khoản, số điện thoại hay email.")
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://may-chu-gia-pha.example")
        self.auto = QCheckBox(tr("Tự động đồng bộ khi mở phả hệ và mỗi 5 phút"))
        self.auto.setChecked(auto)
        form.addRow(tr("Địa chỉ máy chủ"), self.url)
        form.addRow("", self.auto)
        layout.addLayout(form)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        if not can_write:
            note = QLabel(tr("Bạn đang dùng key chỉ xem: chỉ nhận được dữ liệu mới, không gửi lên được."))
            note.setWordWrap(True)
            layout.addWidget(note)
        if last:
            layout.addWidget(QLabel(tr('Lần đồng bộ gần nhất: {0}', last)))
        row = QHBoxLayout()
        self.btn_test = QPushButton(tr("Kiểm tra kết nối"))
        self.btn_off = QPushButton(tr("Tắt đồng bộ"))
        row.addWidget(self.btn_test)
        row.addWidget(self.btn_off)
        row.addStretch(1)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Lưu và đồng bộ"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Hủy"))
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.btn_off.setEnabled(bool(url))
        self.btn_off.clicked.connect(self._off)
        self.btn_test.clicked.connect(self._test)
        self.url.textChanged.connect(lambda _t: self._show_warning())
        self._show_warning()

    def _show_warning(self) -> None:
        text = self.url.text().strip()
        try:
            warn = bool(text) and self._is_insecure(self._normalize(text))
        except self._SyncError:
            warn = False
        self.info.setText(tr("Địa chỉ dùng http:// (không phải https://). Dữ liệu vẫn được mã hóa nhưng nên dùng https.") if warn else "")

    def _test(self) -> None:
        try:
            ok = self._HttpClient(self.url.text(), timeout=8).health()
            self.info.setText(tr("Kết nối được máy chủ.") if ok else tr("Máy chủ trả lời nhưng không đúng giao thức giapha."))
        except self._SyncError as exc:
            self.info.setText(str(exc))

    def _off(self) -> None:
        self.disable_requested = True
        self.accept()

    def _accept(self) -> None:
        try:
            self._normalize(self.url.text())
        except self._SyncError as exc:
            self.info.setText(str(exc))
            return
        self.accept()

    def values(self) -> tuple[str, bool]:
        return self._normalize(self.url.text()), self.auto.isChecked()


def _mono_box(text: str = "", *, read_only: bool = True, height: int = 90) -> QPlainTextEdit:
    box = QPlainTextEdit(text)
    box.setReadOnly(read_only)
    box.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
    box.setMaximumHeight(height)
    return box


def _copy_button(get_text) -> QPushButton:
    btn = QPushButton(tr("Sao chép"))
    btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(get_text()))
    return btn


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    return label


class RequestKeyDialog(QDialog):
    """Người muốn tham gia: tạo mã xin key, rồi dán mã cấp key nhận được."""

    def __init__(self, parent: QWidget | None, pending: list[keyshare.PendingRequest]) -> None:
        super().__init__(parent)
        self.pending = list(pending)
        self.grant: keyshare.Grant | None = None
        self.setWindowTitle(tr("Xin key tham gia phả hệ"))
        self.setMinimumWidth(580)
        layout = QVBoxLayout(self)
        layout.addWidget(_note(
            tr("<b>Bước 1.</b> Nhập tên gọi của bạn (để người giữ key biết là ai), bấm “Tạo mã xin key” rồi gửi mã cho người "
               "giữ key qua bất kỳ kênh nào. Mã này <b>không bí mật</b>.")
        ))
        row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText(tr("Ví dụ: Phan Văn A, con ông B ở Đà Nẵng"))
        self.btn_make = QPushButton(tr("Tạo mã xin key"))
        self.btn_make.clicked.connect(self._make)
        row.addWidget(self.name, 1)
        row.addWidget(self.btn_make)
        layout.addLayout(row)
        self.code_box = _mono_box()
        layout.addWidget(self.code_box)
        row2 = QHBoxLayout()
        self.fp_label = QLabel("")
        row2.addWidget(self.fp_label, 1)
        row2.addWidget(_copy_button(lambda: self.code_box.toPlainText()))
        layout.addLayout(row2)
        layout.addWidget(_note(
            tr("Hãy đọc <b>dấu vân tay</b> ở trên cho người giữ key qua điện thoại/video để họ đối chiếu (chống bị tráo mã).")
        ))
        layout.addSpacing(8)
        layout.addWidget(_note(tr("<b>Bước 2.</b> Dán mã cấp key mà họ gửi lại cho bạn.")))
        self.grant_box = _mono_box(read_only=False)
        self.grant_box.setPlaceholderText("G…")
        layout.addWidget(self.grant_box)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.btn_ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.btn_ok.setText(tr("Nhận key và tham gia"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Đóng"))
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if self.pending:
            self._show(self.pending[-1])

    def _show(self, request: keyshare.PendingRequest) -> None:
        self.code_box.setPlainText(request.code)
        self.fp_label.setText(tr("Dấu vân tay của bạn: <b>{0}</b>", request.fingerprint))

    def _make(self) -> None:
        try:
            request = keyshare.new_request(self.name.text())
        except keyshare.KeyShareError as exc:
            self.status.setText(str(exc))
            return
        self.pending.append(request)
        del self.pending[:-5]  # giữ tối đa 5 yêu cầu gần nhất
        self._show(request)
        self.status.setText(tr("Đã tạo mã. Hãy giữ cửa sổ phần mềm này (hoặc mở lại sau): máy bạn đang giữ khóa riêng để mở mã cấp key."))

    def _accept(self) -> None:
        try:
            self.grant, used = keyshare.open_grant(self.grant_box.toPlainText(), self.pending)
        except keyshare.KeyShareError as exc:
            self.status.setText(tr("Không nhận được: {0}", str(exc)))
            return
        self.pending = [p for p in self.pending if p != used]
        self.accept()


class GrantKeyDialog(QDialog):
    """Người giữ key: dán mã xin key, chọn quyền, tạo mã cấp key."""

    def __init__(self, parent: QWidget | None, access: AccessKey, title: str) -> None:
        super().__init__(parent)
        self.access, self.tree_title = access, title
        self.request: keyshare.KeyRequest | None = None
        self.setWindowTitle(tr("Cấp key cho người khác"))
        self.setMinimumWidth(580)
        layout = QVBoxLayout(self)
        layout.addWidget(_note(tr("<b>Bước 1.</b> Dán mã xin key mà người muốn tham gia gửi cho bạn.")))
        self.req_box = _mono_box(read_only=False, height=70)
        self.req_box.setPlaceholderText("R…")
        self.req_box.textChanged.connect(self._check)
        layout.addWidget(self.req_box)
        self.info = _note("")
        layout.addWidget(self.info)
        form = QFormLayout()
        self.role = QComboBox()
        if access.kind == KIND_FULL:
            self.role.addItem(tr("Chỉnh sửa (xem và sửa)"), KIND_FULL)
        self.role.addItem(tr("Chỉ xem"), KIND_VIEW)
        form.addRow(tr("Quyền cấp"), self.role)
        layout.addLayout(form)
        self.btn_make = QPushButton(tr("Tạo mã cấp key"))
        self.btn_make.setEnabled(False)
        self.btn_make.clicked.connect(self._make)
        layout.addWidget(self.btn_make, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addSpacing(6)
        layout.addWidget(_note(tr("<b>Bước 2.</b> Gửi mã cấp key này lại cho họ. Chỉ máy của họ mở được mã.")))
        self.grant_box = _mono_box(height=110)
        layout.addWidget(self.grant_box)
        row = QHBoxLayout()
        self.confirm_label = _note("")
        row.addWidget(self.confirm_label, 1)
        self.btn_copy = _copy_button(lambda: self.grant_box.toPlainText())
        row.addWidget(self.btn_copy)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr("Đóng"))
        buttons.rejected.connect(self.reject)
        buttons.clicked.connect(lambda _b: self.accept())
        layout.addWidget(buttons)

    def _check(self) -> None:
        self.grant_box.setPlainText("")
        self.confirm_label.setText("")
        text = self.req_box.toPlainText().strip()
        self.request = None
        self.btn_make.setEnabled(False)
        if not text:
            self.info.setText("")
            return
        try:
            self.request = keyshare.decode_request(text)
        except keyshare.KeyShareError as exc:
            self.info.setText(f"<span style='color:#b00020'>{exc}</span>")
            return
        req = self.request
        html = tr(
            "Người xin: <b>{0}</b><br>Dấu vân tay: <b>{1}</b><br>"
            "<i>Hãy gọi điện/video hỏi họ dấu vân tay hiển thị trên máy họ; chỉ cấp key nếu khớp.</i>",
            req.name, req.fingerprint,
        )
        if req.is_stale():
            html += "<br><span style='color:#b00020'>" + tr("Mã xin này đã tạo quá 14 ngày; nên nhờ họ tạo mã mới.") + "</span>"
        self.info.setText(html)
        self.btn_make.setEnabled(True)

    def _make(self) -> None:
        if self.request is None:
            return
        kind = self.role.currentData()
        access = self.access if kind == self.access.kind else self.access.view_only()
        code, sas = keyshare.make_grant(self.request, access, self.tree_title)
        self.grant_box.setPlainText(code)
        self.confirm_label.setText(
            tr("Mã xác nhận: <b>{0}</b><br>Khi họ nhận key, máy họ hiện cùng mã này. Hãy hỏi họ; nếu khác, đừng tin mã đó.", sas)
        )
