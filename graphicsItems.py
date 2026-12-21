# graphicsItems.py

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
)


PLACE_RADIUS = 25
PLACE_DIAMETER = 2 * PLACE_RADIUS


class MovableLabel(QGraphicsSimpleTextItem):
    """
    Movable label associated with a place or transition.
    """

    def __init__(self, text, parent=None):
        super().__init__(text, parent)

        self.setBrush(QBrush(Qt.GlobalColor.black))

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setZValue(10)

    def itemChange(self, change, value):
        result = super().itemChange(change, value)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            scene = self.scene()
            if scene is not None and hasattr(scene, "notify_label_moved"):
                scene.notify_label_moved(self.parentItem())
        return result

    def mousePressEvent(self, event):
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)


class BoundedItemMixin:
    """
    Keeps graphical nodes inside the fixed drawing area.
    """

    def bounded_position(self, proposed_pos):
        scene = self.scene()

        if scene is None:
            return proposed_pos

        scene_rect = scene.sceneRect()
        item_rect = self.rect()

        min_x = scene_rect.left() - item_rect.left()
        max_x = scene_rect.right() - item_rect.right()
        min_y = scene_rect.top() - item_rect.top()
        max_y = scene_rect.bottom() - item_rect.bottom()

        x = min(max(proposed_pos.x(), min_x), max_x)
        y = min(max(proposed_pos.y(), min_y), max_y)

        return QPointF(x, y)


class PlaceItem(BoundedItemMixin, QGraphicsEllipseItem):
    """
    Graphical representation of a place.
    """

    def __init__(self, node_id, x, y, name="p", tokens=0):
        super().__init__(-PLACE_RADIUS, -PLACE_RADIUS, PLACE_DIAMETER, PLACE_DIAMETER)

        self.node_id = node_id
        self.name = name
        self.tokens = tokens
        self.arcs = []

        # P-timed simulation visual state. A place containing at least one
        # token whose residence time has not elapsed is filled with a pale
        # yellow color, clearly distinguishable from the white background.
        # Places without waiting tokens are left unfilled during simulation.
        self.p_timed_visual_active = False
        self.timed_waiting_tokens = 0
        self.default_brush = QBrush(Qt.GlobalColor.white)
        self.p_timed_ready_brush = QBrush(Qt.BrushStyle.NoBrush)
        self.p_timed_waiting_brush = QBrush(QColor(255, 245, 180))

        # Structural-reduction search highlight (used by RA1, RA2, ...).
        self.reduction_highlighted = False

        self.setPos(x, y)

        self.setPen(QPen(Qt.GlobalColor.black, 2))
        self.setBrush(self.default_brush)

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

        self.label = MovableLabel(self.name, self)
        self.label.setPos(-12, 30)

    def set_reduction_highlighted(self, highlighted: bool):
        self.reduction_highlighted = bool(highlighted)
        color = Qt.GlobalColor.red if self.reduction_highlighted else Qt.GlobalColor.black
        width = 3 if self.reduction_highlighted else 2
        self.setPen(QPen(color, width))
        self.update()

    def set_label(self, label: str):
        self.name = label
        self.label.setText(label)

    def toggle_label_visibility(self):
        self.label.setVisible(not self.label.isVisible())
        scene = self.scene()
        if scene is not None and hasattr(scene, "notify_label_visibility_changed"):
            scene.notify_label_visibility_changed(self)

    def set_tokens(self, tokens):
        self.tokens = tokens
        self.update()

    def set_p_timed_visual_state(
        self,
        active: bool,
        frozen_token_present: bool = False,
        waiting_tokens: int = 0,
    ):
        """Update the P-timed place indication.

        During P-timed simulation the place is filled in pale yellow whenever
        at least one token is frozen (its residence time has not elapsed at the
        current simulation time). If there is no frozen token, the place is left
        unfilled. Outside P-timed simulation the normal editor fill is restored.
        """
        self.p_timed_visual_active = bool(active)
        self.timed_waiting_tokens = max(0, int(waiting_tokens))
        frozen_token_present = bool(frozen_token_present)

        if not self.p_timed_visual_active:
            self.setBrush(self.default_brush)
        elif frozen_token_present:
            self.setBrush(self.p_timed_waiting_brush)
        else:
            self.setBrush(self.p_timed_ready_brush)

        self.update()

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return self.bounded_position(value)

        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for arc in self.arcs:
                arc.update_position()

            scene = self.scene()
            if scene is not None and hasattr(scene, "notify_node_moved"):
                scene.notify_node_moved(self)

        return super().itemChange(change, value)

    def paint(self, painter: QPainter, option, widget=None):
        super().paint(painter, option, widget)

        if self.tokens <= 0:
            return

        painter.setPen(QPen(Qt.GlobalColor.black, 1))
        painter.setBrush(QBrush(Qt.GlobalColor.black))

        if self.tokens == 1:
            painter.drawEllipse(QPointF(0, 0), 5, 5)

        elif self.tokens == 2:
            painter.drawEllipse(QPointF(-7, 0), 5, 5)
            painter.drawEllipse(QPointF(7, 0), 5, 5)

        elif self.tokens == 3:
            painter.drawEllipse(QPointF(0, -8), 5, 5)
            painter.drawEllipse(QPointF(-8, 7), 5, 5)
            painter.drawEllipse(QPointF(8, 7), 5, 5)

        else:
            painter.drawText(-8, 5, str(self.tokens))


class TransitionItem(BoundedItemMixin, QGraphicsRectItem):
    """
    Graphical representation of a transition.
    """

    def __init__(self, node_id, x, y, name="t", orientation="vertical"):
        super().__init__()

        self.node_id = node_id
        self.name = name
        self.orientation = orientation
        self.arcs = []

        self.default_brush = QBrush(Qt.GlobalColor.darkGray)
        self.highlight_brush = QBrush(Qt.GlobalColor.blue)
        self.reduction_brush = QBrush(Qt.GlobalColor.red)
        self.reduction_highlighted = False

        self.set_transition_rect()

        self.setPos(x, y)

        self.setPen(QPen(Qt.GlobalColor.black, 2))
        self.setBrush(self.default_brush)

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

        self.label = MovableLabel(self.name, self)
        self.update_label_default_position()

    def set_transition_rect(self):
        if self.orientation == "vertical":
            self.setRect(-8, -28, 16, 56)
        else:
            self.setRect(-28, -8, 56, 16)

    def update_label_default_position(self):
        if self.orientation == "vertical":
            self.label.setPos(-10, 32)
        else:
            self.label.setPos(-10, 18)

    def set_label(self, label: str):
        self.name = label
        self.label.setText(label)

    def toggle_label_visibility(self):
        self.label.setVisible(not self.label.isVisible())
        scene = self.scene()
        if scene is not None and hasattr(scene, "notify_label_visibility_changed"):
            scene.notify_label_visibility_changed(self)

    def set_orientation(self, orientation: str):
        if orientation not in {"vertical", "horizontal"}:
            return

        self.prepareGeometryChange()
        self.orientation = orientation
        self.set_transition_rect()

        for arc in self.arcs:
            arc.update_position()

        self.update()

    def rotate_90(self):
        if self.orientation == "vertical":
            self.set_orientation("horizontal")
        else:
            self.set_orientation("vertical")

    def set_reduction_highlighted(self, highlighted: bool):
        self.reduction_highlighted = bool(highlighted)
        color = Qt.GlobalColor.red if self.reduction_highlighted else Qt.GlobalColor.black
        width = 3 if self.reduction_highlighted else 2
        self.setPen(QPen(color, width))
        self.setBrush(
            self.reduction_brush if self.reduction_highlighted else self.default_brush
        )
        self.update()

    def set_highlighted(self, highlighted: bool):
        if highlighted:
            self.setBrush(self.highlight_brush)
        elif self.reduction_highlighted:
            self.setBrush(self.reduction_brush)
        else:
            self.setBrush(self.default_brush)

        self.update()

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return self.bounded_position(value)

        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for arc in self.arcs:
                arc.update_position()

            scene = self.scene()
            if scene is not None and hasattr(scene, "notify_node_moved"):
                scene.notify_node_moved(self)

        return super().itemChange(change, value)