# analysisMenu.py

import os
import platform
import subprocess
from pathlib import Path

from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QDialogButtonBox,
)

from semiflows import semiflow_report

from reachabilityAnalysis import (
    ReachabilityAnalyzer,
    analyze_liveness_and_reversibility,
    reachability_properties_text,
    save_marking_list_txt,
    save_reachability_graph_pdf,
    save_reachability_properties_txt,
    save_scc_graph_pdf,
)


def open_file_with_default_viewer(file_path: str):
    """
    Opens a file with the default application of the operating system.
    """
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    system = platform.system()

    if system == "Windows":
        os.startfile(str(path))  # noqa: S606

    elif system == "Darwin":
        subprocess.run(["open", str(path)], check=False)

    else:
        subprocess.run(["xdg-open", str(path)], check=False)


class TextReportDialog(QDialog):
    """Simple read-only text report window."""

    def __init__(self, title: str, text: str, parent=None):
        super().__init__(parent)

        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(800, 600)

        layout = QVBoxLayout(self)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlainText(text)
        self.text_edit.setReadOnly(True)

        layout.addWidget(self.text_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)

        layout.addWidget(buttons)


class AnalysisMenuController:
    """
    Controller for the Analysis menu.
    """

    def __init__(self, editor_window):
        self.editor_window = editor_window

        self.analysis_menu = self.editor_window.menuBar().addMenu("Analysis")

        self.action_reachability_graph = QAction(
            "Reachability graph",
            self.editor_window,
        )
        self.action_reachability_graph.triggered.connect(
            self.compute_reachability_graph
        )

        self.action_view_graph_pdf = QAction(
            "View reachability graph",
            self.editor_window,
        )
        self.action_view_graph_pdf.setEnabled(False)
        self.action_view_graph_pdf.setVisible(False)
        self.action_view_graph_pdf.triggered.connect(
            self.view_reachability_graph
        )

        self.action_view_markings = QAction(
            "View reachability markings",
            self.editor_window,
        )
        self.action_view_markings.setEnabled(False)
        self.action_view_markings.setVisible(False)
        self.action_view_markings.triggered.connect(
            self.view_reachability_markings
        )

        self.action_rg_properties = QAction(
            "Liveness and reversibility (SCCs)",
            self.editor_window,
        )
        self.action_rg_properties.setEnabled(False)
        self.action_rg_properties.setVisible(False)
        self.action_rg_properties.triggered.connect(
            self.analyze_reachability_properties
        )

        self.action_view_scc_graph = QAction(
            "View strongly connected components",
            self.editor_window,
        )
        self.action_view_scc_graph.setEnabled(False)
        self.action_view_scc_graph.setVisible(False)
        self.action_view_scc_graph.triggered.connect(
            self.view_scc_graph
        )

        self.action_p_semiflows = QAction("P-semiflows", self.editor_window)
        self.action_t_semiflows = QAction("T-semiflows", self.editor_window)
        self.action_p_semiflows.triggered.connect(lambda: self.show_semiflows("P"))
        self.action_t_semiflows.triggered.connect(lambda: self.show_semiflows("T"))
        self.analysis_menu.addAction(self.action_p_semiflows)
        self.analysis_menu.addAction(self.action_t_semiflows)
        self.analysis_menu.addSeparator()
        self.analysis_menu.addAction(self.action_reachability_graph)
        self.analysis_menu.addSeparator()
        self.analysis_menu.addAction(self.action_view_graph_pdf)
        self.analysis_menu.addAction(self.action_view_markings)
        self.analysis_menu.addSeparator()
        self.analysis_menu.addAction(self.action_rg_properties)
        self.analysis_menu.addAction(self.action_view_scc_graph)

        self.last_reachability_result = None
        self.last_scc_properties = None
        self.last_scc_pdf_path = None
        self.last_properties_txt_path = None

        self._application_analysis_enabled = True
        self.update_availability()

    def set_enabled(self, enabled: bool):
        """Structural analysis in draw mode; RG only for Untimed PN."""
        self._application_analysis_enabled = bool(enabled)
        self.update_availability()

    def update_availability(self):
        """Synchronize Analysis-menu availability with the net type."""
        application_enabled = getattr(
            self,
            "_application_analysis_enabled",
            True,
        )
        untimed = self.editor_window.net.is_untimed()

        available = application_enabled and untimed
        self.analysis_menu.setEnabled(application_enabled)
        self.action_p_semiflows.setEnabled(application_enabled)
        self.action_t_semiflows.setEnabled(application_enabled)
        self.action_reachability_graph.setEnabled(available)

        if untimed:
            self.action_reachability_graph.setToolTip(
                "Build the reachability graph of the Untimed PN."
            )
        else:
            self.action_reachability_graph.setToolTip(
                "Reachability graph is available only for Untimed PN. "
                "Timed nets require a state class graph; interpreted nets require input semantics (not implemented)."
            )

    def show_semiflows(self, kind):
        try:
            report = semiflow_report(self.editor_window.net, kind)
        except (ValueError, RuntimeError) as error:
            QMessageBox.warning(self.editor_window, "Semiflow analysis", str(error))
            return
        dialog = TextReportDialog(f"{kind}-semiflows", report, self.editor_window)
        buttons = dialog.findChild(QDialogButtonBox)
        save = buttons.addButton("Save report...", QDialogButtonBox.ButtonRole.ActionRole)
        def save_report():
            filename, _ = QFileDialog.getSaveFileName(dialog, "Save semiflows", f"{kind}_semiflows.txt", "Text files (*.txt)")
            if filename:
                if not filename.lower().endswith(".txt"):
                    filename += ".txt"
                try:
                    Path(filename).write_text(report, encoding="utf-8")
                except OSError as error:
                    QMessageBox.warning(dialog, "Save error", str(error))
        save.clicked.connect(save_report)
        dialog.exec()

    def invalidate_reachability_results(self):
        """
        Called whenever the model changes.

        Previously generated reachability graph and marking list may no longer
        correspond to the current model, so the view actions are hidden again.
        """
        self.editor_window.last_reachability_pdf_path = None
        self.editor_window.last_reachability_markings_path = None

        self.action_view_graph_pdf.setEnabled(False)
        self.action_view_graph_pdf.setVisible(False)

        self.action_view_markings.setEnabled(False)
        self.action_view_markings.setVisible(False)

        self.last_reachability_result = None
        self.last_scc_properties = None
        self.last_scc_pdf_path = None
        self.last_properties_txt_path = None

        self.action_rg_properties.setEnabled(False)
        self.action_rg_properties.setVisible(False)
        self.action_view_scc_graph.setEnabled(False)
        self.action_view_scc_graph.setVisible(False)

    # ------------------------------------------------------------
    # Reachability graph
    # ------------------------------------------------------------

    def compute_reachability_graph(self):
        # Safety guard in addition to disabling the menu/action.  A classical
        # reachability graph contains markings only and is valid here only for
        # an Untimed PN.  Timed models need a state-class graph instead.
        if not self.editor_window.net.is_untimed():
            QMessageBox.information(
                self.editor_window,
                "Analysis not available",
                (
                    "Reachability graph can be generated only for an Untimed PN.\n\n"
                    "T-timed PN, T-time PN and P-timed PN require a state "
                    "class graph, which is not implemented yet."
                ),
            )
            return

        default_pdf_path = self.default_reachability_pdf_path()

        pdf_path, _ = QFileDialog.getSaveFileName(
            self.editor_window,
            "Save reachability graph",
            default_pdf_path,
            "PDF files (*.pdf);;All files (*)",
        )

        if not pdf_path:
            return

        if not pdf_path.lower().endswith(".pdf"):
            pdf_path += ".pdf"

        txt_path = self.markings_txt_path_from_pdf_path(pdf_path)

        analyzer = ReachabilityAnalyzer(self.editor_window.net)

        result = analyzer.compute(
            max_markings_before_question=10000,
            ask_continue_callback=self.ask_continue_after_10000_markings,
        )

        if result.unbounded:
            QMessageBox.warning(
                self.editor_window,
                "Unbounded Petri net",
                (
                    "The Petri net is not bounded.\n\n"
                    "A newly generated marking strictly covers an ancestor on a firing path.\n"
                    "Therefore, the number of reachable markings is infinite and "
                    "the reachability graph generation has been stopped."
                ),
            )
            return

        try:
            save_reachability_graph_pdf(result, pdf_path)
            save_marking_list_txt(
                result,
                txt_path,
                self.editor_window.current_file_name,
            )
        except Exception as error:
            QMessageBox.critical(
                self.editor_window,
                "Reachability graph error",
                str(error),
            )
            return

        self.editor_window.last_reachability_pdf_path = pdf_path
        self.editor_window.last_reachability_markings_path = txt_path
        self.last_reachability_result = result
        self.last_scc_properties = None
        self.last_scc_pdf_path = None
        self.last_properties_txt_path = None

        self.action_view_graph_pdf.setEnabled(True)
        self.action_view_graph_pdf.setVisible(True)

        self.action_view_markings.setEnabled(True)
        self.action_view_markings.setVisible(True)

        complete_rg = result.completed and not result.stopped_by_user
        self.action_rg_properties.setEnabled(complete_rg)
        self.action_rg_properties.setVisible(complete_rg)
        self.action_view_scc_graph.setEnabled(False)
        self.action_view_scc_graph.setVisible(False)

        if result.stopped_by_user:
            QMessageBox.information(
                self.editor_window,
                "Partial reachability graph generated",
                (
                    "The reachability graph generation was stopped by the user.\n\n"
                    f"Partial PDF saved as:\n{pdf_path}\n\n"
                    f"Marking list saved as:\n{txt_path}"
                ),
            )
        else:
            QMessageBox.information(
                self.editor_window,
                "Reachability graph generated",
                (
                    "The reachability graph has been generated successfully.\n\n"
                    f"PDF saved as:\n{pdf_path}\n\n"
                    f"Marking list saved as:\n{txt_path}"
                ),
            )

    def ask_continue_after_10000_markings(self, number_of_markings: int) -> bool:
        answer = QMessageBox.question(
            self.editor_window,
            "Large reachability graph",
            (
                f"The reachability graph already contains {number_of_markings} markings.\n\n"
                "Do you want to continue the generation?"
            ),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        return answer == QMessageBox.StandardButton.Yes

    # ------------------------------------------------------------
    # Liveness, reversibility and strongly connected components
    # ------------------------------------------------------------

    def analyze_reachability_properties(self):
        result = self.last_reachability_result

        if result is None:
            QMessageBox.warning(
                self.editor_window,
                "No reachability graph available",
                "Generate a complete reachability graph first.",
            )
            return

        if result.stopped_by_user or not result.completed or result.unbounded:
            QMessageBox.warning(
                self.editor_window,
                "Complete reachability graph required",
                (
                    "Liveness and reversibility can be checked only from a "
                    "complete finite reachability graph."
                ),
            )
            return

        try:
            properties = analyze_liveness_and_reversibility(result)
        except Exception as error:
            QMessageBox.critical(
                self.editor_window,
                "Reachability-property analysis error",
                str(error),
            )
            return

        scc_pdf_path = self.scc_pdf_path_from_reachability_path(
            self.editor_window.last_reachability_pdf_path
        )
        properties_txt_path = self.properties_txt_path_from_reachability_path(
            self.editor_window.last_reachability_pdf_path
        )

        try:
            save_scc_graph_pdf(result, properties, scc_pdf_path)
            save_reachability_properties_txt(
                result,
                properties,
                properties_txt_path,
                self.editor_window.current_file_name,
            )
        except Exception as error:
            QMessageBox.critical(
                self.editor_window,
                "SCC graph error",
                str(error),
            )
            return

        self.last_scc_properties = properties
        self.last_scc_pdf_path = scc_pdf_path
        self.last_properties_txt_path = properties_txt_path

        self.action_view_scc_graph.setEnabled(True)
        self.action_view_scc_graph.setVisible(True)

        text = reachability_properties_text(
            result,
            properties,
            self.editor_window.current_file_name,
        )
        text += (
            "\n\nSCC graph PDF:\n"
            + scc_pdf_path
            + "\n\nProperty report:\n"
            + properties_txt_path
        )

        dialog = TextReportDialog(
            "Liveness and reversibility",
            text,
            self.editor_window,
        )
        dialog.exec()

    def view_scc_graph(self):
        pdf_path = self.last_scc_pdf_path

        if pdf_path is None or not Path(pdf_path).exists():
            QMessageBox.warning(
                self.editor_window,
                "No SCC graph available",
                (
                    "Analyze liveness and reversibility first to generate the "
                    "strongly connected component graph."
                ),
            )
            self.action_view_scc_graph.setEnabled(False)
            self.action_view_scc_graph.setVisible(False)
            return

        try:
            open_file_with_default_viewer(pdf_path)
        except Exception as error:
            QMessageBox.critical(
                self.editor_window,
                "Open SCC PDF error",
                str(error),
            )

    # ------------------------------------------------------------
    # View generated files
    # ------------------------------------------------------------

    def view_reachability_graph(self):
        pdf_path = getattr(
            self.editor_window,
            "last_reachability_pdf_path",
            None,
        )

        if pdf_path is None or not Path(pdf_path).exists():
            QMessageBox.warning(
                self.editor_window,
                "No reachability graph available",
                "No reachability graph PDF has been generated yet.",
            )
            self.invalidate_reachability_results()
            return

        try:
            open_file_with_default_viewer(pdf_path)
        except Exception as error:
            QMessageBox.critical(
                self.editor_window,
                "Open PDF error",
                str(error),
            )

    def view_reachability_markings(self):
        txt_path = getattr(
            self.editor_window,
            "last_reachability_markings_path",
            None,
        )

        if txt_path is None or not Path(txt_path).exists():
            QMessageBox.warning(
                self.editor_window,
                "No marking list available",
                "No reachability marking list has been generated yet.",
            )
            self.invalidate_reachability_results()
            return

        with open(txt_path, "r", encoding="utf-8") as file:
            text = file.read()

        dialog = TextReportDialog(
            "Reachability graph markings",
            text,
            self.editor_window,
        )
        dialog.exec()

    # ------------------------------------------------------------
    # Paths
    # ------------------------------------------------------------

    def default_reachability_pdf_path(self) -> str:
        if self.editor_window.current_file_path is not None:
            current_path = Path(self.editor_window.current_file_path)
            return str(
                current_path.with_name(
                    current_path.stem + "_reachability.pdf"
                )
            )

        return "newPN_reachability.pdf"

    @staticmethod
    def markings_txt_path_from_pdf_path(pdf_path: str) -> str:
        path = Path(pdf_path)
        return str(path.with_name(path.stem + "_markings.txt"))

    @staticmethod
    def scc_pdf_path_from_reachability_path(pdf_path: str) -> str:
        path = Path(pdf_path)
        return str(path.with_name(path.stem + "_SCC.pdf"))

    @staticmethod
    def properties_txt_path_from_reachability_path(pdf_path: str) -> str:
        path = Path(pdf_path)
        return str(path.with_name(path.stem + "_properties.txt"))