from __future__ import annotations

from typing import Any

from .hdf5_import_service import materialize_table
from ..state.project_state import ProjectState


def resolve_column_values(project_state: ProjectState, binding: dict[str, Any] | None) -> list[Any]:
    if not binding:
        return []

    datasource_id = binding.get("datasource_id")
    table_key = binding.get("table_key")
    column_name = binding.get("column")
    if not datasource_id or not table_key or not column_name:
        return []

    datasource = next((item for item in project_state.project.datasources if item.datasource_id == datasource_id), None)
    if datasource is None:
        return []

    columns, rows = materialize_table(datasource, table_key)
    try:
        index = columns.index(column_name)
    except ValueError:
        return []
    return [row[index] for row in rows]
