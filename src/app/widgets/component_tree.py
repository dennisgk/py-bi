from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QTreeWidget, QTreeWidgetItem


class ComponentTree(QTreeWidget):
    reparent_requested = Signal(str, object)
    component_selected = Signal(str)

    def __init__(self):
        super().__init__()
        self.setHeaderHidden(True)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.itemSelectionChanged.connect(self._emit_selection)

    def rebuild(self, items: list[dict]) -> None:
        self.clear()
        item_map = {item["component_id"]: item for item in items}
        children: dict[str | None, list[dict]] = {}
        for item in items:
            children.setdefault(item.get("parent_id"), []).append(item)

        def add_children(parent_item: QTreeWidgetItem | None, parent_id: str | None) -> None:
            for item in sorted(children.get(parent_id, []), key=lambda value: value["name"].lower()):
                tree_item = QTreeWidgetItem([item["name"]])
                tree_item.setData(0, Qt.ItemDataRole.UserRole, item["component_id"])
                if parent_item is None:
                    self.addTopLevelItem(tree_item)
                else:
                    parent_item.addChild(tree_item)
                add_children(tree_item, item["component_id"])

        add_children(None, None)
        self.expandAll()

    def dropEvent(self, event) -> None:
        current = self.currentItem()
        if current is None:
            super().dropEvent(event)
            return
        moved_id = current.data(0, Qt.ItemDataRole.UserRole)
        target_item = self.itemAt(event.position().toPoint())
        parent_id = target_item.data(0, Qt.ItemDataRole.UserRole) if target_item is not None and target_item is not current else None
        super().dropEvent(event)
        if moved_id:
            self.reparent_requested.emit(moved_id, parent_id)

    def _emit_selection(self) -> None:
        item = self.currentItem()
        component_id = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        if component_id:
            self.component_selected.emit(component_id)
