from __future__ import annotations

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget


class HoverOverlay(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._point: QPointF | None = None
        self._text = ""
        self.hide()

    def set_hover(self, point: QPointF | None, text: str = "") -> None:
        self._point = point
        self._text = text
        if point is None:
            self.hide()
        else:
            self.show()
            self.raise_()
        self.update()

    def paintEvent(self, event) -> None:
        if self._point is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#0F172A"), 1))
        painter.setBrush(QColor("#F8FAFC"))
        painter.drawEllipse(self._point, 5, 5)

        if self._text:
            metrics = painter.fontMetrics()
            lines = self._text.split("\n")
            width = max(metrics.horizontalAdvance(line) for line in lines) + 14
            height = (metrics.height() * len(lines)) + 12
            x = min(max(8.0, self._point.x() + 10), max(8.0, self.width() - width - 8))
            y = min(max(8.0, self._point.y() + 10), max(8.0, self.height() - height - 8))
            rect = QRectF(x, y, width, height)
            painter.setPen(QPen(QColor("#334155"), 1))
            painter.setBrush(QColor("#0F172A"))
            painter.drawRoundedRect(rect, 6, 6)
            painter.setPen(QPen(QColor("#E2E8F0"), 1))
            painter.drawText(rect.adjusted(7, 6, -7, -6), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self._text)


class LineGraphCanvas(FigureCanvasQTAgg):
    def __init__(self):
        self.figure = Figure()
        super().__init__(self.figure)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.figure.set_layout_engine(None)
        self.axes = self.figure.add_axes([0.06, 0.10, 0.92, 0.86])
        self._series_points: list[dict] = []
        self._hover_overlay = HoverOverlay(self)
        self.mpl_connect("motion_notify_event", self._on_motion)
        self._begin_canvas_pan = None
        self._wheel_canvas = None
        self._update_canvas_pan = None
        self._end_canvas_pan = None
        self._native_gesture = None
        self._global_to_viewport = None

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._hover_overlay.setGeometry(self.rect())

    def leaveEvent(self, event) -> None:
        self._hover_overlay.set_hover(None)
        super().leaveEvent(event)

    def wheelEvent(self, event):
        if self._wheel_canvas is not None:
            self._wheel_canvas(self.mapToGlobal(event.position().toPoint()), event.pixelDelta(), event.angleDelta(), event.modifiers())
            event.accept()
            return
        event.ignore()

    def event(self, event):
        if event.type() == QEvent.Type.NativeGesture and self._native_gesture is not None:
            self._native_gesture(self.mapToGlobal(event.position().toPoint()), event)
            event.accept()
            return True
        return super().event(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton and self._begin_canvas_pan is not None:
            viewport_pos = self._map_event_to_viewport(event)
            self._begin_canvas_pan(viewport_pos if viewport_pos is not None else self.mapToGlobal(event.position().toPoint()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.MiddleButton and self._update_canvas_pan is not None:
            viewport_pos = self._map_event_to_viewport(event)
            self._update_canvas_pan(viewport_pos if viewport_pos is not None else self.mapToGlobal(event.position().toPoint()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton and self._end_canvas_pan is not None:
            self._end_canvas_pan()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def set_canvas_interaction_callbacks(self, begin_pan, wheel_scroll, update_pan, end_pan, native_gesture, global_to_viewport=None):
        self._begin_canvas_pan = begin_pan
        self._wheel_canvas = wheel_scroll
        self._update_canvas_pan = update_pan
        self._end_canvas_pan = end_pan
        self._native_gesture = native_gesture
        self._global_to_viewport = global_to_viewport

    def _map_event_to_viewport(self, event):
        if self._global_to_viewport is None:
            return None
        global_pos = None
        if hasattr(event, "globalPosition"):
            global_pos = event.globalPosition().toPoint()
        elif hasattr(event, "globalPos"):
            global_pos = event.globalPos()
        if global_pos is None:
            global_pos = self.mapToGlobal(event.position().toPoint())
        return self._global_to_viewport(global_pos)

    def reset_axes(self) -> None:
        self.figure.clear()
        self.figure.patch.set_facecolor("#101826")
        self.axes = self.figure.add_axes([0.06, 0.10, 0.92, 0.86])
        self.axes.set_facecolor("#101826")
        for spine in self.axes.spines.values():
            spine.set_color("#475569")
        self.axes.tick_params(colors="#CBD5E1", labelsize=8)
        self.axes.grid(color="#334155", alpha=0.45)
        self._series_points = []
        self._hover_overlay.set_hover(None)

    def _clear_hover(self) -> None:
        self._hover_overlay.set_hover(None)

    def _on_motion(self, event) -> None:
        if event.inaxes != self.axes or not self._series_points:
            self._clear_hover()
            return

        best: dict | None = None
        best_distance = None
        for series in self._series_points:
            points = series["points"]
            if not points:
                continue
            transformed = self.axes.transData.transform(points)
            for index, (px, py) in enumerate(transformed):
                distance = (px - event.x) ** 2 + (py - event.y) ** 2
                if best_distance is None or distance < best_distance:
                    best_distance = distance
                    best = {
                        "series": series["label"],
                        "x": points[index][0],
                        "y": points[index][1],
                    }

        if best is None or best_distance is None or best_distance > 196:
            self._clear_hover()
            return

        px, py = self.axes.transData.transform((best["x"], best["y"]))
        qt_point = QPointF(float(px), float(self.height() - py))
        text = f'{best["series"]}\nx={best["x"]}\ny={best["y"]}'
        self._hover_overlay.set_hover(qt_point, text)


class LineGraphWidget(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.canvas = LineGraphCanvas()
        layout.addWidget(self.canvas)

    def set_canvas_interaction_callbacks(self, begin_pan, wheel_scroll, update_pan, end_pan, native_gesture, global_to_viewport=None):
        self.canvas.set_canvas_interaction_callbacks(begin_pan, wheel_scroll, update_pan, end_pan, native_gesture, global_to_viewport)


def name() -> str:
    return "Line Graph"


def icon() -> str:
    return """
    <svg width="64" height="64" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="8" y="8" width="48" height="48" rx="10" fill="#142033"/>
      <path d="M16 42L26 32L34 36L48 20" stroke="#5EEAD4" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="16" cy="42" r="3" fill="#F8FAFC"/>
      <circle cx="26" cy="32" r="3" fill="#F8FAFC"/>
      <circle cx="34" cy="36" r="3" fill="#F8FAFC"/>
      <circle cx="48" cy="20" r="3" fill="#F8FAFC"/>
    </svg>
    """.strip()


def props() -> dict:
    return {
        "name": "Line Graph",
        "x_binding": None,
        "legend_binding": None,
        "y_bindings": [],
        "x_label": "",
        "y_label": "",
        "line_width": 1.75,
    }


def editor_tabs() -> list[dict]:
    return [
        {
            "name": "Series",
            "fields": [
                {"key": "x_binding", "label": "X Column", "type": "column"},
                {"key": "legend_binding", "label": "Legend Column", "type": "column"},
                {"key": "y_bindings", "label": "Y Columns", "type": "column_list"},
                {"key": "x_label", "label": "X Label", "type": "str"},
                {"key": "y_label", "label": "Y Label", "type": "str"},
                {"key": "line_width", "label": "Line Width", "type": "float", "min": 0.25, "max": 10.0, "default": 1.75},
            ],
        }
    ]


def size_hints() -> dict:
    return {"min_cols": 7, "min_rows": 5, "default_cols": 10, "default_rows": 7}


def create_widget():
    return LineGraphWidget()


def compute_widget_data(props: dict, data: dict, report_progress) -> dict:
    report_progress(60)
    x_values = data.get("x_binding") or []
    legend_values = data.get("legend_binding") or []
    y_series = data.get("y_bindings") or []
    line_width = float(props.get("line_width", 1.75))

    payload = {
        "error": None,
        "x_values": x_values,
        "y_series": y_series,
        "line_width": line_width,
        "x_label": str(props.get("x_label", "")),
        "y_label": str(props.get("y_label", "")),
        "series": [],
    }

    if not x_values or not y_series:
        payload["error"] = "Drag one X column and at least one Y column into the component settings."
        report_progress(100)
        return payload

    for series in y_series:
        if len(series) != len(x_values):
            payload["error"] = "X and Y columns must have the same number of values."
            report_progress(100)
            return payload
    if legend_values and len(legend_values) != len(x_values):
        payload["error"] = "Legend column must have the same number of values as X."
        report_progress(100)
        return payload

    if legend_values:
        legend_order: list[object] = []
        for value in legend_values:
            if value not in legend_order:
                legend_order.append(value)
        total = max(len(y_series) * max(len(legend_order), 1), 1)
        done = 0
        for series_index, series in enumerate(y_series):
            for legend_value in legend_order:
                xs = [x for x, legend in zip(x_values, legend_values) if legend == legend_value]
                ys = [y for y, legend in zip(series, legend_values) if legend == legend_value]
                label = str(legend_value) if len(y_series) == 1 else f"{legend_value} / Y{series_index + 1}"
                payload["series"].append({"label": label, "xs": xs, "ys": ys})
                done += 1
                report_progress(60 + int((done / total) * 35))
    else:
        for index, series in enumerate(y_series):
            label = f"Y{index + 1}"
            payload["series"].append({"label": label, "xs": x_values, "ys": series})
            report_progress(80 + int(((index + 1) / max(len(y_series), 1)) * 15))
    report_progress(100)
    return payload


def render_widget(widget: LineGraphWidget, props: dict, payload: dict, width: int, height: int) -> None:
    widget.resize(max(width, 1), max(height, 1))
    canvas = widget.canvas
    canvas.reset_axes()
    axes = canvas.axes

    error = payload.get("error")
    if error:
        color = "#F8FAFC" if "Drag one X" in error else "#FCA5A5"
        axes.text(0.02, 0.98, error, color=color, va="top", ha="left", wrap=True, transform=axes.transAxes)
        axes.set_xticks([])
        axes.set_yticks([])
        canvas._clear_hover()
        canvas.draw_idle()
        return

    line_width = float(payload.get("line_width", 1.75))
    for series in payload.get("series", []):
        xs = series.get("xs", [])
        ys = series.get("ys", [])
        label = str(series.get("label", "Series"))
        axes.plot(xs, ys, linewidth=line_width, label=label)
        canvas._series_points.append({"label": label, "points": list(zip(xs, ys))})

    if payload.get("x_label"):
        axes.set_xlabel(str(payload["x_label"]), color="#E2E8F0")
    if payload.get("y_label"):
        axes.set_ylabel(str(payload["y_label"]), color="#E2E8F0")
    axes.legend(facecolor="#101826", edgecolor="#334155", labelcolor="#E2E8F0", fontsize=8)
    canvas.draw_idle()

