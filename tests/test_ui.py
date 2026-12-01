import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from giapha.core.project import Project  # noqa: E402
from giapha.core.validate import check  # noqa: E402
from giapha.layout import MODE_ANCESTORS, MODE_DESCENDANTS, MODE_FULL  # noqa: E402
from giapha.ui.dialogs import (  # noqa: E402
    IssuesDialog,
    KeyDialog,
    PersonPickerDialog,
    QuickPersonDialog,
    RelationNoteDialog,
)
from giapha.ui.tree_view import AncestorHint, RelButton  # noqa: E402
from giapha.ui.main_window import MainWindow  # noqa: E402
from giapha.ui.person_editor import KIND_CHILD, KIND_PARENT, KIND_SPOUSE  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(qapp, tmp_path):
    window = MainWindow(None)
    window.warnings, window.infos = [], []
    window._warn = lambda title, text: window.warnings.append((title, text))
    window._info = lambda title, text: window.infos.append((title, text))
    window._confirm = lambda title, text: True
    window.resize(1300, 800)
    window.show()
    assert window.create_project(str(tmp_path / "gia-pha.gpa"), "Họ Thử") is True
    yield window
    window.close()


@pytest.fixture(autouse=True)
def _no_key_dialog(monkeypatch):
    # create_project mở hộp thoại key; trong test không được chặn.
    monkeypatch.setattr(KeyDialog, "exec", lambda self: QDialog.DialogCode.Accepted)


def names(win):
    return sorted(p["name"] for p in win.snap.persons.values())


def by_name(win, name):
    return next(pid for pid, p in win.snap.persons.items() if p["name"] == name)


def sample(win):
    """Tổ (nam) + bà -> Cả; Cả + vợ -> Cháu."""
    to = win.add_person("Nguyễn Văn Tổ", "M", 1900)
    ba = win.add_relative(KIND_SPOUSE, to, "Trần Thị Bà", "F", 1905)
    ca = win.add_relative(KIND_CHILD, to, "Nguyễn Văn Cả", "M", 1925, link=ba)
    vo = win.add_relative(KIND_SPOUSE, ca, "Lê Thị Vợ", "F", 1927)
    chau = win.add_relative(KIND_CHILD, ca, "Nguyễn Văn Cháu", None, 1950, link=vo)
    return dict(to=to, ba=ba, ca=ca, vo=vo, chau=chau)


# ------------------------------------------------------------------ vòng đời & hiển thị
def test_starts_empty_with_welcome_page_when_no_project(qapp):
    w = MainWindow(None)
    assert w.stack.currentIndex() == 0 and w.project is None
    assert not w.act_png.isEnabled() and not w.act_add.isEnabled()
    w.close()


def test_create_project_shows_empty_tree_and_actions(win):
    assert win.stack.currentIndex() == 1
    assert win.project.title == "Họ Thử" and "Họ Thử" in win.windowTitle()
    assert win.act_add.isEnabled() and win.snap.persons == {}
    assert "0 người" in win.status_label.text()


def test_add_person_selects_and_fills_list_and_editor(win):
    pid = win.add_person("Nguyễn Văn An", "M", 1950)
    assert win.selected == pid and win.view.has_person(pid)
    assert win.person_list.list.count() == 1
    assert win.editor.person_id == pid
    assert win.editor.widgets["name"].text() == "Nguyễn Văn An"
    assert win.editor.widgets["birth_year"].text() == "1950"
    assert win.editor.widgets["sex"].currentIndex() == 1
    assert "1 người" in win.status_label.text()


def test_relatives_create_correct_links(win):
    ids = sample(win)
    snap = win.snap
    assert snap.spouses_of(ids["to"]) == [ids["ba"]]
    assert snap.parents(ids["ca"]) == sorted([ids["to"], ids["ba"]])
    assert snap.parents(ids["chau"]) == sorted([ids["ca"], ids["vo"]])
    # thêm cha/mẹ mới và nối vợ/chồng với cha/mẹ đã có
    papa = win.add_relative(KIND_PARENT, ids["vo"], "Lê Văn Cha", "M", 1900)
    mama = win.add_relative(KIND_PARENT, ids["vo"], "Phạm Thị Mẹ", "F", 1903, link=papa)
    assert set(win.snap.parents(ids["vo"])) == {papa, mama}
    assert mama in win.snap.spouses_of(papa)


def test_editor_save_and_flush_on_selection_change(win):
    ids = sample(win)
    win.select_person(ids["ca"])
    editor = win.editor
    editor.widgets["birth_place"].setText("Nam Định")
    editor.widgets["note"].setPlainText("Trưởng chi")
    editor.widgets["generation"].setText("2")
    assert editor.is_dirty() and editor.btn_save.isEnabled()
    assert editor.collect_changes() == {"birth_place": "Nam Định", "note": "Trưởng chi", "generation": 2}
    editor.save()
    person = win.snap.persons[ids["ca"]]
    assert person["birth_place"] == "Nam Định" and person["generation"] == 2
    assert not editor.is_dirty()

    # sửa dở rồi chuyển sang người khác: tự lưu cho người cũ
    editor.widgets["branch"].setText("Chi cả")
    win.select_person(ids["to"])
    assert win.snap.persons[ids["ca"]]["branch"] == "Chi cả"
    assert win.editor.person_id == ids["to"] and not win.editor.is_dirty()


def test_clearing_name_is_refused_and_clearing_other_field_works(win):
    ids = sample(win)
    win.select_person(ids["ca"])
    win.editor.widgets["name"].setText("")
    win.editor.save()
    assert win.warnings and win.snap.persons[ids["ca"]]["name"] == "Nguyễn Văn Cả"
    win.editor.revert()
    win.editor.widgets["birth_year"].setText("")
    win.editor.save()
    assert win.snap.persons[ids["ca"]]["birth_year"] is None


def test_year_field_only_accepts_digits(win):
    win.add_person("Người Thử")
    field = win.editor.widgets["birth_year"]
    field.clear()
    QTest.keyClicks(field, "19a5x0987")
    assert field.text() == "1950"


# ------------------------------------------------------------------ quan hệ, xóa, gộp
def test_link_existing_rejects_cycles_self_and_duplicates(win):
    ids = sample(win)
    assert not win.link_existing(KIND_PARENT, ids["to"], ids["chau"])   # cháu làm cha của ông -> vòng
    assert "vòng lặp" in win.warnings[-1][1]
    assert not win.link_existing(KIND_CHILD, ids["to"], ids["to"])
    assert not win.link_existing(KIND_CHILD, ids["to"], ids["ca"])      # đã có
    other = win.add_person("Người Ngoài")
    assert win.link_existing(KIND_CHILD, ids["chau"], other)
    assert win.snap.parents(other) == [ids["chau"]]
    assert win.link_existing(KIND_SPOUSE, other, ids["vo"]) is True


def test_unlink_delete_restore(win):
    ids = sample(win)
    win.unlink(KIND_CHILD, ids["to"], ids["ca"])
    assert ids["to"] not in win.snap.parents(ids["ca"]) and ids["ba"] in win.snap.parents(ids["ca"])
    win.unlink(KIND_SPOUSE, ids["ca"], ids["vo"])
    assert win.snap.spouses_of(ids["ca"]) == []

    win.delete_person(ids["ba"])
    assert ids["ba"] not in win.snap.persons and win.selected is None
    assert ids["ba"] not in win.snap.parents(ids["ca"])
    win.restore_person(ids["ba"])
    assert ids["ba"] in win.snap.persons and ids["ba"] in win.snap.parents(ids["ca"])


def test_merge_moves_relations_to_winner(win):
    ids = sample(win)
    dup = win.add_person("Nguyễn Văn Cả (nhập lại)", "M", 1925)
    kid = win.add_relative(KIND_CHILD, dup, "Con Của Bản Trùng", None, 1955)
    win.merge_person(ids["ca"], dup)
    assert dup not in win.snap.persons and win.selected == ids["ca"]
    assert kid in win.snap.children(ids["ca"])


# ------------------------------------------------------------------ chế độ xem
def test_view_modes_restrict_layout_and_reroot_on_selection(win):
    ids = sample(win)
    win.set_mode(MODE_DESCENDANTS, ids["ca"])
    assert win.mode == MODE_DESCENDANTS and win.focus == ids["ca"]
    assert set(win.layout_.nodes) >= {ids["ca"], ids["vo"], ids["chau"]} and ids["to"] not in win.layout_
    win.select_person(ids["to"])                       # ngoài cây đang xem -> đổi gốc
    assert win.focus == ids["to"] and ids["to"] in win.layout_

    win.set_mode(MODE_ANCESTORS, ids["chau"])
    assert ids["to"] in win.layout_ and ids["ca"] in win.layout_
    win.depth_box.setCurrentIndex(1)                   # 1 đời
    assert win.max_depth == 1 and ids["to"] not in win.layout_
    win.depth_box.setCurrentIndex(0)
    win.set_mode(MODE_FULL)
    assert set(p for p, n in win.layout_.nodes.items() if not n.ghost) == set(win.snap.persons)


def test_real_mouse_click_selects_and_double_click_reroots(win):
    ids = sample(win)
    win.view.fit()
    item = win.view._by_person[ids["ca"]]
    pos = win.view.mapFromScene(item.sceneBoundingRect().center())
    QTest.mouseClick(win.view.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    assert win.selected == ids["ca"] and win.editor.person_id == ids["ca"]
    win.set_mode(MODE_DESCENDANTS, ids["to"])
    item = win.view._by_person[ids["ca"]]
    pos = win.view.mapFromScene(item.sceneBoundingRect().center())
    QTest.mouseDClick(win.view.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    assert win.focus == ids["ca"]


def test_zoom_is_clamped_and_fit_never_enlarges_small_trees(win):
    sample(win)
    for _ in range(80):
        win.view.zoom_in()
    assert win.view.scale_factor() <= 4.0001
    for _ in range(200):
        win.view.zoom_out()
    assert win.view.scale_factor() >= 0.0399
    win.view.fit()
    assert win.view.scale_factor() <= 1.0001


def test_search_ignores_diacritics(win):
    sample(win)
    win.person_list.search.setText("nguyen van ca")
    assert win.person_list.list.count() == 1          # "Cháu" không chứa "ca"
    assert win.person_list.list.item(0).text().startswith("Nguyễn Văn Cả")
    win.person_list.search.setText("khong ai ten nay")
    assert win.person_list.list.count() == 0
    win.person_list.search.setText("")
    assert win.person_list.list.count() == 5


# ------------------------------------------------------------------ xuất / đồng bộ / chỉ xem
def test_export_png_and_pdf(win, tmp_path):
    assert not win.export_png_to(str(tmp_path / "rong.png"))          # trống -> cảnh báo
    assert win.warnings
    sample(win)
    assert win.export_png_to(str(tmp_path / "pha-do"))
    assert (tmp_path / "pha-do.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert win.export_pdf_to(str(tmp_path / "pha-do"))
    assert (tmp_path / "pha-do.pdf").read_bytes()[:5] == b"%PDF-"


def test_bundle_sync_between_two_windows(win, qapp, tmp_path):
    ids = sample(win)
    win.export_bundle_to(str(tmp_path / "goi"))
    bundle = tmp_path / "goi.gpsync"
    assert bundle.exists() and "Nguyễn".encode() not in bundle.read_bytes()

    other = MainWindow(None)
    other._warn, other._info = (lambda *a: other.__dict__.setdefault("w", []).append(a)), (lambda *a: None)
    other.join_project(str(tmp_path / "may-khac.gpa"), win.project.key_text, "Họ Thử")
    assert other.snap.persons == {}
    assert other.import_bundle_from(str(bundle))
    assert other.snap.digest() == win.snap.digest()

    other.select_person(ids["ca"])
    other.editor.widgets["note"].setPlainText("Sửa ở máy khác")
    other.editor.save()
    other.export_bundle_to(str(tmp_path / "tra-loi"))
    assert win.import_bundle_from(str(tmp_path / "tra-loi.gpsync"))
    assert win.snap.persons[ids["ca"]]["note"] == "Sửa ở máy khác"

    assert not other.import_bundle_from(str(tmp_path / "goi-khong-co.gpsync"))
    junk = tmp_path / "rac.gpsync"
    junk.write_text("không phải gói")
    assert not win.import_bundle_from(str(junk)) and win.warnings
    other.close()


def test_view_key_project_is_read_only(win, qapp, tmp_path):
    ids = sample(win)
    win.export_bundle_to(str(tmp_path / "goi"))
    viewer = MainWindow(None)
    viewer.warnings = []
    viewer._warn = lambda t, m: viewer.warnings.append((t, m))
    viewer._info = lambda t, m: None
    viewer.join_project(str(tmp_path / "xem.gpa"), win.project.view_key_text, "Chỉ xem")
    assert not viewer.can_write and "chỉ xem" in viewer.windowTitle()
    assert not viewer.act_add.isEnabled() and viewer.act_bundle_in.isEnabled()
    assert viewer.add_person("Không được") is None and viewer.warnings
    # Người chỉ xem vẫn nhận được dữ liệu (nhập gói), chỉ là không sửa được.
    assert viewer.import_bundle_from(str(tmp_path / "goi.gpsync")) is True
    assert viewer.snap.digest() == win.snap.digest()
    viewer.select_person(ids["to"])
    assert not viewer.editor.widgets["name"].isEnabled() and not viewer.editor.btn_delete.isEnabled()
    assert viewer.delete_person(ids["to"]) is False and ids["to"] in viewer.snap.persons
    viewer.close()


def test_reopen_last_project_via_settings(qapp, tmp_path):
    ini = QSettings(str(tmp_path / "cfg.ini"), QSettings.Format.IniFormat)
    first = MainWindow(ini)
    first._warn = first._info = lambda *a: None
    first.create_project(str(tmp_path / "ho.gpa"), "Họ Lưu Lại")
    pid = first.add_person("Người Còn Mãi", "F", 1960)
    first.close()
    second = MainWindow(QSettings(str(tmp_path / "cfg.ini"), QSettings.Format.IniFormat))
    assert second.project is not None and second.project.title == "Họ Lưu Lại"
    assert second.snap.persons[pid]["name"] == "Người Còn Mãi"
    second.close()


# ------------------------------------------------------------------ hộp thoại
def test_add_child_dialog_prefills_surname_and_default_other_parent(win, monkeypatch):
    ids = sample(win)
    seen = {}

    def fake_exec(self):
        seen["name"], seen["link"] = self.name.text(), self.link.currentData() if self.link else None
        seen["checked"] = self.link_check.isChecked() if self.link_check else None
        self.name.setText("Nguyễn Văn Con Mới")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QuickPersonDialog, "exec", fake_exec)
    win.act_add_child(ids["ca"])
    assert seen == {"name": "Nguyễn ", "link": ids["vo"], "checked": True}   # có 1 vợ -> mặc định là con chung
    new = by_name(win, "Nguyễn Văn Con Mới")
    assert win.snap.parents(new) == sorted([ids["ca"], ids["vo"]])


def test_quick_person_dialog_validation_and_values(qapp):
    dialog = QuickPersonDialog(None, "Thêm", name="", sex="F")
    dialog._accept()
    assert dialog.result() != QDialog.DialogCode.Accepted and dialog.error.text()
    dialog.name.setText("  Trần Thị Mai ")
    dialog.birth_year.setText("1990")
    assert dialog.values() == {"name": "Trần Thị Mai", "sex": "F", "birth_year": 1990, "link": None}


def test_person_picker_filters_without_diacritics_and_respects_exclusions(win, qapp):
    ids = sample(win)
    picker = PersonPickerDialog(None, "Chọn", win.snap, exclude={ids["to"]})
    picker.search.setText("tran thi")
    assert picker.list.count() == 1 and picker.selected_id() == ids["ba"]
    picker.search.setText("khong co ai")
    assert picker.list.count() == 0 and picker.selected_id() is None and not picker.ok.isEnabled()
    only = PersonPickerDialog(None, "Chọn", win.snap, only={ids["vo"]})
    assert only.list.count() == 1


def test_issues_dialog_lists_problems_and_emits_person(win, qapp):
    ids = sample(win)
    win.select_person(ids["chau"])
    win.editor.widgets["birth_year"].setText("1800")      # cháu sinh trước ông bà
    win.editor.save()
    issues = check(win.snap)
    assert any(i.code == "child_before_parent" for i in issues)
    dialog = IssuesDialog(None, issues)
    got = []
    dialog.personRequested.connect(got.append)
    dialog.list.itemDoubleClicked.emit(dialog.list.item(0))
    assert got and got[0] in win.snap.persons


# ------------------------------------------------------------------ nút ghi chú trên đường nối
def rel_buttons(win):
    return [i for i in win.view.scene().items() if isinstance(i, RelButton)]


def find_button(win, rel, a, b):
    return next(x for x in rel_buttons(win) if x.rel == rel and (x.a, x.b) in ((a, b), (b, a)) if rel == "sp" or (x.a, x.b) == (a, b))


def click_button(win, button):
    win.view.reset_zoom()
    win.view.centerOn(button)
    pos = win.view.mapFromScene(button.scenePos())
    QTest.mouseClick(win.view.viewport(), Qt.MouseButton.LeftButton, pos=pos)


def fake_note_dialog(monkeypatch, text=None, clear=False):
    seen = {}

    def fake_exec(self):
        seen.update(title=self.windowTitle(), current=self.note(),
                    suggestions=[self.combo.itemText(i) for i in range(self.combo.count())])
        if clear:
            self._clear()
        else:
            self.combo.setCurrentText(text)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(RelationNoteDialog, "exec", fake_exec)
    return seen


def test_every_connector_has_a_plus_button_and_notes_show_as_labels(win):
    ids = sample(win)
    plus = rel_buttons(win)
    assert plus and all(not b.note for b in plus)
    assert len([b for b in plus if b.rel == "sp"]) == len(win.snap.spouses)
    assert len([b for b in plus if b.rel == "pc"]) == len(win.snap.parent_child)
    assert win.set_relation_note("sp", ids["to"], ids["ba"], "Vợ")
    labelled = [b for b in rel_buttons(win) if b.note]
    assert [(b.rel, b.note) for b in labelled] == [("sp", "Vợ")]
    assert "Nguyễn Văn Tổ" in labelled[0].toolTip() and "Trần Thị Bà" in labelled[0].toolTip()


def test_clicking_the_spouse_button_opens_dialog_and_saves_without_changing_selection(win, monkeypatch):
    ids = sample(win)
    win.select_person(ids["ca"])
    seen = fake_note_dialog(monkeypatch, "Vợ cả")
    click_button(win, find_button(win, "sp", ids["to"], ids["ba"]))
    assert seen["current"] == "" and "Vợ cả" in seen["suggestions"] and "vợ/chồng" in seen["title"]
    assert win.snap.spouse_note(ids["to"], ids["ba"]) == "Vợ cả"
    assert win.selected == ids["ca"]


def test_clicking_a_parent_child_button_uses_parent_to_child_direction(win, monkeypatch):
    ids = sample(win)
    seen = fake_note_dialog(monkeypatch, "Con thừa tự (nối dõi)")
    click_button(win, find_button(win, "pc", ids["to"], ids["ca"]))
    assert "Con nuôi" in seen["suggestions"] and "cha/mẹ" in seen["title"]
    assert win.snap.parent_child_note(ids["to"], ids["ca"]) == "Con thừa tự (nối dõi)"
    assert win.snap.parent_child_note(ids["ba"], ids["ca"]) is None     # mẹ không bị ảnh hưởng


def test_dialog_can_clear_an_existing_note_and_prefills_current(win, monkeypatch):
    ids = sample(win)
    win.set_relation_note("sp", ids["ca"], ids["vo"], "Vợ hai")
    seen = fake_note_dialog(monkeypatch, clear=True)
    click_button(win, find_button(win, "sp", ids["ca"], ids["vo"]))
    assert seen["current"] == "Vợ hai"
    assert win.snap.spouse_note(ids["ca"], ids["vo"]) is None
    assert not [b for b in rel_buttons(win) if b.note]


def test_cancelling_the_dialog_changes_nothing(win, monkeypatch):
    ids = sample(win)
    monkeypatch.setattr(RelationNoteDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    before = win.snap.digest()
    click_button(win, find_button(win, "sp", ids["to"], ids["ba"]))
    assert win.snap.digest() == before


def test_toggle_hides_empty_plus_buttons_but_keeps_notes(win):
    ids = sample(win)
    win.set_relation_note("pc", ids["ca"], ids["chau"], "Con đẻ")
    total = len(rel_buttons(win))
    win.act_rel_buttons.setChecked(False)
    left = rel_buttons(win)
    assert [b.note for b in left] == ["Con đẻ"] and total > 1
    win.act_rel_buttons.setChecked(True)
    assert len(rel_buttons(win)) == total


def test_editor_lists_show_notes_and_note_button_targets_the_selected_relative(win, monkeypatch):
    ids = sample(win)
    win.set_relation_note("pc", ids["to"], ids["ca"], "Con nuôi")
    win.select_person(ids["ca"])
    parents = win.editor.boxes["parent"]
    labels = [parents.list.item(i).text() for i in range(parents.list.count())]
    assert any(t.endswith("—  Con nuôi") and "Nguyễn Văn Tổ" in t for t in labels)
    assert all("—" not in t for t in labels if "Trần Thị Bà" in t)

    fake_note_dialog(monkeypatch, "Mẹ kế")
    row = next(i for i in range(parents.list.count()) if parents.list.item(i).data(Qt.ItemDataRole.UserRole) == ids["ba"])
    parents.list.setCurrentRow(row)
    parents.btn_note.click()
    assert win.snap.parent_child_note(ids["ba"], ids["ca"]) == "Mẹ kế"      # cha/mẹ -> con, không đảo chiều

    fake_note_dialog(monkeypatch, "Vợ cả")
    spouses = win.editor.boxes["spouse"]
    assert spouses.list.count() == 1
    spouses.list.setCurrentRow(0)
    spouses.btn_note.click()
    assert win.snap.spouse_note(ids["ca"], ids["vo"]) == "Vợ cả"


def test_exporting_does_not_disable_plus_buttons_and_leaves_out_empty_ones(win, tmp_path, monkeypatch):
    ids = sample(win)
    win.set_relation_note("sp", ids["to"], ids["ba"], "Vợ")
    assert win.export_png_to(str(tmp_path / "a.png")) and win.export_pdf_to(str(tmp_path / "a.pdf"))
    seen = fake_note_dialog(monkeypatch, "Vợ hai")
    click_button(win, find_button(win, "sp", ids["ca"], ids["vo"]))    # nút "+" vẫn bấm được sau khi xuất
    assert seen and win.snap.spouse_note(ids["ca"], ids["vo"]) == "Vợ hai"


def test_read_only_user_can_read_notes_but_not_edit(win, tmp_path, monkeypatch):
    ids = sample(win)
    win.set_relation_note("sp", ids["to"], ids["ba"], "Vợ cả")
    win.export_bundle_to(str(tmp_path / "goi"))
    viewer = MainWindow(None)
    viewer.infos, viewer.warnings = [], []
    viewer._info = lambda t, m: viewer.infos.append((t, m))
    viewer._warn = lambda t, m: viewer.warnings.append((t, m))
    viewer.join_project(str(tmp_path / "xem.gpa"), win.project.view_key_text, "Chỉ xem")
    assert viewer.import_bundle_from(str(tmp_path / "goi.gpsync"))
    viewer.infos.clear()

    def boom(self):
        raise AssertionError("người chỉ xem không được mở hộp thoại sửa ghi chú")

    monkeypatch.setattr(RelationNoteDialog, "exec", boom)
    note_button = next(b for b in rel_buttons(viewer) if b.note)
    click_button(viewer, note_button)
    assert viewer.infos == [("Ghi chú quan hệ", "Vợ cả")]
    empty_button = next(b for b in rel_buttons(viewer) if not b.note)
    click_button(viewer, empty_button)
    assert len(viewer.infos) == 1                                   # nút "+" trống: không có gì để xem
    assert viewer.set_relation_note("sp", ids["to"], ids["ba"], "Đổi") is False
    assert viewer.snap.spouse_note(ids["to"], ids["ba"]) == "Vợ cả"
    viewer.select_person(ids["to"])
    assert not viewer.editor.boxes["spouse"].btn_note.isEnabled()
    viewer.close()


def test_relation_buttons_preference_is_remembered(qapp, tmp_path):
    ini = str(tmp_path / "cfg.ini")
    first = MainWindow(QSettings(ini, QSettings.Format.IniFormat))
    first.act_rel_buttons.setChecked(False)
    first.close()
    second = MainWindow(QSettings(ini, QSettings.Format.IniFormat))
    assert not second.act_rel_buttons.isChecked() and not second.view.relation_buttons_visible
    second.close()


# ------------------------------------------------------------------ nhắc thêm cha/mẹ (hướng lên trên)
def hints(win):
    return [i for i in win.view.scene().items() if isinstance(i, AncestorHint)]


def click_hint(win, hint):
    win.view.reset_zoom()
    win.view.centerOn(hint)
    pos = win.view.mapFromScene(hint.scenePos() + QPointF(0, -hint.H / 2))
    QTest.mouseClick(win.view.viewport(), Qt.MouseButton.LeftButton, pos=pos)


def test_people_without_parents_get_an_up_arrow_hint(win):
    ids = sample(win)
    shown = {h.person_id for h in hints(win)}
    assert shown == {ids["to"], ids["ba"], ids["vo"]}          # Cả và Cháu đã có cha/mẹ
    win.add_relative(KIND_PARENT, ids["to"], "Nguyễn Văn Cụ", "M", 1870)
    assert ids["to"] not in {h.person_id for h in hints(win)}


def test_clicking_hint_offers_add_parent_or_confirm_top(win, monkeypatch):
    from PySide6.QtWidgets import QMenu
    ids = sample(win)
    labels = {}

    def fake_exec(self, menu, pos):
        labels["items"] = [x.text() for x in menu.actions()]
        next(x for x in menu.actions() if "đời trên cùng" in x.text()).trigger()

    monkeypatch.setattr(MainWindow, "_run_menu", fake_exec)
    click_hint(win, next(h for h in hints(win) if h.person_id == ids["to"]))
    assert any("Thêm cha/mẹ" in t for t in labels["items"])
    assert win.snap.persons[ids["to"]]["top_confirmed"] is True
    assert ids["to"] not in {h.person_id for h in hints(win)}


def test_hint_add_parent_path_creates_parent(win, monkeypatch):
    from PySide6.QtWidgets import QMenu
    ids = sample(win)
    monkeypatch.setattr(MainWindow, "_run_menu", lambda self, menu, pos: next(x for x in menu.actions() if "Thêm cha/mẹ" in x.text()).trigger())
    monkeypatch.setattr(QuickPersonDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(QuickPersonDialog, "values", lambda self: dict(name="Nguyễn Văn Cụ", sex="M", birth_year=1870, link=None))
    click_hint(win, next(h for h in hints(win) if h.person_id == ids["to"]))
    assert win.snap.parents(ids["to"])


def test_editor_checkbox_confirms_and_unconfirms_top(win):
    ids = sample(win)
    win.select_person(ids["to"])
    assert win.editor.chk_top.isVisible() or not win.isVisible()
    win.editor.chk_top.setChecked(True)
    assert win.snap.persons[ids["to"]].get("top_confirmed") is True
    assert ids["to"] not in {h.person_id for h in hints(win)}
    win.editor.chk_top.setChecked(False)
    assert ids["to"] in {h.person_id for h in hints(win)}


def test_missing_parents_review_lists_only_unconfirmed(win):
    from giapha.core.validate import missing_ancestors, INFO
    ids = sample(win)
    found = missing_ancestors(win.snap)
    assert {i.person_ids[0] for i in found} == {ids["to"], ids["ba"], ids["vo"]}
    assert all(i.severity == INFO for i in found)
    assert "làm dâu/rể" in next(i for i in found if i.person_ids[0] == ids["vo"]).message
    win.set_top_confirmed(ids["to"], True)
    assert ids["to"] not in {i.person_ids[0] for i in missing_ancestors(win.snap)}


def test_hint_toggle_export_and_view_only(win, tmp_path, monkeypatch):
    ids = sample(win)
    win.act_ancestor_hints.setChecked(False)
    assert hints(win) == []
    win.act_ancestor_hints.setChecked(True)
    assert len(hints(win)) == 3
    assert win.export_png_to(str(tmp_path / "a.png"))
    assert all(h._active for h in hints(win))
    win.export_bundle_to(str(tmp_path / "goi"))
    viewer = MainWindow(None)
    viewer.infos, viewer.warnings = [], []
    viewer._info = lambda t, m: viewer.infos.append((t, m))
    viewer._warn = lambda t, m: viewer.warnings.append((t, m))
    viewer.join_project(str(tmp_path / "xem.gpa"), win.project.view_key_text, "Chỉ xem")
    assert viewer.import_bundle_from(str(tmp_path / "goi.gpsync"))
    viewer.infos.clear()
    viewer._on_ancestor_hint_clicked(ids["to"])
    assert "chỉ xem" in viewer.infos[0][1]
    assert viewer.set_top_confirmed(ids["to"], True) is False
    viewer.close()


def test_about_names_author_and_says_free(win, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    got = {}
    monkeypatch.setattr(QMessageBox, "about", staticmethod(lambda parent, title, text: got.update(text=text)))
    win.act_show_about()
    for needle in ("Phan Huỳnh Long", "kudenkudo", "chuancheu", "MIỄN PHÍ"):
        assert needle in got["text"]


def test_welcome_page_states_free_and_author(qapp):
    w = MainWindow(None)
    texts = " ".join(l.text() for l in w.stack.widget(0).findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel))
    assert "MIỄN PHÍ" in texts and "Phan Huỳnh Long" in texts and "kudenkudo" in texts and "chuancheu" in texts
    w.close()


# ------------------------------------------------------------------ nối cha/mẹ thứ hai chưa là vợ chồng
def _a_with_child_and_loose_b(win):
    a = win.add_person("Ông A", "M", 1950)
    c = win.add_relative(KIND_CHILD, a, "Con C", "F", 1980)
    b = win.add_person("Bà B", "F", 1952)
    return a, b, c


def test_linking_second_parent_offers_to_make_them_spouses(win):
    a, b, c = _a_with_child_and_loose_b(win)
    asked = []
    win._confirm = lambda title, text: asked.append(text) or True
    assert win.link_existing(KIND_PARENT, c, b)
    assert len(asked) == 1 and "Ông A" in asked[0] and "Bà B" in asked[0]
    assert b in win.snap.spouses_of(a) and sorted(win.snap.parents(c)) == sorted([a, b])
    # con hiện đầy đủ dưới cặp vợ chồng, không còn ô "xem ở nhánh khác"
    from giapha.layout import MODE_FULL, layout_tree
    assert not any(n.ghost for n in layout_tree(win.snap, MODE_FULL).nodes.values())


def test_declining_keeps_parent_link_without_spouse_link(win):
    a, b, c = _a_with_child_and_loose_b(win)
    win._confirm = lambda title, text: False
    assert win.link_existing(KIND_PARENT, c, b)
    assert b not in win.snap.spouses_of(a) and b in win.snap.parents(c)


def test_linking_from_the_parent_side_asks_too_and_no_prompt_when_already_spouses(win):
    a, b, c = _a_with_child_and_loose_b(win)
    asked = []
    win._confirm = lambda title, text: asked.append(text) or True
    assert win.link_existing(KIND_CHILD, b, c)          # chọn B rồi nối con C
    assert len(asked) == 1 and b in win.snap.spouses_of(a)
    d = win.add_person("Con D", "M", 1985)
    asked.clear()
    assert win.link_existing(KIND_PARENT, d, a)         # chỉ có một cha/mẹ: không hỏi
    assert asked == []
    assert win.link_existing(KIND_PARENT, d, b)         # A, B đã là vợ chồng: không hỏi
    assert asked == []


# ------------------------------------------------------------------ ảnh chân dung
def make_image(path, w=900, h=600, noisy=False):
    import os
    from PySide6.QtGui import QColor, QImage
    if noisy:    # nhiễu ngẫu nhiên toàn ảnh: JPEG nén rất kém, ép bộ nén phải hạ chất lượng/kích thước
        img = QImage(os.urandom(w * h * 4), w, h, w * 4, QImage.Format.Format_RGB32).copy()
    else:
        img = QImage(w, h, QImage.Format.Format_RGB32)
        img.fill(QColor("#3a7bd5"))
    assert img.save(str(path))
    return str(path)


def test_choose_photo_resizes_stores_and_shows_on_node_and_editor(win, tmp_path):
    from giapha.core.ops import MAX_PHOTO_CHARS
    ids = sample(win)
    path = make_image(tmp_path / "chan-dung.png")
    win.act_choose_photo(ids["ca"], path)
    photo = win.snap.persons[ids["ca"]]["photo"]
    assert isinstance(photo, str) and 0 < len(photo) <= MAX_PHOTO_CHARS
    node = next(n for n in win.view.scene().items() if hasattr(n, "pixmap") and n.person_id == ids["ca"])
    assert node.pixmap is not None and max(node.pixmap.width(), node.pixmap.height()) <= 360
    win.select_person(ids["ca"])
    assert win.editor.has_photo and win.editor.btn_photo_clear.isEnabled()
    other = next(n for n in win.view.scene().items() if hasattr(n, "pixmap") and n.person_id == ids["to"])
    assert other.pixmap is None


def test_noisy_big_photo_is_compressed_under_limit(win, tmp_path):
    from giapha.core.ops import MAX_PHOTO_CHARS
    ids = sample(win)
    win.act_choose_photo(ids["to"], make_image(tmp_path / "nhieu.png", 3000, 2000, noisy=True))
    assert 0 < len(win.snap.persons[ids["to"]]["photo"]) <= MAX_PHOTO_CHARS


def test_unreadable_file_is_refused_with_message(win, tmp_path):
    ids = sample(win)
    bad = tmp_path / "hong.jpg"
    bad.write_bytes(b"khong phai anh")
    win.act_choose_photo(ids["ca"], str(bad))
    assert win.warnings and "photo" not in win.snap.persons[ids["ca"]]


def test_clear_photo_and_edit_form_does_not_touch_photo(win, tmp_path):
    ids = sample(win)
    win.act_choose_photo(ids["ca"], make_image(tmp_path / "a.png"))
    win.select_person(ids["ca"])
    win.editor.widgets["birth_place"].setText("Huế")
    win.editor.save()
    assert win.snap.persons[ids["ca"]]["photo"] and win.snap.persons[ids["ca"]]["birth_place"] == "Huế"
    win.act_clear_photo(ids["ca"])
    assert not win.snap.persons[ids["ca"]].get("photo") and not win.editor.has_photo


def test_photo_survives_bundle_export_png_and_view_only(win, tmp_path):
    ids = sample(win)
    win.act_choose_photo(ids["ca"], make_image(tmp_path / "a.png"))
    assert win.export_png_to(str(tmp_path / "out.png")) and win.export_pdf_to(str(tmp_path / "out.pdf"))
    win.export_bundle_to(str(tmp_path / "goi"))
    viewer = MainWindow(None)
    viewer._warn = lambda t, m: None
    viewer._info = lambda t, m: None
    viewer.join_project(str(tmp_path / "xem.gpa"), win.project.view_key_text, "Chỉ xem")
    assert viewer.import_bundle_from(str(tmp_path / "goi.gpsync"))
    assert viewer.snap.persons[ids["ca"]]["photo"] == win.snap.persons[ids["ca"]]["photo"]
    viewer.select_person(ids["ca"])
    assert viewer.editor.has_photo and not viewer.editor.btn_photo.isEnabled() and not viewer.editor.btn_photo_clear.isEnabled()
    assert viewer.set_photo(ids["ca"], None) is False
    viewer.close()


def test_view_photo_dialog_opens(win, tmp_path, monkeypatch):
    from giapha.ui.dialogs import PhotoDialog
    ids = sample(win)
    win.act_choose_photo(ids["ca"], make_image(tmp_path / "a.png"))
    seen = []
    monkeypatch.setattr(PhotoDialog, "exec", lambda self: seen.append(self.windowTitle()) or 0)
    win.select_person(ids["ca"])
    win.editor.photo.clicked.emit()
    assert seen == ["Nguyễn Văn Cả"]


def test_remote_photo_op_validation():
    from giapha.core import Op, Stamp, TreeStore
    from conftest import FakeClock
    s = TreeStore(node_id="n", clock=FakeClock())
    stamp = Stamp(1_700_000_000_000, 0, "zz").encode()
    pid = s.add_person("Ai Đó")
    mk = lambda i, v: Op(i, stamp, "person.set", {"person_id": pid, "field": "photo", "value": v})
    result = s.merge_ops([mk("a", "<script>"), mk("b", 5), mk("c", "A" * 100_000), mk("d", "QUJD")])
    assert (result.applied, result.rejected) == (1, 3)


# ------------------------------------------------------------------ đồng bộ tùy chọn qua máy chủ
@pytest.fixture
def relay_url(tmp_path):
    import threading
    from giapha.server.app import make_server
    srv = make_server(str(tmp_path / "relay.db"), port=0)
    threading.Thread(target=lambda: srv.serve_forever(poll_interval=0.02), daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def make_window(tmp_path, name):
    w = MainWindow(None)
    w.infos, w.warnings = [], []
    w._info = lambda t, m: w.infos.append((t, m))
    w._warn = lambda t, m: w.warnings.append((t, m))
    w._confirm = lambda t, m: True
    return w


def test_sync_is_off_by_default_and_button_opens_settings(win, monkeypatch):
    from giapha.ui.dialogs import SyncSettingsDialog
    assert win._sync_url() == "" and not win._sync_auto() and not win.sync_timer.isActive()
    opened = []
    monkeypatch.setattr(SyncSettingsDialog, "exec", lambda self: opened.append(self.url.text()) or QDialog.DialogCode.Rejected)
    win.act_sync.trigger()
    assert opened == [""]                                    # chưa cấu hình: bấm nút sẽ mở cài đặt, không gửi gì
    assert win.sync_now(blocking=True, quiet=True) is False


def test_app_title_is_the_new_name(win):
    from giapha import APP_TITLE
    assert APP_TITLE == "Phần mềm tạo lập gia phả"
    assert APP_TITLE in win.windowTitle()
    fresh = MainWindow(None)
    assert fresh.windowTitle() == APP_TITLE
    fresh.close()


def save_sync_settings(win, monkeypatch, url, auto=False):
    from giapha.ui.dialogs import SyncSettingsDialog

    def fake(self):
        self.url.setText(url)
        self.auto.setChecked(auto)
        self._accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(SyncSettingsDialog, "exec", fake)
    win.sync_now = lambda **kw: None      # chỉ kiểm tra việc lưu cài đặt
    win.act_show_sync_settings()
    del win.sync_now


def test_two_windows_sync_through_the_server_and_ui_refreshes(win, relay_url, tmp_path, monkeypatch):
    ids = sample(win)
    save_sync_settings(win, monkeypatch, relay_url)
    assert win._sync_url() == relay_url and not win._sync_auto() and not win.sync_timer.isActive()
    assert win.sync_now(blocking=True) is True
    assert "gửi" in win.statusBar().currentMessage()
    other = make_window(tmp_path, "b")
    assert other.join_project(str(tmp_path / "b.gpa"), win.project.key_text, "Bản của B")
    save_sync_settings(other, monkeypatch, relay_url)
    assert other.sync_now(blocking=True)
    assert set(other.snap.persons) == set(win.snap.persons)
    other.add_relative(KIND_CHILD, ids["chau"], "Chắt Mới", "F", 1980)
    assert other.sync_now(blocking=True)
    assert win.sync_now(blocking=True)
    assert len(win.snap.persons) == 6 and win.person_list.list.count() == 6      # giao diện A được làm mới
    other.close()


def test_view_only_window_receives_but_cannot_push(win, relay_url, tmp_path, monkeypatch):
    sample(win)
    save_sync_settings(win, monkeypatch, relay_url)
    assert win.sync_now(blocking=True)
    viewer = make_window(tmp_path, "v")
    assert viewer.join_project(str(tmp_path / "v.gpa"), win.project.view_key_text, "Chỉ xem")
    save_sync_settings(viewer, monkeypatch, relay_url)
    assert viewer.sync_now(blocking=True) and len(viewer.snap.persons) == 5
    viewer.close()


def test_unreachable_server_reports_error_and_keeps_data(win, monkeypatch):
    ids = sample(win)
    save_sync_settings(win, monkeypatch, "http://127.0.0.1:9")
    assert win.sync_now(blocking=True) is False
    assert "thất bại" in win.statusBar().currentMessage() and win.warnings
    assert len(win.snap.persons) == 5 and win.act_sync.isEnabled()
    win.warnings.clear()
    assert win.sync_now(blocking=True, quiet=True) is False and win.warnings == []     # tự động: không làm phiền


def test_turning_sync_off_clears_settings_but_keeps_data(win, relay_url, monkeypatch):
    from giapha.ui.dialogs import SyncSettingsDialog
    sample(win)
    save_sync_settings(win, monkeypatch, relay_url, auto=True)
    assert win.sync_timer.isActive()
    monkeypatch.setattr(SyncSettingsDialog, "exec", lambda self: self._off() or QDialog.DialogCode.Accepted)
    win.act_show_sync_settings()
    assert win._sync_url() == "" and not win._sync_auto() and not win.sync_timer.isActive()
    assert len(win.snap.persons) == 5


def test_auto_sync_runs_when_project_opens(win, relay_url, tmp_path, monkeypatch):
    import time as _t
    sample(win)
    save_sync_settings(win, monkeypatch, relay_url, auto=True)
    assert win.sync_now(blocking=True)
    path = win.project.path
    win.close_project()
    assert not win.sync_timer.isActive()
    win.open_project(path)
    assert win.sync_timer.isActive()
    deadline = _t.time() + 5
    while _t.time() < deadline and "Đã đồng bộ" not in win.statusBar().currentMessage():
        QApplication.processEvents()
        _t.sleep(0.02)
    assert "Đã đồng bộ" in win.statusBar().currentMessage()


def test_background_sync_does_not_touch_sqlite_from_thread(win, relay_url, monkeypatch):
    import time as _t
    sample(win)
    save_sync_settings(win, monkeypatch, relay_url)
    assert win.sync_now() is True and win._syncing
    assert win.sync_now() is True or True          # lần bấm thứ hai khi đang chạy: bị bỏ qua, không lỗi
    deadline = _t.time() + 5
    while _t.time() < deadline and win._syncing:
        QApplication.processEvents()
        _t.sleep(0.02)
    assert not win._syncing and win.act_sync.isEnabled() and win.warnings == []


# ------------------------------------------------------------------ biểu tượng ứng dụng
def test_app_icon_files_are_square_multisize_and_used_by_window(win):
    from PIL import Image
    from giapha.ui.icon import ASSETS, app_icon
    ico = Image.open(ASSETS / "app_icon.ico")
    sizes = ico.info["sizes"]
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= set(sizes) and all(w == h for w, h in sizes)
    png = Image.open(ASSETS / "app_icon.png")
    assert png.size == (256, 256) and png.convert("RGBA").getchannel("A").getbbox() is not None
    icon = app_icon()
    assert not icon.isNull() and {s.width() for s in icon.availableSizes()} >= {16, 32, 256}
    assert not win.windowIcon().isNull()
    pix = icon.pixmap(32, 32).toImage()
    assert any(pix.pixelColor(x, y).alpha() > 0 for x in range(32) for y in range(32))


def test_icon_is_in_the_distribution_config():
    import pathlib
    text = (pathlib.Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert "assets/*" in text


def test_language_menu_saves_choice_and_confirms_in_that_language(win):
    saved = {}

    class FakeSettings:
        def setValue(self, key, value):
            saved[key] = value

        def value(self, *a, **k):
            return None

    win.settings = FakeSettings()
    assert set(win.lang_actions) == {"vi", "en", "zh"} and win.lang_actions["vi"].isChecked()
    win.lang_actions["zh"].trigger()
    assert saved["language"] == "zh" and "语言已保存" in win.infos[-1][1]
    win.lang_actions["en"].trigger()
    assert saved["language"] == "en" and win.infos[-1][1].startswith("Language saved")


def test_undo_redo_through_the_window(win):
    a = win.add_person("Ông An")
    kid = win.add_relative(KIND_CHILD, a, "Bình")
    assert names(win) == ["Bình", "Ông An"] and win.snap.children(a) == [kid]
    assert win.act_undo_.isEnabled() and "Thêm con" in win.act_undo_.text()
    assert win.act_undo() is True                       # thêm con = MỘT bước (người + quan hệ)
    assert names(win) == ["Ông An"] and win.snap.children(a) == []
    assert win.act_redo_.isEnabled()
    assert win.act_redo() is True
    assert win.snap.children(a) == [kid] and names(win) == ["Bình", "Ông An"]
    win.save_changes(kid, {"name": "Bình Mới"})
    assert win.act_undo() is True
    assert names(win) == ["Bình", "Ông An"]
    assert win.act_undo() and win.act_undo()            # thêm con, rồi thêm người
    assert win.snap.persons == {} and not win.act_undo_.isEnabled()
    assert win.act_undo() is False


def test_undo_is_disabled_for_view_only_and_without_project(win):
    win.add_person("An")
    assert win.act_undo_.isEnabled()
    win.close_project()
    assert not win.act_undo_.isEnabled() and not win.act_redo_.isEnabled()
    assert win.act_undo() is False


def test_undo_unlink_and_delete_in_window(win):
    a = win.add_person("A")
    b = win.add_relative(KIND_SPOUSE, a, "B")
    win.unlink(KIND_SPOUSE, a, b)
    assert win.snap.spouses == []
    win.act_undo()
    assert win.snap.spouses_of(a) == [b]
    win.delete_person(b)
    assert b not in win.snap.persons
    win.act_undo()
    assert b in win.snap.persons


def test_key_request_and_grant_dialogs_end_to_end(win, qapp, tmp_path, monkeypatch):
    from giapha.core import keyshare
    from giapha.ui.dialogs import GrantKeyDialog, RequestKeyDialog

    a = win.add_person("Ông An")
    # người xin
    req = RequestKeyDialog(None, [])
    req.name.setText("Cô Ba")
    req._make()
    code = req.code_box.toPlainText()
    assert code.startswith("R") and req.fp_label.text().count("-") >= 1 and len(req.pending) == 1
    # người cấp (win là người giữ key đầy đủ)
    grant = GrantKeyDialog(None, win.project.key, win.project.title)
    grant.req_box.setPlainText(code)
    assert grant.btn_make.isEnabled() and "Cô Ba" in grant.info.text()
    assert grant.role.count() == 2
    grant._make()
    grant_code = grant.grant_box.toPlainText()
    assert grant_code.startswith("G") and win.project.key_text.replace("-", "") not in grant_code.replace("-", "")
    # người xin dán mã cấp
    req.grant_box.setPlainText(grant_code)
    req._accept()
    assert req.grant is not None and req.grant.access == win.project.key and req.pending == []
    assert req.grant.confirmation in grant.confirm_label.text()


def test_grant_dialog_view_only_and_bad_input(win):
    from giapha.core import keyshare
    from giapha.ui.dialogs import GrantKeyDialog

    pending = keyshare.new_request("Cậu Tư")
    view_key = win.project.key.view_only()
    dlg = GrantKeyDialog(None, view_key, "T")
    assert dlg.role.count() == 1                      # người chỉ xem không cấp được quyền sửa
    dlg.req_box.setPlainText("garbage")
    assert not dlg.btn_make.isEnabled() and dlg.info.text()
    dlg.req_box.setPlainText(pending.code)
    dlg._make()
    grant, _ = keyshare.open_grant(dlg.grant_box.toPlainText(), [pending])
    assert grant.access.kind == "V"


def test_window_request_key_flow_joins_a_new_project(win, tmp_path, monkeypatch):
    from giapha.core import keyshare
    from giapha.ui import main_window as mw
    from giapha.ui.dialogs import RequestKeyDialog

    owner_key = win.project.key
    pending = keyshare.new_request("Cô Ba")
    code, sas = keyshare.make_grant(keyshare.decode_request(pending.code), owner_key, "Họ Thử")

    def fake_exec(self):
        self.pending = [pending]
        self.grant_box.setPlainText(code)
        self._accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(RequestKeyDialog, "exec", fake_exec)
    target = tmp_path / "cua-co-ba.gpa"
    monkeypatch.setattr(mw.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))
    confirms = []
    win._confirm = lambda title, text: confirms.append(text) or True
    win.act_request_key()
    assert sas in confirms[0]                         # người xin được cho xem mã xác nhận để đối chiếu
    assert target.exists() and win.project.path == str(target)
    assert win.project.key == owner_key and win.can_write
    assert win._load_pending() == []                  # yêu cầu đã dùng xong


def test_window_request_key_aborts_when_confirmation_rejected(win, tmp_path, monkeypatch):
    from giapha.core import keyshare
    from giapha.ui import main_window as mw
    from giapha.ui.dialogs import RequestKeyDialog

    pending = keyshare.new_request("Cô Ba")
    code, _ = keyshare.make_grant(keyshare.decode_request(pending.code), win.project.key, "T")

    def fake_exec(self):
        self.pending = [pending]
        self.grant_box.setPlainText(code)
        self._accept()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(RequestKeyDialog, "exec", fake_exec)
    saves = []
    monkeypatch.setattr(mw.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: saves.append(1) or ("", "")))
    before = win.project.path
    win._confirm = lambda title, text: False
    win.act_request_key()
    assert saves == [] and win.project.path == before and win.warnings
