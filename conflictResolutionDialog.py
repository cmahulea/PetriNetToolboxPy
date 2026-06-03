# conflictResolutionDialog.py

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from petriNet import ConflictResolutionSet


class ConflictResolutionDialog(QDialog):
    """
    Dialog to define user conflict-resolution sets.

    A conflict-resolution set contains:
    - at least two transitions;
    - either probabilities summing to 1;
    - or priorities, where 0 is the highest priority.
    """

    def __init__(self, net, parent=None):
        super().__init__(parent)

        self.net = net
        self.changed = False
        self.current_conflict_id = None

        self.setWindowTitle("Resolution for Conflicting Transitions")
        self.setModal(True)
        self.resize(850, 500)

        main_layout = QVBoxLayout(self)

        horizontal_layout = QHBoxLayout()
        main_layout.addLayout(horizontal_layout)

        # ------------------------------------------------------------
        # Left side: existing conflict sets
        # ------------------------------------------------------------

        left_layout = QVBoxLayout()
        horizontal_layout.addLayout(left_layout, 1)

        left_layout.addWidget(QLabel("Conflict-resolution sets"))

        self.conflict_list = QListWidget()
        self.conflict_list.currentRowChanged.connect(self.load_selected_conflict_set)
        left_layout.addWidget(self.conflict_list)

        self.new_button = QPushButton("New set")
        self.delete_button = QPushButton("Delete set")

        self.new_button.clicked.connect(self.clear_form)
        self.delete_button.clicked.connect(self.delete_selected_conflict_set)

        left_layout.addWidget(self.new_button)
        left_layout.addWidget(self.delete_button)

        # ------------------------------------------------------------
        # Right side: edition form
        # ------------------------------------------------------------

        right_layout = QVBoxLayout()
        horizontal_layout.addLayout(right_layout, 3)

        form = QFormLayout()

        self.name_edit = QLineEdit()

        self.resolution_type_combo = QComboBox()
        self.resolution_type_combo.addItems(["probability", "priority"])
        self.resolution_type_combo.currentTextChanged.connect(self.update_table_columns_enabled)

        form.addRow("Name", self.name_edit)
        form.addRow("Resolution type", self.resolution_type_combo)

        right_layout.addLayout(form)

        self.transition_table = QTableWidget()
        self.transition_table.setColumnCount(4)
        self.transition_table.setHorizontalHeaderLabels(
            ["Use", "Transition", "Probability", "Priority"]
        )
        self.transition_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.transition_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        right_layout.addWidget(self.transition_table)

        self.equal_probabilities_button = QPushButton("Set equal probabilities")
        self.equal_probabilities_button.clicked.connect(self.set_equal_probabilities)
        right_layout.addWidget(self.equal_probabilities_button)

        self.add_update_button = QPushButton("Add / Update set")
        self.add_update_button.clicked.connect(self.add_or_update_conflict_set)
        right_layout.addWidget(self.add_update_button)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)

        main_layout.addWidget(buttons)

        self.refresh_conflict_list()
        self.populate_transition_table()
        self.clear_form()

    # ------------------------------------------------------------
    # UI population
    # ------------------------------------------------------------

    def refresh_conflict_list(self):
        self.conflict_list.blockSignals(True)
        self.conflict_list.clear()

        for conflict_id in sorted(self.net.conflict_resolution_sets.keys()):
            conflict_set = self.net.conflict_resolution_sets[conflict_id]
            self.conflict_list.addItem(f"{conflict_set.name} ({conflict_set.id})")

        self.conflict_list.blockSignals(False)

    def populate_transition_table(self):
        self.transition_table.setRowCount(len(self.net.transitions))

        for row, transition_id in enumerate(sorted(self.net.transitions.keys())):
            transition = self.net.transitions[transition_id]

            use_item = QTableWidgetItem()
            use_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsSelectable
            )
            use_item.setCheckState(Qt.CheckState.Unchecked)
            use_item.setData(Qt.ItemDataRole.UserRole, transition_id)

            transition_item = QTableWidgetItem(f"{transition.name} ({transition_id})")
            transition_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

            probability_spin = QDoubleSpinBox()
            probability_spin.setMinimum(0.0)
            probability_spin.setMaximum(1.0)
            probability_spin.setDecimals(6)
            probability_spin.setSingleStep(0.05)
            probability_spin.setValue(0.0)

            priority_spin = QSpinBox()
            priority_spin.setMinimum(0)
            priority_spin.setMaximum(1_000_000)
            priority_spin.setValue(0)

            self.transition_table.setItem(row, 0, use_item)
            self.transition_table.setItem(row, 1, transition_item)
            self.transition_table.setCellWidget(row, 2, probability_spin)
            self.transition_table.setCellWidget(row, 3, priority_spin)

        self.update_table_columns_enabled()

    def update_table_columns_enabled(self):
        mode = self.resolution_type_combo.currentText()

        for row in range(self.transition_table.rowCount()):
            probability_spin = self.transition_table.cellWidget(row, 2)
            priority_spin = self.transition_table.cellWidget(row, 3)

            probability_spin.setEnabled(mode == "probability")
            priority_spin.setEnabled(mode == "priority")

        self.equal_probabilities_button.setEnabled(mode == "probability")

    # ------------------------------------------------------------
    # Form management
    # ------------------------------------------------------------

    def clear_form(self):
        self.current_conflict_id = None
        self.name_edit.setText("new conflict set")
        self.resolution_type_combo.setCurrentText("probability")

        for row in range(self.transition_table.rowCount()):
            self.transition_table.item(row, 0).setCheckState(Qt.CheckState.Unchecked)
            self.transition_table.cellWidget(row, 2).setValue(0.0)
            self.transition_table.cellWidget(row, 3).setValue(0)

        self.conflict_list.clearSelection()
        self.update_table_columns_enabled()

    def load_selected_conflict_set(self, row):
        if row < 0:
            return

        conflict_ids = sorted(self.net.conflict_resolution_sets.keys())

        if row >= len(conflict_ids):
            return

        conflict_id = conflict_ids[row]
        conflict_set = self.net.conflict_resolution_sets[conflict_id]

        self.current_conflict_id = conflict_id
        self.name_edit.setText(conflict_set.name)
        self.resolution_type_combo.setCurrentText(conflict_set.resolution_type)

        for table_row in range(self.transition_table.rowCount()):
            transition_id = self.transition_table.item(table_row, 0).data(
                Qt.ItemDataRole.UserRole
            )

            used = transition_id in conflict_set.transition_ids

            self.transition_table.item(table_row, 0).setCheckState(
                Qt.CheckState.Checked if used else Qt.CheckState.Unchecked
            )

            self.transition_table.cellWidget(table_row, 2).setValue(
                float(conflict_set.probabilities.get(transition_id, 0.0))
            )

            self.transition_table.cellWidget(table_row, 3).setValue(
                int(conflict_set.priorities.get(transition_id, 0))
            )

        self.update_table_columns_enabled()

    # ------------------------------------------------------------
    # Collect and validate
    # ------------------------------------------------------------

    def selected_transition_ids(self):
        transition_ids = []

        for row in range(self.transition_table.rowCount()):
            use_item = self.transition_table.item(row, 0)

            if use_item.checkState() == Qt.CheckState.Checked:
                transition_ids.append(use_item.data(Qt.ItemDataRole.UserRole))

        return transition_ids

    def collect_probabilities(self, transition_ids):
        probabilities = {}

        for row in range(self.transition_table.rowCount()):
            transition_id = self.transition_table.item(row, 0).data(
                Qt.ItemDataRole.UserRole
            )

            if transition_id in transition_ids:
                probabilities[transition_id] = self.transition_table.cellWidget(row, 2).value()

        return probabilities

    def collect_priorities(self, transition_ids):
        priorities = {}

        for row in range(self.transition_table.rowCount()):
            transition_id = self.transition_table.item(row, 0).data(
                Qt.ItemDataRole.UserRole
            )

            if transition_id in transition_ids:
                priorities[transition_id] = self.transition_table.cellWidget(row, 3).value()

        return priorities

    def set_equal_probabilities(self):
        transition_ids = self.selected_transition_ids()

        if not transition_ids:
            return

        probability = 1.0 / len(transition_ids)

        for row in range(self.transition_table.rowCount()):
            transition_id = self.transition_table.item(row, 0).data(
                Qt.ItemDataRole.UserRole
            )

            if transition_id in transition_ids:
                self.transition_table.cellWidget(row, 2).setValue(probability)

    # ------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------

    def add_or_update_conflict_set(self):
        name = self.name_edit.text().strip()

        if not name:
            QMessageBox.warning(self, "Invalid conflict set", "The name cannot be empty.")
            return

        transition_ids = self.selected_transition_ids()
        resolution_type = self.resolution_type_combo.currentText()

        probabilities = None
        priorities = None

        if resolution_type == "probability":
            probabilities = self.collect_probabilities(transition_ids)

        elif resolution_type == "priority":
            priorities = self.collect_priorities(transition_ids)

        try:
            if self.current_conflict_id is None:
                conflict_id = self.net.add_conflict_resolution_set(
                    transition_ids=transition_ids,
                    resolution_type=resolution_type,
                    probabilities=probabilities,
                    priorities=priorities,
                    name=name,
                )
                self.current_conflict_id = conflict_id

            else:
                self.net.update_conflict_resolution_set(
                    conflict_id=self.current_conflict_id,
                    transition_ids=transition_ids,
                    resolution_type=resolution_type,
                    probabilities=probabilities,
                    priorities=priorities,
                    name=name,
                )

        except ValueError as error:
            QMessageBox.warning(self, "Invalid conflict set", str(error))
            return

        self.changed = True
        self.refresh_conflict_list()

        conflict_ids = sorted(self.net.conflict_resolution_sets.keys())
        if self.current_conflict_id in conflict_ids:
            self.conflict_list.setCurrentRow(conflict_ids.index(self.current_conflict_id))

    def delete_selected_conflict_set(self):
        if self.current_conflict_id is None:
            return

        self.net.delete_conflict_resolution_set(self.current_conflict_id)
        self.changed = True

        self.refresh_conflict_list()
        self.clear_form()