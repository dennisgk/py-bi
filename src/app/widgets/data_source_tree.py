from __future__ import annotations

import json

from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QAbstractItemView, QTreeWidget, QTreeWidgetItem

from ..state.project_state import ProjectState


class DataSourceTree(QTreeWidget):
    selection_changed = Signal(dict)
    column_mime_type = "application/x-pybi-column-ref"

    def __init__(self, project_state: ProjectState, show_columns: bool = True, drag_columns: bool = False):
        super().__init__()
        self.project_state = project_state
        self.show_columns = show_columns
        self.drag_columns = drag_columns
        self._drag_start_position = QPoint()
        self.setHeaderHidden(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.itemSelectionChanged.connect(self._emit_selection)
        if drag_columns:
            self.setDragEnabled(True)
            self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.project_state.datasources_changed.connect(self.rebuild)
        self.rebuild()

    def rebuild(self) -> None:
        self.clear()
        for datasource in self.project_state.project.datasources:
            root = QTreeWidgetItem([datasource.name])
            root.setData(0, Qt.ItemDataRole.UserRole, {
                "type": "datasource",
                "datasource_id": datasource.datasource_id,
                "path": [],
            })
            self.addTopLevelItem(root)

            folders: dict[tuple[str, ...], QTreeWidgetItem] = {}
            for table in datasource.tables:
                parent = root
                for depth, folder in enumerate(table.folder_parts):
                    key = tuple(table.folder_parts[: depth + 1])
                    if key not in folders:
                        folder_item = QTreeWidgetItem([folder])
                        folder_item.setData(0, Qt.ItemDataRole.UserRole, {
                            "type": "folder",
                            "datasource_id": datasource.datasource_id,
                            "path": list(key),
                        })
                        parent.addChild(folder_item)
                        folders[key] = folder_item
                    parent = folders[key]

                table_item = QTreeWidgetItem([table.name])
                table_item.setData(0, Qt.ItemDataRole.UserRole, {
                    "type": "table",
                    "datasource_id": datasource.datasource_id,
                    "path": table.key.split("/"),
                    "table_key": table.key,
                })
                parent.addChild(table_item)

                if self.show_columns:
                    for column in table.columns:
                        column_item = QTreeWidgetItem([column])
                        column_item.setData(0, Qt.ItemDataRole.UserRole, {
                            "type": "column",
                            "datasource_id": datasource.datasource_id,
                            "path": table.key.split("/") + [column],
                            "table_key": table.key,
                            "column": column,
                        })
                        table_item.addChild(column_item)

            root.setExpanded(True)

    def select_path(self, datasource_id: str, path: list[str]) -> None:
        def walk(item: QTreeWidgetItem) -> bool:
            payload = item.data(0, Qt.ItemDataRole.UserRole)
            if payload and payload.get("datasource_id") == datasource_id and payload.get("path") == path:
                self.setCurrentItem(item)
                return True
            for index in range(item.childCount()):
                if walk(item.child(index)):
                    return True
            return False

        for index in range(self.topLevelItemCount()):
            if walk(self.topLevelItem(index)):
                return

    def _emit_selection(self) -> None:
        item = self.currentItem()
        payload = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        self.selection_changed.emit(payload or {})

    def startDrag(self, supported_actions) -> None:
        if not self.drag_columns:
            return
        item = self.currentItem() or (self.selectedItems()[0] if self.selectedItems() else None) or self.itemAt(self._drag_start_position)
        if item is None:
            return
        payload = item.data(0, Qt.ItemDataRole.UserRole) or {}
        if payload.get("type") != "column":
            return

        drag = QDrag(self)
        mime_data = QMimeData()
        mime_data.setData(self.column_mime_type, json.dumps(payload).encode("utf-8"))
        drag.setMimeData(mime_data)
        drag.setHotSpot(QPoint(4, 4))
        drag.exec(Qt.DropAction.CopyAction)

    def mousePressEvent(self, event) -> None:
        self._drag_start_position = event.position().toPoint()
        super().mousePressEvent(event)
