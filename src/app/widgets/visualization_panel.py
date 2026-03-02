from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QMimeData, QPoint, Qt
from PySide6.QtGui import QDrag, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QListWidget, QListWidgetItem

from .plugin_loader import discover_visualizations


class VisualizationList(QListWidget):
    def __init__(self, plugins_dir: Path):
        super().__init__()
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(QPixmap(40, 40).size())
        self.setSpacing(12)
        self.setWordWrap(True)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setDragEnabled(True)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setUniformItemSizes(True)
        self.populate(plugins_dir)

    def populate(self, plugins_dir: Path) -> None:
        self.clear()
        for plugin in discover_visualizations(plugins_dir):
            item = QListWidgetItem(self._icon_from_svg(plugin.icon_svg), plugin.name)
            item.setData(Qt.ItemDataRole.UserRole, plugin)
            item.setToolTip(str(plugin.path))
            self.addItem(item)

    def startDrag(self, supported_actions):
        item = self.currentItem()
        if item is None:
            return

        plugin = item.data(Qt.ItemDataRole.UserRole)
        drag = QDrag(self)
        mime_data = QMimeData()
        size_hints = plugin.size_hints or {}
        payload = {
            "plugin_id": plugin.plugin_id,
            "name": plugin.name,
            "path": str(plugin.path),
            "props": plugin.props,
            "min_cols": int(size_hints.get("min_cols", 4)),
            "min_rows": int(size_hints.get("min_rows", 3)),
            "default_cols": int(size_hints.get("default_cols", 8)),
            "default_rows": int(size_hints.get("default_rows", 5)),
        }
        mime_data.setData(
            "application/x-visualization-plugin",
            json.dumps(payload).encode("utf-8"),
        )
        drag.setMimeData(mime_data)
        drag.setHotSpot(QPoint(20, 20))
        drag.setPixmap(item.icon().pixmap(40, 40))
        drag.exec(Qt.DropAction.CopyAction)

    @staticmethod
    def _icon_from_svg(svg: str) -> QIcon:
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        pixmap = QPixmap(40, 40)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        return QIcon(pixmap)
