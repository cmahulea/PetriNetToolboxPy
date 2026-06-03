# arcClass.py

from math import atan2, cos, sin, pi, sqrt

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QBrush,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
)


class ArcWeightLabel(QGraphicsSimpleTextItem):
    """
    Movable label for the weight of an arc.
    """

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)

        self._programmatic_move = False

        self.setBrush(QBrush(Qt.GlobalColor.black))

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setZValue(20)

    def mousePressEvent(self, event):
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        parent = self.parentItem()
        if parent is not None and hasattr(parent, "update_label_offset_from_position"):
            parent.update_label_offset_from_position()

        super().mouseReleaseEvent(event)

    def itemChange(self, change, value):
        if (
            change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged
            and not self._programmatic_move
        ):
            parent = self.parentItem()
            if parent is not None and hasattr(parent, "update_label_offset_from_position"):
                parent.update_label_offset_from_position()

        return super().itemChange(change, value)


class ArcItem(QGraphicsPathItem):
    """
    Graphical representation of an arc.

    arc_type:
    - regular: directed arc with one arrowhead;
    - reading: bidirectional test arc;
    - inhibitor: place-to-transition arc with a small circle at the target.
    """

    def __init__(self, arc_id, source_item, target_item, weight=1, arc_type="regular", parent=None):
        super().__init__(parent)

        if weight < 1:
            raise ValueError("The arc weight must be greater than or equal to 1.")

        self.arc_id = arc_id
        self.source_item = source_item
        self.target_item = target_item
        self.weight = weight
        self.arc_type = arc_type

        self.arrow_size = 12.0
        self.inhibitor_circle_radius = 5.0

        self._start_point = QPointF()
        self._end_point = QPointF()
        self._mid_point = QPointF()
        self._label_offset = QPointF(8, 8)

        self.setZValue(-1)
        self.setPen(QPen(Qt.GlobalColor.black, 2))
        self.setBrush(QBrush(Qt.GlobalColor.black))

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)

        self.label = ArcWeightLabel("", self)
        self.update_label_text()

        self.register_in_node(self.source_item)
        self.register_in_node(self.target_item)

        self.update_position()

    def boundingRect(self):
        extra = max(self.arrow_size, self.inhibitor_circle_radius) + self.pen().widthF() + 12
        return super().boundingRect().adjusted(-extra, -extra, extra, extra)

    def register_in_node(self, node):
        if not hasattr(node, "arcs"):
            node.arcs = []

        if self not in node.arcs:
            node.arcs.append(self)

    def update_label_text(self):
        if self.weight == 1:
            self.label.setText("")
            self.label.setVisible(False)
        else:
            self.label.setText(str(self.weight))
            self.label.setVisible(True)

    def set_weight(self, weight):
        if weight < 1:
            raise ValueError("The arc weight must be greater than or equal to 1.")

        self.weight = weight
        self.update_label_text()
        self.update_position()

    def set_arc_type(self, arc_type: str):
        if arc_type not in {"regular", "reading", "inhibitor"}:
            return

        self.arc_type = arc_type
        self.update_position()

    def update_position(self):
        self.prepareGeometryChange()

        source_center = self.source_item.sceneBoundingRect().center()
        target_center = self.target_item.sceneBoundingRect().center()

        self._start_point = self.connection_point(
            self.source_item,
            target_center,
        )

        self._end_point = self.connection_point(
            self.target_item,
            source_center,
        )

        self._mid_point = QPointF(
            (self._start_point.x() + self._end_point.x()) / 2.0,
            (self._start_point.y() + self._end_point.y()) / 2.0,
        )

        path = QPainterPath(self._start_point)

        if self.arc_type == "inhibitor":
            path.lineTo(self.inhibitor_line_end_point())
        else:
            path.lineTo(self._end_point)

        self.setPath(path)

        self.update_label_position()
        self.update()

    def connection_point(self, item, towards_point):
        rect = item.sceneBoundingRect()
        center = rect.center()

        dx = towards_point.x() - center.x()
        dy = towards_point.y() - center.y()

        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return center

        rx = rect.width() / 2.0
        ry = rect.height() / 2.0

        if isinstance(item, QGraphicsEllipseItem):
            scale = 1.0 / sqrt((dx * dx) / (rx * rx) + (dy * dy) / (ry * ry))
            return QPointF(center.x() + dx * scale, center.y() + dy * scale)

        if isinstance(item, QGraphicsRectItem):
            scale_x = rx / abs(dx) if abs(dx) > 1e-9 else float("inf")
            scale_y = ry / abs(dy) if abs(dy) > 1e-9 else float("inf")
            scale = min(scale_x, scale_y)
            return QPointF(center.x() + dx * scale, center.y() + dy * scale)

        return center

    def update_label_position(self):
        new_pos = self._mid_point + self._label_offset

        self.label._programmatic_move = True
        self.label.setPos(new_pos)
        self.label._programmatic_move = False

    def update_label_offset_from_position(self):
        self._label_offset = self.label.pos() - self._mid_point

    def paint(self, painter: QPainter, option, widget=None):
        super().paint(painter, option, widget)

        dx = self._end_point.x() - self._start_point.x()
        dy = self._end_point.y() - self._start_point.y()

        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return

        if self.arc_type == "regular":
            self.draw_arrow_head(painter, self._start_point, self._end_point)

        elif self.arc_type == "reading":
            self.draw_arrow_head(painter, self._start_point, self._end_point)
            self.draw_arrow_head(painter, self._end_point, self._start_point)

        elif self.arc_type == "inhibitor":
            center = self.inhibitor_circle_center()
            self.draw_inhibitor_circle(painter, center)

    def draw_arrow_head(self, painter: QPainter, start: QPointF, end: QPointF):
        dx = end.x() - start.x()
        dy = end.y() - start.y()

        angle = atan2(dy, dx)

        p1 = end

        p2 = QPointF(
            p1.x() - self.arrow_size * cos(angle - pi / 6),
            p1.y() - self.arrow_size * sin(angle - pi / 6),
        )

        p3 = QPointF(
            p1.x() - self.arrow_size * cos(angle + pi / 6),
            p1.y() - self.arrow_size * sin(angle + pi / 6),
        )

        arrow_head = QPolygonF([p1, p2, p3])

        painter.setPen(QPen(Qt.GlobalColor.black, 2))
        painter.setBrush(QBrush(Qt.GlobalColor.black))
        painter.drawPolygon(arrow_head)

    def draw_inhibitor_circle(self, painter: QPainter, center: QPointF):
        painter.setPen(QPen(Qt.GlobalColor.black, 2))
        painter.setBrush(QBrush(Qt.GlobalColor.white))
        painter.drawEllipse(
            center,
            self.inhibitor_circle_radius,
            self.inhibitor_circle_radius,
        )

    def remove(self):
        for node in (self.source_item, self.target_item):
            if hasattr(node, "arcs") and self in node.arcs:
                node.arcs.remove(self)

        if self.scene() is not None:
            self.scene().removeItem(self)

    def direction_vector(self):
        """
        Unit vector from the source endpoint to the target endpoint.
        """
        dx = self._end_point.x() - self._start_point.x()
        dy = self._end_point.y() - self._start_point.y()

        length = sqrt(dx * dx + dy * dy)

        if length < 1e-9:
            return QPointF(0.0, 0.0)

        return QPointF(dx / length, dy / length)

    def inhibitor_circle_center(self):
        """
        Places the inhibitor circle outside the target transition.

        The circle touches the target node border but is not centered on it.
        """
        direction = self.direction_vector()
        r = self.inhibitor_circle_radius

        return QPointF(
            self._end_point.x() - direction.x() * r,
            self._end_point.y() - direction.y() * r,
        )

    def inhibitor_line_end_point(self):
        """
        Ends the arc line at the near side of the inhibitor circle.
        """
        direction = self.direction_vector()
        r = self.inhibitor_circle_radius

        return QPointF(
            self._end_point.x() - direction.x() * 2.0 * r,
            self._end_point.y() - direction.y() * 2.0 * r,
        )