from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..io.project_store import load_project, save_project
from ..services.hdf5_import_service import refresh_cached_datasource
from .models import DataSourceRecord, ProjectRecord


class ProjectState(QObject):
    project_changed = Signal()
    datasources_changed = Signal()
    project_path_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.project = ProjectRecord()
        self.project_path: str | None = None

    def set_project(self, project: ProjectRecord, path: str | None = None) -> None:
        self.project = project
        self.project_path = path
        self.project_changed.emit()
        self.datasources_changed.emit()
        self.project_path_changed.emit(path or "")

    def new_project(self) -> None:
        self.set_project(ProjectRecord(), None)

    def add_datasource(self, datasource: DataSourceRecord) -> None:
        self.project.datasources.append(datasource)
        self.project_changed.emit()
        self.datasources_changed.emit()

    def replace_datasource(self, datasource: DataSourceRecord) -> None:
        for index, item in enumerate(self.project.datasources):
            if item.datasource_id == datasource.datasource_id:
                self.project.datasources[index] = datasource
                self.project_changed.emit()
                self.datasources_changed.emit()
                return

    def cached_datasources(self) -> list[DataSourceRecord]:
        return [item for item in self.project.datasources if item.import_mode == "cache"]

    def refresh_cached_datasources(self) -> None:
        refreshed: list[DataSourceRecord] = []
        for datasource in self.project.datasources:
            refreshed.append(refresh_cached_datasource(datasource))
        self.project.datasources = refreshed
        self.project_changed.emit()
        self.datasources_changed.emit()

    def save(self, path: str | None = None) -> None:
        target = Path(path or self.project_path or "project.pybi")
        save_project(target, self.project)
        self.project_path = str(target)
        self.project_path_changed.emit(self.project_path)

    def load(self, path: str) -> None:
        project = load_project(Path(path))
        self.set_project(project, path)
