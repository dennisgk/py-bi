from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSlider, QSplitter, QStackedWidget, QTabBar, QTabWidget, QToolButton, QVBoxLayout, QWidget

from ..state.models import WorkspaceState
from ..widgets.canvas_view import CanvasScene, CanvasView
from ..widgets.component_tree import ComponentTree
from ..widgets.component_editor import ComponentEditor
from ..widgets.data_source_tree import DataSourceTree
from ..widgets.visualization_panel import VisualizationList
from ..state.project_state import ProjectState


class PlaceholderPanel(QFrame):
    def __init__(self, title: str):
        super().__init__()
        layout = QVBoxLayout(self)
        label = QLabel(title)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        layout.addWidget(label)
        layout.addStretch()


class PageTabBar(QTabBar):
    def __init__(self):
        super().__init__()
        self.setObjectName("pageTabBar")
        self.setDocumentMode(True)
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.TextElideMode.ElideNone)
        self.setMovable(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)


class CanvasPage(QWidget):
    footer_changed = Signal(str, int)

    def __init__(self, plugins_dir: Path, project_state: ProjectState):
        super().__init__()
        self._page_count = 0
        self._canvas_views: list[CanvasView] = []
        self._component_splitter_sizes = [260, 220]
        self.project_state = project_state

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.canvas_stack = QStackedWidget()

        self.right_tabs = QTabWidget()
        self.right_tabs.setObjectName("rightTabs")
        self.right_tabs.setMinimumWidth(260)
        self.right_tabs.setTabPosition(QTabWidget.TabPosition.North)
        self.right_tabs.setDocumentMode(True)
        self.right_tabs.addTab(PlaceholderPanel("Filters panel placeholder"), "Filters")
        self.right_tabs.addTab(VisualizationList(plugins_dir), "Visualizations")
        self.data_tree = DataSourceTree(project_state, show_columns=True, drag_columns=True)
        self.component_tree = ComponentTree()
        self.component_tree.component_selected.connect(self._select_component_from_tree)
        self.component_tree.reparent_requested.connect(self._reparent_component)
        self.right_tabs.addTab(self.data_tree, "Data")
        self.right_tabs.addTab(self.component_tree, "Components")

        self.component_editor = ComponentEditor()
        self.component_editor.cols_changed.connect(self._set_selected_cols)
        self.component_editor.rows_changed.connect(self._set_selected_rows)
        self.component_editor.prop_changed.connect(self._set_selected_prop)
        self.component_panel = QFrame()
        self.component_panel.setObjectName("componentPanel")
        component_layout = QVBoxLayout(self.component_panel)
        component_layout.setContentsMargins(0, 0, 0, 0)
        component_layout.setSpacing(0)
        component_layout.addWidget(self.component_editor)
        self.component_panel.hide()

        self.right_splitter = QSplitter(Qt.Orientation.Vertical)
        self.right_splitter.setObjectName("componentSplitter")
        self.right_splitter.setChildrenCollapsible(False)
        self.right_splitter.addWidget(self.right_tabs)
        self.right_splitter.addWidget(self.component_panel)
        self.right_splitter.setStretchFactor(0, 1)
        self.right_splitter.setStretchFactor(1, 0)
        self.right_splitter.setSizes(self._component_splitter_sizes)
        self.right_splitter.splitterMoved.connect(self._remember_component_splitter_sizes)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        canvas_column = QWidget()
        canvas_column_layout = QVBoxLayout(canvas_column)
        canvas_column_layout.setContentsMargins(0, 0, 0, 0)
        canvas_column_layout.setSpacing(0)
        canvas_column_layout.addWidget(self.canvas_stack, 1)
        canvas_column_layout.addWidget(self._build_page_bar())

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("workspaceSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(canvas_column)
        splitter.addWidget(self.right_splitter)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([1180, 280])

        content_layout.addWidget(splitter, 1)
        root.addWidget(content, 1)

        self._add_page()

    def _build_page_bar(self) -> QWidget:
        container = QFrame()
        container.setObjectName("pageBar")
        container.setFixedHeight(24)
        layout = QHBoxLayout(container)
        layout.setContentsMargins(6, 1, 6, 1)
        layout.setSpacing(4)

        self.page_tabs = PageTabBar()
        self.page_tabs.currentChanged.connect(self._set_current_page)

        self.add_page_button = QToolButton()
        self.add_page_button.setObjectName("addPageButton")
        self.add_page_button.setIcon(self._make_plus_icon())
        self.add_page_button.setIconSize(QSize(12, 12))
        self.add_page_button.setToolTip("Add page")
        self.add_page_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_page_button.clicked.connect(self._add_page)

        layout.addWidget(self.page_tabs, 1)
        layout.addWidget(self.add_page_button)
        return container

    def build_footer(self) -> QWidget:
        container = QFrame()
        container.setObjectName("canvasStatusBar")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(8, 3, 8, 3)
        layout.setSpacing(6)

        self.page_status = QLabel("Page 1 of 1")
        self.page_status.setObjectName("canvasFooterLabel")
        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("canvasFooterLabel")
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(25, 200)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(110)
        self.zoom_slider.valueChanged.connect(self._update_zoom)

        layout.addWidget(self.page_status)
        layout.addStretch()
        layout.addWidget(self.zoom_slider)
        layout.addWidget(self.zoom_label)
        return container

    def _add_page(self) -> None:
        self._page_count += 1
        canvas = CanvasView(self.project_state)
        canvas.set_scene(CanvasScene())
        canvas.selection_changed.connect(self._handle_selection_changed)
        canvas.item_changed.connect(self._handle_item_changed)
        canvas.structure_changed.connect(self._refresh_component_tree)
        canvas.zoom_changed.connect(lambda _value: self._sync_footer())
        self._canvas_views.append(canvas)
        self.canvas_stack.addWidget(canvas)

        index = self.page_tabs.addTab(f"P{self._page_count}")
        self.page_tabs.setCurrentIndex(index)
        self._set_current_page(index)

    def reset_pages(self) -> None:
        self.page_tabs.blockSignals(True)
        while self.page_tabs.count():
            self.page_tabs.removeTab(self.page_tabs.count() - 1)
        self.page_tabs.blockSignals(False)
        self._page_count = 0
        self._canvas_views.clear()
        while self.canvas_stack.count():
            widget = self.canvas_stack.widget(0)
            self.canvas_stack.removeWidget(widget)
            widget.deleteLater()

    def apply_workspace_state(self, workspace: WorkspaceState) -> None:
        self.reset_pages()
        self._component_splitter_sizes = list(workspace.component_splitter_sizes)
        page_states = workspace.canvas_pages or []
        for page_state in page_states:
            self._add_page()
            self._canvas_views[-1].restore_state(page_state)
        if self.page_tabs.count() == 0:
            self._add_page()
        self._set_current_page(min(workspace.active_page_index, self.page_tabs.count() - 1))
        self.right_splitter.setSizes(self._component_splitter_sizes)
        self._refresh_component_tree()

    def update_workspace_state(self, workspace: WorkspaceState) -> None:
        workspace.active_page_index = self.page_tabs.currentIndex()
        workspace.canvas_pages = [view.export_state() for view in self._canvas_views]
        workspace.component_splitter_sizes = list(self._component_splitter_sizes)

    def _set_current_page(self, index: int) -> None:
        if index < 0 or index >= self.canvas_stack.count():
            return
        self.canvas_stack.setCurrentIndex(index)
        if self.page_tabs.currentIndex() != index:
            self.page_tabs.setCurrentIndex(index)
        self._sync_footer()
        self._handle_selection_changed(self.current_canvas().selected_visualization_items())
        self._refresh_component_tree()

    def current_canvas(self) -> CanvasView:
        return self._canvas_views[self.canvas_stack.currentIndex()]

    def _update_zoom(self, value: int) -> None:
        self.current_canvas().set_zoom_percent(value)
        self._sync_footer()

    def _sync_footer(self) -> None:
        if not hasattr(self, "page_status"):
            return
        current_view = self.current_canvas()
        rounded_zoom = current_view.rounded_zoom_percent()
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(rounded_zoom)
        self.zoom_slider.blockSignals(False)
        self.page_status.setText(f"Page {self.canvas_stack.currentIndex() + 1} of {self._page_count}")
        self.zoom_label.setText(f"{rounded_zoom}%")
        self.footer_changed.emit(self.page_status.text(), rounded_zoom)

    def _handle_selection_changed(self, selection) -> None:
        items = selection if isinstance(selection, list) else []
        item = items[0] if len(items) == 1 else None
        self.component_editor.set_component(item)
        self._set_component_panel_visible(item is not None)

    def _handle_item_changed(self, item) -> None:
        if item is self.current_canvas().current_item():
            self.component_editor.set_component(item)
            self._set_component_panel_visible(True)
        self._refresh_component_tree()

    def _set_selected_prop(self, key: str, value) -> None:
        item = self.current_canvas().current_item()
        if item is not None:
            item.set_prop(key, value)

    def _set_selected_cols(self, value: int) -> None:
        item = self.current_canvas().current_item()
        if item is not None:
            item.set_cell_span(value, item.rows)

    def _set_selected_rows(self, value: int) -> None:
        item = self.current_canvas().current_item()
        if item is not None:
            item.set_cell_span(item.cols, value)

    def _set_component_panel_visible(self, visible: bool) -> None:
        if visible:
            self.component_panel.show()
            self.right_splitter.setSizes(self._component_splitter_sizes)
            return
        self._remember_component_splitter_sizes()
        self.component_panel.hide()
        self.right_splitter.setSizes([1, 0])

    def _remember_component_splitter_sizes(self) -> None:
        if not self.component_panel.isVisible():
            return
        sizes = self.right_splitter.sizes()
        if len(sizes) == 2 and sizes[1] > 0:
            self._component_splitter_sizes = sizes

    def _make_plus_icon(self) -> QIcon:
        pixmap = QPixmap(14, 14)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor("#D7DEE8"), 1.6)
        painter.setPen(pen)
        painter.drawLine(7, 2, 7, 12)
        painter.drawLine(2, 7, 12, 7)
        painter.end()
        return QIcon(pixmap)

    def _refresh_component_tree(self) -> None:
        items = [
            {"component_id": item.component_id, "name": item.name, "parent_id": item.parent_id}
            for item in self.current_canvas().visualization_items()
        ]
        self.component_tree.rebuild(items)

    def _select_component_from_tree(self, component_id: str) -> None:
        self.current_canvas().select_component(component_id)

    def _reparent_component(self, component_id: str, parent_id: str | None) -> None:
        self.current_canvas().reparent_component(component_id, parent_id)
