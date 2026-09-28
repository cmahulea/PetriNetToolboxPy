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

            action.triggered.connect(
                lambda checked, selected_type=net_type:
                self.editor_window.set_petri_net_type(selected_type)
            )

            self.net_type_group.addAction(action)
            self.petri_net_type_menu.addAction(action)
            self.net_type_actions[net_type] = action

        # Set the initial selection only after every action belongs to the
        # exclusive QActionGroup. This avoids leaving the default Untimed PN
        # checked when a loaded model selects another net type.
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

    def set_checked_net_type(self, net_type: str):
        """Synchronize the menu with the model net type.

        Exactly one entry must be checked.  We explicitly clear every action
        instead of relying only on QActionGroup's implicit exclusivity because
        this method is also used after loading a PNML file programmatically.
        """
        if net_type not in self.net_type_actions:
            return

        self.net_type_group.setExclusive(False)
        try:
            for current_type, action in self.net_type_actions.items():
                action.blockSignals(True)
                try:
                    action.setChecked(current_type == net_type)
                finally:
                    action.blockSignals(False)
        finally:
            self.net_type_group.setExclusive(True)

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