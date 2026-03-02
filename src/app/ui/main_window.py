from __future__ import annotations

from pathlib import Path
import traceback
from typing import Callable

from PySide6.QtCore import QByteArray, QObject, Qt, QSize, QThread, Signal, Slot
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..pages.canvas_page import CanvasPage
from ..pages.table_page import TablePage
from ..services.hdf5_import_service import (
    Hdf5GenerationError,
    ImportSelection,
    build_custom_datasource,
    build_datasource,
    empty_import_code,
)
from ..state.project_state import ProjectState
from ..widgets.add_data_dialog import AddDataDialog
from ..widgets.import_mode_dialog import ImportModeDialog


class TaskWorker(QObject):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], object]):
        super().__init__()
        self.fn = fn

    def run(self) -> None:
        try:
            self.completed.emit(self.fn())
        except Exception as exc:  # pragma: no cover - UI error path
            detail = str(exc).strip() or exc.__class__.__name__
            self.failed.emit(f"{detail}\n\n{traceback.format_exc()}")


class TaskBridge(QObject):
    def __init__(
        self,
        owner: "MainWindow",
        title: str,
        progress: QProgressDialog,
        thread: QThread,
        worker: TaskWorker,
        on_success: Callable[[object], None],
    ):
        super().__init__(owner)
        self.owner = owner
        self.title = title
        self.progress = progress
        self.thread = thread
        self.worker = worker
        self.on_success = on_success

    @Slot(object)
    def handle_completed(self, result: object) -> None:
        self.progress.close()
        self.thread.quit()
        self.on_success(result)

    @Slot(str)
    def handle_failed(self, message: str) -> None:
        self.progress.close()
        self.thread.quit()
        QMessageBox.critical(self.owner, self.title, message)

    @Slot()
    def cleanup(self) -> None:
        self.worker.deleteLater()
        self.thread.deleteLater()
        self.owner._task_bridges = [bridge for bridge in self.owner._task_bridges if bridge is not self]


class NavButton(QPushButton):
    def __init__(self, text: str):
        super().__init__(text)
        self.setCheckable(True)
        self.setMinimumHeight(34)
        self.setObjectName("navButton")
        self.setAutoDefault(False)
        self.setDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)


class SidebarButton(QToolButton):
    def __init__(self, icon: QIcon, tooltip: str):
        super().__init__()
        self.setObjectName("sidebarButton")
        self.setIcon(icon)
        self.setIconSize(QSize(16, 16))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedSize(30, 30)
        self.setToolTip(tooltip)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)


class PlaceholderView(QFrame):
    def __init__(self, title: str):
        super().__init__()
        layout = QVBoxLayout(self)
        label = QLabel(title)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        layout.addWidget(label)
        layout.addStretch()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("")
        self.resize(1440, 900)

        self.plugins_dir = Path(__file__).resolve().parents[3] / "visualizations"
        self.project_state = ProjectState()
        self._task_bridges: list[TaskBridge] = []

        self._file_button = NavButton("File")
        self._home_button = NavButton("Home")
        self._modeling_button = NavButton("Modeling")

        self._ribbon_sections = QStackedWidget()
        self._workspace_stack = QStackedWidget()
        self._body_stack = QStackedWidget()

        self._build_ui()
        self._wire_events()
        self._select_content_page(0)
        self._select_ribbon("home")
        self.project_state.project_path_changed.connect(self._update_file_status)

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_top_chrome())
        root_layout.addWidget(self._build_body(), 1)

        self.setCentralWidget(root)
        self._apply_styles()

    def _build_top_chrome(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        nav_bar = QFrame()
        nav_bar.setObjectName("navBar")
        nav_layout = QHBoxLayout(nav_bar)
        nav_layout.setContentsMargins(10, 6, 10, 6)
        nav_layout.setSpacing(6)

        nav_layout.addWidget(self._file_button)
        nav_layout.addWidget(self._home_button)
        nav_layout.addWidget(self._modeling_button)
        nav_layout.addStretch()

        self._ribbon_sections.addWidget(self._build_file_section())
        self._ribbon_sections.addWidget(self._build_home_section())
        self._ribbon_sections.addWidget(self._build_modeling_section())

        layout.addWidget(nav_bar)
        layout.addWidget(self._ribbon_sections)
        return container

    def _build_body(self) -> QWidget:
        self._body_stack.addWidget(self._build_workspace())
        self._body_stack.addWidget(self._build_file_page())
        return self._body_stack

    def _build_file_section(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("ribbonSection")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.addWidget(QLabel("Project file controls are on the File page."))
        layout.addStretch()
        return frame

    def _build_home_section(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("ribbonSection")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(12, 8, 12, 8)

        self.add_data_button = QToolButton()
        self.add_data_button.setObjectName("addDataButton")
        self.add_data_button.setText("Add Data")
        self.add_data_button.setIcon(self._make_add_data_icon())
        self.add_data_button.setIconSize(QSize(28, 28))
        self.add_data_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.add_data_button.setFixedSize(76, 68)
        self.add_data_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.refresh_data_button = QToolButton()
        self.refresh_data_button.setObjectName("addDataButton")
        self.refresh_data_button.setText("Refresh Data")
        self.refresh_data_button.setIcon(self._make_refresh_icon())
        self.refresh_data_button.setIconSize(QSize(28, 28))
        self.refresh_data_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.refresh_data_button.setFixedSize(88, 68)
        self.refresh_data_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        layout.addWidget(self.add_data_button)
        layout.addWidget(self.refresh_data_button)
        layout.addStretch()
        return frame

    def _build_modeling_section(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("ribbonSection")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.addWidget(QLabel("Modeling tools will go here."))
        layout.addStretch()
        return frame

    def _build_file_page(self) -> QWidget:
        frame = QWidget()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        title = QLabel("Project")
        title.setObjectName("filePageTitle")
        self.file_path_label = QLabel("Unsaved project")

        buttons = QHBoxLayout()
        self.new_project_button = QPushButton("New Project")
        self.open_project_button = QPushButton("Open Project")
        self.save_project_button = QPushButton("Save Project")
        self.save_as_project_button = QPushButton("Save Project As")
        for widget in (
            self.new_project_button,
            self.open_project_button,
            self.save_project_button,
            self.save_as_project_button,
        ):
            buttons.addWidget(widget)
        buttons.addStretch()

        layout.addWidget(title)
        layout.addWidget(self.file_path_label)
        layout.addLayout(buttons)
        layout.addStretch()
        return frame

    def _build_workspace(self) -> QWidget:
        container = QWidget()
        outer = QVBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QWidget()
        layout = QHBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("leftRail")
        sidebar.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        sidebar.setFixedWidth(42)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(6, 8, 6, 8)
        sidebar_layout.setSpacing(4)

        self.canvas_button = SidebarButton(self._make_histogram_icon(), "Canvas")
        self.table_button = SidebarButton(self._make_table_icon(), "Table")
        self.relationships_button = SidebarButton(self._make_relationship_icon(), "Relationships")

        self.canvas_button.clicked.connect(lambda: self._select_content_page(0))
        self.table_button.clicked.connect(lambda: self._select_content_page(1))
        self.relationships_button.clicked.connect(lambda: self._select_content_page(2))

        sidebar_layout.addWidget(self.canvas_button)
        sidebar_layout.addWidget(self.table_button)
        sidebar_layout.addWidget(self.relationships_button)
        sidebar_layout.addStretch()

        self.canvas_page = CanvasPage(self.plugins_dir, self.project_state)
        self.table_page = TablePage(self.project_state)
        self.footer_bar = self.canvas_page.build_footer()
        self.canvas_page.footer_changed.connect(self._sync_workspace_footer)

        self._workspace_stack.addWidget(self.canvas_page)
        self._workspace_stack.addWidget(self.table_page)
        self._workspace_stack.addWidget(PlaceholderView("Relationships page placeholder"))

        layout.addWidget(sidebar)
        layout.addWidget(self._workspace_stack, 1)

        outer.addWidget(body, 1)
        outer.addWidget(self.footer_bar)
        return container

    def _wire_events(self) -> None:
        self._file_button.clicked.connect(lambda: self._select_ribbon("file"))
        self._home_button.clicked.connect(lambda: self._select_ribbon("home"))
        self._modeling_button.clicked.connect(lambda: self._select_ribbon("modeling"))
        self.add_data_button.clicked.connect(self._handle_add_data)
        self.refresh_data_button.clicked.connect(self._handle_refresh_data)
        self.new_project_button.clicked.connect(self._new_project)
        self.open_project_button.clicked.connect(self._open_project)
        self.save_project_button.clicked.connect(self._save_project)
        self.save_as_project_button.clicked.connect(lambda: self._save_project(save_as=True))

    def _select_ribbon(self, section: str) -> None:
        mapping = {"file": 0, "home": 1, "modeling": 2}
        self._file_button.setChecked(section == "file")
        self._home_button.setChecked(section == "home")
        self._modeling_button.setChecked(section == "modeling")
        self._ribbon_sections.setCurrentIndex(mapping[section])

        if section == "file":
            self._body_stack.setCurrentIndex(1)
            return

        self._body_stack.setCurrentIndex(0)
        self._workspace_stack.setCurrentIndex(self._selected_sidebar_index())

    def _selected_sidebar_index(self) -> int:
        if self.relationships_button.isChecked():
            return 2
        if self.table_button.isChecked():
            return 1
        return 0

    def _select_content_page(self, index: int) -> None:
        buttons = [self.canvas_button, self.table_button, self.relationships_button]
        buttons[index].setChecked(True)
        if not self._file_button.isChecked():
            self._workspace_stack.setCurrentIndex(index)
        self.footer_bar.setVisible(index == 0 and not self._file_button.isChecked())
        self.project_state.project.workspace.active_sidebar_page = index
        if index == 0:
            self.canvas_page._sync_footer()

    def _sync_workspace_footer(self, page_text: str, zoom: int) -> None:
        labels = self.footer_bar.findChildren(QLabel, "canvasFooterLabel")
        if len(labels) >= 2:
            labels[0].setText(page_text)
            labels[1].setText(f"{zoom}%")

    def _update_file_status(self, path: str) -> None:
        self.file_path_label.setText(path or "Unsaved project")

    def _capture_workspace_state(self) -> None:
        workspace = self.project_state.project.workspace
        self.canvas_page.update_workspace_state(workspace)
        workspace.active_sidebar_page = self._selected_sidebar_index()

    def _apply_project_state(self) -> None:
        workspace = self.project_state.project.workspace
        self.canvas_page.apply_workspace_state(workspace)
        self.table_page.apply_workspace_state()
        self._select_content_page(min(workspace.active_sidebar_page, 2))

    def _new_project(self) -> None:
        self.project_state.new_project()
        self._apply_project_state()

    def _open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open Project", "", "PyBI Files (*.pybi)")
        if not path:
            return
        self.project_state.load(path)
        self._apply_project_state()

    def _save_project(self, save_as: bool = False) -> None:
        self._capture_workspace_state()
        target = self.project_state.project_path
        if save_as or not target:
            path, _ = QFileDialog.getSaveFileName(self, "Save Project", "", "PyBI Files (*.pybi)")
            if not path:
                return
            target = path
        self.project_state.save(target)

    def _handle_add_data(self) -> None:
        self._select_ribbon("home")
        self._select_content_page(1)

        dialog = AddDataDialog(self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return

        selection = dialog.selection()
        import_selection = ImportSelection(
            datasource_name=selection["datasource_name"],
            file_path=selection["file_path"],
            import_mode=selection["import_mode"],
        )

        mode_dialog = ImportModeDialog(empty_import_code(), self)
        if mode_dialog.exec() != mode_dialog.DialogCode.Accepted:
            return

        if mode_dialog.use_custom_code():
            import_selection.custom_code = mode_dialog.custom_code()
            datasource = build_custom_datasource(import_selection)
            self._finish_import_dialog(datasource)
            return

        self._run_busy_task(
            "Generating import tables...",
            lambda: build_datasource(import_selection),
            self._finish_import_dialog,
        )

    def _finish_import_dialog(self, datasource) -> None:
        self.project_state.add_datasource(datasource)
        self.table_page.activate_datasource(datasource.datasource_id)

    def _handle_refresh_data(self) -> None:
        cached_sources = self.project_state.cached_datasources()
        if not cached_sources:
            QMessageBox.information(self, "Refresh Data", "There are no cached HDF5 data sources to refresh.")
            return

        def refresh_all():
            refreshed = []
            for datasource in self.project_state.project.datasources:
                if datasource.import_mode == "cache":
                    from ..services.hdf5_import_service import refresh_cached_datasource

                    refreshed.append(refresh_cached_datasource(datasource))
                else:
                    refreshed.append(datasource)
            return refreshed

        self._run_busy_task("Refreshing cached data...", refresh_all, self._apply_refreshed_datasources)

    def _apply_refreshed_datasources(self, datasources) -> None:
        self.project_state.project.datasources = datasources
        self.project_state.project_changed.emit()
        self.project_state.datasources_changed.emit()

    def _run_busy_task(self, title: str, fn: Callable[[], object], on_success: Callable[[object], None]) -> None:
        progress = QProgressDialog(title, None, 0, 0, self)
        progress.setWindowTitle(title)
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setCancelButton(None)
        progress.show()

        thread = QThread(self)
        worker = TaskWorker(fn)
        worker.moveToThread(thread)
        bridge = TaskBridge(self, title, progress, thread, worker, on_success)
        self._task_bridges.append(bridge)

        worker.completed.connect(bridge.handle_completed)
        worker.failed.connect(bridge.handle_failed)
        thread.finished.connect(bridge.cleanup)
        thread.started.connect(worker.run)
        thread.start()

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget {
                font-family: Segoe UI;
                font-size: 10pt;
                background: #0b1220;
            }
            QFrame#navBar, QFrame#ribbonSection, QFrame#leftRail, QFrame#pageBar, QFrame#canvasStatusBar {
                border: 0;
                background: #0b1220;
            }
            QFrame#ribbonSection {
                background: #0f172a;
            }
            QStackedWidget {
                border: 0;
                background: #0b1220;
            }
            QPushButton {
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 6px 12px;
                color: #cbd5e1;
            }
            QPushButton:hover {
                background: #162033;
                color: #f8fafc;
            }
            QPushButton:pressed {
                background: #223047;
                color: #ffffff;
            }
            QPushButton:disabled {
                color: #64748b;
            }
            QPushButton#navButton {
                border: 0;
                border-radius: 4px;
                padding: 4px 10px;
                min-height: 28px;
                background: transparent;
                color: #a8b3c7;
            }
            QPushButton#navButton:hover {
                background: #223047;
                color: #f8fafc;
            }
            QPushButton#navButton:checked {
                background-color: #1e3a8a;
                color: #ffffff;
            }
            QPushButton#navButton:checked:hover {
                background: #2563eb;
                color: #ffffff;
            }
            QPushButton#navButton:pressed {
                background: #2b5fd9;
                color: #ffffff;
            }
            QToolButton {
                border-radius: 8px;
                margin: 0;
                padding: 0;
                border: 0;
                background: transparent;
                color: #cbd5e1;
            }
            QToolButton:hover {
                background: #162033;
                color: #f8fafc;
            }
            QToolButton:pressed {
                background: #223047;
                color: #ffffff;
            }
            QToolButton:disabled {
                color: #64748b;
            }
            QToolButton#sidebarButton {
                border-radius: 8px;
            }
            QToolButton#sidebarButton:hover {
                background: #162033;
            }
            QToolButton#sidebarButton:checked {
                background-color: #1e3a8a;
            }
            QToolButton#sidebarButton:checked:hover {
                background-color: #1d4ed8;
            }
            QLabel {
                background: transparent;
            }
            QTabWidget#rightTabs, QTabWidget#rightTabs QWidget {
                background: #0f172a;
            }
            QFrame#componentPanel, QFrame#componentPanel QWidget {
                background: #0f172a;
            }
            QTabWidget#componentEditorTabs, QTabWidget#componentEditorTabs QWidget {
                background: #0f172a;
            }
            QTabWidget#componentEditorTabs::pane {
                border: 0;
                top: 0px;
            }
            QScrollArea#componentFormScroll {
                border: 0;
                background: #0f172a;
            }
            QTabWidget#rightTabs::pane {
                border: 0;
                top: 0px;
            }
            QSplitter#componentSplitter::handle {
                background: #0b1220;
                height: 2px;
            }
            QTabBar::tab {
                background: #111827;
                border: 0;
                padding: 6px 10px;
                margin: 2px 2px 0 0;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                color: #94a3b8;
            }
            QTabBar::tab:selected {
                background: #1a2436;
                color: #f8fafc;
            }
            QTabBar::tab:hover:!selected {
                background: #162033;
                color: #dbe4f0;
            }
            QSplitter#workspaceSplitter::handle, QSplitter#tablePageSplitter::handle {
                background: #0b1220;
                width: 2px;
            }
            QListWidget, QTreeWidget, QPlainTextEdit, QTableView, QHeaderView::section, QLineEdit {
                background: #0f172a;
                color: #dbe4f0;
            }
            QListWidget, QTreeWidget, QPlainTextEdit, QTableView, QLineEdit {
                border: 0;
                outline: 0;
            }
            QListWidget::item:selected, QTreeWidget::item:selected {
                background-color: #1f2937;
            }
            QTabBar#pageTabBar {
                background: transparent;
            }
            QTabBar#pageTabBar::tab {
                background: transparent;
                border: 0;
                min-height: 18px;
                padding: 1px 6px;
                margin: 0 4px 0 0;
                color: #94a3b8;
                font-size: 7.8pt;
            }
            QTabBar#pageTabBar::tab:selected {
                background: #1a2436;
                color: #f8fafc;
            }
            QTabBar#pageTabBar::tab:hover {
                background: #223047;
                color: #dbe4f0;
            }
            QTabBar#pageTabBar QToolButton {
                border-radius: 4px;
                min-width: 18px;
                min-height: 18px;
                color: #a8b3c7;
            }
            QTabBar#pageTabBar QToolButton:hover {
                background: #334155;
                color: #f8fafc;
            }
            QToolButton#addPageButton {
                border: 0;
                padding: 0;
                min-width: 20px;
                min-height: 20px;
                border-radius: 4px;
            }
            QToolButton#addPageButton:hover,
            QToolButton#addPageButton:pressed {
                background: #334155;
            }
            QLabel#canvasFooterLabel {
                font-size: 7.8pt;
                color: #94a3b8;
            }
            QSlider::groove:horizontal {
                height: 3px;
                background: #243246;
                border-radius: 1px;
            }
            QSlider::handle:horizontal {
                width: 10px;
                margin: -4px 0;
                border-radius: 5px;
                background: #dbe4f0;
            }
            QToolButton#addDataButton {
                border: 1px solid #334155;
                background: #162033;
                color: #e5edf7;
                padding: 6px 6px 8px 6px;
                border-radius: 8px;
            }
            QToolButton#addDataButton:hover {
                border-color: #5b6b82;
                background: #1d2a40;
            }
            QLabel#filePageTitle {
                font-size: 16px;
                font-weight: 700;
            }
            """
        )

    def _make_histogram_icon(self) -> QIcon:
        return self._svg_icon(
            """
            <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
              <rect x="4" y="12" width="3" height="7" rx="1.2" fill="{color}"/>
              <rect x="10" y="8" width="3" height="11" rx="1.2" fill="{color}"/>
              <rect x="16" y="4" width="3" height="15" rx="1.2" fill="{color}"/>
            </svg>
            """
        )

    def _make_table_icon(self) -> QIcon:
        return self._svg_icon(
            """
            <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
              <rect x="4" y="4" width="16" height="16" rx="2.5" stroke="{color}" stroke-width="1.8" fill="none"/>
              <path d="M4 9.5H20M9.5 4V20M14.5 4V20" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>
            </svg>
            """
        )

    def _make_relationship_icon(self) -> QIcon:
        return self._svg_icon(
            """
            <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
              <circle cx="6" cy="6" r="2.5" fill="{color}"/>
              <circle cx="18" cy="6" r="2.5" fill="{color}"/>
              <circle cx="12" cy="18" r="2.5" fill="{color}"/>
              <path d="M8.5 6H15.5M7.5 8.2L10.5 15.2M16.5 8.2L13.5 15.2" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>
            </svg>
            """
        )

    def _make_add_data_icon(self) -> QIcon:
        return self._svg_icon(
            """
            <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
              <rect x="5" y="4" width="10" height="14" rx="2" stroke="{color}" stroke-width="1.8" fill="none"/>
              <path d="M17.5 9V17.5M13.5 13.25H21.5" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>
            </svg>
            """
        )

    def _make_refresh_icon(self) -> QIcon:
        return self._svg_icon(
            """
            <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
              <path d="M18 7V3.5M18 3.5H14.5M18 3.5L14.5 7" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>
              <path d="M18 12.5A6.5 6.5 0 1 1 12 5.5" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>
            </svg>
            """
        )

    def _svg_icon(self, svg: str) -> QIcon:
        icon = QIcon()
        for mode, color in (
            (QIcon.Mode.Normal, "#A8B3C7"),
            (QIcon.Mode.Active, "#F8FAFC"),
            (QIcon.Mode.Selected, "#FFFFFF"),
        ):
            renderer = QSvgRenderer(QByteArray(svg.format(color=color).encode("utf-8")))
            pixmap = QPixmap(48, 48)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
            icon.addPixmap(pixmap, mode)
        return icon
