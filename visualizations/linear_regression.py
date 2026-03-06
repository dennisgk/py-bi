from __future__ import annotations

from math import sqrt
from statistics import NormalDist, fmean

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


class LinearRegressionCanvas(FigureCanvasQTAgg):
    def __init__(self):
        self.figure = Figure()
        super().__init__(self.figure)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.figure.set_layout_engine(None)
        self.main_axes = self.figure.add_axes([0.06, 0.10, 0.92, 0.86])
        self.qq_axes = None
        self._points: list[tuple[float, float]] = []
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

    def reset_axes(self, show_qq: bool) -> None:
        self.figure.clear()
        self.figure.patch.set_facecolor("#101826")
        if show_qq:
            grid = self.figure.add_gridspec(2, 1, height_ratios=[3.0, 1.7], hspace=0.26)
            self.main_axes = self.figure.add_subplot(grid[0, 0])
            self.qq_axes = self.figure.add_subplot(grid[1, 0])
        else:
            self.main_axes = self.figure.add_axes([0.06, 0.10, 0.92, 0.86])
            self.qq_axes = None
        self._style_axis(self.main_axes)
        if self.qq_axes is not None:
            self._style_axis(self.qq_axes)
        self._points = []
        self._hover_overlay.set_hover(None)

    def _style_axis(self, axis) -> None:
        axis.set_facecolor("#101826")
        for spine in axis.spines.values():
            spine.set_color("#475569")
        axis.tick_params(colors="#CBD5E1", labelsize=8)
        axis.grid(color="#334155", alpha=0.45)

    def _clear_hover(self) -> None:
        self._hover_overlay.set_hover(None)

    def _on_motion(self, event) -> None:
        if event.inaxes != self.main_axes or not self._points:
            self._clear_hover()
            return

        transformed = self.main_axes.transData.transform(self._points)
        best_index = None
        best_distance = None
        for index, (px, py) in enumerate(transformed):
            distance = (px - event.x) ** 2 + (py - event.y) ** 2
            if best_distance is None or distance < best_distance:
                best_distance = distance
                best_index = index
        if best_index is None or best_distance is None or best_distance > 196:
            self._clear_hover()
            return
        x_val, y_val = self._points[best_index]
        px, py = self.main_axes.transData.transform((x_val, y_val))
        qt_point = QPointF(float(px), float(self.height() - py))
        self._hover_overlay.set_hover(qt_point, f"x={x_val:.5g}\ny={y_val:.5g}")


class LinearRegressionWidget(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.canvas = LinearRegressionCanvas()
        layout.addWidget(self.canvas)

    def set_canvas_interaction_callbacks(self, begin_pan, wheel_scroll, update_pan, end_pan, native_gesture, global_to_viewport=None):
        self.canvas.set_canvas_interaction_callbacks(begin_pan, wheel_scroll, update_pan, end_pan, native_gesture, global_to_viewport)


def name() -> str:
    return "Linear Regression"


def icon() -> str:
    return """
    <svg width="64" height="64" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="8" y="8" width="48" height="48" rx="10" fill="#142033"/>
      <path d="M16 42L24 34L31 30L38 24L48 18" stroke="#F8FAFC" stroke-width="2.6" stroke-linecap="round"/>
      <circle cx="20" cy="38" r="2.8" fill="#5EEAD4"/>
      <circle cx="28" cy="32" r="2.8" fill="#5EEAD4"/>
      <circle cx="36" cy="26" r="2.8" fill="#5EEAD4"/>
      <circle cx="44" cy="20" r="2.8" fill="#5EEAD4"/>
    </svg>
    """.strip()


def props() -> dict:
    return {
        "name": "Linear Regression",
        "x_binding": None,
        "y_binding": None,
        "x_label": "",
        "y_label": "",
        "show_qq": False,
    }


def editor_tabs() -> list[dict]:
    return [
        {
            "name": "Regression",
            "fields": [
                {"key": "x_binding", "label": "X Column", "type": "column"},
                {"key": "y_binding", "label": "Y Column", "type": "column"},
                {"key": "show_qq", "label": "Show QQ Subplot", "type": "bool"},
                {"key": "x_label", "label": "X Label", "type": "str"},
                {"key": "y_label", "label": "Y Label", "type": "str"},
            ],
        }
    ]


def size_hints() -> dict:
    return {"min_cols": 7, "min_rows": 6, "default_cols": 10, "default_rows": 8}


def create_widget():
    return LinearRegressionWidget()


def compute_widget_data(props: dict, data: dict, report_progress) -> dict:
    show_qq = bool(props.get("show_qq", False))
    x_values = data.get("x_binding") or []
    y_values = data.get("y_binding") or []
    payload = {
        "error": None,
        "show_qq": show_qq,
        "x_label": str(props.get("x_label", "")),
        "y_label": str(props.get("y_label", "")),
        "points": [],
        "line_points": [],
        "line_label": "",
        "qq_theoretical": [],
        "qq_residuals": [],
        "qq_bounds": None,
    }
    report_progress(60)
    if not x_values or not y_values:
        payload["error"] = "Drag one X column and one Y column into the component settings."
        report_progress(100)
        return payload
    if len(x_values) != len(y_values):
        payload["error"] = "X and Y columns must have the same number of values."
        report_progress(100)
        return payload

    pairs: list[tuple[float, float]] = []
    total = max(len(x_values), 1)
    for x_raw, y_raw in zip(x_values, y_values):
        try:
            pairs.append((float(x_raw), float(y_raw)))
        except Exception:
            continue
        if len(pairs) % max(total // 10, 1) == 0:
            report_progress(60 + int((len(pairs) / total) * 15))
    if len(pairs) < 2:
        payload["error"] = "Need at least 2 numeric X/Y rows for regression."
        report_progress(100)
        return payload

    xs = [item[0] for item in pairs]
    ys = [item[1] for item in pairs]
    x_mean = fmean(xs)
    y_mean = fmean(ys)
    ss_xx = sum((x - x_mean) ** 2 for x in xs)
    if ss_xx == 0:
        payload["error"] = "X column has zero variance; linear regression is undefined."
        report_progress(100)
        return payload
    ss_xy = sum((x - x_mean) * (y - y_mean) for x, y in pairs)
    slope = ss_xy / ss_xx
    intercept = y_mean - slope * x_mean

    sorted_pairs = sorted(pairs, key=lambda pair: pair[0])
    x_sorted = [item[0] for item in sorted_pairs]
    y_hat_sorted = [slope * x + intercept for x in x_sorted]
    payload["points"] = list(zip(xs, ys))
    payload["line_points"] = list(zip(x_sorted, y_hat_sorted))
    payload["line_label"] = f"y = {slope:.4g}x + {intercept:.4g}"
    report_progress(85)

    if show_qq:
        residuals = [y - (slope * x + intercept) for x, y in pairs]
        residuals_sorted = sorted(residuals)
        mu = fmean(residuals_sorted)
        if len(residuals_sorted) > 1:
            variance = sum((value - mu) ** 2 for value in residuals_sorted) / (len(residuals_sorted) - 1)
            sigma = sqrt(max(variance, 0.0))
        else:
            sigma = 0.0
        normal = NormalDist()
        theoretical = []
        total = len(residuals_sorted)
        for index in range(total):
            p = (index + 0.5) / total
            z = normal.inv_cdf(p)
            theoretical.append(mu + (sigma * z))
        min_bound = min(theoretical[0], residuals_sorted[0])
        max_bound = max(theoretical[-1], residuals_sorted[-1])
        payload["qq_theoretical"] = theoretical
        payload["qq_residuals"] = residuals_sorted
        payload["qq_bounds"] = (min_bound, max_bound)
    report_progress(100)
    return payload


def render_widget(widget: LinearRegressionWidget, props: dict, payload: dict, width: int, height: int) -> None:
    widget.resize(max(width, 1), max(height, 1))
    canvas = widget.canvas
    show_qq = bool(payload.get("show_qq", False))
    canvas.reset_axes(show_qq=show_qq)
    axis = canvas.main_axes
    qq_axis = canvas.qq_axes

    error = payload.get("error")
    if error:
        color = "#F8FAFC" if "Drag one X" in error else "#FCA5A5"
        axis.text(0.02, 0.98, error, color=color, va="top", ha="left", wrap=True, transform=axis.transAxes)
        axis.set_xticks([])
        axis.set_yticks([])
        canvas._clear_hover()
        canvas.draw_idle()
        return

    points = payload.get("points", [])
    line_points = payload.get("line_points", [])
    axis.scatter([x for x, _ in points], [y for _, y in points], s=20, color="#5EEAD4", alpha=0.9, label="Observed")
    axis.plot([x for x, _ in line_points], [y for _, y in line_points], color="#F8FAFC", linewidth=1.8, label=str(payload.get("line_label", "Regression")))
    canvas._points = points

    if payload.get("x_label"):
        axis.set_xlabel(str(payload["x_label"]), color="#E2E8F0")
    if payload.get("y_label"):
        axis.set_ylabel(str(payload["y_label"]), color="#E2E8F0")
    axis.legend(facecolor="#101826", edgecolor="#334155", labelcolor="#E2E8F0", fontsize=8)

    if qq_axis is not None:
        theoretical = payload.get("qq_theoretical", [])
        residuals_sorted = payload.get("qq_residuals", [])
        qq_axis.scatter(theoretical, residuals_sorted, s=16, color="#5EEAD4", alpha=0.9)
        bounds = payload.get("qq_bounds")
        if bounds:
            min_bound, max_bound = bounds
            qq_axis.plot([min_bound, max_bound], [min_bound, max_bound], color="#F8FAFC", linewidth=1.1)
        qq_axis.set_xlabel("Theoretical Quantiles", color="#E2E8F0")
        qq_axis.set_ylabel("Residual Quantiles", color="#E2E8F0")
        qq_axis.set_title("QQ Plot (Residuals)", color="#E2E8F0", fontsize=9)

    canvas.draw_idle()

