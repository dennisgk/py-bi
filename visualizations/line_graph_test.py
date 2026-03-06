from __future__ import annotations

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget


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


class LineGraphTestWidget(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.label.setStyleSheet("background:#101826;color:#E2E8F0;")
        self.label.setMouseTracking(True)
        self.label.installEventFilter(self)
        layout.addWidget(self.label)
        self.setMouseTracking(True)
        self._hover_overlay = HoverOverlay(self)
        self._hover_points: list[dict] = []
        self._image_width = 0
        self._image_height = 0
        self._begin_canvas_pan = None
        self._wheel_canvas = None
        self._update_canvas_pan = None
        self._end_canvas_pan = None
        self._native_gesture = None
        self._global_to_viewport = None

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._hover_overlay.setGeometry(self.rect())

    def set_hover_payload(self, hover_points: list[dict], image_width: int, image_height: int) -> None:
        self._hover_points = hover_points
        self._image_width = image_width
        self._image_height = image_height
        self._hover_overlay.set_hover(None)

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
        self._update_hover(event.position())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton and self._end_canvas_pan is not None:
            self._end_canvas_pan()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_overlay.set_hover(None)
        super().leaveEvent(event)

    def eventFilter(self, watched, event):
        if watched is self.label:
            if event.type() == QEvent.Type.MouseMove:
                local = event.position()
                self._update_hover(QPointF(self.label.geometry().x() + local.x(), self.label.geometry().y() + local.y()))
            elif event.type() == QEvent.Type.Leave:
                self._hover_overlay.set_hover(None)
        return super().eventFilter(watched, event)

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

    def _update_hover(self, pos) -> None:
        if not self._hover_points or self._image_width <= 0 or self._image_height <= 0:
            self._hover_overlay.set_hover(None)
            return
        pix = self.label.pixmap()
        if pix is None or pix.isNull():
            self._hover_overlay.set_hover(None)
            return
        content_rect = self.label.geometry()
        x0 = content_rect.x() + max((content_rect.width() - self._image_width) // 2, 0)
        y0 = content_rect.y() + max((content_rect.height() - self._image_height) // 2, 0)
        local_x = float(pos.x()) - float(x0)
        local_y = float(pos.y()) - float(y0)
        if local_x < 0 or local_y < 0 or local_x > self._image_width or local_y > self._image_height:
            self._hover_overlay.set_hover(None)
            return
        best = None
        best_dist = None
        for point in self._hover_points:
            dx = float(point["px"]) - local_x
            dy = float(point["py"]) - local_y
            dist = (dx * dx) + (dy * dy)
            if best_dist is None or dist < best_dist:
                best_dist = dist
                best = point
        if best is None or best_dist is None or best_dist > 196:
            self._hover_overlay.set_hover(None)
            return
        self._hover_overlay.set_hover(
            QPointF(float(x0) + float(best["px"]), float(y0) + float(best["py"])),
            str(best["text"]),
        )


def name() -> str:
    return "Line Graph Test (Blit)"


def icon() -> str:
    return """
    <svg width="64" height="64" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="8" y="8" width="48" height="48" rx="10" fill="#142033"/>
      <path d="M15 42L24 33L32 35L49 19" stroke="#60A5FA" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
      <rect x="14" y="46" width="36" height="4" rx="2" fill="#E2E8F0" opacity="0.9"/>
    </svg>
    """.strip()


def props() -> dict:
    return {
        "name": "Line Graph Test (Blit)",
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
    return LineGraphTestWidget()


def compute_widget_data(props: dict, data: dict, report_progress, is_cancelled=None) -> dict:
    x_values = data.get("x_binding") or []
    legend_values = data.get("legend_binding") or []
    y_series = data.get("y_bindings") or []
    line_width = float(props.get("line_width", 1.75))
    width = max(int(props.get("_pybi_render_width", 800) or 800), 1)
    height = max(int(props.get("_pybi_render_height", 400) or 400), 1)

    if not x_values or not y_series:
        return {"error": "Drag one X column and at least one Y column into the component settings."}
    for series in y_series:
        if len(series) != len(x_values):
            return {"error": "X and Y columns must have the same number of values."}
    if legend_values and len(legend_values) != len(x_values):
        return {"error": "Legend column must have the same number of values as X."}

    figure = Figure(figsize=(width / 100.0, height / 100.0), dpi=100)
    figure.patch.set_facecolor("#101826")
    axes = figure.add_axes([0.06, 0.10, 0.92, 0.86])
    axes.set_facecolor("#101826")
    for spine in axes.spines.values():
        spine.set_color("#475569")
    axes.tick_params(colors="#CBD5E1", labelsize=8)
    axes.grid(color="#334155", alpha=0.45)

    report_progress(65)
    series_payload: list[dict] = []
    if legend_values:
        legend_order: list[object] = []
        for value in legend_values:
            if value not in legend_order:
                legend_order.append(value)
        total = max(len(y_series) * max(len(legend_order), 1), 1)
        done = 0
        for series_index, series in enumerate(y_series):
            if callable(is_cancelled) and is_cancelled():
                return {"cancelled": True}
            for legend_value in legend_order:
                xs = [x for x, legend in zip(x_values, legend_values) if legend == legend_value]
                ys = [y for y, legend in zip(series, legend_values) if legend == legend_value]
                label = str(legend_value) if len(y_series) == 1 else f"{legend_value} / Y{series_index + 1}"
                axes.plot(xs, ys, linewidth=line_width, label=label)
                series_payload.append({"label": label, "xs": xs, "ys": ys})
                done += 1
                report_progress(65 + int((done / total) * 25))
    else:
        for index, series in enumerate(y_series):
            if callable(is_cancelled) and is_cancelled():
                return {"cancelled": True}
            label = f"Y{index + 1}"
            axes.plot(x_values, series, linewidth=line_width, label=label)
            series_payload.append({"label": label, "xs": list(x_values), "ys": list(series)})
            report_progress(65 + int(((index + 1) / max(len(y_series), 1)) * 25))

    if props.get("x_label"):
        axes.set_xlabel(str(props.get("x_label")), color="#E2E8F0")
    if props.get("y_label"):
        axes.set_ylabel(str(props.get("y_label")), color="#E2E8F0")
    axes.legend(facecolor="#101826", edgecolor="#334155", labelcolor="#E2E8F0", fontsize=8)

    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    buf = canvas.buffer_rgba()
    hover_points: list[dict] = []
    for series in series_payload:
        label = str(series["label"])
        xs = series["xs"]
        ys = series["ys"]
        if not xs or not ys:
            continue
        transformed = axes.transData.transform(list(zip(xs, ys)))
        for index, (px, py) in enumerate(transformed):
            hover_points.append(
                {
                    "px": float(px),
                    "py": float(height - py),
                    "text": f"{label}\nx={xs[index]}\ny={ys[index]}",
                }
            )
    report_progress(100)
    return {
        "error": None,
        "width": width,
        "height": height,
        "rgba": bytes(buf),
        "hover_points": hover_points,
    }


def render_widget(widget: LineGraphTestWidget, props: dict, payload: dict, width: int, height: int) -> None:
    widget.resize(max(width, 1), max(height, 1))
    error = payload.get("error")
    if error:
        widget.label.setText(f"<div style='color:#FCA5A5;padding:8px;text-align:left'>{error}</div>")
        widget.label.setPixmap(QPixmap())
        return
    if payload.get("cancelled"):
        return
    image_width = int(payload.get("width", 0))
    image_height = int(payload.get("height", 0))
    rgba = payload.get("rgba", b"")
    if image_width <= 0 or image_height <= 0 or not rgba:
        widget.label.setText("<div style='color:#FCA5A5;padding:8px;text-align:left'>Render failed.</div>")
        widget.label.setPixmap(QPixmap())
        return
    image = QImage(rgba, image_width, image_height, image_width * 4, QImage.Format.Format_RGBA8888).copy()
    widget.label.setText("")
    widget.label.setPixmap(QPixmap.fromImage(image))
    widget.set_hover_payload(payload.get("hover_points", []), image_width, image_height)
