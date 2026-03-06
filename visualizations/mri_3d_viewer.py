from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QVector3D
from PySide6.QtDataVisualization import (
    Q3DScatter,
    QAbstract3DGraph,
    QAbstract3DSeries,
    QScatter3DSeries,
    QScatterDataItem,
    QScatterDataProxy,
    QValue3DAxis,
)
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget


class MRI3DViewer(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.graph = Q3DScatter()
        self.graph.activeTheme().setType(self.graph.activeTheme().Theme.ThemeQt)
        self.graph.setShadowQuality(QAbstract3DGraph.ShadowQuality.ShadowQualityNone)
        self.graph.scene().activeCamera().setCameraPreset(self.graph.scene().activeCamera().CameraPreset.CameraPresetFrontHigh)

        axis_x = QValue3DAxis()
        axis_y = QValue3DAxis()
        axis_z = QValue3DAxis()
        axis_x.setTitle("X")
        axis_y.setTitle("Y")
        axis_z.setTitle("Z")
        axis_x.setTitleVisible(True)
        axis_y.setTitleVisible(True)
        axis_z.setTitleVisible(True)
        self.graph.setAxisX(axis_x)
        self.graph.setAxisY(axis_y)
        self.graph.setAxisZ(axis_z)

        self.series = QScatter3DSeries()
        self.series.setItemSize(0.14)
        self.series.setMesh(QAbstract3DSeries.Mesh.MeshSphere)
        self.series.setBaseColor(Qt.GlobalColor.cyan)
        self.series.setItemLabelFormat("@xLabel, @yLabel, @zLabel")
        self.graph.addSeries(self.series)

        self.container = QWidget.createWindowContainer(self.graph)
        self.container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.container.installEventFilter(self)
        layout.addWidget(self.container, 1)
        self.status = QLabel(self)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        self.status.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.status.setStyleSheet(
            "background: rgba(8, 17, 31, 190);"
            "color: #E2E8F0;"
            "padding: 12px;"
            "font-size: 12px;"
        )
        self.status.raise_()
        self._set_status("Bind X, Y, Z, and Value columns to view MRI data.")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.status.setGeometry(self.rect())

    def eventFilter(self, watched, event):
        if watched is self.container and event.type() == QEvent.Type.Wheel:
            self._handle_wheel(event)
            return True
        return super().eventFilter(watched, event)

    def _handle_wheel(self, event) -> None:
        camera = self.graph.scene().activeCamera()
        pixel_delta = event.pixelDelta()
        angle_delta = event.angleDelta()
        dx = pixel_delta.x()
        dy = pixel_delta.y()
        if dx == 0 and dy == 0:
            dx = angle_delta.x() / 8.0
            dy = angle_delta.y() / 8.0

        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            zoom = camera.zoomLevel()
            camera.setZoomLevel(max(10.0, min(500.0, zoom + (dy * 0.08))))
        else:
            camera.setYRotation(camera.yRotation() - (dx * 0.2))
            camera.setXRotation(max(-90.0, min(90.0, camera.xRotation() - (dy * 0.2))))
        event.accept()

    def _set_status(self, message: str | None) -> None:
        if message:
            self.status.setText(message)
            self.status.show()
        else:
            self.status.hide()


def name() -> str:
    return "MRI 3D Viewer"


def icon() -> str:
    return """
    <svg width="64" height="64" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="8" y="8" width="48" height="48" rx="10" fill="#142033"/>
      <ellipse cx="32" cy="22" rx="12" ry="7" stroke="#F8FAFC" stroke-width="2"/>
      <path d="M20 22V38C20 41.866 25.373 45 32 45C38.627 45 44 41.866 44 38V22" stroke="#5EEAD4" stroke-width="2"/>
      <ellipse cx="32" cy="38" rx="12" ry="7" stroke="#F8FAFC" stroke-width="2"/>
    </svg>
    """.strip()


def props() -> dict:
    return {
        "name": "MRI 3D Viewer",
        "x_binding": None,
        "y_binding": None,
        "z_binding": None,
        "value_binding": None,
        "group_binding": None,
        "group_value": "",
        "threshold": 0.0,
        "max_points": 6000,
    }


def editor_tabs() -> list[dict]:
    return [
        {
            "name": "Volume",
            "fields": [
                {"key": "x_binding", "label": "X Column", "type": "column"},
                {"key": "y_binding", "label": "Y Column", "type": "column"},
                {"key": "z_binding", "label": "Z Column", "type": "column"},
                {"key": "value_binding", "label": "Value Column", "type": "column"},
                {"key": "group_binding", "label": "Group Column", "type": "column"},
                {"key": "group_value", "label": "Group Value", "type": "str"},
                {"key": "threshold", "label": "Min Value", "type": "float", "default": 0.0},
                {"key": "max_points", "label": "Max Points", "type": "int", "min": 100, "max": 100000, "default": 6000},
            ],
        }
    ]


def size_hints() -> dict:
    return {"min_cols": 8, "min_rows": 7, "default_cols": 11, "default_rows": 9}


def create_widget():
    return MRI3DViewer()


def compute_widget_data(props: dict, data: dict, report_progress) -> dict:
    report_progress(60)
    x_values = data.get("x_binding") or []
    y_values = data.get("y_binding") or []
    z_values = data.get("z_binding") or []
    value_values = data.get("value_binding") or []
    group_values = data.get("group_binding") or []

    same_length = len(x_values) == len(y_values) == len(z_values) == len(value_values)
    if not same_length or not x_values:
        report_progress(100)
        return {"error": "Bind X, Y, Z, and Value columns with matching row counts."}

    if group_values and len(group_values) != len(x_values):
        report_progress(100)
        return {"error": "Group column must match the row count of X, Y, Z, and Value."}

    group_value = str(props.get("group_value", "")).strip()
    threshold = float(props.get("threshold", 0.0))
    max_points = max(1, int(props.get("max_points", 6000)))

    rows: list[tuple[float, float, float, float, str]] = []
    total = max(len(x_values), 1)
    for index, (x, y, z, value) in enumerate(zip(x_values, y_values, z_values, value_values)):
        label = str(group_values[index]) if group_values else ""
        if group_value and label and label != group_value:
            continue
        try:
            x_f = float(x)
            y_f = float(y)
            z_f = float(z)
            value_f = float(value)
        except Exception:
            continue
        if value_f < threshold:
            continue
        rows.append((x_f, y_f, z_f, value_f, label))
        if index % max(total // 10, 1) == 0:
            report_progress(60 + int(((index + 1) / total) * 30))

    if not rows:
        report_progress(100)
        return {"error": "No voxels matched the current bindings or filter."}

    if len(rows) > max_points:
        step = max(1, len(rows) // max_points)
        rows = rows[::step][:max_points]
    report_progress(95)
    xs = [row[0] for row in rows]
    ys = [row[1] for row in rows]
    zs = [row[2] for row in rows]
    report_progress(100)
    return {
        "rows": rows,
        "x_range": _axis_range(xs),
        "y_range": _axis_range(ys),
        "z_range": _axis_range(zs),
    }


def render_widget(widget: MRI3DViewer, props: dict, payload: dict, width: int, height: int) -> None:
    widget.resize(max(width, 1), max(height, 1))
    error = payload.get("error")
    if error:
        _set_points(widget, [])
        widget._set_status(str(error))
        return

    rows = payload.get("rows", [])
    if not rows:
        _set_points(widget, [])
        widget._set_status("No voxels matched the current bindings or filter.")
        return
    items = [QScatterDataItem(QVector3D(x, y, z)) for x, y, z, _, _ in rows]
    _set_points(widget, items)
    widget._set_status(None)
    widget.series.setItemLabelFormat("@xLabel, @yLabel, @zLabel")
    widget.series.setItemSize(0.14)
    widget.graph.axisX().setRange(*payload.get("x_range", (-0.5, 0.5)))
    widget.graph.axisY().setRange(*payload.get("y_range", (-0.5, 0.5)))
    widget.graph.axisZ().setRange(*payload.get("z_range", (-0.5, 0.5)))




def _set_points(widget: MRI3DViewer, items: list[QScatterDataItem]) -> None:
    proxy: QScatterDataProxy = widget.series.dataProxy()
    proxy.resetArray(items)


def _axis_range(values: list[float]) -> tuple[float, float]:
    low = min(values)
    high = max(values)
    if low == high:
        return low - 0.5, high + 0.5
    padding = (high - low) * 0.04
    return low - padding, high + padding
