import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

import qdarkstyle

from .ui.main_window import MainWindow


def run() -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("Py Power BI")
    app.setStyleSheet(qdarkstyle.load_stylesheet_pyside6())

    window = MainWindow()
    window.show()
    return app.exec()
