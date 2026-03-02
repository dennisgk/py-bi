from __future__ import annotations

from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)


class ImportModeDialog(QDialog):
    def __init__(self, custom_code: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import Strategy")
        self.resize(720, 420)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        self.generate_radio = QRadioButton("Generate Import Code")
        self.custom_radio = QRadioButton("Custom Import Code")
        self.generate_radio.setChecked(True)

        group = QButtonGroup(self)
        group.addButton(self.generate_radio)
        group.addButton(self.custom_radio)
        group.buttonClicked.connect(self._update_editor_enabled)

        radio_row = QHBoxLayout()
        radio_row.addWidget(self.generate_radio)
        radio_row.addWidget(self.custom_radio)
        radio_row.addStretch()
        root.addLayout(radio_row)

        self.description = QLabel()
        self.description.setWordWrap(True)
        root.addWidget(self.description)

        self.editor = QPlainTextEdit()
        self.editor.setPlainText(custom_code)
        root.addWidget(self.editor, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Continue")
        ok.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        root.addLayout(buttons)

        self._update_editor_enabled()

    def use_custom_code(self) -> bool:
        return self.custom_radio.isChecked()

    def custom_code(self) -> str:
        return self.editor.toPlainText()

    def _update_editor_enabled(self) -> None:
        custom_mode = self.custom_radio.isChecked()
        self.editor.setReadOnly(not custom_mode)
        self.editor.setVisible(custom_mode)
        if custom_mode:
            self.description.setText("Custom import script starts empty and currently returns no tables.")
        else:
            self.description.setText("Generate import code algorithmically from the HDF5 layout.")
