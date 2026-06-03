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

    It is a child of ArcItem, but it can be moved manually.
    The ArcItem stores the offset relative to the midpoint of the arc.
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
    Directed arc between two Petri-net nodes.

    source_item: source place or transition.
    target_item: target place or transition.
    weight: arc weight.
    """

    def __init__(self, source_item, target_item, weight=1, parent=None):
        super().__init__(parent)

        if weight < 1:
            raise ValueError("The arc weight must be a positive integer.")

        self.source_item = source_item
        self.target_item = target_item
        self.weight = weight

        self.arrow_size = 12.0

        self._start_point = QPointF()
        self._end_point = QPointF()
        self._mid_point = QPointF()

        # Manual displacement of the weight label relative to the midpoint.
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
        """
        Enlarges the repainting area to avoid visual residues
        from the arrowhead when nodes are moved.
        """
        extra = self.arrow_size + self.pen().widthF() + 12
        return super().boundingRect().adjusted(-extra, -extra, extra, extra)

    def register_in_node(self, node):
        """
        Registers the arc in the source and target nodes.
        The node must call arc.update_position() when it moves.
        """
        if not hasattr(node, "arcs"):
            node.arcs = []

        if self not in node.arcs:
            node.arcs.append(self)

    def update_label_text(self):
        """
        Shows the arc weight only if it is different from 1.
        """
        if self.weight == 1:
            self.label.setText("")
            self.label.setVisible(False)
        else:
            self.label.setText(str(self.weight))
            self.label.setVisible(True)

    def set_weight(self, weight):
        if weight < 1:
            raise ValueError("The arc weight must be a positive integer.")

        self.weight = weight
        self.update_label_text()
        self.update_position()

    def update_position(self):
        """
        Recomputes the geometry of the arc.
        """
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
        path.lineTo(self._end_point)
        self.setPath(path)

        self.update_label_position()
        self.update()

    def connection_point(self, item, towards_point):
        """
        Computes the connection point on the border of the node.

        For places: circle/ellipse boundary.
        For transitions: rectangle boundary.
        """
        rect = item.sceneBoundingRect()
        center = rect.center()

        dx = towards_point.x() - center.x()
        dy = towards_point.y() - center.y()

        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return center

        rx = rect.width() / 2.0
        ry = rect.height() / 2.0

        # Place: circle or ellipse.
        if isinstance(item, QGraphicsEllipseItem):
            scale = 1.0 / sqrt((dx * dx) / (rx * rx) + (dy * dy) / (ry * ry))
            return QPointF(center.x() + dx * scale, center.y() + dy * scale)

        # Transition: rectangle.
        if isinstance(item, QGraphicsRectItem):
            scale_x = rx / abs(dx) if abs(dx) > 1e-9 else float("inf")
            scale_y = ry / abs(dy) if abs(dy) > 1e-9 else float("inf")
            scale = min(scale_x, scale_y)
            return QPointF(center.x() + dx * scale, center.y() + dy * scale)

        return center

    def update_label_position(self):
        """
        Places the weight label at the arc midpoint plus the manual offset.
        """
        new_pos = self._mid_point + self._label_offset

        self.label._programmatic_move = True
        self.label.setPos(new_pos)
        self.label._programmatic_move = False

    def update_label_offset_from_position(self):
        """
        Updates the manual displacement of the label relative to the arc midpoint.
        """
        self._label_offset = self.label.pos() - self._mid_point

    def paint(self, painter: QPainter, option, widget=None):
        """
        Draws the arc line first and then the arrowhead.
        """
        super().paint(painter, option, widget)

        dx = self._end_point.x() - self._start_point.x()
        dy = self._end_point.y() - self._start_point.y()

        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return

        angle = atan2(dy, dx)

        p1 = self._end_point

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

    def remove(self):
        """
        Removes the arc from the scene and from the arc lists of its endpoint nodes.
        """
        for node in (self.source_item, self.target_item):
            if hasattr(node, "arcs") and self in node.arcs:
                node.arcs.remove(self)

        if self.scene() is not None:
            self.scene().removeItem(self)