# main.py

import sys

from PySide6.QtWidgets import (
    QApplication,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QMainWindow,
)
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QPainter, QPen

from arcClass import ArcItem


# ============================================================
# Editor dimensions
# ============================================================

PLACE_RADIUS = 25
PLACE_DIAMETER = 2 * PLACE_RADIUS

GRID_COLUMNS = 30
GRID_ROWS = 30

GRID_SPACING = 80
SCENE_MARGIN = 80

SCENE_WIDTH = 2 * SCENE_MARGIN + PLACE_DIAMETER + (GRID_COLUMNS - 1) * GRID_SPACING
SCENE_HEIGHT = 2 * SCENE_MARGIN + PLACE_DIAMETER + (GRID_ROWS - 1) * GRID_SPACING


def grid_position(column, row):
    """
    Returns the center position of a node placed on the editor grid.
    Columns and rows are zero-based.

    column = 0, ..., 29
    row    = 0, ..., 29
    """
    x = SCENE_MARGIN + PLACE_RADIUS + column * GRID_SPACING
    y = SCENE_MARGIN + PLACE_RADIUS + row * GRID_SPACING
    return QPointF(x, y)


class GridScene(QGraphicsScene):
    """
    Fixed-size drawing scene with a light grid.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSceneRect(0, 0, SCENE_WIDTH, SCENE_HEIGHT)

    def drawBackground(self, painter: QPainter, rect):
        super().drawBackground(painter, rect)

        painter.save()

        # Light grid
        grid_pen = QPen(Qt.GlobalColor.lightGray, 1)
        painter.setPen(grid_pen)

        left = int(rect.left()) - (int(rect.left()) % GRID_SPACING)
        top = int(rect.top()) - (int(rect.top()) % GRID_SPACING)

        x = left
        while x < rect.right():
            painter.drawLine(x, rect.top(), x, rect.bottom())
            x += GRID_SPACING

        y = top
        while y < rect.bottom():
            painter.drawLine(rect.left(), y, rect.right(), y)
            y += GRID_SPACING

        # Scene border
        border_pen = QPen(Qt.GlobalColor.darkGray, 2)
        painter.setPen(border_pen)
        painter.drawRect(self.sceneRect())

        painter.restore()


class MovableLabel(QGraphicsSimpleTextItem):
    """
    Movable label associated with a place or transition.

    The label is a child of the node, so it moves with the node.
    It can also be manually repositioned relative to the node.
    """

    def __init__(self, text, parent=None):
        super().__init__(text, parent)

        self.setBrush(QBrush(Qt.GlobalColor.black))

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setZValue(10)

    def mousePressEvent(self, event):
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(event)


class BoundedItemMixin:
    """
    Mixin to keep graphical nodes inside the fixed editor scene.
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
    Place of a Petri net.
    """

    def __init__(self, x, y, name="p", tokens=0):
        super().__init__(-PLACE_RADIUS, -PLACE_RADIUS, PLACE_DIAMETER, PLACE_DIAMETER)

        self.setPos(x, y)
        self.name = name
        self.tokens = tokens
        self.arcs = []

        self.setPen(QPen(Qt.GlobalColor.black, 2))
        self.setBrush(QBrush(Qt.GlobalColor.white))

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

        self.label = MovableLabel(self.name, self)
        self.label.setPos(-12, 30)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return self.bounded_position(value)

        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for arc in self.arcs:
                arc.update_position()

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
    Transition of a Petri net.
    """

    def __init__(self, x, y, name="t"):
        super().__init__(-8, -28, 16, 56)

        self.setPos(x, y)
        self.name = name
        self.arcs = []

        self.setPen(QPen(Qt.GlobalColor.black, 2))
        self.setBrush(QBrush(Qt.GlobalColor.darkGray))

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

        self.label = MovableLabel(self.name, self)
        self.label.setPos(-10, 32)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return self.bounded_position(value)

        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for arc in self.arcs:
                arc.update_position()

        return super().itemChange(change, value)


class PetriNetEditor(QMainWindow):
    """
    Main window of the Petri net editor.
    """

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Petri Net Editor")

        self.scene = GridScene()

        self.view = QGraphicsView(self.scene)

        self.view.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
        )

        self.view.setViewportUpdateMode(
            QGraphicsView.ViewportUpdateMode.FullViewportUpdate
        )

        # The scene is larger than the window; scrollbars allow moving through it.
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

        self.setCentralWidget(self.view)

        self.create_example_net()

        # Start showing the upper-left part of the editor.
        self.view.centerOn(0, 0)

    def create_example_net(self):
        # Example positions using the 30 x 30 grid
        pos_p1 = grid_position(1, 1)
        pos_t1 = grid_position(3, 1)
        pos_p2 = grid_position(5, 1)
        pos_p3 = grid_position(3, 3)
        pos_t2 = grid_position(5, 3)

        # Create places
        p1 = PlaceItem(pos_p1.x(), pos_p1.y(), "p1", tokens=1)
        p2 = PlaceItem(pos_p2.x(), pos_p2.y(), "p2", tokens=0)
        p3 = PlaceItem(pos_p3.x(), pos_p3.y(), "p3", tokens=2)

        # Create transitions
        t1 = TransitionItem(pos_t1.x(), pos_t1.y(), "t1")
        t2 = TransitionItem(pos_t2.x(), pos_t2.y(), "t2")

        # Add nodes to the scene
        self.scene.addItem(p1)
        self.scene.addItem(t1)
        self.scene.addItem(p2)
        self.scene.addItem(p3)
        self.scene.addItem(t2)

        # Create arcs
        a1 = ArcItem(p1, t1, weight=1)
        a2 = ArcItem(t1, p2, weight=2)
        a3 = ArcItem(p2, t2, weight=1)
        a4 = ArcItem(t2, p3, weight=1)
        a5 = ArcItem(p3, t1, weight=1)

        # Add arcs to the scene
        self.scene.addItem(a1)
        self.scene.addItem(a2)
        self.scene.addItem(a3)
        self.scene.addItem(a4)
        self.scene.addItem(a5)


if __name__ == "__main__":
    app = QApplication(sys.argv)

    window = PetriNetEditor()
    window.resize(900, 600)
    window.show()

    sys.exit(app.exec())