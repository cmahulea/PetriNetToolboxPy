# simulationMenu.py

from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from simulation import (
    BREAKPOINT_FIRINGS,
    BREAKPOINT_SIMULATION_TIME,
    BREAKPOINT_TOKENS_IN_PLACE,
)


class SimulationDelayDialog(QDialog):
    def __init__(self, current_delay_seconds: float, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Simulation delay")
        self.setModal(True)

        self.delay_spin = QDoubleSpinBox()
        self.delay_spin.setMinimum(0.0)
        self.delay_spin.setMaximum(3600.0)
        self.delay_spin.setDecimals(3)
        self.delay_spin.setSingleStep(0.1)
        self.delay_spin.setSuffix(" s")
        self.delay_spin.setValue(current_delay_seconds)

        layout = QVBoxLayout(self)

        form = QFormLayout()
        form.addRow("Simulation delay", self.delay_spin)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

    def value(self) -> float:
        return self.delay_spin.value()


class SimulationSeedDialog(QDialog):
    def __init__(self, current_seed: int, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Seed")
        self.setModal(True)

        self.seed_spin = QSpinBox()
        self.seed_spin.setMinimum(0)
        self.seed_spin.setMaximum(2_147_483_647)
        self.seed_spin.setValue(current_seed)

        layout = QVBoxLayout(self)

        form = QFormLayout()
        form.addRow("Seed", self.seed_spin)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

    def value(self) -> int:
        return self.seed_spin.value()


class FiringsBreakpointDialog(QDialog):
    def __init__(self, current_value: int, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Breakpoint: firings of transitions")
        self.setModal(True)

        self.firings_spin = QSpinBox()
        self.firings_spin.setMinimum(1)
        self.firings_spin.setMaximum(1_000_000_000)
        self.firings_spin.setValue(current_value)

        layout = QVBoxLayout(self)

        form = QFormLayout()
        form.addRow("Maximum number of transition firings", self.firings_spin)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

    def value(self) -> int:
        return self.firings_spin.value()


class SimulationTimeBreakpointDialog(QDialog):
    def __init__(self, current_value: float, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Breakpoint: simulation time")
        self.setModal(True)

        self.time_spin = QDoubleSpinBox()
        self.time_spin.setMinimum(0.000001)
        self.time_spin.setMaximum(1_000_000_000.0)
        self.time_spin.setDecimals(6)
        self.time_spin.setSingleStep(1.0)
        self.time_spin.setValue(current_value)

        layout = QVBoxLayout(self)

        form = QFormLayout()
        form.addRow("Final simulation time", self.time_spin)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

    def value(self) -> float:
        return self.time_spin.value()


class TokensInPlaceBreakpointDialog(QDialog):
    def __init__(
        self,
        place_options: list[tuple[str, str]],
        current_place_id: str | None,
        current_tokens: int,
        parent=None,
    ):
        super().__init__(parent)

        self.setWindowTitle("Breakpoint: tokens arrived in place")
        self.setModal(True)

        self.place_combo = QComboBox()

        for place_id, label in place_options:
            self.place_combo.addItem(f"{label} ({place_id})", place_id)

        if current_place_id is not None:
            index = self.place_combo.findData(current_place_id)
            if index >= 0:
                self.place_combo.setCurrentIndex(index)

        self.tokens_spin = QSpinBox()
        self.tokens_spin.setMinimum(1)
        self.tokens_spin.setMaximum(1_000_000_000)
        self.tokens_spin.setValue(current_tokens)

        layout = QVBoxLayout(self)

        if not place_options:
            layout.addWidget(
                QLabel("There are no places in the model. Create at least one place first.")
            )

        form = QFormLayout()
        form.addRow("Place", self.place_combo)
        form.addRow("Arrived tokens", self.tokens_spin)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        if not place_options:
            buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)

        layout.addWidget(buttons)

    def values(self):
        return {
            "place_id": self.place_combo.currentData(),
            "target_arrived_tokens": self.tokens_spin.value(),
        }


class SimulationMenuController:
    """
    Controller for the Simulation menu.

    It configures:
    - simulation delay;
    - random seed;
    - simulation breakpoint.
    """

    def __init__(self, editor_window):
        self.editor_window = editor_window

        self.simulation_menu = self.editor_window.menuBar().addMenu("Simulation")

        self.action_simulation_delay = QAction("Simulation delay", self.editor_window)
        self.action_simulation_delay.triggered.connect(self.edit_simulation_delay)

        self.action_seed = QAction("Seed", self.editor_window)
        self.action_seed.triggered.connect(self.edit_seed)

        self.simulation_menu.addAction(self.action_simulation_delay)
        self.simulation_menu.addAction(self.action_seed)

        self.action_create_log_file = QAction("Create log file", self.editor_window)
        self.action_create_log_file.setCheckable(True)
        self.action_create_log_file.triggered.connect(self.toggle_log_file)

        self.simulation_menu.addAction(self.action_create_log_file)

        self.action_transition_firing_counts = QAction(
            "Transition firing counts",
            self.editor_window,
        )
        self.action_transition_firing_counts.triggered.connect(
            self.show_transition_firing_counts
        )

        self.simulation_menu.addAction(self.action_transition_firing_counts)

        self.simulation_menu.addSeparator()

        self.breakpoint_menu = self.simulation_menu.addMenu("Breakpoint")

        self.breakpoint_group = QActionGroup(self.editor_window)
        self.breakpoint_group.setExclusive(True)

        self.action_breakpoint_firings = QAction("Firings of transitions", self.editor_window)
        self.action_breakpoint_firings.setCheckable(True)
        self.action_breakpoint_firings.setChecked(True)

        self.action_breakpoint_time = QAction("Simulation time", self.editor_window)
        self.action_breakpoint_time.setCheckable(True)

        self.action_breakpoint_tokens = QAction("Tokens arrived in place", self.editor_window)
        self.action_breakpoint_tokens.setCheckable(True)

        self.breakpoint_group.addAction(self.action_breakpoint_firings)
        self.breakpoint_group.addAction(self.action_breakpoint_time)
        self.breakpoint_group.addAction(self.action_breakpoint_tokens)

        self.breakpoint_menu.addAction(self.action_breakpoint_firings)
        self.breakpoint_menu.addAction(self.action_breakpoint_time)
        self.breakpoint_menu.addAction(self.action_breakpoint_tokens)

        self.action_breakpoint_firings.triggered.connect(self.edit_firings_breakpoint)
        self.action_breakpoint_time.triggered.connect(self.edit_simulation_time_breakpoint)
        self.action_breakpoint_tokens.triggered.connect(self.edit_tokens_in_place_breakpoint)

    def show_transition_firing_counts(self):
        rows = self.editor_window.simulation.transition_firing_count_rows()
        total_firings = self.editor_window.simulation.step_counter
        timed_net = not self.editor_window.net.is_untimed()
        total_simulation_time = self.editor_window.simulation.simulation_time

        dialog = TransitionFiringCountsDialog(
            rows=rows,
            total_firings=total_firings,
            timed_net=timed_net,
            total_simulation_time=total_simulation_time,
            parent=self.editor_window,
        )

        dialog.exec()

    def toggle_log_file(self, checked: bool):
        if checked:
            default_path = self.editor_window.default_log_file_path()

            filename, _ = QFileDialog.getSaveFileName(
                self.editor_window,
                "Create simulation log file",
                default_path,
                "Log files (*.log *.txt);;Text files (*.txt);;All files (*)",
            )

            if not filename:
                self.action_create_log_file.blockSignals(True)
                self.action_create_log_file.setChecked(False)
                self.action_create_log_file.blockSignals(False)
                self.editor_window.set_log_file_enabled(False, None)
                return

            if not filename.lower().endswith((".log", ".txt")):
                filename += ".log"

            self.editor_window.set_log_file_enabled(True, filename)

        else:
            self.editor_window.set_log_file_enabled(False, None)

    def refresh_log_action(self):
        self.action_create_log_file.blockSignals(True)
        self.action_create_log_file.setChecked(self.editor_window.log_file_enabled)
        self.action_create_log_file.blockSignals(False)

    # ------------------------------------------------------------
    # Delay and seed
    # ------------------------------------------------------------

    def edit_simulation_delay(self):
        dialog = SimulationDelayDialog(
            self.editor_window.simulation_delay_seconds,
            self.editor_window,
        )

        if dialog.exec():
            self.editor_window.set_simulation_delay(dialog.value())

    def edit_seed(self):
        dialog = SimulationSeedDialog(
            self.editor_window.simulation_seed,
            self.editor_window,
        )

        if dialog.exec():
            self.editor_window.set_simulation_seed(dialog.value())

    # ------------------------------------------------------------
    # Breakpoints
    # ------------------------------------------------------------

    def edit_firings_breakpoint(self):
        current = self.editor_window.simulation.breakpoint.max_firings

        dialog = FiringsBreakpointDialog(current, self.editor_window)

        if dialog.exec():
            self.editor_window.set_breakpoint_firings(dialog.value())
        else:
            self.refresh_breakpoint_actions()

    def edit_simulation_time_breakpoint(self):
        if self.editor_window.net.is_untimed():
            self.editor_window.reset_breakpoint_to_default()
            self.update_breakpoint_availability()
            return

        current = self.editor_window.simulation.breakpoint.final_time

        dialog = SimulationTimeBreakpointDialog(current, self.editor_window)

        if dialog.exec():
            self.editor_window.set_breakpoint_simulation_time(dialog.value())
        else:
            self.refresh_breakpoint_actions()

    def edit_tokens_in_place_breakpoint(self):
        place_options = [
            (place_id, place.name)
            for place_id, place in self.editor_window.net.places.items()
        ]

        current_place_id = self.editor_window.simulation.breakpoint.place_id
        current_tokens = self.editor_window.simulation.breakpoint.target_arrived_tokens

        dialog = TokensInPlaceBreakpointDialog(
            place_options=place_options,
            current_place_id=current_place_id,
            current_tokens=current_tokens,
            parent=self.editor_window,
        )

        if dialog.exec():
            values = dialog.values()

            self.editor_window.set_breakpoint_tokens_in_place(
                values["place_id"],
                values["target_arrived_tokens"],
            )
        else:
            self.refresh_breakpoint_actions()

    def refresh_breakpoint_actions(self):
        mode = self.editor_window.simulation.breakpoint.mode

        self.action_breakpoint_firings.blockSignals(True)
        self.action_breakpoint_time.blockSignals(True)
        self.action_breakpoint_tokens.blockSignals(True)

        self.action_breakpoint_firings.setChecked(mode == BREAKPOINT_FIRINGS)
        self.action_breakpoint_time.setChecked(mode == BREAKPOINT_SIMULATION_TIME)
        self.action_breakpoint_tokens.setChecked(mode == BREAKPOINT_TOKENS_IN_PLACE)

        self.action_breakpoint_firings.blockSignals(False)
        self.action_breakpoint_time.blockSignals(False)
        self.action_breakpoint_tokens.blockSignals(False)

    def set_enabled(self, enabled: bool):
        self.simulation_menu.setEnabled(enabled)

    def update_breakpoint_availability(self):
        """
        Enables or disables breakpoint options depending on the current Petri-net type.

        Simulation time is only meaningful for timed Petri nets:
        - T-timed PN
        - T-time PN
        - P-timed PN

        It is disabled for:
        - Untimed PN
        """
        simulation_time_allowed = not self.editor_window.net.is_untimed()

        self.action_breakpoint_time.setEnabled(simulation_time_allowed)

        self.refresh_breakpoint_actions()

class TransitionFiringCountsDialog(QDialog):
    """Show firing counts and, for timed nets, firing-rate statistics."""

    def __init__(
        self,
        rows,
        total_firings: int,
        timed_net: bool = False,
        total_simulation_time: float = 0.0,
        parent=None,
    ):
        super().__init__(parent)

        self.setWindowTitle("Transition firing counts")
        self.setModal(True)
        self.resize(820 if timed_net else 500, 400)

        layout = QVBoxLayout(self)

        layout.addWidget(
            QLabel(f"Total number of fired transitions: {total_firings}")
        )

        if timed_net:
            layout.addWidget(
                QLabel(f"Total simulation time: {total_simulation_time:.6g}")
            )

        self.table = QTableWidget()

        if timed_net:
            headers = [
                "Transition ID",
                "Label",
                "Number of firings",
                "Throughput",
                "Mean time between firings",
            ]
        else:
            headers = ["Transition ID", "Label", "Number of firings"]

        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(rows))

        for row_index, row in enumerate(rows):
            self.table.setItem(
                row_index, 0, QTableWidgetItem(row["transition_id"])
            )
            self.table.setItem(
                row_index, 1, QTableWidgetItem(row["label"])
            )
            self.table.setItem(
                row_index, 2, QTableWidgetItem(str(row["firings"]))
            )

            if timed_net:
                throughput = row.get("throughput")
                mean_time = row.get("mean_time_between_firings")

                throughput_text = (
                    "—" if throughput is None else f"{throughput:.6g}"
                )

                if mean_time is None:
                    mean_time_text = "—"
                elif mean_time == float("inf"):
                    mean_time_text = "∞"
                else:
                    mean_time_text = f"{mean_time:.6g}"

                self.table.setItem(
                    row_index, 3, QTableWidgetItem(throughput_text)
                )
                self.table.setItem(
                    row_index, 4, QTableWidgetItem(mean_time_text)
                )

        self.table.resizeColumnsToContents()
        layout.addWidget(self.table)

        if timed_net:
            layout.addWidget(
                QLabel(
                    "Throughput = firings / total simulation time; "
                    "mean time between firings = 1 / throughput."
                )
            )

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
