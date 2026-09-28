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
    """Movable label for the weight of an arc."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self._programmatic_move = False
        self.setBrush(QBrush(Qt.GlobalColor.black))
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        # The handle itself is deliberately not selectable.  The arc owns the
        # selection state; this prevents a click on a visible handle from
        # deselecting the arc (which would immediately hide the handles).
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


class ArcControlPoint(QGraphicsEllipseItem):
    """
    Draggable control point of a cubic Bezier arc.

    The point is a child of ArcItem.  ArcItem itself stays at scene position (0, 0),
    so the control-point coordinates are also scene coordinates.  This makes the
    control points easy to save in PNML and keeps them fixed when only one of the
    endpoint nodes is moved.
    """

    RADIUS = 5.0

    def __init__(self, parent=None):
        r = self.RADIUS
        super().__init__(-r, -r, 2 * r, 2 * r, parent)
        self.setPen(QPen(Qt.GlobalColor.black, 1))
        self.setBrush(QBrush(Qt.GlobalColor.white))
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        # The arc owns the selection state.  Keeping the handle non-selectable
        # prevents clicking it from deselecting the arc and hiding the handles
        # in the middle of a drag.
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setZValue(30)

    def mousePressEvent(self, event):
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        parent = self.parentItem()
        if parent is not None:
            parent.setSelected(True)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)

    def itemChange(self, change, value):
        result = super().itemChange(change, value)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            parent = self.parentItem()
            if parent is not None and not getattr(parent, "_updating_handles", False):
                parent.update_position()
                parent.notify_control_points_changed()
        return result


class ArcItem(QGraphicsPathItem):
    """
    Graphical representation of an arc.

    arc_type:
    - regular: directed arc with one arrowhead;
    - reading: bidirectional test arc;
    - inhibitor: place-to-transition arc with a small circle at the target.

    If two control points are present, the line is drawn as a cubic Bezier curve:
        start -> control point 1 -> control point 2 -> end
    """

    def __init__(
        self,
        arc_id,
        source_item,
        target_item,
        weight=1,
        arc_type="regular",
        control_points=None,
        parent=None,
    ):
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
        self.reduction_highlighted = False

        self._start_point = QPointF()
        self._end_point = QPointF()
        self._mid_point = QPointF()
        self._label_offset = QPointF(8, 8)
        self._updating_handles = False
        self.control_handles = []

        # Last endpoint positions used to detect a rigid multi-selection move.
        # When both endpoint nodes of a curved arc are selected and Qt moves
        # them together, the two Bezier control points must follow by exactly
        # the same translation.
        self._last_source_center = self.source_item.sceneBoundingRect().center()
        self._last_target_center = self.target_item.sceneBoundingRect().center()

        self.setZValue(-1)
        self.setPen(QPen(Qt.GlobalColor.black, 2))
        # An arc is an open path.  Giving QGraphicsPathItem a solid brush makes
        # Qt implicitly close and fill a cubic Bezier path, producing the large
        # black areas that appeared while moving control points.
        self.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)

        self.label = ArcWeightLabel("", self)
        self.update_label_text()

        self.register_in_node(self.source_item)
        self.register_in_node(self.target_item)

        if control_points and len(control_points) == 2:
            self.set_control_points(control_points, notify=False)

        self.update_position()

    def set_reduction_highlighted(self, highlighted: bool):
        """Highlight an arc belonging to a reducible construction in red."""
        self.reduction_highlighted = bool(highlighted)
        color = Qt.GlobalColor.red if self.reduction_highlighted else Qt.GlobalColor.black
        self.setPen(QPen(color, 3 if self.reduction_highlighted else 2))
        self.label.setBrush(QBrush(color))
        self.update()

    # ------------------------------------------------------------
    # Control points / cubic curve
    # ------------------------------------------------------------

    def has_control_points(self):
        return len(self.control_handles) == 2

    def itemChange(self, change, value):
        result = super().itemChange(change, value)
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            self._update_control_points_visibility(bool(value))
        return result

    def _update_control_points_visibility(self, selected=None):
        """Show Bezier handles only while this arc is selected."""
        if selected is None:
            selected = self.isSelected()
        for handle in self.control_handles:
            handle.setVisible(bool(selected))

    def control_point_positions(self):
        return [(handle.pos().x(), handle.pos().y()) for handle in self.control_handles]

    def set_control_points(self, points, notify=True):
        if not points or len(points) != 2:
            self.remove_control_points(notify=notify)
            return

        self._clear_control_handles()
        self._updating_handles = True
        try:
            for point in points:
                if isinstance(point, QPointF):
                    pos = point
                else:
                    pos = QPointF(float(point[0]), float(point[1]))
                handle = ArcControlPoint(self)
                handle.setPos(pos)
                self.control_handles.append(handle)
        finally:
            self._updating_handles = False

        self._update_control_points_visibility()
        self.update_position()
        if notify:
            self.notify_control_points_changed()

    def add_control_points(self):
        """Adds two control points initially located on the current straight arc."""
        if self.has_control_points():
            return

        # Make sure endpoints reflect the current node positions.
        self.update_position()
        start = self._start_point
        end = self._end_point
        p1 = QPointF(
            start.x() + (end.x() - start.x()) / 3.0,
            start.y() + (end.y() - start.y()) / 3.0,
        )
        p2 = QPointF(
            start.x() + 2.0 * (end.x() - start.x()) / 3.0,
            start.y() + 2.0 * (end.y() - start.y()) / 3.0,
        )
        self.set_control_points([p1, p2], notify=True)

    def remove_control_points(self, notify=True):
        if not self.control_handles:
            return
        self._clear_control_handles()
        self.update_position()
        if notify:
            self.notify_control_points_changed()

    def _clear_control_handles(self):
        for handle in self.control_handles:
            scene = handle.scene()
            handle.setParentItem(None)
            if scene is not None:
                scene.removeItem(handle)
        self.control_handles = []

    def notify_control_points_changed(self):
        scene = self.scene()
        if scene is not None and hasattr(scene, "notify_arc_control_points_changed"):
            scene.notify_arc_control_points_changed(self)

    # ------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------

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

        # If the complete selected sub-net is translated, Qt moves the selected
        # nodes one after another. The control points are children of the arc
        # (the arc itself is not movable), so they would otherwise remain at
        # their old scene coordinates. Detect the common endpoint translation
        # and apply it once to both Bezier handles.
        control_points_shifted = False
        if self.has_control_points():
            source_delta = source_center - self._last_source_center
            target_delta = target_center - self._last_target_center

            both_endpoints_selected = (
                self.source_item.isSelected()
                and self.target_item.isSelected()
            )

            same_translation = (
                abs(source_delta.x() - target_delta.x()) < 1e-7
                and abs(source_delta.y() - target_delta.y()) < 1e-7
            )
            nonzero_translation = (
                abs(source_delta.x()) > 1e-7
                or abs(source_delta.y()) > 1e-7
            )

            if both_endpoints_selected and same_translation and nonzero_translation:
                self._updating_handles = True
                try:
                    for handle in self.control_handles:
                        handle.setPos(handle.pos() + source_delta)
                finally:
                    self._updating_handles = False

                control_points_shifted = True
                self._last_source_center = QPointF(source_center)
                self._last_target_center = QPointF(target_center)

            elif not both_endpoints_selected:
                # Ordinary editing of a single endpoint keeps the control points
                # fixed in scene coordinates. Update the reference positions so a
                # later group move starts from the correct geometry.
                self._last_source_center = QPointF(source_center)
                self._last_target_center = QPointF(target_center)

        else:
            self._last_source_center = QPointF(source_center)
            self._last_target_center = QPointF(target_center)

        if self.has_control_points():
            cp1 = self.control_handles[0].pos()
            cp2 = self.control_handles[1].pos()
            source_towards = cp1
            target_towards = cp2
        else:
            cp1 = cp2 = None
            source_towards = target_center
            target_towards = source_center

        self._start_point = self.connection_point(self.source_item, source_towards)
        self._end_point = self.connection_point(self.target_item, target_towards)

        final_line_point = (
            self.inhibitor_line_end_point()
            if self.arc_type == "inhibitor"
            else self._end_point
        )

        path = QPainterPath(self._start_point)
        if self.has_control_points():
            path.cubicTo(cp1, cp2, final_line_point)
        else:
            path.lineTo(final_line_point)

        self.setPath(path)
        self._mid_point = path.pointAtPercent(0.5)
        self.update_label_position()
        self.update()

        if control_points_shifted:
            # Persist the automatically translated control points in the logical
            # arc so Save/PNML stores the moved curve, not its previous shape.
            self.notify_control_points_changed()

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

    # ------------------------------------------------------------
    # Painting arrowheads / inhibitor circle
    # ------------------------------------------------------------

    def paint(self, painter: QPainter, option, widget=None):
        super().paint(painter, option, widget)

        if self.has_control_points():
            cp1 = self.control_handles[0].pos()
            cp2 = self.control_handles[1].pos()
            start_tangent_from = cp1
            end_tangent_from = cp2
        else:
            start_tangent_from = self._end_point
            end_tangent_from = self._start_point

        if self.arc_type == "regular":
            self.draw_arrow_head(painter, end_tangent_from, self._end_point)

        elif self.arc_type == "reading":
            self.draw_arrow_head(painter, end_tangent_from, self._end_point)
            self.draw_arrow_head(painter, start_tangent_from, self._start_point)

        elif self.arc_type == "inhibitor":
            self.draw_inhibitor_circle(painter, self.inhibitor_circle_center())

    def draw_arrow_head(self, painter: QPainter, start: QPointF, end: QPointF):
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return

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
        color = Qt.GlobalColor.red if self.reduction_highlighted else Qt.GlobalColor.black
        painter.setPen(QPen(color, 2))
        painter.setBrush(QBrush(color))
        painter.drawPolygon(arrow_head)

    def draw_inhibitor_circle(self, painter: QPainter, center: QPointF):
        color = Qt.GlobalColor.red if self.reduction_highlighted else Qt.GlobalColor.black
        painter.setPen(QPen(color, 2))
        painter.setBrush(QBrush(Qt.GlobalColor.white))
        painter.drawEllipse(
            center,
            self.inhibitor_circle_radius,
            self.inhibitor_circle_radius,
        )

    # ------------------------------------------------------------
    # Removal and tangent helpers
    # ------------------------------------------------------------

    def remove(self):
        for node in (self.source_item, self.target_item):
            if hasattr(node, "arcs") and self in node.arcs:
                node.arcs.remove(self)
        if self.scene() is not None:
            self.scene().removeItem(self)

    def direction_vector(self):
        """Unit tangent vector at the target endpoint."""
        if self.has_control_points():
            origin = self.control_handles[1].pos()
        else:
            origin = self._start_point

        dx = self._end_point.x() - origin.x()
        dy = self._end_point.y() - origin.y()
        length = sqrt(dx * dx + dy * dy)
        if length < 1e-9:
            return QPointF(0.0, 0.0)
        return QPointF(dx / length, dy / length)

    def inhibitor_circle_center(self):
        direction = self.direction_vector()
        r = self.inhibitor_circle_radius
        return QPointF(
            self._end_point.x() - direction.x() * r,
            self._end_point.y() - direction.y() * r,
        )

    def inhibitor_line_end_point(self):
        direction = self.direction_vector()
        r = self.inhibitor_circle_radius
        return QPointF(
            self._end_point.x() - direction.x() * 2.0 * r,
            self._end_point.y() - direction.y() * 2.0 * r,
        )
