from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QSortFilterProxyModel
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QStackedWidget,
    QTableView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..services.hdf5_import_service import load_table_rows_chunk, materialize_table, table_columns
from ..state.project_state import ProjectState
from ..widgets.data_source_tree import DataSourceTree
from ..widgets.monaco_editor import MonacoEditor


class PythonCodeView(MonacoEditor):
    def __init__(self):
        super().__init__()
        self._initialized = False
        self._pending_text = ""
        self._read_only = True
        self.initialized.connect(self._handle_initialized)
        self.setLanguage("python")
        self.setTheme("vs-dark")

    def setPlainText(self, text: str) -> None:
        self._pending_text = text
        if self._initialized:
            self.setText(text)

    def toPlainText(self) -> str:
        return self.text()

    def setReadOnly(self, read_only: bool) -> None:
        self._read_only = read_only
        if self._initialized:
            self._apply_editor_options()

    def _handle_initialized(self) -> None:
        self._initialized = True
        self.setLanguage("python")
        self.setTheme("vs-dark")
        self.setText(self._pending_text)
        self._apply_editor_options()

    def _apply_editor_options(self) -> None:
        read_only = "true" if self._read_only else "false"
        self.page().runJavaScript(
            "\n".join(
                [
                    "if (typeof editor !== 'undefined' && editor) {",
                    "  editor.updateOptions({",
                    f"    readOnly: {read_only},",
                    "    minimap: { enabled: false },",
                    "    fontFamily: 'Cascadia Code, Consolas, monospace',",
                    "    fontSize: 13,",
                    "    lineNumbers: 'on',",
                    "    renderLineHighlight: 'line',",
                    "    scrollBeyondLastLine: false,",
                    "    wordWrap: 'off',",
                    "    tabSize: 4,",
                    "    insertSpaces: true",
                    "  });",
                    "}",
                ]
            )
        )


class CodeEditorPane(QWidget):
    def __init__(self, project_state: ProjectState):
        super().__init__()
        self.project_state = project_state
        self._datasource = None
        self._original_code = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(6)

        self.title_label = QLabel("Import Code")
        self.edit_button = QPushButton("Edit")
        self.save_button = QPushButton("Save")
        self.cancel_button = QPushButton("Cancel")
        self.save_button.hide()
        self.cancel_button.hide()
        self.edit_button.clicked.connect(self._begin_edit)
        self.save_button.clicked.connect(self._save)
        self.cancel_button.clicked.connect(self._cancel)

        toolbar.addWidget(self.title_label)
        toolbar.addStretch()
        toolbar.addWidget(self.edit_button)
        toolbar.addWidget(self.save_button)
        toolbar.addWidget(self.cancel_button)

        self.editor = PythonCodeView()

        root.addLayout(toolbar)
        root.addWidget(self.editor, 1)

    def set_datasource(self, datasource) -> None:
        self._datasource = datasource
        self._original_code = datasource.import_code
        self.editor.setPlainText(datasource.import_code)
        self.editor.setReadOnly(True)
        self.edit_button.show()
        self.save_button.hide()
        self.cancel_button.hide()

    def _begin_edit(self) -> None:
        if self._datasource is None:
            return
        self.editor.setReadOnly(False)
        self.edit_button.hide()
        self.save_button.show()
        self.cancel_button.show()
        self.editor.setFocus()

    def _save(self) -> None:
        if self._datasource is None:
            return
        self._datasource.import_code = self.editor.toPlainText()
        self._original_code = self._datasource.import_code
        self.project_state.replace_datasource(self._datasource)
        self.editor.setReadOnly(True)
        self.edit_button.show()
        self.save_button.hide()
        self.cancel_button.hide()

    def _cancel(self) -> None:
        self.editor.setPlainText(self._original_code)
        self.editor.setReadOnly(True)
        self.edit_button.show()
        self.save_button.hide()
        self.cancel_button.hide()


class TableModel(QAbstractTableModel):
    def __init__(self, columns: list[str], rows: list[list[Any]]):
        super().__init__()
        self.columns = columns
        self.rows = rows

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            value = self.rows[index.row()][index.column()]
            return "" if value is None else str(value)
        return None


class StreamTableModel(QAbstractTableModel):
    chunk_size = 512

    def __init__(self, datasource, table_key: str):
        super().__init__()
        self.datasource = datasource
        self.table_key = table_key
        self.columns = table_columns(datasource, table_key)
        self.rows: list[list[Any]] = []
        self.total_rows = 0
        self._load_more(0, self.chunk_size)

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            value = self.rows[index.row()][index.column()]
            return "" if value is None else str(value)
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self.columns[section]
        return str(section + 1)

    def canFetchMore(self, parent=QModelIndex()) -> bool:
        return not parent.isValid() and len(self.rows) < self.total_rows

    def fetchMore(self, parent=QModelIndex()) -> None:
        if parent.isValid():
            return
        self._load_more(len(self.rows), self.chunk_size)

    def _load_more(self, offset: int, limit: int) -> None:
        columns, chunk, total_rows = load_table_rows_chunk(self.datasource, self.table_key, offset, limit)
        self.columns = columns
        self.total_rows = total_rows
        if not chunk:
            return
        start = len(self.rows)
        end = start + len(chunk) - 1
        self.beginInsertRows(QModelIndex(), start, end)
        self.rows.extend(chunk)
        self.endInsertRows()

    def headerData(self, section: int, orientation: Qt.Orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self.columns[section]
        return str(section + 1)


class MultiColumnFilterProxy(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.filters: dict[int, str] = {}
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def set_column_filter(self, column: int, text: str) -> None:
        self.filters[column] = text.strip().lower()
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if model is None:
            return True
        for column, filter_text in self.filters.items():
            if not filter_text:
                continue
            value = model.index(source_row, column, source_parent).data()
            if filter_text not in str(value).lower():
                return False
        return True


class FilterableTableView(QWidget):
    def __init__(self):
        super().__init__()
        self._model: TableModel | None = None
        self._proxy = MultiColumnFilterProxy()
        self._filters_layout = QHBoxLayout()
        self._filters_layout.setContentsMargins(0, 0, 0, 0)
        self._filters_layout.setSpacing(4)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        filters = QWidget()
        filters.setLayout(self._filters_layout)

        self.table = QTableView()
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)

        root.addWidget(filters)
        root.addWidget(self.table, 1)

    def set_table(self, columns: list[str], rows: list[list[Any]]) -> None:
        self._model = TableModel(columns, rows)
        self._proxy = MultiColumnFilterProxy()
        self._proxy.setSourceModel(self._model)
        self.table.setModel(self._proxy)
        self._rebuild_filters(columns)
        self.table.resizeColumnsToContents()
        self.table.setSortingEnabled(True)

    def set_streaming_table(self, datasource, table_key: str) -> None:
        self._model = StreamTableModel(datasource, table_key)
        self._proxy = MultiColumnFilterProxy()
        self._proxy.setSourceModel(self._model)
        self.table.setModel(self._proxy)
        self._rebuild_filters(self._model.columns)
        self.table.resizeColumnsToContents()
        self.table.setSortingEnabled(False)

    def _rebuild_filters(self, columns: list[str]) -> None:
        while self._filters_layout.count():
            item = self._filters_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        for column, label in enumerate(columns):
            edit = QLineEdit()
            edit.setPlaceholderText(f"Filter {label}")
            edit.textChanged.connect(lambda text, idx=column: self._proxy.set_column_filter(idx, text))
            self._filters_layout.addWidget(edit)


@dataclass(slots=True)
class FolderChild:
    name: str
    kind: str
    size_label: str


class FolderView(QListWidget):
    def set_children(self, children: list[FolderChild]) -> None:
        self.clear()
        for child in children:
            item = QListWidgetItem(f"{child.name}    {child.kind}    {child.size_label}")
            self.addItem(item)


class TablePage(QWidget):
    def __init__(self, project_state: ProjectState):
        super().__init__()
        self.project_state = project_state
        self._current_selection: dict[str, Any] = {}

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("tablePageSplitter")
        self.splitter.setChildrenCollapsible(False)

        self.main_stack = QStackedWidget()
        self.empty_view = QLabel("No data source selected.")
        self.empty_view.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.code_view = CodeEditorPane(project_state)
        self.folder_view = FolderView()
        self.table_view = FilterableTableView()

        self.main_stack.addWidget(self.empty_view)
        self.main_stack.addWidget(self.code_view)
        self.main_stack.addWidget(self.folder_view)
        self.main_stack.addWidget(self.table_view)

        self.tree = DataSourceTree(project_state)
        self.tree.selection_changed.connect(self._handle_tree_selection)

        self.splitter.addWidget(self.main_stack)
        self.splitter.addWidget(self.tree)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes(project_state.project.workspace.table_splitter_sizes)
        self.splitter.splitterMoved.connect(self._remember_sizes)

        root.addWidget(self.splitter, 1)
        self.project_state.datasources_changed.connect(self._refresh_current_view)
        self.apply_workspace_state()

    def activate_datasource(self, datasource_id: str) -> None:
        self.tree.select_path(datasource_id, [])

    def apply_workspace_state(self) -> None:
        self.splitter.setSizes(self.project_state.project.workspace.table_splitter_sizes)

    def _handle_tree_selection(self, payload: dict[str, Any]) -> None:
        self._current_selection = payload
        selection_type = payload.get("type")
        datasource = self._datasource_by_id(payload.get("datasource_id"))
        if datasource is None:
            self.main_stack.setCurrentIndex(0)
            return

        if selection_type == "datasource":
            self.code_view.set_datasource(datasource)
            self.main_stack.setCurrentWidget(self.code_view)
            self.project_state.project.workspace.table_selection_path = []
            return

        if selection_type == "folder":
            self.folder_view.set_children(self._folder_children(datasource.datasource_id, payload.get("path", [])))
            self.main_stack.setCurrentWidget(self.folder_view)
            self.project_state.project.workspace.table_selection_path = payload.get("path", [])
            return

        if selection_type == "table":
            if datasource.import_mode == "stream":
                self.table_view.set_streaming_table(datasource, payload["table_key"])
            else:
                columns, rows = materialize_table(datasource, payload["table_key"])
                self.table_view.set_table(columns, rows)
            self.main_stack.setCurrentWidget(self.table_view)
            self.project_state.project.workspace.table_selection_path = payload.get("path", [])
            return

        self.main_stack.setCurrentIndex(0)

    def _datasource_by_id(self, datasource_id: str | None):
        return next((item for item in self.project_state.project.datasources if item.datasource_id == datasource_id), None)

    def _folder_children(self, datasource_id: str, folder_path: list[str]) -> list[FolderChild]:
        datasource = self._datasource_by_id(datasource_id)
        if datasource is None:
            return []

        prefix = "/".join(folder_path)
        folder_names: set[str] = set()
        children: list[FolderChild] = []
        for table in datasource.tables:
            current_folder = "/".join(table.folder_parts)
            if current_folder == prefix:
                children.append(FolderChild(table.name, "table", f"{table.row_count} rows"))
                continue
            if prefix and not current_folder.startswith(prefix + "/"):
                continue
            if not prefix and not table.folder_parts:
                continue
            suffix_parts = table.folder_parts[len(folder_path) :]
            if suffix_parts:
                next_folder = suffix_parts[0]
                if next_folder not in folder_names:
                    folder_names.add(next_folder)
                    size = sum(
                        child.row_count
                        for child in datasource.tables
                        if child.folder_parts[: len(folder_path) + 1] == folder_path + [next_folder]
                    )
                    children.append(FolderChild(next_folder, "folder", f"{size} rows"))
        return sorted(children, key=lambda item: (item.kind, item.name))

    def _remember_sizes(self) -> None:
        self.project_state.project.workspace.table_splitter_sizes = self.splitter.sizes()

    def _refresh_current_view(self) -> None:
        if not self._current_selection:
            self.main_stack.setCurrentIndex(0)
            return
        self._handle_tree_selection(self._current_selection)
