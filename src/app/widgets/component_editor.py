from __future__ import annotations

import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSpinBox,
    QDoubleSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .data_source_tree import DataSourceTree


class ColumnDropBox(QLineEdit):
    binding_changed = Signal(dict)

    def __init__(self):
        super().__init__()
        self._binding: dict | None = None
        self.setAcceptDrops(True)
        self.setReadOnly(True)
        self.setPlaceholderText("Drag a column here")

    def set_binding(self, binding: dict | None) -> None:
        self._binding = binding
        if binding:
            self.setText(f"{binding['table_key']} / {binding['column']}")
        else:
            self.clear()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(DataSourceTree.column_mime_type):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasFormat(DataSourceTree.column_mime_type):
            payload = json.loads(bytes(event.mimeData().data(DataSourceTree.column_mime_type)).decode("utf-8"))
            self.set_binding(payload)
            self.binding_changed.emit(payload)
            event.acceptProposedAction()
            return
        super().dropEvent(event)


class ColumnListDropBox(QListWidget):
    bindings_changed = Signal(list)

    def __init__(self):
        super().__init__()
        self._bindings: list[dict] = []
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragDropMode(QListWidget.DragDropMode.DropOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setDropIndicatorShown(True)
        self.setMinimumHeight(96)
        self.setAlternatingRowColors(True)
        self._empty_text = "Drag Y columns here"

    def set_bindings(self, bindings: list[dict]) -> None:
        self._bindings = list(bindings or [])
        self.clear()
        for binding in self._bindings:
            self.addItem(QListWidgetItem(f"{binding['table_key']} / {binding['column']}"))
        self.viewport().update()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(DataSourceTree.column_mime_type):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(DataSourceTree.column_mime_type):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasFormat(DataSourceTree.column_mime_type):
            payload = json.loads(bytes(event.mimeData().data(DataSourceTree.column_mime_type)).decode("utf-8"))
            self._bindings.append(payload)
            self.addItem(QListWidgetItem(f"{payload['table_key']} / {payload['column']}"))
            self.bindings_changed.emit(list(self._bindings))
            self.viewport().update()
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.count() != 0:
            return
        painter = QPainter(self.viewport())
        painter.setPen(QColor("#64748b"))
        painter.drawText(self.viewport().rect().adjusted(8, 8, -8, -8), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, self._empty_text)
        painter.end()


class ComponentEditor(QFrame):
    cols_changed = Signal(int)
    rows_changed = Signal(int)
    prop_changed = Signal(str, object)

    def __init__(self):
        super().__init__()
        self._item = None
        self._prop_widgets: dict[str, QWidget] = {}
        self._current_tab_name = "Component"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("componentEditorTabs")
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs)
        self.tabs.addTab(self._build_empty_tab(), "Component")

    def set_component(self, item) -> None:
        self._item = item
        self._rebuild()

    def _rebuild(self) -> None:
        if self.tabs.count():
            self._current_tab_name = self.tabs.tabText(self.tabs.currentIndex())
        while self.tabs.count():
            widget = self.tabs.widget(0)
            self.tabs.removeTab(0)
            if widget is not None:
                widget.deleteLater()
        self._prop_widgets.clear()

        if self._item is None:
            self.tabs.addTab(self._build_empty_tab(), "Component")
            return

        data = self._item.component_data()
        self.tabs.addTab(self._build_component_tab(data), "Component")
        for tab in data.get("editor_tabs", []):
            self.tabs.addTab(self._build_plugin_tab(tab, data["props"]), tab.get("name", "Settings"))
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == self._current_tab_name:
                self.tabs.setCurrentIndex(index)
                break

    def _build_empty_tab(self) -> QWidget:
        label = QLabel("Select a single visualization to edit its component settings.")
        label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        label.setWordWrap(True)
        return self._scroll_host(label)

    def _build_component_tab(self, data: dict) -> QWidget:
        host = QWidget()
        form = QFormLayout(host)
        form.setContentsMargins(12, 12, 12, 12)
        form.setSpacing(8)

        name_edit = QLineEdit(data["name"])
        name_edit.editingFinished.connect(lambda: self.prop_changed.emit("name", name_edit.text()))
        form.addRow("Component Name", name_edit)
        form.addRow("Component Type", QLabel(data["plugin_name"]))

        cols_spin = QSpinBox()
        cols_spin.setRange(data["min_cols"], 999)
        cols_spin.setValue(data["cols"])
        cols_spin.valueChanged.connect(self.cols_changed.emit)
        form.addRow("Width", cols_spin)

        rows_spin = QSpinBox()
        rows_spin.setRange(data["min_rows"], 999)
        rows_spin.setValue(data["rows"])
        rows_spin.valueChanged.connect(self.rows_changed.emit)
        form.addRow("Height", rows_spin)
        return self._scroll_host(host)

    def _build_plugin_tab(self, definition: dict, props: dict) -> QWidget:
        host = QWidget()
        form = QFormLayout(host)
        form.setContentsMargins(12, 12, 12, 12)
        form.setSpacing(8)
        for field in definition.get("fields", []):
            key = field["key"]
            widget = self._make_widget_for_field(field, props.get(key))
            self._prop_widgets[key] = widget
            form.addRow(field.get("label", key), widget)
        return self._scroll_host(host)

    def _make_widget_for_field(self, field: dict, value):
        field_type = field.get("type", "str")
        key = field["key"]
        if field_type == "bool":
            widget = QCheckBox()
            widget.setChecked(bool(value))
            widget.toggled.connect(lambda checked, prop_key=key: self.prop_changed.emit(prop_key, checked))
            return widget
        if field_type == "int":
            widget = QSpinBox()
            widget.setRange(field.get("min", -999999), field.get("max", 999999))
            widget.setValue(int(value or field.get("default", 0)))
            widget.valueChanged.connect(lambda changed, prop_key=key: self.prop_changed.emit(prop_key, changed))
            return widget
        if field_type == "float":
            widget = QDoubleSpinBox()
            widget.setDecimals(3)
            widget.setRange(field.get("min", -999999.0), field.get("max", 999999.0))
            widget.setValue(float(value if value is not None else field.get("default", 0.0)))
            widget.valueChanged.connect(lambda changed, prop_key=key: self.prop_changed.emit(prop_key, changed))
            return widget
        if field_type == "column":
            widget = ColumnDropBox()
            widget.set_binding(value)
            widget.binding_changed.connect(lambda payload, prop_key=key: self.prop_changed.emit(prop_key, payload))
            return widget
        if field_type == "column_list":
            widget = ColumnListDropBox()
            widget.set_bindings(value or [])
            widget.bindings_changed.connect(lambda payload, prop_key=key: self.prop_changed.emit(prop_key, payload))
            return widget

        widget = QLineEdit("" if value is None else str(value))
        widget.editingFinished.connect(lambda prop_key=key, source=widget: self.prop_changed.emit(prop_key, source.text()))
        return widget

    def _scroll_host(self, widget: QWidget) -> QWidget:
        scroll = QScrollArea()
        scroll.setObjectName("componentFormScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(widget)
        return scroll
