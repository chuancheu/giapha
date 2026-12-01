"""Khung vẽ phả đồ: zoom bằng con lăn, kéo để di chuyển, bấm để chọn, xuất ảnh/PDF."""

from __future__ import annotations

from ..i18n import tr

from typing import Any, Mapping

from PySide6.QtCore import QMarginsF, QPoint, QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsView,
    QStyleOptionGraphicsItem,
    QWidget,
)

from .photo import pixmap_of
from ..core.graph import display_name, is_deceased, life_span_text
from ..core.ops import REL_PARENT_CHILD, REL_SPOUSE
from ..core.store import Snapshot
from ..core.validate import lacks_parents
from ..layout import SPOUSE_GAP, Layout, LNode

BACKGROUND = QColor("#f6f3ec")
EDGE_COLOR = QColor("#7a766c")
SPOUSE_COLOR = QColor("#b4533c")
SELECT_COLOR = QColor("#e07a00")
TEXT_COLOR = QColor("#1f1d1a")
MUTED_COLOR = QColor("#5f5b52")

# (nền, viền) theo giới tính
PALETTE = {
    "M": (QColor("#dbe8f7"), QColor("#4a7bb5")),
    "F": (QColor("#f8dfe8"), QColor("#c0587f")),
    None: (QColor("#ebe9e3"), QColor("#8d897e")),
}

MIN_SCALE = 0.04
MAX_SCALE = 4.0
MAX_EXPORT_PIXELS = 60_000_000
MAX_PDF_POINTS = 14_000.0  # giới hạn trang PDF của nhiều trình đọc (~200 inch)
_EXPORTING = False        # đang xuất ảnh/PDF: ẩn các nút "+" trống


class NodeItem(QGraphicsItem):
    """Ô một người (hoặc ô "bóng" trỏ về người thật ở nhánh khác)."""

    def __init__(self, node: LNode, person: Mapping[str, Any]) -> None:
        super().__init__()
        self.node = node
        self.person_id = node.person_id
        self.ghost = node.ghost
        self.name = display_name(person)
        self.span = "" if node.ghost else life_span_text(person)
        self.sex = person.get("sex") if person.get("sex") in ("M", "F") else None
        self.deceased = is_deceased(person)
        photo = None if node.ghost else person.get("photo")
        self.pixmap = pixmap_of(photo) if isinstance(photo, str) and photo else None
        if self.pixmap is not None and self.pixmap.isNull():
            self.pixmap = None
        self.is_selected = False
        self.setPos(node.x, node.y)
        self.setZValue(2)
        self.setAcceptHoverEvents(False)

    def boundingRect(self) -> QRectF:
        return QRectF(-3, -3, self.node.w + 6, self.node.h + 12)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        w, h = self.node.w, self.node.h
        fill, border = PALETTE[self.sex]
        lod = 1.0 if _EXPORTING else option.levelOfDetailFromTransform(painter.worldTransform())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pen = QPen(SELECT_COLOR if self.is_selected else border)
        pen.setWidthF(3.4 if self.is_selected else 1.6)
        if self.ghost:
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setBrush(QBrush(QColor(255, 255, 255, 140)))
        else:
            painter.setBrush(QBrush(fill))
        painter.setPen(pen)
        painter.drawRoundedRect(QRectF(0, 0, w, h), 9, 9)

        if self.deceased and not self.ghost:  # vạch đen nhỏ ở góc: đã mất
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor("#3b3935")))
            painter.drawRoundedRect(QRectF(w - 22, 0, 14, 5), 2, 2)

        pad = 8.0
        if self.pixmap is not None:   # ảnh chân dung ở bên trái ô
            size = h - 12
            frame = QRectF(6, 6, size, size)
            clip = QPainterPath()
            clip.addRoundedRect(frame, 6, 6)
            painter.save()
            painter.setClipPath(clip)
            scaled = self.pixmap.scaled(int(size * 2), int(size * 2), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                        Qt.TransformationMode.SmoothTransformation)
            sx, sy = (scaled.width() - size * 2) / 2, (scaled.height() - size * 2) / 2
            painter.drawPixmap(frame, scaled, QRectF(sx, sy, size * 2, size * 2))
            painter.restore()
            painter.setPen(QPen(border, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(frame, 6, 6)
            pad = 6 + size + 6

        if lod >= 0.3:
            painter.setPen(MUTED_COLOR if self.ghost else TEXT_COLOR)
            name_font = QFont(painter.font())
            name_font.setPixelSize(15)
            name_font.setBold(not self.ghost)
            name_font.setItalic(self.ghost)
            second_line = tr("xem ở nhánh khác") if self.ghost else self.span
            fm = QFontMetricsF(name_font)
            if second_line and fm.horizontalAdvance(self.name) > w - pad - 8:
                name_font.setPixelSize(13)  # tên dài xuống hai dòng: thu nhỏ để không chạm dòng năm sinh
                fm = QFontMetricsF(name_font)
            painter.setFont(name_font)
            name_rect = QRectF(pad, 4, w - pad - 8, 36 if second_line else h - 10)
            text = fm.elidedText(self.name, Qt.TextElideMode.ElideRight, (w - pad - 8) * 1.85)
            painter.drawText(
                name_rect,
                int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                text,
            )
            if second_line:
                small = QFont(painter.font())
                small.setPixelSize(12)
                small.setBold(False)
                small.setItalic(False)
                painter.setFont(small)
                painter.setPen(MUTED_COLOR)
                painter.drawText(
                    QRectF(pad, h - 22, w - pad - 8, 16), int(Qt.AlignmentFlag.AlignCenter), second_line
                )

        if self.node.hidden and not self.ghost:
            pill = QRectF(w / 2 - 20, h - 2, 40, 16)
            painter.setPen(QPen(border, 1.2))
            painter.setBrush(QBrush(QColor("#ffffff")))
            painter.drawRoundedRect(pill, 8, 8)
            if lod >= 0.3:
                f = QFont(painter.font())
                f.setPixelSize(11)
                f.setBold(True)
                painter.setFont(f)
                painter.setPen(TEXT_COLOR)
                painter.drawText(pill, int(Qt.AlignmentFlag.AlignCenter), f"+{self.node.hidden}")


class AncestorHint(QGraphicsItem):
    """Nút "↑" nhỏ trên đầu ô của người chưa có cha/mẹ: bấm để thêm cha/mẹ hoặc xác nhận đã hết."""

    W, H = 30.0, 17.0

    def __init__(self, node: LNode, name: str) -> None:
        super().__init__()
        self.person_id = node.person_id
        self._hover = False
        self._active = True
        self.setPos(node.x + node.w / 2, node.y - 1)
        self.setZValue(6)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr('{0} chưa có cha/mẹ.\nBấm để thêm cha/mẹ, hoặc xác nhận đây là đời trên cùng.', name))

    def boundingRect(self) -> QRectF:
        return QRectF(-self.W / 2 - 2, -self.H - 2, self.W + 4, self.H + 4)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        if self._active:
            path.addRoundedRect(QRectF(-self.W / 2, -self.H, self.W, self.H), 8, 8)
        return path

    def hoverEnterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def hoverLeaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        if _EXPORTING:
            return   # ảnh/PDF xuất không có nút nhắc
        lod = option.levelOfDetailFromTransform(painter.worldTransform())
        self._active = lod >= 0.45
        if not self._active:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor("#c28a1b"), 1.3))
        painter.setBrush(QBrush(QColor("#ffe2a0") if self._hover else QColor("#fff4d6")))
        painter.drawRoundedRect(QRectF(-self.W / 2, -self.H, self.W, self.H), 8, 8)
        painter.setPen(QPen(QColor("#8a5d00"), 1.8))
        painter.drawLine(QPointF(0, -3.5), QPointF(0, -13.5))
        painter.drawLine(QPointF(0, -13.5), QPointF(-4, -9.5))
        painter.drawLine(QPointF(0, -13.5), QPointF(4, -9.5))


class RelButton(QGraphicsItem):
    """Nút nằm trên đường nối: hiện ghi chú của quan hệ, hoặc dấu "+" để thêm ghi chú."""

    HEIGHT = 18.0

    def __init__(self, rel: str, a: str, b: str, note: str | None, anchor_x: float, y: float,
                 side: int, max_width: float, color: QColor, who: str = "") -> None:
        super().__init__()
        self.rel, self.a, self.b = rel, a, b   # a, b: ID người (cha-con: a = cha/mẹ)
        self.note = note or ""
        self.color = color
        self._hover = False
        self._active = True
        self._font = QFont()
        self._font.setPixelSize(11)
        if self.note:
            fm = QFontMetricsF(self._font)
            self._text = fm.elidedText(self.note, Qt.TextElideMode.ElideRight, max(max_width - 14, 12))
            self.w = min(max_width, fm.horizontalAdvance(self._text) + 14)
        else:
            self._text, self.w = "", self.HEIGHT
        # side != 0: mép trong của nút cách điểm neo 9px, nút lệch về phía `side`.
        self.setPos(QPointF(anchor_x + side * (9 + self.w / 2) if side else anchor_x, y))
        self.setZValue(5)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip((f"{who}\n" if who else "") + (self.note or tr("Bấm để thêm ghi chú quan hệ")))

    def boundingRect(self) -> QRectF:
        return QRectF(-self.w / 2 - 2, -self.HEIGHT / 2 - 2, self.w + 4, self.HEIGHT + 4)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        if self._active:  # nút "+" đang ẩn (thu nhỏ quá) thì không bắt chuột
            path.addRoundedRect(QRectF(-self.w / 2, -self.HEIGHT / 2, self.w, self.HEIGHT), 9, 9)
        return path

    def hoverEnterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def hoverLeaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        empty = not self.note
        if _EXPORTING:
            if empty:
                return  # ảnh/PDF xuất không có nút "+" trống; xuất không được đổi trạng thái của nút trên màn hình
            lod = 1.0
        else:
            lod = option.levelOfDetailFromTransform(painter.worldTransform())
            self._active = not (empty and lod < 0.45)
            if not self._active:
                return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(-self.w / 2, -self.HEIGHT / 2, self.w, self.HEIGHT)
        painter.setPen(QPen(self.color, 1.3))
        painter.setBrush(QBrush(QColor("#ffe2a0") if self._hover else QColor("#fffaf0" if empty else "#ffffff")))
        painter.drawRoundedRect(rect, self.HEIGHT / 2, self.HEIGHT / 2)
        if empty:
            painter.setPen(QPen(self.color, 1.7))
            painter.drawLine(QPointF(-4, 0), QPointF(4, 0))
            painter.drawLine(QPointF(0, -4), QPointF(0, 4))
        elif lod >= 0.3:
            painter.setFont(self._font)
            painter.setPen(TEXT_COLOR)
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self._text)


class TreeView(QGraphicsView):
    personClicked = Signal(str)
    relationClicked = Signal(str, str, str)  # (loại quan hệ, ID người a, ID người b)
    ancestorHintClicked = Signal(str)        # ID người chưa có cha/mẹ
    personDoubleClicked = Signal(str)
    contextRequested = Signal(str, QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setBackgroundBrush(QBrush(BACKGROUND))
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self._items: dict[str, NodeItem] = {}        # khóa nút -> ô
        self._by_person: dict[str, NodeItem] = {}    # ID người -> ô thật
        self._selected: str | None = None
        self._press_pos = QPoint()
        self._empty_hint = tr("Chưa có ai trong phả hệ.\nChọn “Thêm người” để bắt đầu.")
        self._empty = True
        self._show_relation_buttons = True
        self._show_ancestor_hints = True
        self._last: tuple[Layout, Snapshot] | None = None

    # ------------------------------------------------------------------ nội dung
    def set_layout(self, layout: Layout, snap: Snapshot, *, keep_view: bool = True) -> None:
        self._scene.clear()
        self._items.clear()
        self._by_person.clear()
        self._empty = not layout.nodes
        self._last = (layout, snap)

        for edge in layout.edges:
            a, b = layout.nodes[edge.a], layout.nodes[edge.b]
            path = QPainterPath()
            if edge.kind == "child":
                ax, ay = a.x + a.w / 2, a.y + a.h
                bx, by = b.x + b.w / 2, b.y
                mid = (ay + by) / 2
                path.moveTo(ax, ay)
                path.lineTo(ax, mid)
                path.lineTo(bx, mid)
                path.lineTo(bx, by)
                pen = QPen(EDGE_COLOR, 1.5)
                z = 0
            else:
                left, right = (a, b) if a.x <= b.x else (b, a)
                y = left.y + left.h / 2
                path.moveTo(left.x + left.w, y)
                path.lineTo(right.x, y)
                pen = QPen(SPOUSE_COLOR, 2.6)
                z = 1
            pen.setCosmetic(True)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            item = QGraphicsPathItem(path)
            item.setPen(pen)
            item.setZValue(z)
            self._scene.addItem(item)

        for key, node in layout.nodes.items():
            item = NodeItem(node, snap.persons.get(node.person_id, {}))
            self._scene.addItem(item)
            self._items[key] = item
            if not node.ghost:
                self._by_person[node.person_id] = item
        self._add_relation_buttons(layout, snap)
        if self._show_ancestor_hints:
            for node in layout.nodes.values():
                if not node.ghost and lacks_parents(snap, node.person_id):
                    self._scene.addItem(AncestorHint(node, self._name(snap, node.person_id)))
        self.set_selected(self._selected)
        self._scene.setSceneRect(QRectF(0, 0, max(layout.width, 1), max(layout.height, 1)))
        if not keep_view:
            self.fit()
        self.viewport().update()

    @property
    def relation_buttons_visible(self) -> bool:
        return self._show_relation_buttons

    def set_relation_buttons(self, visible: bool) -> None:
        """Bật/tắt các nút "+" trên đường nối (ghi chú đã có luôn hiện)."""
        if visible != self._show_relation_buttons:
            self._show_relation_buttons = visible
            if self._last is not None:
                self.set_layout(*self._last)

    @property
    def ancestor_hints_visible(self) -> bool:
        return self._show_ancestor_hints

    def set_ancestor_hints(self, visible: bool) -> None:
        if visible != self._show_ancestor_hints:
            self._show_ancestor_hints = visible
            if self._last is not None:
                self.set_layout(*self._last)

    def _add_relation_buttons(self, layout: Layout, snap: Snapshot) -> None:
        rows: dict[float, list[tuple[float, float]]] = {}
        for n in layout.nodes.values():
            rows.setdefault(n.y, []).append((n.x, n.x + n.w))
        placed: dict[int, list[QRectF]] = {}  # theo hàng: vùng các nút đã đặt, để nút sau không đè lên
        for edge in layout.edges:
            a, b = layout.nodes[edge.a], layout.nodes[edge.b]
            if edge.kind == "spouse":
                left, right = (a, b) if a.x <= b.x else (b, a)
                note = snap.spouse_note(left.person_id, right.person_id)
                gap_l, gap_r = left.x + left.w, right.x
                if any(gap_l <= x0 and x1 <= gap_r for x0, x1 in rows[left.y]):
                    gap_l = gap_r - SPOUSE_GAP  # có ô khác nằm giữa: đặt sát ô bên phải
                anchor, y, side = (gap_l + gap_r) / 2, left.y + left.h / 2, 0
                # Nhãn được phủ lên mép hai ô một chút (chữ trong ô nằm giữa nên không bị che).
                max_w = min(max(gap_r - gap_l, 18.0) + 30.0, 150.0)
                args = (REL_SPOUSE, left.person_id, right.person_id, SPOUSE_COLOR)
                who = f"{self._name(snap, left.person_id)}  ♥  {self._name(snap, right.person_id)}"
            else:
                note = snap.parent_child_note(a.person_id, b.person_id)
                ax, bx = a.x + a.w / 2, b.x + b.w / 2
                anchor, y = bx, ((a.y + a.h) + b.y) / 2
                side = (ax > bx) - (ax < bx)
                max_w = 110.0
                args = (REL_PARENT_CHILD, a.person_id, b.person_id, EDGE_COLOR)
                who = tr('{0} (cha/mẹ)  →  {1} (con)', self._name(snap, a.person_id), self._name(snap, b.person_id))
            if not note and not self._show_relation_buttons:
                continue
            button = RelButton(args[0], args[1], args[2], note, anchor, y, side, max_w, args[3], who)
            taken = placed.setdefault(round(y / 12), [])
            for _ in range(8):  # trùng chỗ (vd. con có hai cha mẹ cùng bên trái): dịch ra xa dọc đường nối
                if not any(button.sceneBoundingRect().intersects(r) for r in taken):
                    break
                button.moveBy((side or 1) * (button.w + 6), 0)
            taken.append(button.sceneBoundingRect())
            self._scene.addItem(button)

    @staticmethod
    def _name(snap: Snapshot, pid: str) -> str:
        return display_name(snap.persons.get(pid, {}))

    def set_selected(self, pid: str | None) -> None:
        self._selected = pid
        for item in self._items.values():
            flag = pid is not None and item.person_id == pid and not item.ghost
            if item.is_selected != flag:
                item.is_selected = flag
                item.setZValue(3 if flag else 2)
                item.update()

    def has_person(self, pid: str) -> bool:
        return pid in self._by_person

    def center_on_person(self, pid: str) -> None:
        item = self._by_person.get(pid)
        if item is not None:
            self.centerOn(item)

    # ------------------------------------------------------------------ zoom
    def scale_factor(self) -> float:
        return self.transform().m11()

    def zoom_by(self, factor: float) -> None:
        target = min(max(self.scale_factor() * factor, MIN_SCALE), MAX_SCALE)
        factor = target / self.scale_factor()
        self.scale(factor, factor)

    def zoom_in(self) -> None:
        self.zoom_by(1.25)

    def zoom_out(self) -> None:
        self.zoom_by(0.8)

    def reset_zoom(self) -> None:
        self.resetTransform()

    def fit(self) -> None:
        rect = self._scene.sceneRect()
        if rect.isEmpty() or self._empty:
            return
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        if self.scale_factor() > 1.0:  # cây nhỏ: không phóng to quá cỡ thật
            self.resetTransform()
            self.centerOn(rect.center())
        elif self.scale_factor() < MIN_SCALE:
            self.resetTransform()
            self.scale(MIN_SCALE, MIN_SCALE)

    def wheelEvent(self, event) -> None:  # noqa: N802 (tên do Qt quy định)
        delta = event.angleDelta().y()
        if delta:
            self.zoom_by(1.0015 ** delta)
        event.accept()

    # ------------------------------------------------------------------ chuột
    def _hit(self, pos: QPoint) -> NodeItem | RelButton | AncestorHint | None:
        """Phần tử trên cùng dưới con trỏ: nút ghi chú, hoặc ô người."""
        for item in self.items(pos):  # từ trên xuống dưới
            if isinstance(item, (RelButton, NodeItem, AncestorHint)):
                return item
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton and (pos - self._press_pos).manhattanLength() < 5:
            item = self._hit(pos)
            if isinstance(item, RelButton):
                self.relationClicked.emit(item.rel, item.a, item.b)
            elif isinstance(item, AncestorHint):
                self.ancestorHintClicked.emit(item.person_id)
            elif isinstance(item, NodeItem):
                self.personClicked.emit(item.person_id)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        item = self._hit(event.position().toPoint())
        if isinstance(item, (RelButton, AncestorHint)):
            event.accept()
            return
        if isinstance(item, NodeItem) and event.button() == Qt.MouseButton.LeftButton:
            self.personDoubleClicked.emit(item.person_id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        item = self._hit(event.pos())
        if isinstance(item, NodeItem):
            self.contextRequested.emit(item.person_id, event.globalPos())
            event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_in()
        elif key == Qt.Key.Key_Minus:
            self.zoom_out()
        elif key == Qt.Key.Key_0:
            self.fit()
        else:
            super().keyPressEvent(event)

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802
        if self._empty:
            painter.resetTransform()
            painter.setPen(MUTED_COLOR)
            font = QFont(painter.font())
            font.setPixelSize(17)
            painter.setFont(font)
            painter.drawText(
                QRectF(self.viewport().rect()),
                int(Qt.AlignmentFlag.AlignCenter),
                self._empty_hint,
            )

    # ------------------------------------------------------------------ xuất
    def _render(self, painter: QPainter, target: QRectF) -> None:
        global _EXPORTING
        previous = self._selected
        self.set_selected(None)  # ảnh xuất không có viền chọn
        _EXPORTING = True        # ... và không có nút "+" trống
        try:
            self._scene.render(painter, target, self._scene.sceneRect())
        finally:
            _EXPORTING = False
            self.set_selected(previous)

    def render_image(self, scale: float = 1.5) -> QImage:
        rect = self._scene.sceneRect()
        if self._empty or rect.isEmpty():
            raise ValueError(tr("phả hệ đang trống"))
        scale = min(scale, (MAX_EXPORT_PIXELS / (rect.width() * rect.height())) ** 0.5)
        w, h = max(1, int(rect.width() * scale)), max(1, int(rect.height() * scale))
        image = QImage(w, h, QImage.Format.Format_ARGB32)
        image.fill(BACKGROUND)
        painter = QPainter(image)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        try:
            self._render(painter, QRectF(0, 0, w, h))
        finally:
            painter.end()
        return image

    def export_pdf(self, path: str, title: str = tr("Gia phả")) -> None:
        """PDF vector, một trang vừa khít cả phả đồ (thu nhỏ nếu vượt giới hạn trang)."""
        rect = self._scene.sceneRect()
        if self._empty or rect.isEmpty():
            raise ValueError(tr("phả hệ đang trống"))
        to_points = 72.0 / 96.0
        w_pt, h_pt = rect.width() * to_points, rect.height() * to_points
        shrink = min(1.0, MAX_PDF_POINTS / max(w_pt, h_pt))
        w_pt, h_pt = max(w_pt * shrink, 72.0), max(h_pt * shrink, 72.0)

        writer = QPdfWriter(path)
        writer.setResolution(72)
        writer.setTitle(title)
        writer.setPageSize(QPageSize(QSizeF(w_pt, h_pt), QPageSize.Unit.Point))
        writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Point)
        painter = QPainter(writer)
        try:
            painter.fillRect(QRectF(0, 0, w_pt, h_pt), BACKGROUND)
            painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
            self._render(painter, QRectF(0, 0, w_pt, h_pt))
        finally:
            painter.end()
