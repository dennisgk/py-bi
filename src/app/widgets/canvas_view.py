from __future__ import annotations

import uuid
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QDragEnterEvent, QDropEvent, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsItem,
    QGraphicsObject,
    QGraphicsProxyWidget,
    QGraphicsScene,
    QGraphicsView,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ..services.data_binding_service import resolve_column_values
from ..state.models import CanvasPageState, VisualizationPlacement
from ..state.project_state import ProjectState
from .plugin_loader import load_plugin_module


class InteractionForwarder(QObject):
    def __init__(self, item: "VisualizationItem"):
        super().__init__(item)
        self.item = item

    def eventFilter(self, watched, event):
        if bool(getattr(watched, "property", lambda _name: False)("pybi_manages_canvas_input")):
            return super().eventFilter(watched, event)
        if event.type() == QEvent.Type.Wheel:
            view = self.item._view()
            if view is not None:
                view.handle_external_wheel_global(
                    watched.mapToGlobal(event.position().toPoint()),
                    event.pixelDelta(),
                    event.angleDelta(),
                    event.modifiers(),
                )
                event.accept()
                return True
        return super().eventFilter(watched, event)


class VisualizationItem(QGraphicsObject):
    changed = Signal(object)

    def __init__(
        self,
        project_state: ProjectState,
        component_id: str,
        name: str,
        plugin_path: str,
        props: dict,
        cols: int,
        rows: int,
        min_cols: int,
        min_rows: int,
        cell_size: int,
        parent_id: str | None = None,
    ):
        super().__init__()
        self.project_state = project_state
        self.component_id = component_id
        self.parent_id = parent_id
        self.name = name
        self.plugin_path = plugin_path
        self.props = dict(props)
        self.cols = max(cols, min_cols)
        self.rows = max(rows, min_rows)
        self.min_cols = min_cols
        self.min_rows = min_rows
        self.cell_size = cell_size
        self._resize_handle = 16
        self._move_handle = 16
        self._handle_margin = 10
        self._resizing = False
        self._dragging = False
        self._drag_offset = QPointF()
        self._plugin_widget: QWidget | None = None
        self._event_forwarder = InteractionForwarder(self)
        self._proxy = QGraphicsProxyWidget(self)
        self._proxy.setZValue(-1)
        self._proxy.setTransformOriginPoint(0, 0)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )

    def boundingRect(self) -> QRectF:
        return QRectF(
            -self._handle_margin,
            -self._handle_margin,
            self.cols * self.cell_size + (self._handle_margin * 2),
            self.rows * self.cell_size + (self._handle_margin * 2),
        )

    def paint(self, painter: QPainter, option, widget=None) -> None:
        rect = self._frame_rect()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#70D7C9"), 2 if self.isSelected() else 1))
        painter.setBrush(QColor("#101826"))
        painter.drawRoundedRect(rect, 8, 8)
        if self.isSelected():
            painter.setBrush(QColor("#F59E0B"))
            painter.setPen(Qt.PenStyle.NoPen)
            move_triangle = QPolygonF(
                [
                    QPointF(-self._handle_margin, -self._handle_margin),
                    QPointF(-self._handle_margin + self._move_handle, -self._handle_margin),
                    QPointF(-self._handle_margin, -self._handle_margin + self._move_handle),
                ]
            )
            painter.setBrush(QColor("#22C55E"))
            resize_triangle = QPolygonF(
                [
                    QPointF(rect.right() + self._handle_margin, rect.bottom() + self._handle_margin),
                    QPointF(rect.right() + self._handle_margin - self._resize_handle, rect.bottom() + self._handle_margin),
                    QPointF(rect.right() + self._handle_margin, rect.bottom() + self._handle_margin - self._resize_handle),
                ]
            )
            painter.drawPolygon(move_triangle)
            painter.drawPolygon(resize_triangle)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return self._snap_point(value)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            view = self._view()
            if view is not None:
                view.sync_overlay_widget(self)
            self.changed.emit(self)
        return super().itemChange(change, value)

    def mousePressEvent(self, event) -> None:
        if self._in_move_zone(event.pos()):
            self._dragging = True
            self._drag_offset = event.scenePos() - self.pos()
            self.setSelected(True)
            event.accept()
            return
        if self._in_resize_zone(event.pos()):
            self._resizing = True
            self.setSelected(True)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self.setPos(self._snap_point(event.scenePos() - self._drag_offset))
            self.changed.emit(self)
            event.accept()
            return
        if self._resizing:
            cols = max(self.min_cols, round(max(event.pos().x(), self.min_cols * self.cell_size) / self.cell_size))
            rows = max(self.min_rows, round(max(event.pos().y(), self.min_rows * self.cell_size) / self.cell_size))
            if cols != self.cols or rows != self.rows:
                self.prepareGeometryChange()
                self.cols = cols
                self.rows = rows
                self._update_plugin_widget()
                self.changed.emit(self)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging:
            self._dragging = False
            event.accept()
            return
        if self._resizing:
            self._resizing = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def set_cell_span(self, cols: int, rows: int) -> None:
        cols = max(cols, self.min_cols)
        rows = max(rows, self.min_rows)
        if cols == self.cols and rows == self.rows:
            return
        self.prepareGeometryChange()
        self.cols = cols
        self.rows = rows
        self._update_plugin_widget()
        self.changed.emit(self)

    def set_prop(self, key: str, value) -> None:
        if key == "name":
            self.name = str(value)
        self.props[key] = value
        self._update_plugin_widget()
        self.changed.emit(self)

    def component_data(self) -> dict:
        module = load_plugin_module(Path(self.plugin_path))
        editor_tabs = getattr(module, "editor_tabs", None)
        plugin_name = getattr(module, "name", lambda: Path(self.plugin_path).stem.replace("_", " ").title())()
        return {
            "component_id": self.component_id,
            "name": self.name,
            "plugin_name": plugin_name,
            "cols": self.cols,
            "rows": self.rows,
            "min_cols": self.min_cols,
            "min_rows": self.min_rows,
            "props": dict(self.props),
            "editor_tabs": editor_tabs() if callable(editor_tabs) else [],
        }

    def placement(self) -> VisualizationPlacement:
        return VisualizationPlacement(
            component_id=self.component_id,
            plugin_path=self.plugin_path,
            name=self.name,
            parent_id=self.parent_id,
            x=self.pos().x(),
            y=self.pos().y(),
            cols=self.cols,
            rows=self.rows,
            min_cols=self.min_cols,
            min_rows=self.min_rows,
            props=dict(self.props),
        )

    def _in_resize_zone(self, pos: QPointF) -> bool:
        rect = self._frame_rect()
        return (
            rect.right() <= pos.x() <= rect.right() + self._handle_margin
            and rect.bottom() <= pos.y() <= rect.bottom() + self._handle_margin
        )

    def _in_move_zone(self, pos: QPointF) -> bool:
        return (
            -self._handle_margin <= pos.x() <= 0
            and -self._handle_margin <= pos.y() <= 0
        )

    def _snap_point(self, point: QPointF) -> QPointF:
        return QPointF(round(point.x() / self.cell_size) * self.cell_size, round(point.y() / self.cell_size) * self.cell_size)

    def _binding_payload(self) -> dict:
        payload: dict[str, object] = {}
        for key, value in self.props.items():
            if key.endswith("_binding") or key.endswith("_bindings"):
                payload[key] = value
        return payload

    def _update_plugin_widget(self) -> None:
        module = load_plugin_module(Path(self.plugin_path))
        if module is None:
            self._set_widget(self._build_error_widget("Visualization plugin could not be loaded."))
            return

        create_widget = getattr(module, "create_widget", None)
        update_widget = getattr(module, "update_widget", None)
        if not callable(create_widget) or not callable(update_widget):
            self._set_widget(self._build_error_widget("Visualization plugin is missing create_widget()/update_widget()."))
            return

        if self._plugin_widget is None or self._plugin_widget.property("plugin_path") != self.plugin_path:
            try:
                widget = create_widget()
                widget.setProperty("plugin_path", self.plugin_path)
                self._set_widget(widget)
            except Exception as exc:
                self._set_widget(self._build_error_widget(str(exc)))
                return

        data_context = {
            key: resolve_column_values(self.project_state, value) if key.endswith("_binding") else [resolve_column_values(self.project_state, entry) for entry in value]
            for key, value in self._binding_payload().items()
        }
        content_rect = self._content_rect()
        view = self._view()
        device_ratio = view.devicePixelRatioF() if view is not None else 1.0
        if view is not None:
            top_left = view.mapFromScene(self.mapToScene(content_rect.topLeft()))
            bottom_right = view.mapFromScene(self.mapToScene(content_rect.bottomRight()))
            viewport_rect = QRectF(QPointF(top_left), QPointF(bottom_right)).normalized().toRect()
            scaled_width = max(viewport_rect.width(), 1)
            scaled_height = max(viewport_rect.height(), 1)
        else:
            scaled_width = max(int(content_rect.width()), 1)
            scaled_height = max(int(content_rect.height()), 1)
        if self._plugin_widget is not None:
            self._plugin_widget.resize(scaled_width, scaled_height)
        try:
            update_widget(
                self._plugin_widget,
                dict(self.props),
                data_context,
                max(scaled_width, 1),
                max(scaled_height, 1),
            )
        except Exception as exc:
            self._set_widget(self._build_error_widget(str(exc)))
            return
        if view is not None:
            view.sync_overlay_widget(self)

    def _set_widget(self, widget: QWidget) -> None:
        self._plugin_widget = widget
        view = self._view()
        if hasattr(widget, "set_canvas_interaction_callbacks"):
            widget.setProperty("pybi_manages_canvas_input", True)
            for child in widget.findChildren(QWidget):
                child.setProperty("pybi_manages_canvas_input", True)
            widget.set_canvas_interaction_callbacks(
                view.begin_external_pan_global if view is not None else None,
                view.handle_external_wheel_global if view is not None else None,
                view.update_external_pan_global if view is not None else None,
                view.end_external_pan if view is not None else None,
                view.handle_external_native_gesture if view is not None else None,
                view.global_to_viewport if view is not None else None,
            )
        self._install_event_forwarding(widget)
        self._proxy.setWidget(None)
        if view is not None:
            view.register_overlay_widget(self, widget)
        else:
            widget.show()
        self.update()

    def _install_event_forwarding(self, widget: QWidget) -> None:
        widget.installEventFilter(self._event_forwarder)
        for child in widget.findChildren(QWidget):
            child.installEventFilter(self._event_forwarder)

    def _view(self):
        return self.scene().views()[0] if self.scene() is not None and self.scene().views() else None

    def _content_rect(self) -> QRectF:
        return self._frame_rect().adjusted(2, 2, -2, -2)

    def _frame_rect(self) -> QRectF:
        return QRectF(0, 0, self.cols * self.cell_size, self.rows * self.cell_size)

    @staticmethod
    def _build_error_widget(message: str) -> QWidget:
        host = QWidget()
        host.setStyleSheet("background:#101826;color:#FCA5A5;")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(10, 10, 10, 10)
        label = QLabel(message)
        label.setWordWrap(True)
        layout.addWidget(label)
        return host


class CanvasScene(QGraphicsScene):
    def __init__(self):
        super().__init__()
        self.setSceneRect(QRectF(-1000000, -1000000, 2000000, 2000000))


class CanvasView(QGraphicsView):
    mime_type = "application/x-visualization-plugin"
    selection_changed = Signal(object)
    item_changed = Signal(object)
    zoom_changed = Signal(float)
    structure_changed = Signal()

    def __init__(self, project_state: ProjectState):
        super().__init__()
        self.project_state = project_state
        self._zoom = 100.0
        self._panning = False
        self._pan_start = QPoint()
        self._pan_origin_h = 0
        self._pan_origin_v = 0
        self.cell_size = 24
        self._overlay_widgets: dict[str, QWidget] = {}
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setScene(CanvasScene())
        self.scene().selectionChanged.connect(self._emit_selection_changed)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundBrush(QColor("#0A1220"))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.centerOn(0, 0)

    def set_scene(self, scene: CanvasScene) -> None:
        self._clear_overlay_widgets()
        self.setScene(scene)
        self.scene().selectionChanged.connect(self._emit_selection_changed)

    def zoom_percent(self) -> float:
        return self._zoom

    def rounded_zoom_percent(self) -> int:
        return int(round(self._zoom))

    def set_zoom_percent(self, value: float) -> None:
        value = max(25.0, min(200.0, float(value)))
        if value == self._zoom:
            return
        factor = value / self._zoom
        self.scale(factor, factor)
        self._zoom = value
        for item in self.visualization_items():
            item._update_plugin_widget()
        self.sync_overlay_widgets()
        self.zoom_changed.emit(self._zoom)

    def zoom_by_factor(self, factor: float) -> None:
        self.set_zoom_percent(self._zoom * factor)

    def zoom_by_factor_at(self, factor: float, viewport_pos: QPoint) -> None:
        factor = max(0.1, float(factor))
        before = self.mapToScene(viewport_pos)
        self.set_zoom_percent(self._zoom * factor)
        after = self.mapToScene(viewport_pos)
        delta = after - before
        center = self.mapToScene(self.viewport().rect().center()) - delta
        self.centerOn(center)
        self.sync_overlay_widgets()

    def current_item(self):
        selected = self.selected_visualization_items()
        return selected[0] if len(selected) == 1 else None

    def selected_visualization_items(self) -> list[VisualizationItem]:
        scene = self.scene()
        if scene is None:
            return []
        return [item for item in scene.selectedItems() if isinstance(item, VisualizationItem)]

    def visualization_items(self) -> list[VisualizationItem]:
        scene = self.scene()
        if scene is None:
            return []
        return [item for item in scene.items() if isinstance(item, VisualizationItem)]

    def select_component(self, component_id: str) -> None:
        for item in self.visualization_items():
            item.setSelected(item.component_id == component_id)

    def reparent_component(self, component_id: str, parent_id: str | None) -> None:
        for item in self.visualization_items():
            if item.component_id == component_id and parent_id != component_id:
                item.parent_id = parent_id
                self.structure_changed.emit()
                self.item_changed.emit(item)
                break

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.save()
        painter.fillRect(rect, QColor("#08111F"))
        minor_pen = QPen(QColor("#243246"))
        major_pen = QPen(QColor("#36506B"))
        grid_size = self.cell_size
        major_step = grid_size * 5
        left = int(rect.left()) - (int(rect.left()) % grid_size)
        top = int(rect.top()) - (int(rect.top()) % grid_size)
        x = left
        while x <= int(rect.right()):
            painter.setPen(major_pen if x % major_step == 0 else minor_pen)
            painter.drawLine(x, int(rect.top()), x, int(rect.bottom()))
            x += grid_size
        y = top
        while y <= int(rect.bottom()):
            painter.setPen(major_pen if y % major_step == 0 else minor_pen)
            painter.drawLine(int(rect.left()), y, int(rect.right()), y)
            y += grid_size
        painter.restore()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self.begin_external_pan(event.position().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._panning:
            new_pos = event.position().toPoint()
            delta = new_pos - self._pan_start
            self.horizontalScrollBar().setValue(self._pan_origin_h - delta.x())
            self.verticalScrollBar().setValue(self._pan_origin_v - delta.y())
            self.sync_overlay_widgets()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton and self._panning:
            self.end_external_pan()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.pixelDelta().y() or event.angleDelta().y()
            factor = self._zoom_factor_from_delta(delta)
            self.zoom_by_factor_at(factor, event.position().toPoint())
            event.accept()
            return
        self._pan_from_wheel(event.pixelDelta(), event.angleDelta())
        event.accept()
        return
        super().wheelEvent(event)

    def event(self, event):
        if event.type() == QEvent.Type.NativeGesture:
            self.handle_external_native_gesture(self.mapToGlobal(event.position().toPoint()), event)
            event.accept()
            return True
        return super().event(event)

    def begin_external_pan(self, viewport_pos: QPoint) -> None:
        self._panning = True
        self._pan_start = QPoint(viewport_pos)
        self._pan_origin_h = self.horizontalScrollBar().value()
        self._pan_origin_v = self.verticalScrollBar().value()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def begin_external_pan_global(self, global_pos: QPoint) -> None:
        self.begin_external_pan(self.viewport().mapFromGlobal(global_pos))

    def update_external_pan(self, viewport_pos: QPoint) -> None:
        if not self._panning:
            return
        delta = viewport_pos - self._pan_start
        self.horizontalScrollBar().setValue(self._pan_origin_h - delta.x())
        self.verticalScrollBar().setValue(self._pan_origin_v - delta.y())
        self.sync_overlay_widgets()

    def update_external_pan_global(self, global_pos: QPoint) -> None:
        self.update_external_pan(self.viewport().mapFromGlobal(global_pos))

    def global_to_viewport(self, global_pos: QPoint) -> QPoint:
        return self.viewport().mapFromGlobal(global_pos)

    def end_external_pan(self) -> None:
        self._panning = False
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def handle_external_wheel_global(self, global_pos: QPoint, pixel_delta, angle_delta, modifiers) -> None:
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            delta = pixel_delta.y() or angle_delta.y()
            factor = self._zoom_factor_from_delta(delta)
            self.zoom_by_factor_at(factor, self.viewport().mapFromGlobal(QCursor.pos()))
            return
        self._pan_from_wheel(pixel_delta, angle_delta)

    def handle_external_native_gesture(self, global_pos: QPoint, event) -> None:
        gesture_type = getattr(event, "gestureType", lambda: None)()
        zoom_type = getattr(type(gesture_type), "ZoomNativeGesture", None)
        pan_type = getattr(type(gesture_type), "PanNativeGesture", None)
        if zoom_type is not None and gesture_type == zoom_type:
            factor = max(0.9985, min(1.0015, 1.0 + (float(event.value()) * 0.0015)))
            self.zoom_by_factor_at(factor, self.viewport().mapFromGlobal(QCursor.pos()))
            return
        if pan_type is not None and gesture_type == pan_type:
            delta = event.position() - event.lastPosition()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - delta.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - delta.y()))
            self.sync_overlay_widgets()

    def _pan_from_wheel(self, pixel_delta, angle_delta) -> None:
        dx = pixel_delta.x()
        dy = pixel_delta.y()
        if dx == 0 and dy == 0:
            dx = angle_delta.x() / 4.0
            dy = angle_delta.y() / 4.0
        self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - dx))
        self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - dy))
        self.sync_overlay_widgets()

    @staticmethod
    def _zoom_factor_from_delta(delta: float) -> float:
        if delta == 0:
            return 1.0
        return pow(1.0015, float(delta))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(self.mime_type):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(self.mime_type):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event) -> None:
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        if not event.mimeData().hasFormat(self.mime_type):
            super().dropEvent(event)
            return
        import json

        payload = json.loads(bytes(event.mimeData().data(self.mime_type)).decode("utf-8"))
        scene_pos = self.mapToScene(event.position().toPoint())
        item = VisualizationItem(
            project_state=self.project_state,
            component_id=uuid.uuid4().hex,
            name=payload["name"],
            plugin_path=payload["path"],
            props=payload.get("props", {}),
            cols=int(payload.get("default_cols", 8)),
            rows=int(payload.get("default_rows", 5)),
            min_cols=int(payload.get("min_cols", 4)),
            min_rows=int(payload.get("min_rows", 3)),
            cell_size=self.cell_size,
        )
        item.changed.connect(self.item_changed.emit)
        item.setPos(QPointF(round(scene_pos.x() / self.cell_size) * self.cell_size, round(scene_pos.y() / self.cell_size) * self.cell_size))
        self.scene().addItem(item)
        item._update_plugin_widget()
        item.setSelected(True)
        self.item_changed.emit(item)
        self.structure_changed.emit()
        event.acceptProposedAction()

    def _emit_selection_changed(self) -> None:
        self.selection_changed.emit(self.selected_visualization_items())

    def export_state(self) -> CanvasPageState:
        center = self.mapToScene(self.viewport().rect().center())
        return CanvasPageState(
            zoom_percent=self._zoom,
            center_x=center.x(),
            center_y=center.y(),
            items=[item.placement() for item in self.visualization_items()],
        )

    def restore_state(self, state: CanvasPageState) -> None:
        self._clear_overlay_widgets()
        self.setScene(CanvasScene())
        self.scene().selectionChanged.connect(self._emit_selection_changed)
        self._zoom = 100.0
        self.resetTransform()
        for placement in state.items:
            item = VisualizationItem(
                project_state=self.project_state,
                component_id=placement.component_id or uuid.uuid4().hex,
                name=placement.name,
                plugin_path=placement.plugin_path,
                props=placement.props,
                cols=placement.cols,
                rows=placement.rows,
                min_cols=placement.min_cols,
                min_rows=placement.min_rows,
                cell_size=self.cell_size,
                parent_id=placement.parent_id,
            )
            item.changed.connect(self.item_changed.emit)
            item.setPos(QPointF(placement.x, placement.y))
            self.scene().addItem(item)
            item._update_plugin_widget()
        self.set_zoom_percent(state.zoom_percent)
        self.centerOn(state.center_x, state.center_y)
        self.sync_overlay_widgets()
        self.structure_changed.emit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.sync_overlay_widgets()

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self.sync_overlay_widgets()

    def register_overlay_widget(self, item: VisualizationItem, widget: QWidget) -> None:
        widget.setParent(self.viewport())
        widget.show()
        self._overlay_widgets[item.component_id] = widget
        self.sync_overlay_widget(item)

    def sync_overlay_widget(self, item: VisualizationItem) -> None:
        if item.component_id not in self._overlay_widgets:
            return
        if self.scene() is None or self.viewport() is None:
            return
        widget = self._overlay_widgets[item.component_id]
        if widget is None or widget.parent() is None:
            self._overlay_widgets.pop(item.component_id, None)
            return
        bounds = item._content_rect()
        top_left = self.mapFromScene(item.mapToScene(bounds.topLeft()))
        bottom_right = self.mapFromScene(item.mapToScene(bounds.bottomRight()))
        rect = QRectF(QPointF(top_left), QPointF(bottom_right)).normalized().toRect()
        widget.setGeometry(rect)
        widget.setVisible(self.viewport().rect().intersects(rect))
        widget.raise_()

    def sync_overlay_widgets(self) -> None:
        if self.scene() is None or self.viewport() is None:
            return
        for item in self.visualization_items():
            self.sync_overlay_widget(item)

    def _clear_overlay_widgets(self) -> None:
        for widget in self._overlay_widgets.values():
            widget.deleteLater()
        self._overlay_widgets.clear()
