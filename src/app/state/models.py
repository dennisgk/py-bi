from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class TableRecord:
    key: str
    name: str
    folder_parts: list[str]
    data_column: str
    columns: list[str]
    row_count: int
    dtype: str
    ndim: int
    source_path_parts: list[str]
    repeated_group_path: list[str]
    repeated_group_names: list[str]
    group_selector_path: list[str]
    dimension_count: int
    matched_dataset_paths: list[list[str]] = field(default_factory=list)
    selector_positions: list[int] = field(default_factory=list)
    selector_parent_paths: list[list[str]] = field(default_factory=list)
    cached_rows: list[list[Any]] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TableRecord:
        return cls(**data)


@dataclass(slots=True)
class DataSourceRecord:
    datasource_id: str
    name: str
    location_kind: str
    source_type: str
    file_path: str
    import_mode: str
    import_code: str
    tables: list[TableRecord] = field(default_factory=list)
    cached_file_bytes: bytes | None = None
    last_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["tables"] = [table.to_dict() for table in self.tables]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DataSourceRecord:
        payload = dict(data)
        payload["tables"] = [TableRecord.from_dict(item) for item in payload.get("tables", [])]
        return cls(**payload)


@dataclass(slots=True)
class VisualizationPlacement:
    component_id: str
    plugin_path: str
    name: str
    parent_id: str | None
    x: float
    y: float
    cols: int
    rows: int
    min_cols: int
    min_rows: int
    props: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VisualizationPlacement:
        payload = dict(data)
        payload.setdefault("component_id", "")
        payload.setdefault("parent_id", None)
        return cls(**payload)


@dataclass(slots=True)
class CanvasPageState:
    zoom_percent: float = 100.0
    center_x: float = 0.0
    center_y: float = 0.0
    items: list[VisualizationPlacement] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "zoom_percent": self.zoom_percent,
            "center_x": self.center_x,
            "center_y": self.center_y,
            "items": [item.to_dict() for item in self.items],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CanvasPageState:
        payload = dict(data)
        payload["items"] = [VisualizationPlacement.from_dict(item) for item in payload.get("items", [])]
        return cls(**payload)


@dataclass(slots=True)
class WorkspaceState:
    active_page_index: int = 0
    canvas_pages: list[CanvasPageState] = field(default_factory=lambda: [CanvasPageState()])
    component_splitter_sizes: list[int] = field(default_factory=lambda: [260, 220])
    table_splitter_sizes: list[int] = field(default_factory=lambda: [1080, 320])
    table_selection_path: list[str] = field(default_factory=list)
    active_sidebar_page: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_page_index": self.active_page_index,
            "canvas_pages": [page.to_dict() for page in self.canvas_pages],
            "component_splitter_sizes": list(self.component_splitter_sizes),
            "table_splitter_sizes": list(self.table_splitter_sizes),
            "table_selection_path": list(self.table_selection_path),
            "active_sidebar_page": self.active_sidebar_page,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkspaceState:
        payload = dict(data)
        payload["canvas_pages"] = [CanvasPageState.from_dict(item) for item in payload.get("canvas_pages", [])]
        return cls(**payload)


@dataclass(slots=True)
class ProjectRecord:
    version: int = 1
    datasources: list[DataSourceRecord] = field(default_factory=list)
    workspace: WorkspaceState = field(default_factory=WorkspaceState)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "datasources": [source.to_dict() for source in self.datasources],
            "workspace": self.workspace.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProjectRecord:
        payload = dict(data)
        payload["datasources"] = [DataSourceRecord.from_dict(item) for item in payload.get("datasources", [])]
        payload["workspace"] = WorkspaceState.from_dict(payload.get("workspace", {}))
        return cls(**payload)
