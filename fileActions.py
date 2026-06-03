# fileActions.py

from PySide6.QtGui import QAction


class FileMenuController:
    """
    Controller for the File menu.
    """

    def __init__(self, editor_window):
        self.editor_window = editor_window

        self.file_menu = self.editor_window.menuBar().addMenu("File")

        self.action_new_file = QAction("New File", self.editor_window)
        self.action_open = QAction("Open...", self.editor_window)
        self.action_save = QAction("Save", self.editor_window)
        self.action_save_as = QAction("Save As...", self.editor_window)

        self.action_new_file.triggered.connect(self.editor_window.create_new_file)
        self.action_open.triggered.connect(self.editor_window.open_file)
        self.action_save.triggered.connect(self.editor_window.save_file)
        self.action_save_as.triggered.connect(self.editor_window.save_file_as)

        self.file_menu.addAction(self.action_new_file)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.action_open)
        self.file_menu.addAction(self.action_save)
        self.file_menu.addAction(self.action_save_as)