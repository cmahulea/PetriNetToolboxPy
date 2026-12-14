"""Interactive Boolean I/O simulator for interpreted Petri nets."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QPushButton, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget,
)


class InterpretedSimulationDialog(QDialog):
    """The editor is modal-locked; the live scene is a view of a separate marking.

    Automatic scans emulate the ST block, not real-time Petri net delays.
    Closing the dialog restores the editor's original marking display.
    """
    def __init__(self, editor, simulator):
        super().__init__(editor)
        self.editor = editor
        self.simulator = simulator
        self.setWindowTitle('Interpreted PN — interactive simulation')
        self.resize(540, 430)
        self.setModal(True)
        self.inputs = {}
        self.outputs = {}
        self.highlighted = []
        layout = QVBoxLayout(self)
        info = QLabel('Click an input to toggle its Boolean value. Outputs are read-only. '
                      'Each scan is one PLC cycle as in H19: tokens present at the start of the '
                      'cycle are reserved in transition order; several non-conflicting '
                      'transitions can fire in the same cycle, new tokens wait for the next one.')
        info.setWordWrap(True)
        layout.addWidget(info)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        content = QWidget(scroll)
        columns = QHBoxLayout(content)
        for title, names, editable in [('Inputs', simulator.input_names, True),
                                        ('Outputs (read-only)', simulator.output_names, False)]:
            group = QGroupBox(title, content)
            form = QFormLayout(group)
            if not names:
                form.addRow(QLabel('No variables defined.'))
            for name in names:
                if editable:
                    widget = QCheckBox('FALSE (0)', group)
                    widget.toggled.connect(lambda checked, n=name: self.input_changed(n, checked))
                    self.inputs[name] = widget
                else:
                    widget = QLabel('FALSE (0)', group)
                    self.outputs[name] = widget
                form.addRow(name, widget)
            columns.addWidget(group, 1, Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        controls = QHBoxLayout()
        self.auto = QCheckBox('Automatic scans', self)
        self.auto.setChecked(True)
        self.interval = QSpinBox(self)
        self.interval.setRange(50, 10000)
        self.interval.setValue(500)
        self.interval.setSingleStep(100)
        self.interval.setSuffix(' ms')
        self.interval.setToolTip('Wall-clock interval between PLC scans; not simulated time.')
        controls.addWidget(self.auto)
        controls.addWidget(self.interval)
        layout.addLayout(controls)
        buttons_row = QHBoxLayout()
        self.step = QPushButton('Step (one scan)', self)
        self.reset = QPushButton('Reset', self)
        buttons_row.addWidget(self.step)
        buttons_row.addWidget(self.reset)
        layout.addLayout(buttons_row)
        self.status = QLabel(self)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.scan)
        self.auto.toggled.connect(self.update_timer)
        self.interval.valueChanged.connect(self.update_timer)
        self.step.clicked.connect(self.scan)
        self.reset.clicked.connect(self.reset_simulation)
        self.finished.connect(self.cleanup)
        self.refresh()
        self.update_timer()

    def update_timer(self, *_):
        self.timer.stop()
        self.step.setEnabled(not self.auto.isChecked())
        self.interval.setEnabled(self.auto.isChecked())
        if self.auto.isChecked():
            self.timer.start(self.interval.value())

    def input_changed(self, name, checked):
        self.simulator.set_input(name, checked)
        self.inputs[name].setText('TRUE (1)' if checked else 'FALSE (0)')
        if self.auto.isChecked():
            self.scan()
            self.timer.start(self.interval.value())
        else:
            self.refresh()

    def scan(self):
        self.simulator.scan()
        self.refresh()

    def reset_simulation(self):
        self.auto.setChecked(False)
        self.simulator.reset()
        for widget in self.inputs.values():
            previous = widget.blockSignals(True)
            widget.setChecked(False)
            widget.setText('FALSE (0)')
            widget.blockSignals(previous)
        self.refresh()

    def refresh(self):
        sim = self.simulator
        for name, value in sim.outputs().items():
            label = self.outputs[name]
            label.setText('TRUE (1)' if value else 'FALSE (0)')
            label.setStyleSheet('background: #d6efda; color: #155724; padding: 3px;' if value
                                else 'background: #e7e7e7; color: #333333; padding: 3px;')
        for place, marking in zip(sim.place_ids, sim.marking):
            item = self.editor.scene.place_items.get(place)
            if item is not None:
                item.set_tokens(marking)
        for item in self.highlighted:
            item.set_highlighted(False)
        self.highlighted = [item for item in (self.editor.scene.transition_items.get(t)
                                              for t in sim.last_fired) if item is not None]
        for item in self.highlighted:
            item.set_highlighted(True)
        last = ', '.join(f'{t} ({self.editor.net.transitions[t].name})'
                         for t in sim.last_fired) or 'None'
        self.status.setText(f'Scans: {sim.scan_count} | Firings: {sum(sim.firing_counts.values())}\n'
                            f'Last scan: {last}')

    def cleanup(self, *_):
        self.timer.stop()
        for item in self.highlighted:
            item.set_highlighted(False)
        self.highlighted = []
        self.editor.scene.update_tokens_from_net()
