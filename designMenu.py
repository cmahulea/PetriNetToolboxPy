# designMenu.py

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QAction, QBrush, QPainter, QPalette, QPen

from petriNet import PetriNet, node_sort_key
from simulation import (
    BREAKPOINT_FIRINGS,
    BREAKPOINT_SIMULATION_TIME,
    BREAKPOINT_TOKENS_IN_PLACE,
    PetriNetSimulation,
)


METRIC_THROUGHPUT = "throughput"
METRIC_MEAN_BETWEEN_FIRINGS = "mean_time_between_firings"


class ParameterSweepDialog(QDialog):
    """Configure a one-parameter design experiment for a timed Petri net."""

    def __init__(
        self,
        parameter_options,
        transition_options,
        net_type: str,
        seed: int,
        breakpoint,
        place_options,
        parent=None,
    ):
        super().__init__(parent)

        self.setWindowTitle("Design: temporal parameter sweep")
        self.setModal(True)
        self.resize(620, 360)

        layout = QVBoxLayout(self)

        explanatory_text = (
            "The selected mean-time parameter is varied linearly between the minimum "
            "and maximum values. One simulation is run for each point from the initial "
            "marking, using the same random seed and the breakpoint selected below."
        )
        explanation = QLabel(explanatory_text)
        explanation.setWordWrap(True)
        layout.addWidget(explanation)

        form = QFormLayout()

        self.parameter_combo = QComboBox()
        for element_id, label, distribution, mean_time in parameter_options:
            self.parameter_combo.addItem(
                f"{label} ({element_id}) — {distribution}, current mean = {mean_time:.6g}",
                element_id,
            )

        self.output_transition_combo = QComboBox()
        for transition_id, label in transition_options:
            self.output_transition_combo.addItem(
                f"{label} ({transition_id})",
                transition_id,
            )

        self.metric_combo = QComboBox()
        self.metric_combo.addItem("Throughput", METRIC_THROUGHPUT)
        self.metric_combo.addItem(
            "Mean time between firings",
            METRIC_MEAN_BETWEEN_FIRINGS,
        )

        self.minimum_spin = QDoubleSpinBox()
        self.minimum_spin.setRange(0.0, 1_000_000_000.0)
        self.minimum_spin.setDecimals(6)
        self.minimum_spin.setValue(0.1)

        self.maximum_spin = QDoubleSpinBox()
        self.maximum_spin.setRange(0.0, 1_000_000_000.0)
        self.maximum_spin.setDecimals(6)
        self.maximum_spin.setValue(10.0)

        self.points_spin = QSpinBox()
        self.points_spin.setRange(2, 1000)
        self.points_spin.setValue(11)

        # ------------------------------------------------------------
        # Breakpoint used only by this Design experiment
        # ------------------------------------------------------------
        self.breakpoint_combo = QComboBox()
        self.breakpoint_combo.addItem(
            "Number of transition firings",
            BREAKPOINT_FIRINGS,
        )
        self.breakpoint_combo.addItem(
            "Simulation time",
            BREAKPOINT_SIMULATION_TIME,
        )
        self.breakpoint_combo.addItem(
            "Tokens arrived in place",
            BREAKPOINT_TOKENS_IN_PLACE,
        )

        self.breakpoint_stack = QStackedWidget()

        firings_page = QWidget()
        firings_form = QFormLayout(firings_page)
        self.breakpoint_firings_spin = QSpinBox()
        self.breakpoint_firings_spin.setRange(1, 1_000_000_000)
        self.breakpoint_firings_spin.setValue(
            max(1, int(getattr(breakpoint, "max_firings", 1000)))
        )
        firings_form.addRow(
            "Maximum number of transition firings",
            self.breakpoint_firings_spin,
        )
        self.breakpoint_stack.addWidget(firings_page)

        time_page = QWidget()
        time_form = QFormLayout(time_page)
        self.breakpoint_time_spin = QDoubleSpinBox()
        self.breakpoint_time_spin.setRange(0.000001, 1_000_000_000.0)
        self.breakpoint_time_spin.setDecimals(6)
        self.breakpoint_time_spin.setSingleStep(1.0)
        current_final_time = float(getattr(breakpoint, "final_time", 1000.0))
        self.breakpoint_time_spin.setValue(max(0.000001, current_final_time))
        time_form.addRow("Final simulation time", self.breakpoint_time_spin)
        self.breakpoint_stack.addWidget(time_page)

        tokens_page = QWidget()
        tokens_form = QFormLayout(tokens_page)
        self.breakpoint_place_combo = QComboBox()
        for place_id, label in place_options:
            self.breakpoint_place_combo.addItem(
                f"{label} ({place_id})",
                place_id,
            )

        current_place_id = getattr(breakpoint, "place_id", None)
        if current_place_id is not None:
            index = self.breakpoint_place_combo.findData(current_place_id)
            if index >= 0:
                self.breakpoint_place_combo.setCurrentIndex(index)

        self.breakpoint_tokens_spin = QSpinBox()
        self.breakpoint_tokens_spin.setRange(1, 1_000_000_000)
        self.breakpoint_tokens_spin.setValue(
            max(1, int(getattr(breakpoint, "target_arrived_tokens", 1)))
        )
        tokens_form.addRow("Place", self.breakpoint_place_combo)
        tokens_form.addRow("Arrived tokens", self.breakpoint_tokens_spin)
        self.breakpoint_stack.addWidget(tokens_page)

        mode_index = self.breakpoint_combo.findData(
            getattr(breakpoint, "mode", BREAKPOINT_FIRINGS)
        )
        if mode_index < 0:
            mode_index = 0
        self.breakpoint_combo.setCurrentIndex(mode_index)
        self.breakpoint_combo.currentIndexChanged.connect(
            self._update_breakpoint_page
        )
        self._update_breakpoint_page()

        parameter_label = (
            "Transition mean time" if net_type == "T-timed PN" else "Place mean time"
        )

        form.addRow(parameter_label, self.parameter_combo)
        form.addRow("Transition to evaluate", self.output_transition_combo)
        form.addRow("Performance measure", self.metric_combo)
        form.addRow("Minimum value", self.minimum_spin)
        form.addRow("Maximum value", self.maximum_spin)
        form.addRow("Number of points (including endpoints)", self.points_spin)
        form.addRow("Random seed", QLabel(str(seed)))
        form.addRow("Design breakpoint", self.breakpoint_combo)
        form.addRow("", self.breakpoint_stack)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _update_breakpoint_page(self):
        mode = self.breakpoint_combo.currentData()
        page_by_mode = {
            BREAKPOINT_FIRINGS: 0,
            BREAKPOINT_SIMULATION_TIME: 1,
            BREAKPOINT_TOKENS_IN_PLACE: 2,
        }
        self.breakpoint_stack.setCurrentIndex(page_by_mode.get(mode, 0))

    def validate_and_accept(self):
        minimum = self.minimum_spin.value()
        maximum = self.maximum_spin.value()

        if maximum <= minimum:
            QMessageBox.warning(
                self,
                "Invalid range",
                "The maximum value must be greater than the minimum value.",
            )
            return

        if self.parameter_combo.currentData() is None:
            QMessageBox.warning(
                self,
                "No temporal parameter",
                "There is no temporal parameter available for the sweep.",
            )
            return

        if self.output_transition_combo.currentData() is None:
            QMessageBox.warning(
                self,
                "No transition",
                "Select a transition whose performance will be measured.",
            )
            return

        if (
            self.breakpoint_combo.currentData() == BREAKPOINT_TOKENS_IN_PLACE
            and self.breakpoint_place_combo.currentData() is None
        ):
            QMessageBox.warning(
                self,
                "No place",
                "Select a place for the tokens-arrived breakpoint.",
            )
            return

        self.accept()

    def breakpoint_values(self):
        mode = self.breakpoint_combo.currentData()

        if mode == BREAKPOINT_FIRINGS:
            return {
                "mode": mode,
                "max_firings": self.breakpoint_firings_spin.value(),
            }

        if mode == BREAKPOINT_SIMULATION_TIME:
            return {
                "mode": mode,
                "final_time": self.breakpoint_time_spin.value(),
            }

        return {
            "mode": BREAKPOINT_TOKENS_IN_PLACE,
            "place_id": self.breakpoint_place_combo.currentData(),
            "target_arrived_tokens": self.breakpoint_tokens_spin.value(),
        }

    def values(self):
        return {
            "parameter_id": self.parameter_combo.currentData(),
            "transition_id": self.output_transition_combo.currentData(),
            "metric": self.metric_combo.currentData(),
            "minimum": self.minimum_spin.value(),
            "maximum": self.maximum_spin.value(),
            "points": self.points_spin.value(),
            "breakpoint": self.breakpoint_values(),
        }


class DesignPlotWidget(QWidget):
    """Lightweight Qt plot used by the Design results dialog."""

    def __init__(self, x_values, y_values, x_label: str, y_label: str, parent=None):
        super().__init__(parent)
        self.x_values = list(x_values)
        self.y_values = list(y_values)
        self.x_label = x_label
        self.y_label = y_label
        self.setMinimumHeight(330)

    def paintEvent(self, event):
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        palette = self.palette()
        background = palette.color(QPalette.ColorRole.Base)
        foreground = palette.color(QPalette.ColorRole.Text)
        accent = palette.color(QPalette.ColorRole.Highlight)
        grid_color = palette.color(QPalette.ColorRole.Mid)

        painter.fillRect(self.rect(), QBrush(background))

        left_margin = 85.0
        right_margin = 25.0
        top_margin = 25.0
        bottom_margin = 70.0

        plot_rect = QRectF(
            left_margin,
            top_margin,
            max(1.0, self.width() - left_margin - right_margin),
            max(1.0, self.height() - top_margin - bottom_margin),
        )

        finite_points = [
            (x, y)
            for x, y in zip(self.x_values, self.y_values)
            if y is not None and math.isfinite(y)
        ]

        painter.setPen(QPen(foreground, 1))
        painter.drawLine(plot_rect.bottomLeft(), plot_rect.bottomRight())
        painter.drawLine(plot_rect.bottomLeft(), plot_rect.topLeft())

        if not finite_points:
            painter.drawText(
                plot_rect,
                Qt.AlignmentFlag.AlignCenter,
                "No finite result is available for this performance measure.",
            )
            self._draw_axis_labels(painter, plot_rect, foreground)
            return

        x_min = min(x for x, _ in finite_points)
        x_max = max(x for x, _ in finite_points)
        y_min = min(y for _, y in finite_points)
        y_max = max(y for _, y in finite_points)

        if abs(x_max - x_min) <= 1e-15:
            x_min -= 0.5
            x_max += 0.5

        if abs(y_max - y_min) <= 1e-15:
            padding = max(abs(y_min) * 0.1, 0.5)
            y_min -= padding
            y_max += padding
        else:
            padding = 0.05 * (y_max - y_min)
            y_min -= padding
            y_max += padding

        def map_point(x, y):
            px = plot_rect.left() + (x - x_min) / (x_max - x_min) * plot_rect.width()
            py = plot_rect.bottom() - (y - y_min) / (y_max - y_min) * plot_rect.height()
            return QPointF(px, py)

        tick_count = 5
        painter.setPen(QPen(grid_color, 1, Qt.PenStyle.DotLine))
        for index in range(tick_count + 1):
            fraction = index / tick_count
            x = plot_rect.left() + fraction * plot_rect.width()
            y = plot_rect.bottom() - fraction * plot_rect.height()
            painter.drawLine(QPointF(x, plot_rect.top()), QPointF(x, plot_rect.bottom()))
            painter.drawLine(QPointF(plot_rect.left(), y), QPointF(plot_rect.right(), y))

        painter.setPen(QPen(foreground, 1))
        metrics = painter.fontMetrics()
        for index in range(tick_count + 1):
            fraction = index / tick_count

            x_value = x_min + fraction * (x_max - x_min)
            x = plot_rect.left() + fraction * plot_rect.width()
            text = f"{x_value:.4g}"
            text_width = metrics.horizontalAdvance(text)
            painter.drawText(
                QPointF(x - text_width / 2.0, plot_rect.bottom() + 20.0),
                text,
            )

            y_value = y_min + fraction * (y_max - y_min)
            y = plot_rect.bottom() - fraction * plot_rect.height()
            text = f"{y_value:.4g}"
            text_width = metrics.horizontalAdvance(text)
            painter.drawText(
                QPointF(plot_rect.left() - text_width - 10.0, y + 4.0),
                text,
            )

        mapped_points = [map_point(x, y) for x, y in finite_points]
        painter.setPen(QPen(accent, 2))
        for first, second in zip(mapped_points, mapped_points[1:]):
            painter.drawLine(first, second)

        painter.setBrush(QBrush(accent))
        painter.setPen(QPen(accent, 1))
        radius = 4.0
        for point in mapped_points:
            painter.drawEllipse(point, radius, radius)

        self._draw_axis_labels(painter, plot_rect, foreground)

    def _draw_axis_labels(self, painter, plot_rect, foreground):
        painter.setPen(QPen(foreground, 1))
        painter.drawText(
            QRectF(
                plot_rect.left(),
                plot_rect.bottom() + 35.0,
                plot_rect.width(),
                25.0,
            ),
            Qt.AlignmentFlag.AlignCenter,
            self.x_label,
        )

        painter.save()
        painter.translate(20.0, plot_rect.center().y())
        painter.rotate(-90.0)
        painter.drawText(
            QRectF(-plot_rect.height() / 2.0, -15.0, plot_rect.height(), 30.0),
            Qt.AlignmentFlag.AlignCenter,
            self.y_label,
        )
        painter.restore()


class DesignResultsDialog(QDialog):
    """Display the design sweep as a graph and a numerical table."""

    def __init__(
        self,
        results,
        net_type: str,
        parameter_label: str,
        parameter_id: str,
        transition_label: str,
        transition_id: str,
        metric: str,
        breakpoint_description: str,
        parent=None,
    ):
        super().__init__(parent)

        self.setWindowTitle("Design results")
        self.setModal(True)
        self.resize(950, 760)

        layout = QVBoxLayout(self)

        metric_label = (
            "Throughput"
            if metric == METRIC_THROUGHPUT
            else "Mean time between firings"
        )

        header = QLabel(
            f"{net_type}: varying mean time of {parameter_label} ({parameter_id}); "
            f"measuring {metric_label.lower()} of {transition_label} ({transition_id})."
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        x_values = [row["parameter_value"] for row in results]
        y_values = [row[metric] for row in results]

        plot = DesignPlotWidget(
            x_values=x_values,
            y_values=y_values,
            x_label=f"Mean time of {parameter_label} ({parameter_id})",
            y_label=metric_label,
            parent=self,
        )
        layout.addWidget(plot, 1)

        self.table = QTableWidget()
        headers = [
            "Parameter value",
            "Firings",
            "Simulation time",
            "Throughput",
            "Mean time between firings",
            "Stop reason",
        ]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(results))

        for row_index, row in enumerate(results):
            values = [
                f'{row["parameter_value"]:.6g}',
                str(row["firings"]),
                f'{row["simulation_time"]:.6g}',
                self._format_value(row["throughput"]),
                self._format_value(row["mean_time_between_firings"]),
                row["stop_reason"],
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in {0, 1, 2, 3, 4}:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(row_index, column, item)

        self.table.resizeColumnsToContents()
        layout.addWidget(self.table, 1)

        note = QLabel(
            "Each point starts from the initial marking and uses the same random seed. "
            f"Stopping condition for this Design experiment: {breakpoint_description}."
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    @staticmethod
    def _format_value(value):
        if value is None:
            return "—"
        if math.isinf(value):
            return "∞"
        return f"{value:.6g}"


class DesignMenuController:
    """Top-level Design menu for one-parameter timed-PN experiments."""

    MAX_FIRINGS_PER_POINT = 10_000_000

    def __init__(self, editor_window):
        self.editor_window = editor_window
        self.design_menu = self.editor_window.menuBar().addMenu("Design")

        self.action_parameter_sweep = QAction(
            "Temporal parameter sweep...",
            self.editor_window,
        )
        self.action_parameter_sweep.triggered.connect(self.run_parameter_sweep)
        self.design_menu.addAction(self.action_parameter_sweep)

        self._application_enabled = True
        self.update_availability()

    def set_enabled(self, enabled: bool):
        self._application_enabled = bool(enabled)
        self.update_availability()

    def update_availability(self):
        supported_type = (
            self.editor_window.net.is_t_timed()
            or self.editor_window.net.is_p_timed()
        )
        available = self._application_enabled and supported_type
        self.design_menu.setEnabled(available)
        self.action_parameter_sweep.setEnabled(available)

    def _parameter_options(self):
        net = self.editor_window.net

        if net.is_t_timed():
            return [
                (
                    transition_id,
                    transition.name,
                    transition.time_distribution,
                    transition.mean_time,
                )
                for transition_id, transition in sorted(net.transitions.items(), key=lambda item: node_sort_key(item[0]))
                if transition.time_distribution != "untimed"
            ]

        if net.is_p_timed():
            return [
                (
                    place_id,
                    place.name,
                    place.time_distribution,
                    place.mean_time,
                )
                for place_id, place in sorted(net.places.items(), key=lambda item: node_sort_key(item[0]))
                if place.time_distribution != "untimed"
            ]

        return []

    def _transition_options(self):
        return [
            (transition_id, transition.name)
            for transition_id, transition in sorted(
                self.editor_window.net.transitions.items()
            )
        ]

    def run_parameter_sweep(self):
        net = self.editor_window.net

        if not (net.is_t_timed() or net.is_p_timed()):
            QMessageBox.information(
                self.editor_window,
                "Design",
                "Temporal parameter sweeps are currently available only for "
                "T-timed PN and P-timed PN.",
            )
            return

        parameter_options = self._parameter_options()
        transition_options = self._transition_options()

        if not parameter_options:
            node_word = "transition" if net.is_t_timed() else "place"
            QMessageBox.information(
                self.editor_window,
                "No temporal parameter",
                f"There is no timed {node_word} with a deterministic or exponential "
                "distribution. Assign a time distribution first.",
            )
            return

        if not transition_options:
            QMessageBox.information(
                self.editor_window,
                "No transition",
                "The model does not contain any transition to evaluate.",
            )
            return

        dialog = ParameterSweepDialog(
            parameter_options=parameter_options,
            transition_options=transition_options,
            net_type=net.net_type,
            seed=self.editor_window.simulation_seed,
            breakpoint=self.editor_window.simulation.breakpoint,
            place_options=[
                (place_id, place.name)
                for place_id, place in sorted(net.places.items(), key=lambda item: node_sort_key(item[0]))
            ],
            parent=self.editor_window,
        )

        if not dialog.exec():
            return

        config = dialog.values()
        results = self._execute_parameter_sweep(config)
        if not results:
            return

        parameter_id = config["parameter_id"]
        transition_id = config["transition_id"]

        if net.is_t_timed():
            parameter_label = net.transitions[parameter_id].name
        else:
            parameter_label = net.places[parameter_id].name

        transition_label = net.transitions[transition_id].name

        results_dialog = DesignResultsDialog(
            results=results,
            net_type=net.net_type,
            parameter_label=parameter_label,
            parameter_id=parameter_id,
            transition_label=transition_label,
            transition_id=transition_id,
            metric=config["metric"],
            breakpoint_description=self._breakpoint_description(config["breakpoint"]),
            parent=self.editor_window,
        )
        results_dialog.exec()

    def _execute_parameter_sweep(self, config):
        number_of_points = int(config["points"])
        minimum = float(config["minimum"])
        maximum = float(config["maximum"])

        step = (maximum - minimum) / (number_of_points - 1)
        parameter_values = [
            minimum + index * step
            for index in range(number_of_points)
        ]
        # Avoid accumulated floating-point error at the endpoint.
        parameter_values[-1] = maximum

        progress = QProgressDialog(
            "Running design simulations...",
            "Cancel",
            0,
            number_of_points,
            self.editor_window,
        )
        progress.setWindowTitle("Design")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setValue(0)

        results = []

        for index, parameter_value in enumerate(parameter_values):
            if progress.wasCanceled():
                break

            progress.setLabelText(
                f"Simulation {index + 1} of {number_of_points}: "
                f"mean time = {parameter_value:.6g}"
            )
            QApplication.processEvents()

            result = self._run_one_design_simulation(
                parameter_id=config["parameter_id"],
                parameter_value=parameter_value,
                transition_id=config["transition_id"],
                breakpoint_config=config["breakpoint"],
            )
            results.append(result)

            progress.setValue(index + 1)
            QApplication.processEvents()

        progress.close()

        if len(results) < number_of_points:
            QMessageBox.information(
                self.editor_window,
                "Design cancelled",
                f"The sweep was cancelled after {len(results)} of "
                f"{number_of_points} simulations.",
            )

        return results

    def _run_one_design_simulation(
        self,
        parameter_id: str,
        parameter_value: float,
        transition_id: str,
        breakpoint_config: dict,
    ):
        # Clone the logical model: the design experiment must not modify the model
        # currently displayed by the editor.
        experiment_net = PetriNet.from_dict(self.editor_window.net.to_dict())
        experiment_net.reset_marking()

        if experiment_net.is_t_timed():
            experiment_net.transitions[parameter_id].mean_time = parameter_value
        elif experiment_net.is_p_timed():
            experiment_net.places[parameter_id].mean_time = parameter_value
        else:
            raise ValueError("Design sweep is supported only for T-timed and P-timed PN.")

        simulation = PetriNetSimulation(
            experiment_net,
            seed=self.editor_window.simulation_seed,
        )
        self._apply_breakpoint_config(simulation, breakpoint_config)

        remaining = self.MAX_FIRINGS_PER_POINT
        stop_reason = "deadlock"

        while remaining > 0:
            if simulation.breakpoint_reached():
                stop_reason = "breakpoint"
                break

            fired = simulation.step()
            if fired is None:
                if simulation.breakpoint_reached():
                    stop_reason = "breakpoint"
                else:
                    stop_reason = "deadlock"
                break

            remaining -= 1

        if remaining == 0 and not simulation.breakpoint_reached():
            stop_reason = "safety limit"

        rows = simulation.transition_firing_count_rows()
        target_row = next(
            row for row in rows
            if row["transition_id"] == transition_id
        )

        return {
            "parameter_value": parameter_value,
            "firings": target_row["firings"],
            "simulation_time": simulation.simulation_time,
            "throughput": target_row.get("throughput"),
            "mean_time_between_firings": target_row.get(
                "mean_time_between_firings"
            ),
            "stop_reason": stop_reason,
        }

    @staticmethod
    def _apply_breakpoint_config(simulation, breakpoint_config: dict):
        mode = breakpoint_config.get("mode", BREAKPOINT_FIRINGS)

        if mode == BREAKPOINT_FIRINGS:
            simulation.set_breakpoint_firings(
                int(breakpoint_config.get("max_firings", 1000))
            )
            return

        if mode == BREAKPOINT_SIMULATION_TIME:
            simulation.set_breakpoint_simulation_time(
                float(breakpoint_config.get("final_time", 1000.0))
            )
            return

        if mode == BREAKPOINT_TOKENS_IN_PLACE:
            place_id = breakpoint_config.get("place_id")
            if place_id in simulation.net.places:
                simulation.set_breakpoint_tokens_in_place(
                    place_id,
                    int(breakpoint_config.get("target_arrived_tokens", 1)),
                )
                return

        simulation.reset_breakpoint_to_default()

    @staticmethod
    def _breakpoint_description(breakpoint_config: dict) -> str:
        mode = breakpoint_config.get("mode", BREAKPOINT_FIRINGS)

        if mode == BREAKPOINT_FIRINGS:
            return (
                f'{int(breakpoint_config.get("max_firings", 1000))} '
                "transition firings"
            )

        if mode == BREAKPOINT_SIMULATION_TIME:
            return (
                "simulation time "
                f'{float(breakpoint_config.get("final_time", 1000.0)):.6g}'
            )

        if mode == BREAKPOINT_TOKENS_IN_PLACE:
            return (
                f'{int(breakpoint_config.get("target_arrived_tokens", 1))} tokens '
                f'arrived in place {breakpoint_config.get("place_id")}'
            )

        return "unknown"
