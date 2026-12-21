# propertiesDialogs.py

from interpreted import BooleanExpression, normalize_functions

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
)


class TimePropertiesMixin:
    def setup_time_controls(self, form_layout, time_distribution="untimed", mean_time=0.0):
        self.time_distribution_combo = QComboBox()
        self.time_distribution_combo.addItems(["untimed", "deterministic", "exponential"])
        self.time_distribution_combo.setCurrentText(time_distribution)

        self.mean_time_spin = QDoubleSpinBox()
        self.mean_time_spin.setMinimum(0.0)
        self.mean_time_spin.setMaximum(1_000_000.0)
        self.mean_time_spin.setDecimals(2)
        self.mean_time_spin.setValue(mean_time)

        self.time_distribution_combo.currentTextChanged.connect(
            self.on_time_distribution_changed
        )

        form_layout.addRow("Time distribution", self.time_distribution_combo)
        form_layout.addRow("Mean time", self.mean_time_spin)

        self.on_time_distribution_changed(self.time_distribution_combo.currentText())

    def on_time_distribution_changed(self, value):
        if value == "untimed":
            self.mean_time_spin.setValue(0.0)
            self.mean_time_spin.setEnabled(False)
        else:
            self.mean_time_spin.setEnabled(True)

    def time_values(self):
        return {
            "time_distribution": self.time_distribution_combo.currentText(),
            "mean_time": self.mean_time_spin.value(),
        }


class TimeIntervalMixin:
    def setup_time_interval_controls(self, form_layout, min_time=0.0, max_time=None):
        self.min_time_spin = QDoubleSpinBox()
        self.min_time_spin.setMinimum(0.0)
        self.min_time_spin.setMaximum(1_000_000.0)
        self.min_time_spin.setDecimals(2)
        self.min_time_spin.setValue(min_time)

        self.max_time_infinite_check = QCheckBox("Infinity")
        self.max_time_infinite_check.setChecked(max_time is None)

        self.max_time_spin = QDoubleSpinBox()
        self.max_time_spin.setMinimum(0.0)
        self.max_time_spin.setMaximum(1_000_000.0)
        self.max_time_spin.setDecimals(2)

        if max_time is not None:
            self.max_time_spin.setValue(max_time)
        else:
            self.max_time_spin.setValue(max(min_time + 1.0, 1.0))

        self.max_time_spin.setEnabled(max_time is not None)

        self.max_time_infinite_check.toggled.connect(
            self.on_max_time_infinite_changed
        )

        form_layout.addRow("Minimum firing time", self.min_time_spin)
        form_layout.addRow("Maximum firing time", self.max_time_spin)
        form_layout.addRow("", self.max_time_infinite_check)

    def on_max_time_infinite_changed(self, checked):
        self.max_time_spin.setEnabled(not checked)

    def time_interval_values(self):
        min_time = self.min_time_spin.value()

        if self.max_time_infinite_check.isChecked():
            max_time = None
        else:
            max_time = self.max_time_spin.value()

        return {
            "min_time": min_time,
            "max_time": max_time,
        }

    def validate_time_interval(self):
        values = self.time_interval_values()

        min_time = values["min_time"]
        max_time = values["max_time"]

        if max_time is not None and max_time < min_time:
            QMessageBox.warning(
                self,
                "Invalid time interval",
                "Maximum firing time must be greater than or equal to minimum firing time.",
            )
            return False

        return True


class PlacePropertiesDialog(QDialog, TimePropertiesMixin):
    def __init__(self, place, show_timing=False, parent=None, interpreted_net=None):
        super().__init__(parent)

        self.setWindowTitle("Place properties")
        self.setModal(True)

        self.show_timing = show_timing
        self.interpreted_net = interpreted_net

        self.label_edit = QLineEdit(place.name)

        self.tokens_spin = QSpinBox()
        self.tokens_spin.setMinimum(0)
        self.tokens_spin.setMaximum(1_000_000)
        self.tokens_spin.setValue(place.tokens)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        form.addRow("Label", self.label_edit)
        form.addRow("Tokens", self.tokens_spin)
        if interpreted_net is not None:
            self.function_edit = QPlainTextEdit(place.output_function)
            self.function_edit.setPlaceholderText("Motor\nLamp := NOT Stop")
            form.addRow("Output functions", self.function_edit)
            form.addRow(QLabel("Outputs: " + (", ".join(interpreted_net.output_variables) or "none")))
            form.addRow(QLabel("Inputs: " + (", ".join(interpreted_net.input_variables) or "none")))

        if self.show_timing:
            self.setup_time_controls(
                form,
                place.time_distribution,
                place.mean_time,
            )

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.on_accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

    def on_accept(self):
        if self.interpreted_net is not None:
            try:
                normalize_functions(self.function_edit.toPlainText(), self.interpreted_net.input_variables, self.interpreted_net.output_variables)
            except (ValueError, RecursionError) as error:
                QMessageBox.warning(self, "Invalid output function", str(error))
                return
        self.accept()

    def values(self):
        values = {
            "name": self.label_edit.text(),
            "tokens": self.tokens_spin.value(),
        }

        if self.interpreted_net is not None:
            values["output_function"] = self.function_edit.toPlainText()
        if self.show_timing:
            values.update(self.time_values())

        return values


class TransitionPropertiesDialog(QDialog, TimePropertiesMixin, TimeIntervalMixin):
    """
    mode:
    - "none": no timing fields
    - "timed": time distribution + mean time
    - "time_interval": min/max firing interval
    """

    def __init__(self, transition, mode="none", parent=None, interpreted_net=None):
        super().__init__(parent)

        self.setWindowTitle("Transition properties")
        self.setModal(True)

        self.mode = mode
        self.interpreted_net = interpreted_net

        self.label_edit = QLineEdit(transition.name)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        form.addRow("Label", self.label_edit)
        if interpreted_net is not None:
            self.guard_edit = QLineEdit(transition.guard)
            form.addRow("Guard (BOOL)", self.guard_edit)
            form.addRow(QLabel("Inputs: " + (", ".join(interpreted_net.input_variables) or "none")))
            form.addRow(QLabel("TRUE, FALSE, NOT, AND, XOR, OR, parentheses"))

        if self.mode == "timed":
            self.setup_time_controls(
                form,
                transition.time_distribution,
                transition.mean_time,
            )

        elif self.mode == "time_interval":
            self.setup_time_interval_controls(
                form,
                transition.min_time,
                transition.max_time,
            )

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.on_accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

    def on_accept(self):
        if self.interpreted_net is not None:
            try:
                BooleanExpression(self.guard_edit.text().strip() or "TRUE", self.interpreted_net.input_variables)
            except (ValueError, RecursionError) as error:
                QMessageBox.warning(self, "Invalid guard", str(error))
                return
        if self.mode == "time_interval":
            if not self.validate_time_interval():
                return

        self.accept()

    def values(self):
        values = {
            "name": self.label_edit.text(),
        }

        if self.interpreted_net is not None:
            values["guard"] = self.guard_edit.text().strip() or "TRUE"
        if self.mode == "timed":
            values.update(self.time_values())

        elif self.mode == "time_interval":
            values.update(self.time_interval_values())

        return values


class ArcPropertiesDialog(QDialog):
    def __init__(self, arc, inhibitor_allowed=True, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Arc properties")
        self.setModal(True)

        self.type_combo = QComboBox()
        self.type_combo.addItem("regular", "regular")
        self.type_combo.addItem("reading", "reading")

        if inhibitor_allowed:
            self.type_combo.addItem("inhibidor", "inhibitor")

        index = self.type_combo.findData(arc.arc_type)
        if index >= 0:
            self.type_combo.setCurrentIndex(index)

        self.weight_spin = QSpinBox()
        self.weight_spin.setMinimum(1)
        self.weight_spin.setMaximum(1_000_000)
        self.weight_spin.setValue(arc.weight)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        form.addRow("Type", self.type_combo)
        form.addRow("Weight", self.weight_spin)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

    def values(self):
        return {
            "arc_type": self.type_combo.currentData(),
            "weight": self.weight_spin.value(),
        }


class ConflictResolutionDialog(QDialog):
    """
    Placeholder dialog for future implementation.
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Resolution for Conflicting Transitions")
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "This window will be used later to define priorities and probabilities "
                "for enabled conflicting transitions."
            )
        )

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)

        layout.addWidget(buttons)