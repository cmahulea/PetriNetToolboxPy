# modelingMenu.py

from PySide6.QtGui import QAction, QActionGroup

from conflictResolutionDialog import ConflictResolutionDialog

class ModelingMenuController:
    """
    Controller for the Modeling menu.
    """

    def __init__(self, editor_window):
        self.editor_window = editor_window

        self.modeling_menu = self.editor_window.menuBar().addMenu("Modeling")

        # ------------------------------------------------------------
        # Petri net type
        # ------------------------------------------------------------

        self.petri_net_type_menu = self.modeling_menu.addMenu("Petri Net Type")

        self.net_type_group = QActionGroup(self.editor_window)
        # Petri-net types are strictly mutually exclusive: one, and only one,
        # type can be checked at any time.
        self.net_type_group.setExclusive(True)

        self.net_type_actions = {}

        for net_type in [
            "Untimed PN",
            "T-timed PN",
            "T-time PN",
            "P-timed PN",
        ]:
            action = QAction(net_type, self.editor_window)
            action.setCheckable(True)
            action.setData(net_type)

            self.net_type_group.addAction(action)
            self.petri_net_type_menu.addAction(action)
            self.net_type_actions[net_type] = action

        # Handle the selection centrally through the exclusive QActionGroup.
        # This avoids having four independent checkable actions whose visual
        # state can become out of sync after loading a PNML file.
        self.net_type_group.triggered.connect(self._on_net_type_triggered)

        # Set the initial selection only after every action belongs to the
        # exclusive QActionGroup.
        self.set_checked_net_type("Untimed PN")

        self.modeling_menu.addSeparator()

        # ------------------------------------------------------------
        # Default transition representation
        # ------------------------------------------------------------

        self.transitions_representation_menu = self.modeling_menu.addMenu(
            "Transitions Representation"
        )

        self.orientation_group = QActionGroup(self.editor_window)
        self.orientation_group.setExclusive(True)

        self.action_vertical = QAction("Vertical", self.editor_window)
        self.action_vertical.setCheckable(True)
        self.action_vertical.setChecked(True)

        self.action_horizontal = QAction("Horizontal", self.editor_window)
        self.action_horizontal.setCheckable(True)

        self.orientation_group.addAction(self.action_vertical)
        self.orientation_group.addAction(self.action_horizontal)

        self.transitions_representation_menu.addAction(self.action_vertical)
        self.transitions_representation_menu.addAction(self.action_horizontal)

        self.action_vertical.triggered.connect(
            lambda: self.editor_window.set_default_transition_orientation("vertical")
        )

        self.action_horizontal.triggered.connect(
            lambda: self.editor_window.set_default_transition_orientation("horizontal")
        )

        self.modeling_menu.addSeparator()

        # ------------------------------------------------------------
        # Conflict resolution
        # ------------------------------------------------------------

        self.action_conflict_resolution = QAction(
            "Resolution for Conflicting Transitions",
            self.editor_window,
        )

        self.action_conflict_resolution.triggered.connect(
            self.open_conflict_resolution
        )

        self.modeling_menu.addAction(self.action_conflict_resolution)

    def _on_net_type_triggered(self, action):
        """Apply the type selected in the mutually-exclusive menu."""
        net_type = action.data()
        if net_type not in self.net_type_actions:
            return

        # QActionGroup has already made this action the unique checked entry,
        # but synchronize explicitly before updating the model as a safeguard.
        self.set_checked_net_type(net_type)
        self.editor_window.set_petri_net_type(net_type)

    def set_checked_net_type(self, net_type: str):
        """Synchronize the menu with the model net type.

        The QActionGroup remains exclusive at all times.  Selecting the target
        action therefore unchecks the previously selected type automatically.
        We never temporarily disable exclusivity, which prevents two net types
        from being displayed as checked after loading a PNML file.
        """
        target_action = self.net_type_actions.get(net_type)
        if target_action is None:
            return

        # Prevent programmatic synchronization from invoking the menu handler.
        self.net_type_group.blockSignals(True)
        for action in self.net_type_actions.values():
            action.blockSignals(True)

        try:
            self.net_type_group.setExclusive(True)
            target_action.setChecked(True)

            # Defensive cleanup. Under an exclusive QActionGroup this should
            # already be true, but explicitly clear any stale checked state.
            for action in self.net_type_actions.values():
                if action is not target_action and action.isChecked():
                    action.setChecked(False)
        finally:
            for action in self.net_type_actions.values():
                action.blockSignals(False)
            self.net_type_group.blockSignals(False)

    def open_conflict_resolution(self):
        dialog = ConflictResolutionDialog(self.editor_window.net, self.editor_window)
        dialog.exec()

        if dialog.changed:
            self.editor_window.mark_dirty()
            self.editor_window.statusBar().showMessage(
                "Conflict-resolution sets updated"
            )

    def set_enabled(self, enabled: bool):
        """
        Enables or disables the whole Modeling menu.
        """
        self.modeling_menu.setEnabled(enabled)