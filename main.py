# main.py

import sys

from PySide6.QtWidgets import QApplication

from gui import PetriNetEditor


def main():
    app = QApplication(sys.argv)

    window = PetriNetEditor()
    window.resize(1000, 700)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()