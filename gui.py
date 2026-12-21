# gui.py

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QPainter, QPen
from PySide6.QtWidgets import (
    QGraphicsScene,
    QGraphicsView,
    QMainWindow,
    QMenu,
    QToolBar,
    QToolButton,
    QMessageBox,
    QFileDialog,
    QLabel,
)

from arcClass import ArcItem
from fileActions import FileMenuController
from graphicsItems import PlaceItem, TransitionItem, PLACE_RADIUS, PLACE_DIAMETER
from modelingMenu import ModelingMenuController
from interpretationMenu import InterpretationMenuController
from petriNet import PetriNet
from propertiesDialogs import (
    ArcPropertiesDialog,
    PlacePropertiesDialog,
    TransitionPropertiesDialog,
)
from simulation import (
    BREAKPOINT_SIMULATION_TIME,
    BREAKPOINT_TOKENS_IN_PLACE,
    PetriNetSimulation,
)
from simulationMenu import SimulationMenuController
import os
from pnmlIO import save_pnml, load_pnml
from pathlib import Path
from analysisMenu import AnalysisMenuController
from designMenu import DesignMenuController
from reductionMenu import ReductionMenuController

# ============================================================
# Fixed editor size
# ============================================================

GRID_COLUMNS = 30
GRID_ROWS = 30
GRID_SPACING = 80
SCENE_MARGIN = 80

SCENE_WIDTH = 2 * SCENE_MARGIN + PLACE_DIAMETER + (GRID_COLUMNS - 1) * GRID_SPACING
SCENE_HEIGHT = 2 * SCENE_MARGIN + PLACE_DIAMETER + (GRID_ROWS - 1) * GRID_SPACING


def grid_position(column, row):
    x = SCENE_MARGIN + PLACE_RADIUS + column * GRID_SPACING
    y = SCENE_MARGIN + PLACE_RADIUS + row * GRID_SPACING
    return x, y


class EditorMode:
    SELECT = None
    PLACE = "place"
    TRANSITION = "transition"
    ARC = "arc"
    TOKEN = "token"


class ApplicationMode:
    DRAW = "draw"
    SIMULATION = "simulation"


class PetriNetScene(QGraphicsScene):
    """
    Graphical scene for the Petri net editor.
    """

    def __init__(self, net: PetriNet, editor_window=None, parent=None):
        super().__init__(parent)

        self.net = net
        self.editor_window = editor_window

        self.setSceneRect(0, 0, SCENE_WIDTH, SCENE_HEIGHT)

        self.mode = EditorMode.SELECT
        self.pending_arc_source = None

        self.place_items = {}
        self.transition_items = {}
        self.arc_items = {}

    # ------------------------------------------------------------
    # Scene reset
    # ------------------------------------------------------------

    def clear_editor_scene(self):
        self.pending_arc_source = None

        self.place_items.clear()
        self.transition_items.clear()
        self.arc_items.clear()

        super().clear()

    # ------------------------------------------------------------
    # Drawing background
    # ------------------------------------------------------------

    def drawBackground(self, painter: QPainter, rect):
        super().drawBackground(painter, rect)

        painter.save()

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

        border_pen = QPen(Qt.GlobalColor.darkGray, 2)
        painter.setPen(border_pen)
        painter.drawRect(self.sceneRect())

        painter.restore()

    # ------------------------------------------------------------
    # Mode
    # ------------------------------------------------------------

    def set_mode(self, mode):
        """
        Changes the current drawing mode.

        If an arc creation was half-started, it is cancelled.
        """
        if self.pending_arc_source is not None:
            self.pending_arc_source.setSelected(False)

        self.mode = mode
        self.pending_arc_source = None

    # ------------------------------------------------------------
    # Mouse interaction
    # ------------------------------------------------------------

    def mousePressEvent(self, event):
        scene_pos = event.scenePos()

        if event.button() == Qt.MouseButton.RightButton:
            if self.editor_window is not None:
                # In drawing mode, right-click cancels any active drawing tool.
                if self.editor_window.application_mode == ApplicationMode.DRAW:
                    self.editor_window.set_drawing_mode(None)
                    self.open_context_menu(event)
                    event.accept()
                    return

                # In Run slow, right-click stops the simulation.
                if (
                        self.editor_window.application_mode == ApplicationMode.SIMULATION
                        and self.editor_window.action_run_slow.isChecked()
                ):
                    self.editor_window.stop_simulation_by_user()
                    event.accept()
                    return

            event.accept()
            return

        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        # Avoid creating a new place/transition on top of an existing item.
        # This also helps double-clicking existing items to open properties cleanly.
        clicked_node = self.node_item_at(scene_pos)
        clicked_arc = self.arc_item_at(scene_pos)

        if self.mode in {EditorMode.PLACE, EditorMode.TRANSITION}:
            if clicked_node is not None or clicked_arc is not None:
                super().mousePressEvent(event)
                return

        if self.mode == EditorMode.PLACE:
            self.create_place(scene_pos.x(), scene_pos.y())
            event.accept()
            return

        if self.mode == EditorMode.TRANSITION:
            self.create_transition(scene_pos.x(), scene_pos.y())
            event.accept()
            return

        if self.mode == EditorMode.TOKEN:
            item = clicked_node

            if isinstance(item, PlaceItem):
                self.add_token_to_place(item)
                event.accept()
                return

        if self.mode == EditorMode.ARC:
            item = clicked_node

            if isinstance(item, (PlaceItem, TransitionItem)):
                self.handle_arc_click(item)
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        """
        Opens the properties window when the user double-clicks
        a place, transition or arc.
        """
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event)
            return

        if self.editor_window is None:
            super().mouseDoubleClickEvent(event)
            return

        scene_pos = event.scenePos()

        # Double-click cancels any active drawing tool.
        if self.editor_window.application_mode == ApplicationMode.DRAW:
            self.editor_window.set_drawing_mode(None)

        node_item = self.node_item_at(scene_pos)

        if isinstance(node_item, PlaceItem):
            self.editor_window.edit_place_properties(node_item)
            event.accept()
            return

        if isinstance(node_item, TransitionItem):
            self.editor_window.edit_transition_properties(node_item)
            event.accept()
            return

        arc_item = self.arc_item_at(scene_pos)

        if isinstance(arc_item, ArcItem):
            self.editor_window.edit_arc_properties(arc_item)
            event.accept()
            return

        super().mouseDoubleClickEvent(event)

    def rebuild_from_net(self):
        """
        Rebuilds the graphical scene from the logical PetriNet object.
        Used after opening a PNML file.
        """
        self.clear_editor_scene()

        # Places
        for place_id, place in self.net.places.items():
            item = PlaceItem(
                node_id=place.id,
                x=place.x,
                y=place.y,
                name=place.name,
                tokens=place.tokens,
            )

            if place.label_position is not None:
                item.label.setPos(*place.label_position)
            item.label.setVisible(place.label_visible)
            self.place_items[place_id] = item
            self.addItem(item)

        # Transitions
        for transition_id, transition in self.net.transitions.items():
            item = TransitionItem(
                node_id=transition.id,
                x=transition.x,
                y=transition.y,
                name=transition.name,
                orientation=transition.orientation,
            )

            if transition.label_position is not None:
                item.label.setPos(*transition.label_position)
            item.label.setVisible(transition.label_visible)
            self.transition_items[transition_id] = item
            self.addItem(item)

        # Arcs
        for arc_id, arc in self.net.arcs.items():
            source_item = self.place_items.get(arc.source) or self.transition_items.get(arc.source)
            target_item = self.place_items.get(arc.target) or self.transition_items.get(arc.target)

            if source_item is None or target_item is None:
                continue

            arc_item = ArcItem(
                arc_id=arc.id,
                source_item=source_item,
                target_item=target_item,
                weight=arc.weight,
                arc_type=arc.arc_type,
                control_points=arc.control_points,
            )

            self.arc_items[arc_id] = arc_item
            self.addItem(arc_item)
        self.refresh_interpretation_annotations()

    def refresh_interpretation_annotations(self):
        interpreted = self.net.is_interpreted()
        for pid,item in self.place_items.items():
            model = self.net.places[pid]
            extra = model.output_function.strip() if interpreted else ""
            item.label.setText(model.name + ("\n" + extra if extra else ""))
            item.setToolTip(extra)
        for tid,item in self.transition_items.items():
            model = self.net.transitions[tid]
            extra = model.guard.strip() if interpreted else ""
            item.label.setText(model.name + ("\n[" + extra + "]" if extra else ""))
            item.setToolTip(extra)

    def node_item_at(self, scene_pos):
        item = self.item_at(scene_pos)

        while item is not None:
            if isinstance(item, (PlaceItem, TransitionItem)):
                return item

            item = item.parentItem()

        return None

    def arc_item_at(self, scene_pos):
        item = self.item_at(scene_pos)

        while item is not None:
            if isinstance(item, ArcItem):
                return item

            item = item.parentItem()

        return None

    def item_at(self, scene_pos):
        transform = self.views()[0].transform() if self.views() else None
        return self.itemAt(scene_pos, transform)

    # ------------------------------------------------------------
    # Context menus
    # ------------------------------------------------------------

    def open_context_menu(self, event):
        scene_pos = event.scenePos()

        node_item = self.node_item_at(scene_pos)

        if isinstance(node_item, PlaceItem):
            self.open_place_context_menu(node_item, event.screenPos())
            return

        if isinstance(node_item, TransitionItem):
            self.open_transition_context_menu(node_item, event.screenPos())
            return

        arc_item = self.arc_item_at(scene_pos)

        if isinstance(arc_item, ArcItem):
            self.open_arc_context_menu(arc_item, event.screenPos())

    def open_place_context_menu(self, place_item: PlaceItem, screen_pos):
        menu = QMenu()

        action_view_label = menu.addAction("View Label")
        action_properties = menu.addAction("Properties")
        action_delete = menu.addAction("Delete")

        action_apply_reduction = None
        reduction_controller = getattr(
            self.editor_window, "reduction_menu_controller", None
        )
        if (
            reduction_controller is not None
            and reduction_controller.item_belongs_to_active_candidate(place_item)
        ):
            action_text = reduction_controller.active_apply_action_text()
            if action_text:
                menu.addSeparator()
                action_apply_reduction = menu.addAction(action_text)

        selected_action = menu.exec(screen_pos)

        if selected_action == action_view_label:
            place_item.toggle_label_visibility()

        elif selected_action == action_properties:
            self.editor_window.edit_place_properties(place_item)

        elif selected_action == action_delete:
            self.delete_place_item(place_item)

        elif (
            action_apply_reduction is not None
            and selected_action == action_apply_reduction
        ):
            reduction_controller.apply_active_candidate()

    def open_transition_context_menu(self, transition_item: TransitionItem, screen_pos):
        menu = QMenu()

        action_view_label = menu.addAction("View Label")
        action_rotate = menu.addAction("Rotate")
        action_properties = menu.addAction("Properties")
        action_delete = menu.addAction("Delete")

        action_apply_reduction = None
        reduction_controller = getattr(
            self.editor_window, "reduction_menu_controller", None
        )
        if (
            reduction_controller is not None
            and reduction_controller.item_belongs_to_active_candidate(transition_item)
        ):
            action_text = reduction_controller.active_apply_action_text()
            if action_text:
                menu.addSeparator()
                action_apply_reduction = menu.addAction(action_text)

        selected_action = menu.exec(screen_pos)

        if selected_action == action_view_label:
            transition_item.toggle_label_visibility()

        elif selected_action == action_rotate:
            self.rotate_transition_item(transition_item)

        elif selected_action == action_properties:
            self.editor_window.edit_transition_properties(transition_item)

        elif selected_action == action_delete:
            self.delete_transition_item(transition_item)

        elif (
            action_apply_reduction is not None
            and selected_action == action_apply_reduction
        ):
            reduction_controller.apply_active_candidate()

    def open_arc_context_menu(self, arc_item: ArcItem, screen_pos):
        menu = QMenu()

        if arc_item.has_control_points():
            action_curve = menu.addAction("Remove curve points")
        else:
            action_curve = menu.addAction("Add curve points")

        menu.addSeparator()
        action_properties = menu.addAction("Properties")
        action_delete = menu.addAction("Delete")

        action_apply_reduction = None
        reduction_controller = getattr(
            self.editor_window, "reduction_menu_controller", None
        )
        if (
            reduction_controller is not None
            and reduction_controller.item_belongs_to_active_candidate(arc_item)
        ):
            action_text = reduction_controller.active_apply_action_text()
            if action_text:
                menu.addSeparator()
                action_apply_reduction = menu.addAction(action_text)

        selected_action = menu.exec(screen_pos)

        if selected_action == action_curve:
            if arc_item.has_control_points():
                arc_item.remove_control_points()
            else:
                arc_item.add_control_points()
                # Keep the edited arc selected so its control points remain visible
                # immediately after choosing "Add curve points".
                arc_item.setSelected(True)
                arc_item._update_control_points_visibility(True)

        elif selected_action == action_properties:
            self.editor_window.edit_arc_properties(arc_item)

        elif selected_action == action_delete:
            self.delete_arc_item(arc_item)

        elif (
            action_apply_reduction is not None
            and selected_action == action_apply_reduction
        ):
            reduction_controller.apply_active_candidate()

    # ------------------------------------------------------------
    # Create graphical and logical elements
    # ------------------------------------------------------------

    def create_place(self, x, y):
        place_id = self.net.add_place(x=x, y=y, tokens=0)
        place = self.net.places[place_id]

        item = PlaceItem(
            node_id=place.id,
            x=place.x,
            y=place.y,
            name=place.name,
            tokens=place.tokens,
        )

        self.place_items[place_id] = item
        self.addItem(item)

        if self.editor_window is not None:
            self.editor_window.mark_dirty()

    def create_transition(self, x, y):
        orientation = self.editor_window.default_transition_orientation

        transition_id = self.net.add_transition(
            x=x,
            y=y,
            orientation=orientation,
        )

        transition = self.net.transitions[transition_id]

        item = TransitionItem(
            node_id=transition.id,
            x=transition.x,
            y=transition.y,
            name=transition.name,
            orientation=transition.orientation,
        )

        self.transition_items[transition_id] = item
        self.addItem(item)
        self.refresh_interpretation_annotations()

        if self.editor_window is not None:
            self.editor_window.mark_dirty()

    def handle_arc_click(self, item):
        if self.pending_arc_source is None:
            self.pending_arc_source = item
            item.setSelected(True)
            return

        source_item = self.pending_arc_source
        target_item = item

        self.pending_arc_source = None
        source_item.setSelected(False)

        source_id = source_item.node_id
        target_id = target_item.node_id

        if not self.net.is_valid_arc(source_id, target_id):
            return

        arc_id = self.net.add_arc(source_id, target_id, weight=1, arc_type="regular")
        arc = self.net.arcs[arc_id]

        arc_item = ArcItem(
            arc_id=arc.id,
            source_item=source_item,
            target_item=target_item,
            weight=arc.weight,
            arc_type=arc.arc_type,
        )

        self.arc_items[arc_id] = arc_item
        self.addItem(arc_item)

        if self.editor_window is not None:
            self.editor_window.mark_dirty()

    def add_token_to_place(self, place_item: PlaceItem):
        self.net.add_token(place_item.node_id, amount=1, update_initial=True)

        tokens = self.net.places[place_item.node_id].tokens
        place_item.set_tokens(tokens)

        if self.editor_window is not None:
            self.editor_window.mark_dirty()

    # ------------------------------------------------------------
    # Delete graphical and logical elements
    # ------------------------------------------------------------

    def delete_place_item(self, place_item: PlaceItem):
        place_id = place_item.node_id

        removed_arc_ids = self.net.delete_place(place_id)

        for arc_id in removed_arc_ids:
            self.remove_arc_graphics(arc_id)

        self.place_items.pop(place_id, None)
        self.removeItem(place_item)

        if self.editor_window is not None:
            self.editor_window.handle_place_deleted_for_breakpoint(place_id)
            self.editor_window.mark_dirty()

    def delete_transition_item(self, transition_item: TransitionItem):
        transition_id = transition_item.node_id

        removed_arc_ids = self.net.delete_transition(transition_id)

        for arc_id in removed_arc_ids:
            self.remove_arc_graphics(arc_id)

        self.transition_items.pop(transition_id, None)
        self.removeItem(transition_item)

        if self.editor_window is not None:
            self.editor_window.mark_dirty()

    def delete_arc_item(self, arc_item: ArcItem):
        arc_id = arc_item.arc_id

        self.net.delete_arc(arc_id)
        self.remove_arc_graphics(arc_id)

        if self.editor_window is not None:
            self.editor_window.mark_dirty()

    def remove_arc_graphics(self, arc_id: str):
        arc_item = self.arc_items.pop(arc_id, None)

        if arc_item is not None:
            arc_item.remove()

    # ------------------------------------------------------------
    # Transition rotation
    # ------------------------------------------------------------

    def rotate_transition_item(self, transition_item: TransitionItem):
        transition_item.rotate_90()
        self.net.set_transition_orientation(
            transition_item.node_id,
            transition_item.orientation,
        )
        if self.editor_window is not None:
            self.editor_window.mark_dirty()

    # ------------------------------------------------------------
    # Sync graphical positions with logical model
    # ------------------------------------------------------------

    def notify_node_moved(self, item):
        pos = item.pos()

        if isinstance(item, PlaceItem):
            self.net.set_place_position(item.node_id, pos.x(), pos.y())

        elif isinstance(item, TransitionItem):
            self.net.set_transition_position(item.node_id, pos.x(), pos.y())

        if self.editor_window is not None:
            self.editor_window.mark_dirty()

    def _label_model(self, item):
        if isinstance(item, PlaceItem):
            return self.net.places.get(item.node_id)
        if isinstance(item, TransitionItem):
            return self.net.transitions.get(item.node_id)
        return None

    def notify_label_moved(self, item):
        model = self._label_model(item)
        if model is not None:
            pos = item.label.pos()
            offset = (pos.x(), pos.y())
            if model.label_position != offset:
                model.label_position = offset
                if self.editor_window is not None:
                    self.editor_window.mark_dirty()

    def notify_label_visibility_changed(self, item):
        model = self._label_model(item)
        if model is not None:
            model.label_visible = item.label.isVisible()
            if self.editor_window is not None:
                self.editor_window.mark_dirty()

    def notify_arc_control_points_changed(self, arc_item: ArcItem):
        """Stores graphical Bezier control points in the logical arc."""
        arc = self.net.arcs.get(arc_item.arc_id)
        if arc is None:
            return

        arc.control_points = arc_item.control_point_positions()

        if self.editor_window is not None:
            self.editor_window.mark_dirty()

    # ------------------------------------------------------------
    # Simulation visual update
    # ------------------------------------------------------------

    def update_tokens_from_net(self):
        p_timed_simulation = (
            self.editor_window is not None
            and self.editor_window.application_mode == ApplicationMode.SIMULATION
            and self.net.is_p_timed()
            and hasattr(self.editor_window, "simulation")
        )

        for place_id, place_item in self.place_items.items():
            if place_id not in self.net.places:
                continue

            place_item.set_tokens(self.net.places[place_id].tokens)

            waiting_tokens = 0
            frozen_token_present = False
            if p_timed_simulation:
                waiting_tokens = self.editor_window.simulation.waiting_tokens_in_place(
                    place_id
                )
                frozen_token_present = waiting_tokens > 0

            place_item.set_p_timed_visual_state(
                active=p_timed_simulation,
                frozen_token_present=frozen_token_present,
                waiting_tokens=waiting_tokens,
            )

    # ------------------------------------------------------------
    # Structural-reduction highlighting
    # ------------------------------------------------------------

    def clear_reduction_highlight(self):
        for item in self.place_items.values():
            if hasattr(item, "set_reduction_highlighted"):
                item.set_reduction_highlighted(False)

        for item in self.transition_items.values():
            if hasattr(item, "set_reduction_highlighted"):
                item.set_reduction_highlighted(False)

        for item in self.arc_items.values():
            if hasattr(item, "set_reduction_highlighted"):
                item.set_reduction_highlighted(False)

    def highlight_reduction_candidate(self, candidate):
        """Paint the nodes and arcs of the active reduction construction in red."""
        self.clear_reduction_highlight()

        for node_id in candidate.node_ids():
            item = self.place_items.get(node_id) or self.transition_items.get(node_id)
            if item is not None and hasattr(item, "set_reduction_highlighted"):
                item.set_reduction_highlighted(True)

        for arc_id in candidate.arc_ids():
            item = self.arc_items.get(arc_id)
            if item is not None and hasattr(item, "set_reduction_highlighted"):
                item.set_reduction_highlighted(True)

    def highlight_ra1_candidate(self, candidate):
        """Backward-compatible alias used by older RA1 code."""
        self.highlight_reduction_candidate(candidate)

    # ------------------------------------------------------------
    # Initial example net
    # ------------------------------------------------------------

    def create_example_net(self):
        p1x, p1y = grid_position(1, 1)
        t1x, t1y = grid_position(3, 1)
        p2x, p2y = grid_position(5, 1)

        p1 = self.net.add_place(p1x, p1y, tokens=1)
        t1 = self.net.add_transition(t1x, t1y)
        p2 = self.net.add_place(p2x, p2y, tokens=0)

        p1_item = PlaceItem(p1, p1x, p1y, "p1", tokens=1)
        t1_item = TransitionItem(t1, t1x, t1y, "t1")
        p2_item = PlaceItem(p2, p2x, p2y, "p2", tokens=0)

        self.place_items[p1] = p1_item
        self.transition_items[t1] = t1_item
        self.place_items[p2] = p2_item

        self.addItem(p1_item)
        self.addItem(t1_item)
        self.addItem(p2_item)

        a1 = self.net.add_arc(p1, t1, weight=1, arc_type="regular")
        a2 = self.net.add_arc(t1, p2, weight=1, arc_type="regular")

        a1_item = ArcItem(a1, p1_item, t1_item, weight=1, arc_type="regular")
        a2_item = ArcItem(a2, t1_item, p2_item, weight=1, arc_type="regular")

        self.arc_items[a1] = a1_item
        self.arc_items[a2] = a2_item

        self.addItem(a1_item)
        self.addItem(a2_item)


class PetriNetEditor(QMainWindow):
    """
    Main Petri net editor window.
    """

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Petri Net Editor")

        self.net = PetriNet()
        self.current_file_path = None
        self.current_file_name = "newPN.xml"
        self.is_dirty = False

        self.last_reachability_markings_path = None
        self.last_reachability_pdf_path = None

        self.simulation_delay_seconds = 0.5
        self.simulation_seed = 100
        self.log_file_enabled = False
        self.log_file_path = None

        self.simulation = PetriNetSimulation(
            self.net,
            seed=self.simulation_seed,
        )

        self.default_transition_orientation = "vertical"

        self.scene = PetriNetScene(self.net, editor_window=self)

        self.view = QGraphicsView(self.scene)
        # In selection mode, dragging on empty canvas creates a rubber-band
        # selection rectangle. Qt then moves all selected movable nodes together
        # when any selected node is dragged.
        self.view.setDragMode(QGraphicsView.DragMode.RubberBandDrag)

        self.view.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
        )

        self.view.setViewportUpdateMode(
            QGraphicsView.ViewportUpdateMode.FullViewportUpdate
        )

        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

        self.setCentralWidget(self.view)
        self.create_simulation_status_widgets()

        self.visual_timer = QTimer(self)
        self.visual_timer.setSingleShot(True)
        self.visual_timer.timeout.connect(self.complete_visual_step)

        self.output_wait_timer = QTimer(self)
        self.output_wait_timer.setSingleShot(True)
        self.output_wait_timer.timeout.connect(self.continue_after_output_wait)

        self.application_mode = ApplicationMode.DRAW
        self.firing_in_progress = False
        self.output_wait_in_progress = False

        self.highlighted_transition_item = None
        self.run_after_visual_step = False
        self.visual_step_duration_ms = 1000

        self.draw_actions = {}
        self.sim_actions = {}

        self.file_menu_controller = FileMenuController(self)
        self.modeling_menu_controller = ModelingMenuController(self)
        self.simulation_menu_controller = SimulationMenuController(self)
        self.design_menu_controller = DesignMenuController(self)
        self.reduction_menu_controller = ReductionMenuController(self)
        self.analysis_menu_controller = AnalysisMenuController(self)
        self.interpretation_menu_controller = InterpretationMenuController(self)
        self.simulation_menu_controller.update_breakpoint_availability()

        self.create_toolbar()

        # Start with an empty Petri-net editor.  Nodes are created only by the
        # user (or loaded from a PNML file).
        self.set_application_mode(ApplicationMode.DRAW)

        QTimer.singleShot(0, self.scroll_to_top_left)
        self.update_window_title()
        self.update_simulation_status()
        self.set_simulation_status_visible(False)

        self.statusBar().showMessage(
            f"Draw mode. Scene size: {SCENE_WIDTH} × {SCENE_HEIGHT} px"
        )

    def invalidate_reachability_results(self):
        """
        Invalidates previously generated reachability graph files
        when the model or conflict-resolution rules change.
        """
        if hasattr(self, "analysis_menu_controller"):
            self.analysis_menu_controller.invalidate_reachability_results()
        else:
            self.last_reachability_pdf_path = None
            self.last_reachability_markings_path = None

    # ------------------------------------------------------------
    # Window title and dirty state
    # ------------------------------------------------------------

    def update_window_title(self):
        suffix = "*" if self.is_dirty else ""
        self.setWindowTitle(f"{self.current_file_name}{suffix}")

    def mark_dirty(self):
        """
        Marks the model as modified and invalidates analysis results.
        """
        if hasattr(self, "reduction_menu_controller"):
            self.reduction_menu_controller.clear_active_candidate()
            self.reduction_menu_controller.update_availability()

        if not self.is_dirty:
            self.is_dirty = True
            self.update_window_title()

        self.invalidate_reachability_results()

    def set_clean(self):
        """
        Marks the model as saved / not modified.
        """
        self.is_dirty = False
        self.update_window_title()

    # ------------------------------------------------------------
    # Simulation log file
    # ------------------------------------------------------------

    def default_log_file_path(self) -> str:
        """
        Returns a default path for the simulation log.
        """
        if self.current_file_path is not None:
            base = Path(self.current_file_path)
            return str(base.with_suffix(".log"))

        return "newPN.log"

    def set_log_file_enabled(self, enabled: bool, log_file_path: str | None):
        self.log_file_enabled = enabled
        self.log_file_path = log_file_path

        self.simulation.configure_log_file(
            enabled=self.log_file_enabled,
            log_file_path=self.log_file_path,
            model_name=self.current_file_name,
        )

        if hasattr(self, "simulation_menu_controller"):
            self.simulation_menu_controller.refresh_log_action()

        if enabled:
            self.statusBar().showMessage(f"Simulation log enabled: {log_file_path}")
        else:
            self.statusBar().showMessage("Simulation log disabled")

    def configure_simulation_log(self):
        """
        Applies the current GUI log configuration to the simulation object.
        """
        self.simulation.configure_log_file(
            enabled=self.log_file_enabled,
            log_file_path=self.log_file_path,
            model_name=self.current_file_name,
        )

    # ------------------------------------------------------------
    # File menu support
    # ------------------------------------------------------------

    def create_new_file(self):
        if not self.ask_save_if_dirty():
            return

        self.stop_run()

        if hasattr(self, "reduction_menu_controller"):
            self.reduction_menu_controller.clear_active_candidate()

        self.scene.clear_editor_scene()
        self.net.clear(reset_type=True)

        self.simulation = PetriNetSimulation(
            self.net,
            seed=self.simulation_seed,
        )
        self.configure_simulation_log()

        self.simulation.reset_breakpoint_to_default()

        self.current_file_path = None
        self.current_file_name = "newPN.xml"
        self.invalidate_reachability_results()

        if hasattr(self, "modeling_menu_controller"):
            self.modeling_menu_controller.set_checked_net_type(self.net.net_type)

        if hasattr(self, "simulation_menu_controller"):
            self.simulation_menu_controller.update_breakpoint_availability()

        self.set_application_mode(ApplicationMode.DRAW)
        self.set_drawing_mode(None)

        self.set_clean()
        self.statusBar().showMessage("New file created")

    # ------------------------------------------------------------
    # Modeling menu support
    # ------------------------------------------------------------

    def set_default_transition_orientation(self, orientation: str):
        if orientation not in {"vertical", "horizontal"}:
            return

        self.default_transition_orientation = orientation
        self.statusBar().showMessage(
            f"Default transition representation: {orientation}"
        )

    # ------------------------------------------------------------
    # Property dialogs
    # ------------------------------------------------------------

    def edit_place_properties(self, place_item: PlaceItem):
        place = self.net.places[place_item.node_id]

        dialog = PlacePropertiesDialog(
            place,
            show_timing=self.net.place_timing_allowed(),
            interpreted_net=self.net if self.net.is_interpreted() else None,
            parent=self,
        )

        if dialog.exec():
            values = dialog.values()

            try:
                self.net.set_place_properties(
                    place_id=place.id,
                    name=values["name"],
                    tokens=values["tokens"],
                    time_distribution=values.get("time_distribution"),
                    mean_time=values.get("mean_time"),
                )
            except ValueError as error:
                QMessageBox.warning(self, "Invalid properties", str(error))
                return

            if "output_function" in values:
                place.output_function = values["output_function"]
            updated_place = self.net.places[place.id]

            place_item.set_label(updated_place.name)
            place_item.set_tokens(updated_place.tokens)
            self.scene.refresh_interpretation_annotations()
            self.mark_dirty()

    def edit_transition_properties(self, transition_item: TransitionItem):
        transition = self.net.transitions[transition_item.node_id]

        if self.net.transition_timing_allowed():
            mode = "timed"
        elif self.net.transition_interval_allowed():
            mode = "time_interval"
        else:
            mode = "none"

        dialog = TransitionPropertiesDialog(
            transition,
            mode=mode,
            interpreted_net=self.net if self.net.is_interpreted() else None,
            parent=self,
        )

        if dialog.exec():
            values = dialog.values()

            try:
                self.net.set_transition_properties(
                    transition_id=transition.id,
                    name=values["name"],
                    time_distribution=values.get("time_distribution"),
                    mean_time=values.get("mean_time"),
                    min_time=values.get("min_time"),
                    max_time=values.get("max_time"),
                )
            except ValueError as error:
                QMessageBox.warning(self, "Invalid properties", str(error))
                return

            if "guard" in values:
                transition.guard = values["guard"]
            updated_transition = self.net.transitions[transition.id]
            transition_item.set_label(updated_transition.name)
            self.scene.refresh_interpretation_annotations()
            self.mark_dirty()

    def edit_arc_properties(self, arc_item: ArcItem):
        arc = self.net.arcs[arc_item.arc_id]

        inhibitor_allowed = (
            self.net.is_place(arc.source)
            and self.net.is_transition(arc.target)
        )

        dialog = ArcPropertiesDialog(
            arc,
            inhibitor_allowed=inhibitor_allowed,
            parent=self,
        )

        if dialog.exec():
            values = dialog.values()

            try:
                self.net.set_arc_properties(
                    arc_id=arc.id,
                    arc_type=values["arc_type"],
                    weight=values["weight"],
                )
            except ValueError as error:
                QMessageBox.warning(self, "Invalid arc properties", str(error))
                return

            updated_arc = self.net.arcs[arc.id]

            arc_item.set_arc_type(updated_arc.arc_type)
            arc_item.set_weight(updated_arc.weight)
            self.mark_dirty()

    # ------------------------------------------------------------
    # Toolbar
    # ------------------------------------------------------------

    def create_toolbar(self):
        toolbar = QToolBar("Petri net tools")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        # Drawing group

        self.action_place = QAction("Place", self)
        self.action_place.setCheckable(True)
        self.action_place.triggered.connect(
            lambda checked: self.set_drawing_mode(EditorMode.PLACE if checked else None)
        )

        self.action_transition = QAction("Transition", self)
        self.action_transition.setCheckable(True)
        self.action_transition.triggered.connect(
            lambda checked: self.set_drawing_mode(EditorMode.TRANSITION if checked else None)
        )

        self.action_arc = QAction("Arc", self)
        self.action_arc.setCheckable(True)
        self.action_arc.triggered.connect(
            lambda checked: self.set_drawing_mode(EditorMode.ARC if checked else None)
        )

        self.action_token = QAction("Token", self)
        self.action_token.setCheckable(True)
        self.action_token.triggered.connect(
            lambda checked: self.set_drawing_mode(EditorMode.TOKEN if checked else None)
        )

        self.draw_actions = {
            EditorMode.PLACE: self.action_place,
            EditorMode.TRANSITION: self.action_transition,
            EditorMode.ARC: self.action_arc,
            EditorMode.TOKEN: self.action_token,
        }

        toolbar.addAction(self.action_place)
        toolbar.addAction(self.action_transition)
        toolbar.addAction(self.action_arc)
        toolbar.addAction(self.action_token)

        toolbar.addSeparator()

        # Switch button

        self.action_switch_mode = QAction("Switch to Simulation", self)
        self.action_switch_mode.setCheckable(False)
        self.action_switch_mode.triggered.connect(self.toggle_application_mode)

        self.switch_mode_button = QToolButton(self)
        self.switch_mode_button.setDefaultAction(self.action_switch_mode)
        self.switch_mode_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)

        toolbar.addWidget(self.switch_mode_button)

        toolbar.addSeparator()

        # Simulation group

        self.action_reset = QAction("Reset", self)
        self.action_reset.setCheckable(False)
        self.action_reset.triggered.connect(self.reset_simulation)

        self.action_step = QAction("Step", self)
        self.action_step.setCheckable(False)
        self.action_step.triggered.connect(self.step_simulation)

        self.action_run_slow = QAction("Run slow", self)
        self.action_run_slow.setCheckable(True)
        self.action_run_slow.triggered.connect(
            lambda checked: self.start_or_stop_run("slow", checked)
        )

        self.action_run_fast = QAction("Run fast", self)
        self.action_run_fast.setCheckable(True)
        self.action_run_fast.triggered.connect(
            lambda checked: self.start_or_stop_run("fast", checked)
        )

        self.sim_actions = {
            "reset": self.action_reset,
            "step": self.action_step,
            "run_slow": self.action_run_slow,
            "run_fast": self.action_run_fast,
        }

        toolbar.addAction(self.action_reset)
        toolbar.addAction(self.action_step)
        toolbar.addAction(self.action_run_slow)
        toolbar.addAction(self.action_run_fast)

        self.update_switch_button_style()

    # ------------------------------------------------------------
    # View position
    # ------------------------------------------------------------

    def scroll_to_top_left(self):
        self.view.horizontalScrollBar().setValue(
            self.view.horizontalScrollBar().minimum()
        )
        self.view.verticalScrollBar().setValue(
            self.view.verticalScrollBar().minimum()
        )

    # ------------------------------------------------------------
    # Application mode
    # ------------------------------------------------------------

    def toggle_application_mode(self):
        if self.application_mode == ApplicationMode.DRAW:
            self.set_application_mode(ApplicationMode.SIMULATION)
        else:
            self.set_application_mode(ApplicationMode.DRAW)

    def set_application_mode(self, mode):
        if mode == ApplicationMode.SIMULATION and self.net.is_interpreted():
            self.interpretation_menu_controller.simulate_interpreted()
            return
        previous_mode = self.application_mode
        self.application_mode = mode

        if mode == ApplicationMode.DRAW:
            # If we are returning from simulation mode, restore the initial marking.
            if previous_mode == ApplicationMode.SIMULATION:
                self.stop_run()
                self.simulation.reset()
                self.scene.update_tokens_from_net()
                self.update_simulation_status()
            else:
                self.stop_run()

            self.set_drawing_actions_enabled(True)
            self.set_simulation_actions_enabled(False)

            self.uncheck_simulation_run_buttons()

            self.action_switch_mode.setText("Switch to Simulation")
            self.scene.set_mode(EditorMode.SELECT)
            self.view.setDragMode(QGraphicsView.DragMode.RubberBandDrag)

            self.set_simulation_status_visible(False)

            if hasattr(self, "modeling_menu_controller"):
                self.modeling_menu_controller.set_enabled(True)

            self.statusBar().showMessage("Draw mode. Net reset to initial marking")

            if hasattr(self, "analysis_menu_controller"):
                self.analysis_menu_controller.set_enabled(True)

            if hasattr(self, "design_menu_controller"):
                self.design_menu_controller.set_enabled(True)

            if hasattr(self, "reduction_menu_controller"):
                self.reduction_menu_controller.set_enabled(True)

        elif mode == ApplicationMode.SIMULATION:
            self.set_drawing_mode(None)

            self.configure_simulation_log()
            self.simulation.reset()
            self.scene.update_tokens_from_net()

            self.set_drawing_actions_enabled(False)
            self.set_simulation_actions_enabled(True)

            self.action_switch_mode.setText("Switch to Draw")
            self.scene.set_mode(EditorMode.SELECT)
            self.view.setDragMode(QGraphicsView.DragMode.NoDrag)

            self.update_simulation_status()
            self.set_simulation_status_visible(True)

            if hasattr(self, "modeling_menu_controller"):
                self.modeling_menu_controller.set_enabled(False)

            self.statusBar().showMessage("Simulation mode")

            if hasattr(self, "analysis_menu_controller"):
                self.analysis_menu_controller.set_enabled(False)

            if hasattr(self, "design_menu_controller"):
                self.design_menu_controller.set_enabled(False)

            if hasattr(self, "reduction_menu_controller"):
                self.reduction_menu_controller.set_enabled(False)

        self.action_switch_mode.setEnabled(True)
        if self.net.is_interpreted():
            self.action_switch_mode.setText("Interactive Simulation")
        elif self.application_mode == ApplicationMode.DRAW:
            self.action_switch_mode.setText("Switch to Simulation")
        self.simulation_menu_controller.set_enabled(not self.net.is_interpreted())
        self.interpretation_menu_controller.update_availability()
        self.scene.refresh_interpretation_annotations()
        self.update_switch_button_style()

    def show_successful_simulation_end(self):
        self.statusBar().showMessage(
            f"Simulation finished successfully: breakpoint reached. "
            f"{self.simulation.breakpoint_description()}"
        )

    def stop_simulation_by_user(self):
        """
        Stops Run slow when the user right-clicks during simulation.
        """
        self.stop_run()
        self.scene.update_tokens_from_net()
        self.update_simulation_status()
        self.set_simulation_status_visible(True)

        self.statusBar().showMessage("Simulation stopped by the user.")

    def show_no_enabled_transition_end(self):
        self.statusBar().showMessage(
            "End of simulation: no enabled transition exists."
        )

    def update_switch_button_style(self):
        if not hasattr(self, "switch_mode_button"):
            return

        if self.application_mode == ApplicationMode.DRAW:
            self.switch_mode_button.setStyleSheet("""
                QToolButton {
                    background-color: #2F80ED;
                    color: white;
                    font-weight: bold;
                    padding: 6px 14px;
                    border-radius: 6px;
                    border: 1px solid #1C5FB8;
                }
                QToolButton:hover {
                    background-color: #1C6DD0;
                }
                QToolButton:pressed {
                    background-color: #174EA6;
                }
            """)
        else:
            self.switch_mode_button.setStyleSheet("""
                QToolButton {
                    background-color: #F2994A;
                    color: white;
                    font-weight: bold;
                    padding: 6px 14px;
                    border-radius: 6px;
                    border: 1px solid #C76F1F;
                }
                QToolButton:hover {
                    background-color: #E0802D;
                }
                QToolButton:pressed {
                    background-color: #B85E12;
                }
            """)

    # ------------------------------------------------------------
    # Drawing buttons
    # ------------------------------------------------------------

    def set_drawing_mode(self, mode):
        if self.application_mode != ApplicationMode.DRAW:
            return

        for action_mode, action in self.draw_actions.items():
            action.blockSignals(True)
            action.setChecked(action_mode == mode)
            action.blockSignals(False)

        self.scene.set_mode(mode)

        if mode is None:
            self.view.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            self.statusBar().showMessage("Draw mode: selection")
        else:
            self.view.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.statusBar().showMessage(f"Draw mode: {mode}")

    def set_drawing_actions_enabled(self, enabled: bool):
        for action in self.draw_actions.values():
            action.setEnabled(enabled)

            if not enabled:
                action.blockSignals(True)
                action.setChecked(False)
                action.blockSignals(False)

    def set_simulation_actions_enabled(self, enabled: bool):
        for action in self.sim_actions.values():
            action.setEnabled(enabled)

            if not enabled and action.isCheckable():
                action.blockSignals(True)
                action.setChecked(False)
                action.blockSignals(False)

    # ------------------------------------------------------------
    # Simulation buttons
    # ------------------------------------------------------------

    def reset_simulation(self):
        if self.application_mode != ApplicationMode.SIMULATION:
            return

        self.stop_run()

        self.simulation.set_seed(self.simulation_seed)
        self.configure_simulation_log()
        self.simulation.reset()

        self.scene.update_tokens_from_net()
        self.update_simulation_status()
        self.set_simulation_status_visible(True)

        self.statusBar().showMessage(
            f"Simulation reset to initial marking. Seed: {self.simulation_seed}"
        )

    def step_simulation(self):
        if self.application_mode != ApplicationMode.SIMULATION:
            return

        self.set_simulation_status_visible(True)

        self.start_visual_step(
            continue_run=False,
            duration_ms=self.simulation_delay_ms(),
        )

    def start_or_stop_run(self, speed, checked):
        if self.application_mode != ApplicationMode.SIMULATION:
            return

        if checked:
            if speed == "slow":
                self.action_run_fast.blockSignals(True)
                self.action_run_fast.setChecked(False)
                self.action_run_fast.blockSignals(False)

                self.set_simulation_status_visible(True)

                slow_delay_ms = max(1000, 2 * self.simulation_delay_ms())

                self.start_visual_step(
                    continue_run=True,
                    duration_ms=slow_delay_ms,
                )

            elif speed == "fast":
                self.action_run_slow.blockSignals(True)
                self.action_run_slow.setChecked(False)
                self.action_run_slow.blockSignals(False)

                self.run_fast_until_stop()

        else:
            self.stop_run()

    def run_fast_until_stop(self):
        """
        Runs the simulation at maximum speed.

        During Run fast, the bottom simulation status is hidden.
        Only the final values are shown after the run has stopped.
        """
        if self.firing_in_progress:
            return

        self.set_simulation_status_visible(False)

        max_guard = 10_000_000
        fired_any = False
        stopped_by_breakpoint = False
        stopped_by_deadlock = False

        while max_guard > 0:
            if self.simulation.breakpoint_reached():
                stopped_by_breakpoint = True
                break

            fired = self.simulation.step()

            if fired is None:
                if self.simulation.breakpoint_reached():
                    stopped_by_breakpoint = True
                else:
                    stopped_by_deadlock = True
                break

            fired_any = True
            max_guard -= 1

        if max_guard == 0:
            stopped_by_breakpoint = False
            stopped_by_deadlock = False

        self.scene.update_tokens_from_net()
        self.update_simulation_status()

        self.uncheck_simulation_run_buttons()

        if self.application_mode == ApplicationMode.SIMULATION:
            self.set_simulation_status_visible(True)

        if stopped_by_breakpoint or self.simulation.breakpoint_reached():
            self.show_successful_simulation_end()

        elif stopped_by_deadlock or not fired_any:
            self.show_no_enabled_transition_end()

        elif max_guard == 0:
            self.statusBar().showMessage(
                "Simulation stopped by the safety guard before reaching the breakpoint."
            )

        else:
            self.show_no_enabled_transition_end()

    def start_visual_step(self, continue_run: bool, duration_ms: int):
        if self.firing_in_progress:
            return

        if self.simulation.breakpoint_reached():
            self.stop_run()
            self.update_simulation_status()
            self.set_simulation_status_visible(True)
            self.show_successful_simulation_end()
            return

        fired = self.simulation.begin_step()

        if fired is None:
            self.stop_run()
            self.scene.update_tokens_from_net()
            self.update_simulation_status()
            self.set_simulation_status_visible(True)
            if self.simulation.breakpoint_reached():
                self.show_successful_simulation_end()
            else:
                self.show_no_enabled_transition_end()
            return

        self.scene.update_tokens_from_net()
        self.update_simulation_status()

        transition_item = self.scene.transition_items.get(fired)

        if transition_item is not None:
            transition_item.set_highlighted(True)

        self.highlighted_transition_item = transition_item
        self.firing_in_progress = True
        self.run_after_visual_step = continue_run
        self.visual_step_duration_ms = duration_ms

        self.statusBar().showMessage(f"Firing transition: {fired}")

        self.visual_timer.start(duration_ms)

    def complete_visual_step(self):
        if not self.firing_in_progress:
            return

        fired = self.simulation.complete_step()
        self.scene.update_tokens_from_net()
        self.update_simulation_status()

        if self.highlighted_transition_item is not None:
            self.highlighted_transition_item.set_highlighted(False)

        self.highlighted_transition_item = None
        self.firing_in_progress = False

        if fired is not None:
            self.statusBar().showMessage(f"Fired transition: {fired}")

        # In Run slow, after producing the output marking, keep it visible
        # for the same animation time before continuing.
        if (
                self.run_after_visual_step
                and self.application_mode == ApplicationMode.SIMULATION
                and self.action_run_slow.isChecked()
        ):
            self.output_wait_in_progress = True
            self.output_wait_timer.start(self.visual_step_duration_ms)
            return

        # For Step and Run fast-like visual modes, keep the previous behavior.
        if self.simulation.breakpoint_reached():
            self.stop_run()
            self.update_simulation_status()
            self.set_simulation_status_visible(True)
            self.show_successful_simulation_end()
            return

        if self.run_after_visual_step and self.application_mode == ApplicationMode.SIMULATION:
            if self.action_run_slow.isChecked() or self.action_run_fast.isChecked():
                self.start_visual_step(
                    continue_run=True,
                    duration_ms=self.visual_step_duration_ms,
                )

    def continue_after_output_wait(self):
        """
        Continues Run slow after the output marking has been displayed
        for one animation interval.
        """
        self.output_wait_in_progress = False

        if self.application_mode != ApplicationMode.SIMULATION:
            return

        if not self.action_run_slow.isChecked():
            return

        if self.simulation.breakpoint_reached():
            self.stop_run()
            self.update_simulation_status()
            self.set_simulation_status_visible(True)
            self.show_successful_simulation_end()
            return

        self.start_visual_step(
            continue_run=True,
            duration_ms=self.visual_step_duration_ms,
        )

    def stop_run(self):
        self.visual_timer.stop()
        self.output_wait_timer.stop()
        self.output_wait_in_progress = False

        if self.firing_in_progress:
            self.simulation.complete_step()
            self.scene.update_tokens_from_net()
            self.update_simulation_status()

            if self.highlighted_transition_item is not None:
                self.highlighted_transition_item.set_highlighted(False)

            self.highlighted_transition_item = None
            self.firing_in_progress = False

        self.uncheck_simulation_run_buttons()

    def uncheck_simulation_run_buttons(self):
        if not hasattr(self, "action_run_slow") or not hasattr(self, "action_run_fast"):
            return

        self.action_run_slow.blockSignals(True)
        self.action_run_fast.blockSignals(True)

        self.action_run_slow.setChecked(False)
        self.action_run_fast.setChecked(False)

        self.action_run_slow.blockSignals(False)
        self.action_run_fast.blockSignals(False)

    def set_petri_net_type(self, net_type: str):
        """
        Changes the Petri net type.

        Timing-related editing and simulation options depend on the selected type:

        - Untimed PN:
            no timing parameters;
            Simulation-time breakpoint disabled.

        - T-timed PN:
            timing parameters only for transitions;
            Simulation-time breakpoint enabled.

        - T-time PN:
            firing intervals only for transitions;
            Simulation-time breakpoint enabled.

        - P-timed PN:
            timing parameters only for places;
            Simulation-time breakpoint enabled.
        """
        try:
            self.net.set_net_type(net_type)
        except ValueError as error:
            QMessageBox.warning(self, "Invalid Petri net type", str(error))
            return

        # Keep the menu and the logical model strictly synchronized.
        if hasattr(self, "modeling_menu_controller"):
            self.modeling_menu_controller.set_checked_net_type(self.net.net_type)

        # If the model becomes untimed and the active breakpoint is simulation time,
        # reset automatically to the default firing-based breakpoint.
        if (
                not self.net.is_timed()
                and self.simulation.breakpoint.mode == BREAKPOINT_SIMULATION_TIME
        ):
            self.simulation.reset_breakpoint_to_default()

        if hasattr(self, "simulation_menu_controller"):
            self.simulation_menu_controller.update_breakpoint_availability()

        if hasattr(self, "analysis_menu_controller"):
            self.analysis_menu_controller.update_availability()

        if hasattr(self, "design_menu_controller"):
            self.design_menu_controller.update_availability()

        if hasattr(self, "reduction_menu_controller"):
            self.reduction_menu_controller.update_availability()

        self.action_switch_mode.setEnabled(True)
        if self.net.is_interpreted():
            self.action_switch_mode.setText("Interactive Simulation")
        elif self.application_mode == ApplicationMode.DRAW:
            self.action_switch_mode.setText("Switch to Simulation")
        self.simulation_menu_controller.set_enabled(not self.net.is_interpreted())
        self.interpretation_menu_controller.update_availability()
        self.scene.refresh_interpretation_annotations()
        self.statusBar().showMessage(
            f"Petri net type: {net_type}. {self.simulation.breakpoint_description()}"
        )
        self.mark_dirty()

    def set_simulation_delay(self, delay_seconds: float):
        """
        Sets the delay used for visual simulation steps.

        This value controls:
        - the blue highlighting time in Step;
        - the delay used in Run fast.
        """
        if delay_seconds < 0:
            delay_seconds = 0.0

        self.simulation_delay_seconds = delay_seconds

        self.statusBar().showMessage(
            f"Simulation delay set to {self.simulation_delay_seconds:.3f} s"
        )

    def simulation_delay_ms(self) -> int:
        """
        Returns the simulation delay in milliseconds.
        """
        return int(round(self.simulation_delay_seconds * 1000))

    def set_simulation_seed(self, seed: int):
        """
        Sets the random seed used by the simulation object.
        """
        self.simulation_seed = seed
        self.simulation.set_seed(seed)

        self.statusBar().showMessage(
            f"Simulation seed set to {self.simulation_seed}"
        )

    def set_breakpoint_firings(self, max_firings: int):
        try:
            self.simulation.set_breakpoint_firings(max_firings)
        except ValueError as error:
            QMessageBox.warning(self, "Invalid breakpoint", str(error))
            return

        if hasattr(self, "simulation_menu_controller"):
            self.simulation_menu_controller.refresh_breakpoint_actions()

        self.statusBar().showMessage(self.simulation.breakpoint_description())

    def set_breakpoint_simulation_time(self, final_time: float):
        try:
            self.simulation.set_breakpoint_simulation_time(final_time)
        except ValueError as error:
            QMessageBox.warning(self, "Invalid breakpoint", str(error))
            return

        if hasattr(self, "simulation_menu_controller"):
            self.simulation_menu_controller.refresh_breakpoint_actions()

        self.statusBar().showMessage(self.simulation.breakpoint_description())

    def set_breakpoint_tokens_in_place(self, place_id: str, target_arrived_tokens: int):
        try:
            self.simulation.set_breakpoint_tokens_in_place(
                place_id,
                target_arrived_tokens,
            )
        except ValueError as error:
            QMessageBox.warning(self, "Invalid breakpoint", str(error))
            return

        if hasattr(self, "simulation_menu_controller"):
            self.simulation_menu_controller.refresh_breakpoint_actions()

        self.statusBar().showMessage(self.simulation.breakpoint_description())

    def reset_breakpoint_to_default(self):
        self.simulation.reset_breakpoint_to_default()

        if hasattr(self, "simulation_menu_controller"):
            self.simulation_menu_controller.refresh_breakpoint_actions()

        self.statusBar().showMessage(self.simulation.breakpoint_description())

    def handle_place_deleted_for_breakpoint(self, place_id: str):
        """
        If the current breakpoint depends on a deleted place,
        reset it to the default firing-based breakpoint.
        """
        breakpoint = self.simulation.breakpoint

        if (
                breakpoint.mode == BREAKPOINT_TOKENS_IN_PLACE
                and breakpoint.place_id == place_id
        ):
            self.reset_breakpoint_to_default()

    # ------------------------------------------------------------
    # Window title and dirty state
    # ------------------------------------------------------------

    def ask_save_if_dirty(self) -> bool:
        """
        Returns True if the operation can continue.
        Returns False if the user cancels.
        """
        if not self.is_dirty:
            return True

        answer = QMessageBox.question(
            self,
            "Unsaved model",
            f"The model '{self.current_file_name}' has unsaved changes.\n\n"
            "Do you want to save it?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )

        if answer == QMessageBox.StandardButton.Save:
            return self.save_file()

        if answer == QMessageBox.StandardButton.Discard:
            return True

        return False

    def closeEvent(self, event):
        if self.ask_save_if_dirty():
            event.accept()
        else:
            event.ignore()

    # ------------------------------------------------------------
    # PNML file operations
    # ------------------------------------------------------------

    def save_file(self) -> bool:
        """
        Saves the current Petri net.

        If the file has not been saved before, opens Save As.
        """
        if self.current_file_path is None:
            return self.save_file_as()

        try:
            save_pnml(self.net, self.current_file_path)
        except Exception as error:
            QMessageBox.critical(self, "Save error", str(error))
            return False

        self.current_file_name = os.path.basename(self.current_file_path)
        self.set_clean()

        self.statusBar().showMessage(f"Saved: {self.current_file_name}")
        return True

    def save_file_as(self) -> bool:
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save Petri net",
            self.current_file_name,
            "PNML files (*.pnml *.xml);;XML files (*.xml);;All files (*)",
        )

        if not filename:
            return False

        if not filename.lower().endswith((".pnml", ".xml")):
            filename += ".pnml"

        old_path, old_name = self.current_file_path, self.current_file_name
        self.current_file_path = filename
        self.current_file_name = os.path.basename(filename)
        if self.save_file():
            return True
        self.current_file_path, self.current_file_name = old_path, old_name
        self.update_window_title()
        return False

    def open_file(self):
        if not self.ask_save_if_dirty():
            return

        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open Petri net",
            "",
            "PNML files (*.pnml *.xml);;XML files (*.xml);;All files (*)",
        )

        if not filename:
            return

        try:
            loaded_net = load_pnml(filename)
        except Exception as error:
            QMessageBox.critical(self, "Open error", str(error))
            return

        self.stop_run()

        if hasattr(self, "reduction_menu_controller"):
            self.reduction_menu_controller.clear_active_candidate()

        self.net = loaded_net
        self.net.rebuild_transition_structures()
        self.scene.net = self.net
        self.scene.rebuild_from_net()

        self.simulation = PetriNetSimulation(
            self.net,
            seed=self.simulation_seed,
        )
        self.configure_simulation_log()

        self.simulation.reset_breakpoint_to_default()

        self.current_file_path = filename
        self.current_file_name = os.path.basename(filename)

        self.invalidate_reachability_results()

        if hasattr(self, "simulation_menu_controller"):
            self.simulation_menu_controller.update_breakpoint_availability()

        self.set_application_mode(ApplicationMode.DRAW)
        self.set_drawing_mode(None)

        # Do this last so the PNML type is the only checked menu entry after
        # all mode-dependent UI updates have completed.
        if hasattr(self, "modeling_menu_controller"):
            self.modeling_menu_controller.set_checked_net_type(self.net.net_type)

        self.set_clean()
        self.update_simulation_status()

        self.statusBar().showMessage(f"Opened: {self.current_file_name}")

    # ------------------------------------------------------------
    # Bottom simulation information bar
    # ------------------------------------------------------------

    def create_simulation_status_widgets(self):
        self.fired_transitions_label = QLabel("number of fired transitions: 0")
        self.current_time_label = QLabel("Current time: 0.000")

        self.fired_transitions_label.setMinimumWidth(220)
        self.current_time_label.setMinimumWidth(160)

        self.statusBar().addPermanentWidget(self.fired_transitions_label)
        self.statusBar().addPermanentWidget(self.current_time_label)

        self.set_simulation_status_visible(False)

    def set_simulation_status_visible(self, visible: bool):
        self.fired_transitions_label.setVisible(visible)
        self.current_time_label.setVisible(visible)

    def update_simulation_status(self):
        self.fired_transitions_label.setText(
            f"number of fired transitions: {self.simulation.step_counter}"
        )

        self.current_time_label.setText(
            f"Current time: {self.simulation.simulation_time:.3f}"
        )