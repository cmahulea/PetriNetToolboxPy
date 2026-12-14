"""Editing Boolean I/O and exporting Structured Text from an interpreted PN."""
from pathlib import Path
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QComboBox,QDialog,QDialogButtonBox,QFormLayout,QPlainTextEdit,
    QVBoxLayout,QLabel,QMessageBox,QFileDialog)
from interpreted import validate_io, BooleanExpression, normalize_functions, generate_st, InterpretedSimulator, ST_DIALECTS
from interpretedSimulationDialog import InterpretedSimulationDialog


class IODialog(QDialog):
    def __init__(self, net, parent=None):
        super().__init__(parent)
        self.net=net
        self.setWindowTitle('Boolean input and output variables')
        self.resize(550,360)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel('One IEC variable name per line. All variables are BOOL.'))
        form=QFormLayout()
        self.inputs=QPlainTextEdit('\n'.join(net.input_variables))
        self.outputs=QPlainTextEdit('\n'.join(net.output_variables))
        form.addRow('Inputs',self.inputs); form.addRow('Outputs',self.outputs)
        layout.addLayout(form)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.check); buttons.rejected.connect(self.reject); layout.addWidget(buttons)

    def values(self):
        return ([x.strip() for x in self.inputs.toPlainText().splitlines() if x.strip()],
                [x.strip() for x in self.outputs.toPlainText().splitlines() if x.strip()])

    def check(self):
        inputs,outputs=self.values()
        try:
            validate_io(inputs,outputs)
            for t in self.net.transitions.values(): BooleanExpression(t.guard or 'TRUE',inputs)
            for p in self.net.places.values(): normalize_functions(p.output_function,inputs,outputs)
        except (ValueError,RecursionError) as e:
            QMessageBox.warning(self,'Invalid I/O',str(e)+'\nUpdate existing guards/output functions before removing referenced variables.')
            return
        self.accept()


class InterpretationMenuController:
    def __init__(self, editor):
        self.editor=editor
        self.menu=editor.menuBar().addMenu('Interpretation')
        self.io=QAction('Input and output variables...',editor)
        self.io.triggered.connect(self.edit_io); self.menu.addAction(self.io)
        self.export=QAction('Generate Structured Text (ST)...',editor)
        self.export.triggered.connect(self.export_st); self.menu.addAction(self.export)
        self.simulate=QAction('Interactive simulation...',editor)
        self.simulate.triggered.connect(self.simulate_interpreted); self.menu.addAction(self.simulate)
        self.update_availability()

    def update_availability(self):
        self.menu.setEnabled(self.editor.net.is_interpreted() and self.editor.application_mode=='draw')

    def simulate_interpreted(self):
        try: simulator = InterpretedSimulator(self.editor.net)
        except (ValueError, RecursionError) as e:
            QMessageBox.warning(self.editor, 'Cannot simulate interpreted PN', str(e)); return
        dialog = InterpretedSimulationDialog(self.editor, simulator)
        try:
            dialog.exec()
        finally:
            dialog.cleanup()

    def edit_io(self):
        d=IODialog(self.editor.net,self.editor)
        if d.exec():
            self.editor.net.input_variables,self.editor.net.output_variables=d.values()
            self.editor.mark_dirty()

    def export_st(self):
        try: sources={dialect:generate_st(self.editor.net,dialect) for dialect in ST_DIALECTS}
        except (ValueError,RecursionError) as e:
            QMessageBox.warning(self.editor,'Cannot generate ST',str(e)); return
        d=QDialog(self.editor); d.setWindowTitle('Structured Text — PN_Controller'); d.resize(900,650)
        layout=QVBoxLayout(d)
        info=QLabel('Function block with the H19 cycle: tokens present at the start of the cycle are '
                    'reserved in fixed transition order; several transitions can fire per cycle; '
                    'outputs and P-invariant supervision (PN_Fallo) from the new marking.')
        info.setWordWrap(True); layout.addWidget(info)
        dialect_box=QComboBox(d)
        for dialect,label in ST_DIALECTS.items(): dialect_box.addItem(label,dialect)
        layout.addWidget(dialect_box)
        text=QPlainTextEdit(sources['tia']); text.setReadOnly(True); layout.addWidget(text)
        dialect_box.currentIndexChanged.connect(lambda *_: text.setPlainText(sources[dialect_box.currentData()]))
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        save=buttons.addButton('Save...',QDialogButtonBox.ButtonRole.ActionRole)
        def save_source():
            dialect=dialect_box.currentData(); source=sources[dialect]
            suffix='.scl' if dialect=='tia' else '.st'
            pattern='TIA Portal SCL source (*.scl)' if dialect=='tia' else 'Structured Text (*.st)'
            filename,_=QFileDialog.getSaveFileName(d,'Save Structured Text',str(Path(self.editor.current_file_name or 'PN_Controller').with_suffix(suffix)),pattern)
            if not filename: return
            if not filename.lower().endswith(suffix): filename+=suffix
            try: Path(filename).write_text(source,encoding='utf-8')
            except OSError as e: QMessageBox.critical(d,'Save error',str(e)); return
            self.editor.statusBar().showMessage('ST saved: '+filename)
        save.clicked.connect(save_source); buttons.rejected.connect(d.reject); layout.addWidget(buttons); d.exec()
