"""Cửa sổ chính: danh sách người, phả đồ, bảng chỉnh sửa, và các thao tác trên phả hệ."""

from __future__ import annotations

import json

from ..i18n import LANGUAGES, language, tr, tr_in

from pathlib import Path
from typing import Callable

import threading
import time

from PySide6.QtCore import QByteArray, QSettings, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDockWidget,
    QFileDialog,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .. import APP_TITLE, CONTACTS, FREE_NOTICE, LICENSE_NOTICE, __author__, __version__
from ..core.bundle import BundleError, export_bundle, import_bundle
from ..core.graph import display_name, would_create_cycle
from ..core.ops import REL_PARENT_CHILD, REL_SPOUSE
from ..core import keyshare
from ..core.project import Project, ProjectError
from ..core.store import Snapshot
from ..core import sync as relay_sync
from ..core.validate import check, lacks_parents, missing_ancestors
from ..dedupe.normalize import normalize_text
from ..layout import MODE_ANCESTORS, MODE_DESCENDANTS, MODE_FULL, Layout, layout_tree
from .dialogs import (
    PARENT_CHILD_NOTE_SUGGESTIONS,
    SPOUSE_NOTE_SUGGESTIONS,
    IssuesDialog,
    PhotoDialog,
    SyncSettingsDialog,
    JoinDialog,
    KeyDialog,
    GrantKeyDialog,
    PersonPickerDialog,
    QuickPersonDialog,
    RelationNoteDialog,
    RequestKeyDialog,
    person_label,
)
from .person_editor import KIND_CHILD, KIND_PARENT, KIND_SPOUSE, PersonEditor
from .icon import app_icon
from .photo import FILE_FILTER, PhotoError, load_photo_file
from .tree_view import TreeView

_UNSET = object()
GPA_FILTER = tr("Phả hệ giapha (*.gpa)")
BUNDLE_FILTER = tr("Gói đồng bộ giapha (*.gpsync)")
MAX_BUNDLE_BYTES = 512 * 1024 * 1024

DEPTH_CHOICES = [(tr("Tất cả các đời"), None), (tr("1 đời"), 1), (tr("2 đời"), 2), (tr("3 đời"), 3), (tr("4 đời"), 4),
                 (tr("5 đời"), 5), (tr("6 đời"), 6), (tr("8 đời"), 8), (tr("10 đời"), 10)]
MODE_CHOICES = [(tr("Toàn bộ phả hệ"), MODE_FULL), (tr("Hậu duệ của người đang chọn"), MODE_DESCENDANTS),
                (tr("Tổ tiên của người đang chọn"), MODE_ANCESTORS)]


class PersonList(QWidget):
    """Danh sách mọi người, có ô tìm kiếm không phân biệt dấu."""

    from PySide6.QtCore import Signal as _Signal

    personSelected = _Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Tìm theo tên…"))
        self.search.setClearButtonEnabled(True)
        self.list = QListWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        self.count = QLabel("")
        layout.addWidget(self.count)
        self._rows: list[tuple[str, str, str]] = []
        self._selected: str | None = None
        self.search.textChanged.connect(lambda _t: self._refill())
        self.list.currentItemChanged.connect(self._on_current)

    def set_persons(self, snap: Snapshot, selected: str | None) -> None:
        self._selected = selected
        self._rows = [
            (pid, person_label(p), normalize_text(f"{p.get('name') or ''} {p.get('other_names') or ''}"))
            for pid, p in sorted(snap.persons.items(), key=lambda kv: normalize_text(str(kv[1].get("name") or "")) + kv[0])
        ]
        self._refill()

    def select(self, pid: str | None) -> None:
        self._selected = pid
        self.list.blockSignals(True)
        try:
            self.list.clearSelection()
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.ItemDataRole.UserRole) == pid:
                    self.list.setCurrentRow(i)
                    break
            else:
                self.list.setCurrentRow(-1)
        finally:
            self.list.blockSignals(False)

    def _refill(self) -> None:
        tokens = normalize_text(self.search.text()).split()
        self.list.blockSignals(True)
        try:
            self.list.clear()
            for pid, label, hay in self._rows:
                if all(t in hay for t in tokens):
                    item = QListWidgetItem(label)
                    item.setData(Qt.ItemDataRole.UserRole, pid)
                    self.list.addItem(item)
                    if pid == self._selected:
                        self.list.setCurrentItem(item)
        finally:
            self.list.blockSignals(False)
        self.count.setText(tr('{0} / {1} người', self.list.count(), len(self._rows)))

    def _on_current(self, current: QListWidgetItem | None, _prev: object) -> None:
        if current is not None:
            self.personSelected.emit(current.data(Qt.ItemDataRole.UserRole))


class MainWindow(QMainWindow):
    syncFinished = Signal(object, object, object, bool)   # (project, job, lỗi hoặc None, im lặng)

    def __init__(self, settings: QSettings | None = None) -> None:
        super().__init__()
        self._syncing = False
        self._auto_synced_for: str | None = None
        self.sync_timer = QTimer(self)
        self.sync_timer.setInterval(5 * 60 * 1000)
        self.sync_timer.timeout.connect(lambda: self.sync_now(quiet=True))
        self.syncFinished.connect(self._on_sync_done)
        self.settings = settings
        self.project: Project | None = None
        self.snap = Snapshot()
        self.layout_ = Layout()
        self.selected: str | None = None
        self.focus: str | None = None
        self.mode = MODE_FULL
        self.max_depth: int | None = None
        self.resize(1360, 820)
        self.setWindowIcon(app_icon())

        self.view = TreeView()
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_welcome())
        self.stack.addWidget(self.view)
        self.setCentralWidget(self.stack)

        self.person_list = PersonList()
        left = QDockWidget(tr("Danh sách"), self)
        left.setObjectName("dock-list")
        left.setWidget(self.person_list)
        left.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, left)

        self.editor = PersonEditor()
        right = QDockWidget(tr("Thông tin"), self)
        right.setObjectName("dock-editor")
        right.setWidget(self.editor)
        right.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, right)
        self.docks = (left, right)
        left.setMinimumWidth(230)
        right.setMinimumWidth(340)

        self.status_label = QLabel("")
        self.statusBar().addPermanentWidget(self.status_label)

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._connect()
        self._update_state()
        if settings is not None:
            geometry = settings.value("geometry")
            if isinstance(geometry, QByteArray):
                self.restoreGeometry(geometry)
            self.act_rel_buttons.setChecked(str(settings.value("relation_buttons", "true")).lower() != "false")
            self.act_ancestor_hints.setChecked(str(settings.value("ancestor_hints", "true")).lower() != "false")
            self._reopen_last()

    # ================================================================== dựng giao diện
    def _build_welcome(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addStretch(2)
        title = QLabel(tr(APP_TITLE))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 30px; font-weight: 600;")
        sub = QLabel(
            tr("Lập và lưu gia phả dòng họ trên máy của bạn.\n"
            "Mỗi phả hệ có một key; ai có key đều có thể cùng chỉnh sửa.")
        )
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        layout.addWidget(sub)
        layout.addSpacing(18)
        self.welcome_buttons: list[QPushButton] = []
        for text, slot_name in (
            (tr("Tạo phả hệ mới"), "act_new"),
            (tr("Mở phả hệ đã có…"), "act_open"),
            (tr("Tham gia bằng key…"), "act_join"),
            (tr("Xin key tham gia…"), "act_request_key"),
        ):
            button = QPushButton(text)
            button.setMinimumHeight(36)
            button.setMaximumWidth(280)
            button.clicked.connect(lambda _c=False, n=slot_name: getattr(self, n)())
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignCenter)
            self.welcome_buttons.append(button)
        layout.addSpacing(24)
        foot = QLabel(tr('{0}\nTác giả: {1} · ', tr(FREE_NOTICE), __author__) + " · ".join(f"{l}: {v}" for l, v in CONTACTS))
        foot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        foot.setStyleSheet("color: #5f5b52;")
        layout.addWidget(foot)
        layout.addStretch(3)
        return page

    def _action(self, text: str, slot: Callable[[], None], shortcut: str | QKeySequence.StandardKey | None = None) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(lambda _checked=False: slot())
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        return action

    def _edit(self, label: str):
        """Gom các chỉnh sửa trong khối `with` thành một bước hoàn tác."""
        return self.project.store.group(label)

    def _build_actions(self) -> None:
        a = self._action
        self.act_new_ = a(tr("Phả hệ mới…"), self.act_new, "Ctrl+N")
        self.act_open_ = a(tr("Mở…"), self.act_open, "Ctrl+O")
        self.act_join_ = a(tr("Tham gia bằng key…"), self.act_join)
        self.act_request_ = a(tr("Xin key tham gia…"), self.act_request_key)
        self.act_grant_ = a(tr("Cấp key cho người khác…"), self.act_grant_key)
        self.act_close_ = a(tr("Đóng phả hệ"), self.close_project)
        self.act_png = a(tr("Xuất ảnh PNG…"), self.act_export_png)
        self.act_pdf = a(tr("Xuất PDF…"), self.act_export_pdf)
        self.act_bundle_out = a(tr("Xuất gói đồng bộ…"), self.act_export_bundle)
        self.act_bundle_in = a(tr("Nhập gói đồng bộ…"), self.act_import_bundle)
        self.act_quit = a(tr("Thoát"), self.close, "Ctrl+Q")
        self.act_add = a(tr("Thêm người"), self.act_add_person, "Ctrl+Shift+N")
        self.act_save = a(tr("Lưu thay đổi của người đang chọn"), self.act_save_editor, "Ctrl+S")
        self.act_undo_ = a(tr("Hoàn tác"), self.act_undo, QKeySequence.StandardKey.Undo)
        self.act_redo_ = a(tr("Làm lại"), self.act_redo)
        self.act_redo_.setShortcuts([QKeySequence(QKeySequence.StandardKey.Redo), QKeySequence("Ctrl+Y")])
        self.act_add_child_ = a(tr("Thêm con"), self.act_add_child)
        self.act_add_spouse_ = a(tr("Thêm vợ/chồng"), self.act_add_spouse)
        self.act_add_parent_ = a(tr("Thêm cha/mẹ"), self.act_add_parent)
        self.act_delete_ = a(tr("Xóa người đang chọn"), self.act_delete)
        self.act_restore_ = a(tr("Khôi phục người đã xóa…"), self.act_restore)
        self.act_find = a(tr("Tìm người"), lambda: self.person_list.search.setFocus(), "Ctrl+F")
        self.act_zoom_in_ = a(tr("Phóng to"), self.view.zoom_in, "Ctrl++")
        self.act_zoom_out_ = a(tr("Thu nhỏ"), self.view.zoom_out, "Ctrl+-")
        self.act_fit_ = a(tr("Vừa khung hình"), self.view.fit, "Ctrl+0")
        self.act_key_ = a(tr("Key của phả hệ…"), self.act_show_key)
        self.act_rename = a(tr("Đổi tên phả hệ…"), self.act_rename_project)
        self.act_check_ = a(tr("Kiểm tra dữ liệu…"), self.act_check_data)
        self.act_about = a(tr("Giới thiệu"), self.act_show_about)
        self.act_rel_buttons = QAction(tr("Nút ghi chú quan hệ"), self)
        self.act_rel_buttons.setCheckable(True)
        self.act_rel_buttons.setChecked(True)
        self.act_rel_buttons.setToolTip(tr("Hiện nút “+” trên đường nối để ghi chú quan hệ (vợ cả, con nuôi...)"))
        self.act_rel_buttons.toggled.connect(self._on_rel_buttons_toggled)
        self.act_sync = a(tr("Đồng bộ"), self.act_sync_clicked)
        self.act_sync.setToolTip(tr("Đồng bộ phả hệ qua máy chủ (tùy chọn). Dữ liệu gửi đi đã được mã hóa bằng key."))
        self.act_sync_settings = a(tr("Cài đặt đồng bộ…"), self.act_show_sync_settings)
        self.act_ancestor_hints = QAction(tr("Nhắc người còn thiếu cha/mẹ"), self)
        self.act_ancestor_hints.setCheckable(True)
        self.act_ancestor_hints.setChecked(True)
        self.act_ancestor_hints.setToolTip(tr("Hiện nút ↑ trên ô của người chưa có cha/mẹ để bạn thêm lên trên nếu lỡ quên"))
        self.act_ancestor_hints.toggled.connect(self._on_ancestor_hints_toggled)
        self.act_check_missing = a(tr("Rà soát người thiếu cha/mẹ…"), self.act_review_missing_parents)
        self._project_actions = [
            self.act_ancestor_hints, self.act_check_missing, self.act_sync, self.act_sync_settings,
            self.act_rel_buttons, self.act_bundle_in,  # nhập gói là nhận dữ liệu của người khác, người chỉ xem cũng cần
            self.act_close_, self.act_png, self.act_pdf, self.act_bundle_out, self.act_find,
            self.act_zoom_in_, self.act_zoom_out_, self.act_fit_, self.act_key_, self.act_grant_, self.act_rename,
            self.act_check_,
        ]
        self._write_actions = [
            self.act_add, self.act_save, self.act_add_child_, self.act_add_spouse_,
            self.act_add_parent_, self.act_delete_, self.act_restore_,
        ]

    def _build_menus(self) -> None:
        bar = self.menuBar()
        file_menu = bar.addMenu(tr("&Tệp"))
        for act in (self.act_new_, self.act_open_, self.act_join_, self.act_request_, self.act_close_):
            file_menu.addAction(act)
        file_menu.addSeparator()
        for act in (self.act_png, self.act_pdf):
            file_menu.addAction(act)
        file_menu.addSeparator()
        for act in (self.act_bundle_out, self.act_bundle_in):
            file_menu.addAction(act)
        file_menu.addSeparator()
        file_menu.addAction(self.act_sync)
        file_menu.addAction(self.act_sync_settings)
        file_menu.addSeparator()
        file_menu.addAction(self.act_quit)

        edit_menu = bar.addMenu(tr("&Chỉnh sửa"))
        edit_menu.addAction(self.act_undo_)
        edit_menu.addAction(self.act_redo_)
        edit_menu.addSeparator()
        for act in (self.act_add, self.act_add_child_, self.act_add_spouse_, self.act_add_parent_):
            edit_menu.addAction(act)
        edit_menu.addSeparator()
        for act in (self.act_save, self.act_delete_, self.act_restore_):
            edit_menu.addAction(act)
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_find)

        view_menu = bar.addMenu(tr('&Xem'))
        for act in (self.act_zoom_in_, self.act_zoom_out_, self.act_fit_):
            view_menu.addAction(act)
        view_menu.addSeparator()
        view_menu.addAction(self.act_rel_buttons)
        view_menu.addAction(self.act_ancestor_hints)

        tree_menu = bar.addMenu(tr("&Phả hệ"))
        for act in (self.act_key_, self.act_grant_, self.act_rename, self.act_check_, self.act_check_missing):
            tree_menu.addAction(act)

        help_menu = bar.addMenu(tr("&Trợ giúp"))
        lang_menu = help_menu.addMenu("Ngôn ngữ / Language / 语言")
        self.lang_group = QActionGroup(self)
        self.lang_actions = {}
        for code, name in LANGUAGES.items():
            act = QAction(name, self, checkable=True)
            act.setChecked(code == language())
            act.triggered.connect(lambda _c=False, c=code: self.set_ui_language(c))
            self.lang_group.addAction(act)
            lang_menu.addAction(act)
            self.lang_actions[code] = act
        help_menu.addAction(self.act_about)

    def _build_toolbar(self) -> None:
        bar = QToolBar(tr("Công cụ"), self)
        bar.setObjectName("toolbar-main")
        bar.setMovable(False)
        self.addToolBar(bar)
        bar.addAction(self.act_add)
        bar.addSeparator()
        self.mode_box = QComboBox()
        for text, _m in MODE_CHOICES:
            self.mode_box.addItem(text)
        self.depth_box = QComboBox()
        for text, _d in DEPTH_CHOICES:
            self.depth_box.addItem(text)
        bar.addWidget(QLabel(tr(" Hiển thị: ")))
        bar.addWidget(self.mode_box)
        bar.addWidget(QLabel(tr("  Số đời: ")))
        bar.addWidget(self.depth_box)
        bar.addSeparator()
        for act in (self.act_zoom_out_, self.act_zoom_in_, self.act_fit_):
            bar.addAction(act)
        bar.addSeparator()
        bar.addAction(self.act_rel_buttons)
        bar.addAction(self.act_ancestor_hints)
        bar.addSeparator()
        bar.addAction(self.act_sync)
        self.toolbar = bar

    def _connect(self) -> None:
        self.view.personClicked.connect(self._on_tree_click)
        self.view.personDoubleClicked.connect(self._on_tree_double_click)
        self.view.contextRequested.connect(self._on_tree_context)
        self.view.relationClicked.connect(self._on_relation_clicked)
        self.view.ancestorHintClicked.connect(self._on_ancestor_hint_clicked)
        self.person_list.personSelected.connect(lambda pid: self.select_person(pid, center=True))
        ed = self.editor
        ed.saveRequested.connect(self._on_editor_save)
        ed.addNewRequested.connect(self._on_editor_add_new)
        ed.linkRequested.connect(self._on_editor_link)
        ed.unlinkRequested.connect(self.act_unlink)
        ed.relationNoteRequested.connect(self._on_editor_relation_note)
        ed.topConfirmedToggled.connect(self._on_editor_top_confirmed)
        ed.photoChooseRequested.connect(lambda: self.act_choose_photo())
        ed.photoClearRequested.connect(lambda: self.act_clear_photo())
        ed.photoViewRequested.connect(lambda: self.act_view_photo())
        ed.jumpRequested.connect(lambda pid: self.select_person(pid, center=True))
        ed.mergeRequested.connect(self.act_merge)
        ed.deleteRequested.connect(self.act_delete)
        self.mode_box.currentIndexChanged.connect(self._on_mode_changed)
        self.depth_box.currentIndexChanged.connect(self._on_depth_changed)

    # ================================================================== thông báo (dễ thay trong test)
    def _warn(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    def _info(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    def _confirm(self, title: str, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=self)
        yes = box.addButton(tr("Đồng ý"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("Hủy"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is yes

    # ================================================================== trạng thái
    @property
    def can_write(self) -> bool:
        return self.project is not None and self.project.can_write

    def _need_write(self) -> bool:
        if self.project is None:
            return False
        if not self.project.can_write:
            self._warn(tr("Chỉ xem"), tr("Phả hệ này đang mở bằng key chỉ xem nên không thể chỉnh sửa."))
            return False
        return True

    def _update_state(self) -> None:
        has = self.project is not None
        for act in self._project_actions:
            act.setEnabled(has)
        for act in self._write_actions:
            act.setEnabled(has and self.can_write)
        self.mode_box.setEnabled(has)
        self.depth_box.setEnabled(has and self.mode != MODE_FULL)
        for dock in self.docks:
            dock.setVisible(has)
        self.stack.setCurrentIndex(1 if has else 0)
        if has:
            suffix = "" if self.can_write else tr(" (chỉ xem)")
            self.setWindowTitle(f"{self.project.title}{suffix} — {tr(APP_TITLE)}")
        else:
            self.setWindowTitle(tr(APP_TITLE))
            self.status_label.setText("")
        self._update_undo_actions()
        self._apply_sync_settings()

    # ================================================================== dự án
    def _reopen_last(self) -> None:
        last = self.settings.value("last_path") if self.settings else None
        if isinstance(last, str) and last and Path(last).is_file():
            try:
                self.open_project(last, quiet=True)
            except ProjectError:
                pass

    def open_project(self, path: str, *, quiet: bool = False) -> bool:
        try:
            project = Project.open(path)
        except ProjectError as exc:
            if quiet:
                raise
            self._warn(tr("Không mở được"), str(exc))
            return False
        self._set_project(project)
        return True

    def _set_project(self, project: Project) -> None:
        self.close_project()
        self.project = project
        self.selected = self.focus = None
        self.mode = MODE_FULL
        for box, index in ((self.mode_box, 0), (self.depth_box, 0)):
            box.blockSignals(True)
            box.setCurrentIndex(index)
            box.blockSignals(False)
        self.max_depth = None
        if self.settings is not None:
            self.settings.setValue("last_path", project.path)
        self._update_state()
        self.reload(fit=True)

    def close_project(self) -> None:
        if self.project is None:
            return
        self._flush_editor()
        self.project.close()
        self.project = None
        self.snap = Snapshot()
        self.selected = self.focus = None
        self.view.set_layout(Layout(), self.snap)
        self.person_list.set_persons(self.snap, None)
        self.editor.set_person(None, None, self.snap, read_only=False)
        self._update_state()

    def act_new(self) -> None:
        title, ok = QInputDialog.getText(self, tr("Phả hệ mới"), tr("Tên phả hệ (ví dụ: Họ Nguyễn - Nam Định):"))
        if not ok:
            return
        path, _f = QFileDialog.getSaveFileName(self, tr("Lưu phả hệ"), f"{title.strip() or 'gia-pha'}.gpa", GPA_FILTER)
        if not path:
            return
        self.create_project(path, title)

    def create_project(self, path: str, title: str) -> bool:
        if not path.lower().endswith(".gpa"):
            path += ".gpa"
        try:
            project = Project.create(path, title)
        except ProjectError as exc:
            self._warn(tr("Không tạo được"), str(exc))
            return False
        self._set_project(project)
        self.act_show_key(first_time=True)
        return True

    def act_open(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, tr("Mở phả hệ"), "", GPA_FILTER)
        if path:
            self.open_project(path)

    def act_join(self) -> None:
        dialog = JoinDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        path, _f = QFileDialog.getSaveFileName(
            self, tr("Lưu phả hệ trên máy này"), f"{dialog.title.text().strip() or 'gia-pha'}.gpa", GPA_FILTER
        )
        if path:
            self.join_project(path, dialog.key.text(), dialog.title.text())

    def join_project(self, path: str, key_text: str, title: str) -> bool:
        if not path.lower().endswith(".gpa"):
            path += ".gpa"
        try:
            project = Project.join(path, key_text, title)
        except ProjectError as exc:
            self._warn(tr("Không tham gia được"), str(exc))
            return False
        self._set_project(project)
        self._info(tr("Đã tham gia"), tr("Đã tạo phả hệ trống trên máy này với key của bạn.\n"
                                  "Dùng Tệp → Nhập gói đồng bộ để lấy dữ liệu từ người trong họ."))
        return True

    # ------------------------------------------------------------------ xin / cấp key
    def _load_pending(self) -> list[keyshare.PendingRequest]:
        if self.settings is None:
            return list(getattr(self, "_pending_mem", []))
        try:
            raw = json.loads(str(self.settings.value("pending_key_requests", "[]")))
            return [keyshare.PendingRequest.from_dict(d) for d in raw]
        except (ValueError, TypeError, keyshare.KeyShareError):
            return []

    def _save_pending(self, pending: list[keyshare.PendingRequest]) -> None:
        self._pending_mem = list(pending)
        if self.settings is not None:
            self.settings.setValue("pending_key_requests", json.dumps([p.to_dict() for p in pending]))

    def act_request_key(self) -> None:
        """Người muốn tham gia: tạo mã xin key, nhận mã cấp key, tạo phả hệ trống bằng key đó."""
        dialog = RequestKeyDialog(self, self._load_pending())
        result = dialog.exec()
        self._save_pending(dialog.pending)
        if result != QDialog.DialogCode.Accepted or dialog.grant is None:
            return
        grant = dialog.grant
        if not self._confirm(
            tr("Đối chiếu mã xác nhận"),
            tr("Mã xác nhận: {0}\n\nHãy hỏi người cấp key xem máy họ có hiện đúng mã này không. "
               "Chỉ chọn Có nếu khớp.", grant.confirmation),
        ):
            self._warn(tr("Đã hủy"), tr("Mã xác nhận không khớp nên key không được dùng. Hãy tạo mã xin key mới."))
            return
        title = grant.title or tr("Gia phả")
        path, _f = QFileDialog.getSaveFileName(self, tr("Lưu phả hệ trên máy này"), f"{title}.gpa", GPA_FILTER)
        if path:
            self.join_project(path, grant.access.encode(), title)

    def act_grant_key(self) -> None:
        """Người giữ key: cấp key (chỉnh sửa hoặc chỉ xem) cho người xin, mã hóa riêng cho máy họ."""
        if self.project is None:
            return
        GrantKeyDialog(self, self.project.key, self.project.title).exec()

    def act_show_key(self, *, first_time: bool = False) -> None:
        if self.project is None:
            return
        dialog = KeyDialog(self, key_text=self.project.key_text, view_key_text=self.project.view_key_text,
                           can_write=self.can_write)
        if first_time:
            dialog.setWindowTitle(tr("Phả hệ đã được tạo — hãy lưu key này"))
        dialog.exec()

    def act_rename_project(self) -> None:
        if self.project is None:
            return
        title, ok = QInputDialog.getText(self, tr("Đổi tên phả hệ"), tr("Tên phả hệ:"), text=self.project.title)
        if ok and title.strip():
            self.project.title = title
            self._update_state()

    # ================================================================== đồng bộ qua tệp / xuất
    def act_export_bundle(self) -> None:
        if self.project is None:
            return
        self._flush_editor()
        default = f"{self.project.title}.gpsync"
        path, _f = QFileDialog.getSaveFileName(self, tr("Xuất gói đồng bộ"), default, BUNDLE_FILTER)
        if path:
            self.export_bundle_to(path)

    def export_bundle_to(self, path: str) -> None:
        assert self.project is not None
        if not path.lower().endswith(".gpsync"):
            path += ".gpsync"
        Path(path).write_bytes(export_bundle(self.project.store, self.project.keys))
        self.statusBar().showMessage(tr('Đã xuất gói đồng bộ: {0}', path), 6000)

    def act_import_bundle(self) -> None:
        if self.project is None:
            return
        path, _f = QFileDialog.getOpenFileName(self, tr("Nhập gói đồng bộ"), "", BUNDLE_FILTER)
        if path:
            self.import_bundle_from(path)

    def import_bundle_from(self, path: str) -> bool:
        if self.project is None:
            return False
        self._flush_editor()
        try:
            size = Path(path).stat().st_size
            if size > MAX_BUNDLE_BYTES:
                raise BundleError(tr("tệp quá lớn"))
            result = import_bundle(self.project.store, self.project.keys, Path(path).read_bytes())
        except (BundleError, OSError) as exc:
            self._warn(tr("Không nhập được"), str(exc))
            return False
        self.reload(fit=not self.snap.persons)
        self._info(
            tr("Đã nhập gói đồng bộ"),
            tr('Thay đổi mới: {0}\nĐã có sẵn: {1}\nBị bỏ qua (hỏng/không hợp lệ): {2}', result.applied, result.duplicates, result.rejected),
        )
        return True

    def act_export_png(self) -> None:
        if self.project is None:
            return
        path, _f = QFileDialog.getSaveFileName(self, tr("Xuất ảnh"), f"{self.project.title}.png", tr("Ảnh PNG (*.png)"))
        if path:
            self.export_png_to(path)

    def export_png_to(self, path: str, scale: float = 1.5) -> bool:
        try:
            image = self.view.render_image(scale)
        except ValueError as exc:
            self._warn(tr("Không xuất được"), str(exc))
            return False
        if not path.lower().endswith(".png"):
            path += ".png"
        if not image.save(path, "PNG"):
            self._warn(tr("Không xuất được"), tr('Không ghi được tệp: {0}', path))
            return False
        self.statusBar().showMessage(tr('Đã xuất ảnh: {0}', path), 6000)
        return True

    def act_export_pdf(self) -> None:
        if self.project is None:
            return
        path, _f = QFileDialog.getSaveFileName(self, tr("Xuất PDF"), f"{self.project.title}.pdf", "PDF (*.pdf)")
        if path:
            self.export_pdf_to(path)

    def export_pdf_to(self, path: str) -> bool:
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            self.view.export_pdf(path, self.project.title if self.project else tr(APP_TITLE))
        except ValueError as exc:
            self._warn(tr("Không xuất được"), str(exc))
            return False
        self.statusBar().showMessage(tr('Đã xuất PDF: {0}', path), 6000)
        return True

    # ================================================================== hiển thị
    def reload(self, *, select: object = _UNSET, center: bool = False, fit: bool = False) -> None:
        if self.project is None:
            return
        self.snap = self.project.store.snapshot()
        if select is not _UNSET:
            self.selected = select  # type: ignore[assignment]
        if self.selected not in self.snap.persons:
            self.selected = None
        if self.mode != MODE_FULL and self.focus not in self.snap.persons:
            self.focus = self.selected
        self._relayout(fit=fit)
        self.person_list.set_persons(self.snap, self.selected)
        self._show_selection(center=center)
        self._update_status()
        self._update_undo_actions()

    def _relayout(self, *, fit: bool = False) -> None:
        mode = self.mode
        if mode != MODE_FULL and self.focus not in self.snap.persons:
            mode = MODE_FULL  # chưa có ai để làm gốc: tạm hiện toàn bộ
        self.layout_ = layout_tree(self.snap, mode, self.focus, self.max_depth)
        self.view.set_layout(self.layout_, self.snap, keep_view=not fit)
        self.view.set_selected(self.selected)

    def _show_selection(self, *, center: bool) -> None:
        pid = self.selected
        if pid is not None and self.mode != MODE_FULL and pid not in self.layout_:
            self.focus = pid
            self._relayout(fit=False)
        self.view.set_selected(pid)
        self.person_list.select(pid)
        person = self.snap.persons.get(pid) if pid else None
        self.editor.set_person(pid, person, self.snap, read_only=not self.can_write)
        if center and pid is not None:
            self.view.center_on_person(pid)

    def _update_status(self) -> None:
        text = (tr('{0} người · {1} quan hệ cha mẹ–con · {2} cặp vợ chồng', len(self.snap.persons), len(self.snap.parent_child), len(self.snap.spouses)))
        if not self.can_write:
            text += tr(" · chỉ xem")
        self.status_label.setText(text)

    def select_person(self, pid: str | None, *, center: bool = True) -> None:
        if self.project is None or (pid == self.selected and not center):
            return
        if self._flush_editor():
            self.reload(select=pid, center=center)
            return
        self.selected = pid if pid in self.snap.persons else None
        self._show_selection(center=center)

    def _on_tree_click(self, pid: str) -> None:
        self.select_person(pid, center=False)

    def _on_tree_double_click(self, pid: str) -> None:
        if self.mode != MODE_FULL and pid != self.focus:
            self._flush_editor()
            self.selected = self.focus = pid
            self._relayout(fit=False)
            self._show_selection(center=True)
        else:
            self.select_person(pid, center=True)

    def _on_mode_changed(self, index: int) -> None:
        self.mode = MODE_CHOICES[index][1]
        if self.mode != MODE_FULL:
            self.focus = self.selected or self.focus
        self._update_state_depth()
        self._relayout(fit=True)
        self._show_selection(center=False)

    def _on_depth_changed(self, index: int) -> None:
        self.max_depth = DEPTH_CHOICES[index][1]
        self._relayout(fit=True)

    def _update_state_depth(self) -> None:
        self.depth_box.setEnabled(self.project is not None and self.mode != MODE_FULL)

    def set_mode(self, mode: str, focus: str | None = None) -> None:
        index = next(i for i, (_t, m) in enumerate(MODE_CHOICES) if m == mode)
        if focus is not None:
            self.selected = focus
        self.mode_box.setCurrentIndex(index) if self.mode_box.currentIndex() != index else self._on_mode_changed(index)

    def _on_tree_context(self, pid: str, pos) -> None:
        self.select_person(pid, center=False)
        menu = QMenu(self)
        for text, slot in (
            (tr("Thêm con"), lambda: self.act_add_child(pid)),
            (tr("Thêm vợ/chồng"), lambda: self.act_add_spouse(pid)),
            (tr("Thêm cha/mẹ"), lambda: self.act_add_parent(pid)),
        ):
            action = menu.addAction(text)
            action.setEnabled(self.can_write)
            action.triggered.connect(lambda _c=False, s=slot: s())
        if lacks_parents(self.snap, pid):
            confirm = menu.addAction(tr("Đây là đời trên cùng (không nhắc thêm cha/mẹ)"))
            confirm.setEnabled(self.can_write)
            confirm.triggered.connect(lambda _c=False: self.set_top_confirmed(pid, True))
        photo_action = menu.addAction(tr("Chọn ảnh chân dung…"))
        photo_action.setEnabled(self.can_write)
        photo_action.triggered.connect(lambda _c=False: self.act_choose_photo(pid))
        menu.addSeparator()
        menu.addAction(tr("Xem hậu duệ")).triggered.connect(lambda _c=False: self.set_mode(MODE_DESCENDANTS, pid))
        menu.addAction(tr("Xem tổ tiên")).triggered.connect(lambda _c=False: self.set_mode(MODE_ANCESTORS, pid))
        menu.addAction(tr("Xem toàn bộ phả hệ")).triggered.connect(lambda _c=False: self.set_mode(MODE_FULL))
        menu.addSeparator()
        delete = menu.addAction(tr("Xóa người này"))
        delete.setEnabled(self.can_write)
        delete.triggered.connect(lambda _c=False: self.act_delete(pid))
        self._run_menu(menu, pos)

    # ================================================================== chỉnh sửa dữ liệu
    def _flush_editor(self) -> bool:
        """Lưu các thay đổi đang gõ dở trong bảng thông tin. Trả về True nếu đã ghi gì đó."""
        if self.project is None or not self.can_write or not self.editor.is_dirty():
            return False
        pid, changes = self.editor.person_id, self.editor.collect_changes()
        if pid is None:
            return False
        if "name" in changes and changes["name"] is None:
            self.statusBar().showMessage(tr("Đã bỏ thay đổi chưa lưu vì họ tên bị để trống"), 6000)
            return False
        with self._edit(tr("Sửa thông tin")):
            self.project.store.update_person(pid, **changes)
        return True

    def save_changes(self, pid: str, changes: dict) -> bool:
        if not self._need_write():
            return False
        if "name" in changes and changes["name"] is None:
            self._warn(tr("Thiếu họ tên"), tr("Họ tên không được để trống."))
            return False
        with self._edit(tr("Sửa thông tin")):
            self.project.store.update_person(pid, **changes)
        self.reload(select=pid)
        return True

    def act_save_editor(self) -> None:
        self.editor.save()

    def _on_editor_save(self, changes: dict) -> None:
        if self.editor.person_id is not None:
            self.save_changes(self.editor.person_id, changes)

    def add_person(self, name: str, sex: str | None = None, birth_year: int | None = None) -> str | None:
        if not self._need_write():
            return None
        self._flush_editor()
        fields = {k: v for k, v in (("sex", sex), ("birth_year", birth_year)) if v is not None}
        with self._edit(tr("Thêm người")):
            pid = self.project.store.add_person(name, **fields)
        self.reload(select=pid, center=True, fit=len(self.snap.persons) == 0)
        return pid

    def add_relative(
        self, kind: str, anchor: str, name: str, sex: str | None = None,
        birth_year: int | None = None, link: str | None = None,
    ) -> str | None:
        if not self._need_write():
            return None
        self._flush_editor()
        store = self.project.store
        fields = {k: v for k, v in (("sex", sex), ("birth_year", birth_year)) if v is not None}
        label = {KIND_CHILD: tr("Thêm con"), KIND_SPOUSE: tr("Thêm vợ/chồng"), KIND_PARENT: tr("Thêm cha/mẹ")}.get(kind)
        if label is None:
            raise ValueError(kind)
        with self._edit(label):
            new = store.add_person(name, **fields)
            if kind == KIND_CHILD:
                store.link_parent_child(anchor, new)
                if link:
                    store.link_parent_child(link, new)
            elif kind == KIND_SPOUSE:
                store.link_spouses(anchor, new)
            else:
                store.link_parent_child(new, anchor)
                if link:
                    store.link_spouses(new, link)
        self.reload(select=anchor)
        return new

    def link_existing(self, kind: str, anchor: str, other: str) -> bool:
        if not self._need_write():
            return False
        self._flush_editor()
        self.snap = self.project.store.snapshot()
        if other == anchor:
            self._warn(tr("Không hợp lệ"), tr("Không thể liên kết một người với chính họ."))
            return False
        store = self.project.store
        if kind == KIND_SPOUSE:
            if other in self.snap.spouses_of(anchor):
                self._info(tr("Đã liên kết"), tr("Hai người này đã là vợ/chồng."))
                return False
            with self._edit(tr("Nối quan hệ")):
                store.link_spouses(anchor, other)
        else:
            parent, child = (other, anchor) if kind == KIND_PARENT else (anchor, other)
            if would_create_cycle(self.snap, parent, child):
                self._warn(
                    tr("Không hợp lệ"),
                    tr('{0} là hậu duệ của {1}; liên kết này sẽ tạo vòng lặp trong phả hệ.', display_name(self.snap.persons[parent]), display_name(self.snap.persons[child])),
                )
                return False
            if child in self.snap.children(parent):
                self._info(tr("Đã liên kết"), tr("Quan hệ này đã có."))
                return False
            with self._edit(tr("Nối quan hệ")):
                store.link_parent_child(parent, child)
                self._offer_spouse_link(parent, child)
        self.reload(select=anchor)
        return True

    def _offer_spouse_link(self, parent: str, child: str) -> None:
        """Đứa con có đúng hai cha/mẹ chưa là vợ/chồng: hỏi có nối luôn họ thành vợ/chồng không.

        Nếu không nối, hai nhánh cha và mẹ nằm rời nhau và con chỉ hiện đầy đủ ở một bên
        (bên kia là ô "xem ở nhánh khác"), nên đây là lỗi thường gặp khi nhập liệu.
        """
        snap = self.project.store.snapshot()
        others = [p for p in snap.parents(child) if p != parent]
        if len(others) != 1 or others[0] in snap.spouses_of(parent):
            return
        other = others[0]
        names = [display_name(snap.persons[x]) for x in (parent, other, child)]
        if self._confirm(
            tr("Nối vợ/chồng?"),
            tr('{0} và {1} cùng là cha/mẹ của {2} nhưng chưa được nối là vợ/chồng.\n\nNối hai người thành vợ/chồng luôn? (Chọn Không nếu họ không phải vợ chồng.)', names[0], names[1], names[2]),
        ):
            self.project.store.link_spouses(parent, other)

    def unlink(self, kind: str, anchor: str, other: str) -> bool:
        if not self._need_write():
            return False
        self._flush_editor()
        store = self.project.store
        if kind not in (KIND_SPOUSE, KIND_PARENT, KIND_CHILD):
            raise ValueError(kind)
        with self._edit(tr("Gỡ quan hệ")):
            if kind == KIND_SPOUSE:
                store.unlink_spouses(anchor, other)
            elif kind == KIND_PARENT:
                store.unlink_parent_child(other, anchor)
            else:
                store.unlink_parent_child(anchor, other)
        self.reload(select=anchor)
        return True

    def delete_person(self, pid: str) -> bool:
        if not self._need_write():
            return False
        self._flush_editor()
        with self._edit(tr("Xóa người")):
            self.project.store.delete_person(pid)
        self.reload(select=None)
        return True

    def restore_person(self, pid: str) -> bool:
        if not self._need_write():
            return False
        with self._edit(tr("Khôi phục người")):
            self.project.store.restore_person(pid)
        self.reload(select=pid, center=True)
        return True

    def merge_person(self, winner: str, loser: str) -> bool:
        if not self._need_write():
            return False
        self._flush_editor()
        with self._edit(tr("Gộp người")):
            self.project.store.merge_persons(winner, loser)
        self.reload(select=winner, center=True)
        return True

    # ------------------------------------------------------------------ hoàn tác / làm lại
    def _update_undo_actions(self) -> None:
        store = self.project.store if self.project is not None else None
        usable = store is not None and self.can_write
        for act, base, can, label in (
            (self.act_undo_, tr("Hoàn tác"), usable and store.can_undo, store.undo_label if store else None),
            (self.act_redo_, tr("Làm lại"), usable and store.can_redo, store.redo_label if store else None),
        ):
            act.setEnabled(bool(can))
            act.setText(f"{base}: {label}" if can and label else base)

    def act_undo(self) -> bool:
        return self._undo_redo(redo=False)

    def act_redo(self) -> bool:
        return self._undo_redo(redo=True)

    def _undo_redo(self, *, redo: bool) -> bool:
        if self.project is None or not self.can_write:
            return False
        store = self.project.store
        if not (store.can_redo if redo else store.can_undo):
            self.statusBar().showMessage(tr("Không có gì để làm lại") if redo else tr("Không có gì để hoàn tác"), 4000)
            return False
        self._flush_editor()
        result = store.redo() if redo else store.undo()
        self.reload(select=self.selected)
        if result is None or result.applied == 0:
            self.statusBar().showMessage(tr("Không thực hiện được vì thay đổi này đã bị người khác sửa tiếp"), 8000)
            return False
        text = tr("Đã làm lại: {0}", result.label) if redo else tr("Đã hoàn tác: {0}", result.label)
        if result.skipped:
            text += tr(" ({0} mục giữ nguyên vì người khác đã sửa tiếp)", result.skipped)
        self.statusBar().showMessage(text, 6000)
        return True

    # ------------------------------------------------------------------ các hộp thoại thao tác
    def _anchor(self, pid: str | None) -> str | None:
        anchor = pid or self.selected
        if anchor is None or anchor not in self.snap.persons:
            self.statusBar().showMessage(tr("Hãy chọn một người trước."), 4000)
            return None
        return anchor

    def _surname_guess(self, pids: list[str]) -> str:
        for pid in pids:
            person = self.snap.persons.get(pid, {})
            tokens = str(person.get("name") or "").split()
            if person.get("sex") == "M" and len(tokens) >= 2:
                return tokens[0] + " "
        return ""

    def act_add_person(self) -> None:
        if not self._need_write():
            return
        dialog = QuickPersonDialog(self, tr("Thêm người"))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.add_person(v["name"], v["sex"], v["birth_year"])

    def act_add_child(self, pid: str | None = None) -> None:
        anchor = self._anchor(pid)
        if anchor is None or not self._need_write():
            return
        spouses = self.snap.spouses_of(anchor)
        dialog = QuickPersonDialog(
            self, tr('Thêm con của {0}', display_name(self.snap.persons[anchor])),
            name=self._surname_guess([anchor, *spouses]),
            link_label=tr("Cũng là con của:"),
            link_choices=[(display_name(self.snap.persons[s]), s) for s in spouses],
            default_link=spouses[0] if len(spouses) == 1 else None,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.add_relative(KIND_CHILD, anchor, v["name"], v["sex"], v["birth_year"], v["link"])

    def act_add_spouse(self, pid: str | None = None) -> None:
        anchor = self._anchor(pid)
        if anchor is None or not self._need_write():
            return
        sex = self.snap.persons[anchor].get("sex")
        dialog = QuickPersonDialog(
            self, tr('Thêm vợ/chồng của {0}', display_name(self.snap.persons[anchor])),
            sex={"M": "F", "F": "M"}.get(sex),
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.add_relative(KIND_SPOUSE, anchor, v["name"], v["sex"], v["birth_year"])

    def act_add_parent(self, pid: str | None = None) -> None:
        anchor = self._anchor(pid)
        if anchor is None or not self._need_write():
            return
        existing = self.snap.parents(anchor)
        sexes = {self.snap.persons[p].get("sex") for p in existing}
        sex = "F" if "M" in sexes and "F" not in sexes else "M"
        dialog = QuickPersonDialog(
            self, tr('Thêm cha/mẹ của {0}', display_name(self.snap.persons[anchor])),
            name=self._surname_guess([anchor]) if sex == "M" else "",
            sex=sex,
            link_label=tr("Là vợ/chồng của:"),
            link_choices=[(display_name(self.snap.persons[p]), p) for p in existing],
            default_link=existing[0] if len(existing) == 1 else None,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            v = dialog.values()
            self.add_relative(KIND_PARENT, anchor, v["name"], v["sex"], v["birth_year"], v["link"])

    def _on_editor_add_new(self, kind: str) -> None:
        {KIND_CHILD: self.act_add_child, KIND_SPOUSE: self.act_add_spouse, KIND_PARENT: self.act_add_parent}[kind]()

    def _on_editor_link(self, kind: str) -> None:
        anchor = self._anchor(None)
        if anchor is None or not self._need_write():
            return
        related = set(self.snap.parents(anchor)) | set(self.snap.children(anchor)) | set(self.snap.spouses_of(anchor))
        noun = {KIND_PARENT: tr("cha/mẹ"), KIND_SPOUSE: tr("vợ/chồng"), KIND_CHILD: tr("con")}[kind]
        dialog = PersonPickerDialog(
            self, tr('Liên kết {0} có sẵn', noun), self.snap, exclude={anchor, *related},
            hint=tr('Chọn người sẽ là {0} của {1}.', noun, display_name(self.snap.persons[anchor])),
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_id():
            self.link_existing(kind, anchor, dialog.selected_id())

    # ------------------------------------------------------------------ ghi chú quan hệ
    def set_relation_note(self, rel: str, a: str, b: str, note: str | None) -> bool:
        """Đặt (hoặc xóa, khi rỗng) ghi chú cho quan hệ. Cha-con: a = cha/mẹ, b = con."""
        if not self._need_write():
            return False
        self._flush_editor()
        try:
            with self._edit(tr("Ghi chú quan hệ")):
                self.project.store.set_relation_note(rel, a, b, note)
        except (ValueError, KeyError) as exc:
            self._warn(tr("Không lưu được ghi chú"), str(exc))
            return False
        self.reload(select=self.selected)
        return True

    def _current_relation_note(self, rel: str, a: str, b: str) -> str:
        snap = self.snap
        note = snap.spouse_note(a, b) if rel == REL_SPOUSE else snap.parent_child_note(a, b)
        return note or ""

    def act_relation_note(self, rel: str, a: str, b: str) -> None:
        if not self._need_write() or a not in self.snap.persons or b not in self.snap.persons:
            return
        name_a, name_b = display_name(self.snap.persons[a]), display_name(self.snap.persons[b])
        if rel == REL_SPOUSE:
            title, text, hints = tr("Ghi chú quan hệ vợ/chồng"), f"{name_a}  ♥  {name_b}", SPOUSE_NOTE_SUGGESTIONS
        else:
            title = tr("Ghi chú quan hệ cha/mẹ – con")
            text, hints = tr('{0} (cha/mẹ)  →  {1} (con)', name_a, name_b), PARENT_CHILD_NOTE_SUGGESTIONS
        dialog = RelationNoteDialog(self, title, text, hints, self._current_relation_note(rel, a, b))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.set_relation_note(rel, a, b, dialog.note())

    def _on_relation_clicked(self, rel: str, a: str, b: str) -> None:
        if self.can_write:
            self.act_relation_note(rel, a, b)
        else:
            note = self._current_relation_note(rel, a, b)
            if note:
                self._info(tr("Ghi chú quan hệ"), note)

    def _on_editor_relation_note(self, kind: str, other: str) -> None:
        anchor = self._anchor(None)
        if anchor is None:
            return
        if kind == KIND_SPOUSE:
            self.act_relation_note(REL_SPOUSE, anchor, other)
        elif kind == KIND_PARENT:
            self.act_relation_note(REL_PARENT_CHILD, other, anchor)
        else:
            self.act_relation_note(REL_PARENT_CHILD, anchor, other)

    # ------------------------------------------------------------------ đồng bộ qua máy chủ (tùy chọn)
    def _sync_url(self) -> str:
        return (self.project.store.get_meta("sync_url") or "") if self.project else ""

    def _sync_auto(self) -> bool:
        return bool(self.project) and self.project.store.get_meta("sync_auto") == "1"

    def _apply_sync_settings(self) -> None:
        """Hẹn giờ tự động đồng bộ theo cài đặt của phả hệ đang mở (mặc định tắt)."""
        active = self.project is not None and bool(self._sync_url()) and self._sync_auto()
        if not active:
            self.sync_timer.stop()
            if self.project is None:
                self._auto_synced_for = None
            return
        if not self.sync_timer.isActive():
            self.sync_timer.start()
        if self._auto_synced_for != self.project.path:
            self._auto_synced_for = self.project.path
            QTimer.singleShot(400, lambda: self.sync_now(quiet=True))

    def act_sync_clicked(self) -> None:
        if self._sync_url():
            self.sync_now()
        else:
            self.act_show_sync_settings()

    def act_show_sync_settings(self) -> None:
        if self.project is None:
            return
        store = self.project.store
        dialog = SyncSettingsDialog(self, self._sync_url(), self._sync_auto(), store.get_meta("sync_last") or "", self.can_write)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if dialog.disable_requested:
            store.set_meta("sync_url", "")
            store.set_meta("sync_auto", "0")
            store.reset_sync()
            self._auto_synced_for = None
            self._apply_sync_settings()
            self.statusBar().showMessage(tr("Đã tắt đồng bộ. Dữ liệu vẫn nằm trên máy bạn."), 6000)
            return
        url, auto = dialog.values()
        if url != self._sync_url():
            store.reset_sync()   # máy chủ mới: đẩy lại từ đầu
        store.set_meta("sync_url", url)
        store.set_meta("sync_auto", "1" if auto else "0")
        self._auto_synced_for = self.project.path if auto else None
        self._apply_sync_settings()
        self.sync_now()

    def sync_now(self, *, blocking: bool = False, quiet: bool = False) -> bool:
        """Đồng bộ với máy chủ đã cấu hình. `blocking` dùng cho test; mặc định chạy mạng ở luồng nền."""
        if self.project is None or self._syncing:
            return False
        url = self._sync_url()
        if not url:
            if not quiet:
                self.act_show_sync_settings()
            return False
        self._flush_editor()
        project = self.project
        try:
            job = relay_sync.prepare(project.store, project.keys, url)
        except relay_sync.SyncError as exc:
            if not quiet:
                self._warn(tr("Đồng bộ"), str(exc))
            return False
        self._syncing = True
        self.act_sync.setEnabled(False)
        self.statusBar().showMessage(tr("Đang đồng bộ…"))

        def work() -> None:
            error: Exception | None = None
            try:
                job.run(relay_sync.HttpClient(job.url))
            except Exception as exc:  # noqa: BLE001 - mọi lỗi mạng đều báo cho người dùng
                error = exc if isinstance(exc, relay_sync.SyncError) else relay_sync.SyncError(tr('Lỗi đồng bộ: {0}', exc))
            self.syncFinished.emit(project, job, error, quiet)

        if blocking:
            work()
            return self._last_sync_ok
        threading.Thread(target=work, daemon=True).start()
        return True

    _last_sync_ok = False

    def _on_sync_done(self, project, job, error, quiet: bool) -> None:
        self._syncing = False
        self._last_sync_ok = False
        if project is not self.project:   # đã đóng hoặc mở phả hệ khác trong lúc chờ
            return
        self.act_sync.setEnabled(True)
        if error is not None:
            self.statusBar().showMessage(tr('Đồng bộ thất bại: {0}', error), 10000)
            if not quiet:
                self._warn(tr("Đồng bộ thất bại"), str(error))
            return
        try:
            result = relay_sync.finish(project.store, project.keys, job)
        except Exception as exc:  # noqa: BLE001
            self.statusBar().showMessage(tr('Đồng bộ thất bại: {0}', exc), 10000)
            if not quiet:
                self._warn(tr("Đồng bộ thất bại"), str(exc))
            return
        self._last_sync_ok = True
        project.store.set_meta("sync_last", time.strftime("%d/%m/%Y %H:%M"))
        if result.changed:
            self.reload()
        text = tr('Đã đồng bộ lúc {0}: gửi {1}, nhận {2} thay đổi mới.', time.strftime('%H:%M'), result.pushed, result.applied)
        if result.rejected:
            text += tr(' Bỏ qua {0} khối không hợp lệ.', result.rejected)
        self.statusBar().showMessage(text, 8000)

    # ------------------------------------------------------------------ ảnh chân dung
    def set_photo(self, pid: str, photo: str | None) -> bool:
        """Đặt (hoặc xóa, khi None) ảnh chân dung; photo là JPEG base64 đã thu nhỏ."""
        if self.project is None or not self._need_write() or pid not in self.snap.persons:
            return False
        self._flush_editor()
        try:
            with self._edit(tr("Đổi ảnh")):
                self.project.store.update_person(pid, photo=photo)
        except ValueError as exc:
            self._warn(tr("Không lưu được ảnh"), str(exc))
            return False
        self.reload(select=pid)
        return True

    def act_choose_photo(self, pid: str | None = None, path: str | None = None) -> None:
        anchor = self._anchor(pid)
        if anchor is None or not self._need_write():
            return
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, tr("Chọn ảnh chân dung"), "", FILE_FILTER)
            if not path:
                return
        try:
            photo = load_photo_file(path)
        except PhotoError as exc:
            self._warn(tr("Không thêm được ảnh"), str(exc))
            return
        self.set_photo(anchor, photo)

    def act_clear_photo(self, pid: str | None = None) -> None:
        anchor = self._anchor(pid)
        if anchor is not None and self.snap.persons[anchor].get("photo") and self._need_write():
            self.set_photo(anchor, None)

    def act_view_photo(self, pid: str | None = None) -> None:
        anchor = self._anchor(pid)
        photo = self.snap.persons.get(anchor, {}).get("photo") if anchor else None
        if photo:
            PhotoDialog(self, display_name(self.snap.persons[anchor]), photo).exec()

    # ------------------------------------------------------------------ nhắc thêm tổ tiên
    def set_top_confirmed(self, pid: str, confirmed: bool) -> bool:
        """Đánh dấu "đã xác nhận không còn cha/mẹ nào bị sót" cho một người."""
        if self.project is None or not self._need_write() or pid not in self.snap.persons:
            return False
        with self._edit(tr("Xác nhận đời trên cùng")):
            self.project.store.update_person(pid, top_confirmed=True if confirmed else None)
        self.reload()
        return True

    def _on_editor_top_confirmed(self, checked: bool) -> None:
        pid = self.editor.person_id
        if pid is not None:
            self.set_top_confirmed(pid, checked)

    def _on_ancestor_hint_clicked(self, pid: str) -> None:
        self.select_person(pid, center=False)
        name = display_name(self.snap.persons.get(pid, {}))
        if not self.can_write:
            self._info(tr("Chưa có cha/mẹ"), tr('{0} chưa có cha/mẹ trong phả hệ.\n(Bạn đang ở chế độ chỉ xem.)', name))
            return
        menu = QMenu(self)
        menu.addAction(tr('Thêm cha/mẹ của {0}…', name)).triggered.connect(lambda _c=False: self.act_add_parent(pid))
        menu.addAction(tr("Đây đã là đời trên cùng, không nhắc nữa")).triggered.connect(
            lambda _c=False: self.set_top_confirmed(pid, True))
        self._run_menu(menu, self.cursor().pos())

    def _run_menu(self, menu: QMenu, pos) -> None:
        menu.exec(pos)   # tách riêng để test thay thế được

    def _on_ancestor_hints_toggled(self, checked: bool) -> None:
        self.view.set_ancestor_hints(checked)
        if self.settings is not None:
            self.settings.setValue("ancestor_hints", "true" if checked else "false")

    def act_review_missing_parents(self) -> None:
        issues = missing_ancestors(self.snap)
        if not issues:
            self._info(tr("Rà soát cha/mẹ"), tr("Mọi người đều đã có cha/mẹ hoặc được xác nhận là đời trên cùng."))
            return
        dialog = IssuesDialog(self, issues, tr("Người chưa có cha/mẹ"))
        dialog.personRequested.connect(lambda pid: self.select_person(pid, center=True))
        dialog.exec()

    def _on_rel_buttons_toggled(self, checked: bool) -> None:
        self.view.set_relation_buttons(checked)
        if self.settings is not None:
            self.settings.setValue("relation_buttons", "true" if checked else "false")

    def act_unlink(self, kind: str, other: str) -> None:
        anchor = self._anchor(None)
        if anchor is None or not self._need_write():
            return
        a, b = display_name(self.snap.persons[anchor]), display_name(self.snap.persons.get(other, {}))
        if self._confirm(tr("Gỡ liên kết"), tr('Gỡ liên kết giữa {0} và {1}?\n(Cả hai người vẫn còn trong phả hệ.)', a, b)):
            self.unlink(kind, anchor, other)

    def act_delete(self, pid: str | None = None) -> None:
        anchor = self._anchor(pid if isinstance(pid, str) else None)
        if anchor is None or not self._need_write():
            return
        name = display_name(self.snap.persons[anchor])
        if self._confirm(tr("Xóa người"), tr('Xóa {0} khỏi phả hệ?\nCó thể khôi phục lại từ menu Chỉnh sửa → Khôi phục người đã xóa.', name)):
            self.delete_person(anchor)

    def act_restore(self) -> None:
        if not self._need_write():
            return
        everyone = self.project.store.snapshot(include_deleted=True).persons
        deleted = {pid: p for pid, p in everyone.items() if p.get("deleted")}
        if not deleted:
            self._info(tr("Khôi phục"), tr("Không có người nào đã bị xóa."))
            return
        dialog = PersonPickerDialog(self, tr("Khôi phục người đã xóa"), self.snap, persons=deleted,
                                    hint=tr("Chọn người cần khôi phục (quan hệ cũ sẽ được giữ nguyên)."))
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_id():
            self.restore_person(dialog.selected_id())

    def act_merge(self) -> None:
        anchor = self._anchor(None)
        if anchor is None or not self._need_write():
            return
        name = display_name(self.snap.persons[anchor])
        dialog = PersonPickerDialog(
            self, tr("Gộp người trùng"), self.snap, exclude={anchor},
            hint=tr('Chọn người trùng với {0}. Người được chọn sẽ được gộp vào {1}: quan hệ được chuyển sang, với thông tin mà cả hai đều có thì giá trị nhập sau cùng được giữ.', name, name),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_id():
            return
        other = dialog.selected_id()
        if self._confirm(tr("Gộp người"), tr('Gộp {0} vào {1}?', display_name(self.snap.persons[other]), name)):
            self.merge_person(anchor, other)

    def act_check_data(self) -> None:
        if self.project is None:
            return
        self._flush_editor()
        self.snap = self.project.store.snapshot()
        issues = check(self.snap)
        if not issues:
            self._info(tr("Kiểm tra dữ liệu"), tr("Không phát hiện vấn đề nào."))
            return
        dialog = IssuesDialog(self, issues)
        dialog.personRequested.connect(lambda pid: self.select_person(pid, center=True))
        dialog.exec()

    def set_ui_language(self, code: str) -> None:
        """Lưu ngôn ngữ giao diện; có hiệu lực sau khi mở lại ứng dụng."""
        if self.settings is not None:
            self.settings.setValue("language", code)
        self._info(
            LANGUAGES[code],
            tr_in(code, "Đã lưu ngôn ngữ. Hãy đóng và mở lại ứng dụng để áp dụng."),
        )

    def act_show_about(self) -> None:
        contacts = "".join(f"<li>{label}: <b>{value}</b></li>" for label, value in CONTACTS)
        QMessageBox.about(
            self, tr('Giới thiệu — {0}', tr(APP_TITLE)),
            tr('<h3>{0}</h3><p>Phiên bản {1}</p><p>Ứng dụng lập gia phả: dữ liệu lưu trên máy bạn, đồng bộ qua key và mã hóa đầu cuối.</p><p><b>{2}</b><br>{5}<br>Nếu bạn phải trả tiền cho phần mềm này, hãy báo cho tác giả.</p><p>Tác giả: <b>{3}</b><br>Liên hệ:</p><ul>{4}</ul>', tr(APP_TITLE), __version__, tr(FREE_NOTICE), __author__, contacts, tr(LICENSE_NOTICE)),
        )

    # ================================================================== đóng cửa sổ
    def closeEvent(self, event) -> None:  # noqa: N802
        self._flush_editor()
        if self.settings is not None:
            self.settings.setValue("geometry", self.saveGeometry())
        if self.project is not None:
            self.project.close()
            self.project = None
        super().closeEvent(event)
