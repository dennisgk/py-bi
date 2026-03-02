from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)


class AddDataDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Data")
        self.resize(460, 280)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        source_box = QWidget()
        source_layout = QVBoxLayout(source_box)
        source_layout.setContentsMargins(0, 0, 0, 0)
        source_layout.setSpacing(8)

        self.remote_radio = QRadioButton("Remote")
        self.local_radio = QRadioButton("Local")
        self.local_radio.setChecked(True)

        self.location_group = QButtonGroup(self)
        self.location_group.addButton(self.remote_radio)
        self.location_group.addButton(self.local_radio)
        self.location_group.buttonClicked.connect(self._update_source_options)

        location_row = QHBoxLayout()
        location_row.addWidget(self.remote_radio)
        location_row.addWidget(self.local_radio)
        location_row.addStretch()
        source_layout.addLayout(location_row)

        self.source_type_combo = QComboBox()
        source_layout.addWidget(self.source_type_combo)

        self.file_label = QLabel("No file selected")
        self.select_file_button = QPushButton("Select File")
        self.select_file_button.clicked.connect(self._select_file)

        file_row = QHBoxLayout()
        file_row.addWidget(self.select_file_button)
        file_row.addWidget(self.file_label, 1)
        source_layout.addLayout(file_row)

        self.stream_radio = QRadioButton("Stream")
        self.cache_radio = QRadioButton("Cache")
        self.stream_radio.setChecked(True)
        self.mode_group = QButtonGroup(self)
        self.mode_group.addButton(self.stream_radio)
        self.mode_group.addButton(self.cache_radio)

        mode_row = QHBoxLayout()
        mode_row.addWidget(self.stream_radio)
        mode_row.addWidget(self.cache_radio)
        mode_row.addStretch()
        source_layout.addLayout(mode_row)

        self.name_label = QLabel("")
        source_layout.addWidget(self.name_label)

        root.addWidget(source_box)
        root.addStretch()

        buttons_row = QHBoxLayout()
        buttons_row.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.import_button = QPushButton("Import")
        self.import_button.clicked.connect(self.accept)
        buttons_row.addWidget(cancel)
        buttons_row.addWidget(self.import_button)
        root.addLayout(buttons_row)

        self._selected_path: str | None = None
        self._update_source_options()

    def selection(self) -> dict[str, str]:
        return {
            "location_kind": "local" if self.local_radio.isChecked() else "remote",
            "source_type": self.source_type_combo.currentData() or "",
            "file_path": self._selected_path or "",
            "import_mode": "cache" if self.cache_radio.isChecked() else "stream",
            "datasource_name": Path(self._selected_path).stem if self._selected_path else "",
        }

    def accept(self) -> None:
        selection = self.selection()
        if selection["location_kind"] != "local" or selection["source_type"] != "hdf5" or not selection["file_path"]:
            return
        super().accept()

    def _update_source_options(self) -> None:
        self.source_type_combo.clear()
        if self.local_radio.isChecked():
            self.source_type_combo.addItem("HDF5", "hdf5")
            self.select_file_button.setEnabled(True)
            self.stream_radio.setEnabled(True)
            self.cache_radio.setEnabled(True)
        else:
            self.source_type_combo.addItem("No remote sources yet", "")
            self.select_file_button.setEnabled(False)
            self.stream_radio.setEnabled(False)
            self.cache_radio.setEnabled(False)
        self.import_button.setEnabled(self.local_radio.isChecked())

    def _select_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select HDF5 File",
            "",
            "HDF5 Files (*.h5 *.hdf5);;All Files (*.*)",
        )
        if not path:
            return
        self._selected_path = path
        self.file_label.setText(Path(path).name)
        self.name_label.setText(path)
