from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import uuid

import h5py
import numpy as np

from ..state.models import DataSourceRecord, TableRecord


class Hdf5GenerationError(RuntimeError):
    pass


@dataclass(slots=True)
class ImportSelection:
    datasource_name: str
    file_path: str
    import_mode: str
    custom_code: str | None = None


def empty_import_code() -> str:
    return "\n".join(
        [
            "def tables():",
            "    return {}",
        ]
    )


def build_custom_datasource(selection: ImportSelection) -> DataSourceRecord:
    path = Path(selection.file_path)
    return DataSourceRecord(
        datasource_id=uuid.uuid4().hex,
        name=selection.datasource_name or path.stem,
        location_kind="local",
        source_type="hdf5",
        file_path=str(path),
        import_mode=selection.import_mode,
        import_code=selection.custom_code or empty_import_code(),
        tables=[],
        cached_file_bytes=path.read_bytes() if selection.import_mode == "cache" else None,
    )


def build_datasource(selection: ImportSelection) -> DataSourceRecord:
    path = Path(selection.file_path)
    with h5py.File(path, "r") as handle:
        tables = _discover_tables(handle)
        if not tables:
            raise Hdf5GenerationError("No importable HDF5 table structures were recognized.")

        import_code = selection.custom_code or generate_import_code(tables)

        for table in tables:
            if selection.import_mode == "cache":
                table.cached_rows = _materialize_table_rows(handle, table)

        cached_bytes = path.read_bytes() if selection.import_mode == "cache" else None

    return DataSourceRecord(
        datasource_id=uuid.uuid4().hex,
        name=selection.datasource_name or Path(selection.file_path).stem,
        location_kind="local",
        source_type="hdf5",
        file_path=str(path),
        import_mode=selection.import_mode,
        import_code=import_code,
        tables=tables,
        cached_file_bytes=cached_bytes,
    )


def refresh_cached_datasource(datasource: DataSourceRecord) -> DataSourceRecord:
    if datasource.source_type != "hdf5" or datasource.import_mode != "cache":
        return datasource

    selection = ImportSelection(
        datasource_name=datasource.name,
        file_path=datasource.file_path,
        import_mode=datasource.import_mode,
        custom_code=datasource.import_code,
    )
    refreshed = build_datasource(selection)
    refreshed.datasource_id = datasource.datasource_id
    return refreshed


def materialize_table(datasource: DataSourceRecord, table_key: str) -> tuple[list[str], list[list[Any]]]:
    table = next((item for item in datasource.tables if item.key == table_key), None)
    if table is None:
        raise Hdf5GenerationError(f"Unknown table key: {table_key}")

    if datasource.import_mode == "cache" and table.cached_rows is not None:
        return table.columns, table.cached_rows

    with h5py.File(datasource.file_path, "r") as handle:
        rows = _materialize_table_rows(handle, table)
    return table.columns, rows


def table_columns(datasource: DataSourceRecord, table_key: str) -> list[str]:
    table = next((item for item in datasource.tables if item.key == table_key), None)
    if table is None:
        raise Hdf5GenerationError(f"Unknown table key: {table_key}")
    return table.columns


def load_table_rows_chunk(
    datasource: DataSourceRecord,
    table_key: str,
    offset: int,
    limit: int,
) -> tuple[list[str], list[list[Any]], int]:
    table = next((item for item in datasource.tables if item.key == table_key), None)
    if table is None:
        raise Hdf5GenerationError(f"Unknown table key: {table_key}")

    if datasource.import_mode == "cache" and table.cached_rows is not None:
        return table.columns, table.cached_rows[offset : offset + limit], table.row_count

    with h5py.File(datasource.file_path, "r") as handle:
        rows = _materialize_table_rows_chunk(handle, table, offset, limit)
    return table.columns, rows, table.row_count


def generate_import_code(tables: list[TableRecord]) -> str:
    lines: list[str] = [
        "def tables():",
        "    return {",
    ]

    for table in tables:
        lines.append(f'        "{table.key}": {{')
        selector_exprs: list[str] = []

        for pc_index, selector_parent_path in enumerate(table.selector_parent_paths):
            group_expr = f"GroupSelector({_pattern_expression(selector_parent_path, selector_exprs)})"
            lines.append(f'            "PC{pc_index}": {group_expr},')
            selector_exprs.append(group_expr)

        path_expr = _pattern_expression(table.source_path_parts, selector_exprs)

        for axis in range(table.dimension_count):
            dim_expr = f"DimensionSelector({path_expr}, {axis})"
            lines.append(f'            "PC{len(selector_exprs)}": {dim_expr},')
            selector_exprs.append(dim_expr)

        dimension_exprs = selector_exprs[len(table.selector_parent_paths) :]
        selector_expr = f"[{', '.join(dimension_exprs)}]"
        lines.append(
            f'            "{table.data_column}": '
            f"ValueSelector({path_expr}, {selector_expr}),"
        )
        lines.append("        },")

    lines.append("    }")
    return "\n".join(lines)


def _discover_tables(handle: h5py.File) -> list[TableRecord]:
    signature_cache: dict[str, tuple[tuple[str, str, int], ...]] = {}
    repeated_parent_cache: dict[tuple[str, ...], bool] = {}
    grouped: dict[tuple[tuple[str, ...], str, int], list[list[str]]] = {}
    metadata: dict[tuple[tuple[str, ...], str, int], tuple[int, str, list[int], list[list[str]]]] = {}

    for dataset_path, dataset in _iter_datasets(handle):
        actual_parts = [part for part in dataset_path.strip("/").split("/") if part]
        selector_positions = _selector_positions_for_path(handle, actual_parts, signature_cache, repeated_parent_cache)
        pattern_parts = [("*" if index in selector_positions else part) for index, part in enumerate(actual_parts)]
        key = (tuple(pattern_parts), str(dataset.dtype), dataset.ndim)
        grouped.setdefault(key, []).append(actual_parts)
        metadata[key] = (
            dataset.ndim,
            dataset_path.split("/")[-1],
            selector_positions,
            [_selector_parent_path(pattern_parts, position) for position in selector_positions],
        )

    tables: list[TableRecord] = []
    for (pattern_parts, dtype, ndim), matched_paths in grouped.items():
        pattern = list(pattern_parts)
        row_count = 0
        for actual_parts in matched_paths:
            dataset = handle["/".join(actual_parts)]
            row_count += max(1, int(np.prod(dataset.shape or (1,))))

        _, name, selector_positions, selector_parent_paths = metadata[(pattern_parts, dtype, ndim)]
        key_parts = [part for part in pattern if part != "*"]
        key = "/".join(key_parts)
        columns = [f"PC{i}" for i in range(len(selector_positions) + ndim)] + [name]
        tables.append(
            TableRecord(
                key=key,
                name=name,
                folder_parts=key_parts[:-1],
                data_column=name,
                columns=columns,
                row_count=row_count,
                dtype=dtype,
                ndim=ndim,
                source_path_parts=pattern,
                repeated_group_path=[],
                repeated_group_names=[],
                group_selector_path=[],
                dimension_count=ndim,
                matched_dataset_paths=matched_paths,
                selector_positions=selector_positions,
                selector_parent_paths=selector_parent_paths,
            )
        )

    return sorted(tables, key=lambda item: item.key)


def _selector_positions_for_path(
    handle: h5py.File,
    actual_parts: list[str],
    signature_cache: dict[str, tuple[tuple[str, str, int], ...]],
    repeated_parent_cache: dict[tuple[str, ...], bool],
) -> list[int]:
    positions: list[int] = []
    for index in range(len(actual_parts) - 1):
        parent_parts = actual_parts[:index]
        parent_key = tuple(parent_parts)
        if parent_key not in repeated_parent_cache:
            parent = handle["/".join(parent_parts)] if parent_parts else handle
            child_groups = [name for name, value in parent.items() if isinstance(value, h5py.Group)]
            if len(child_groups) < 2:
                repeated_parent_cache[parent_key] = False
            else:
                signatures = [_group_signature(parent[name], signature_cache) for name in child_groups]
                repeated_parent_cache[parent_key] = bool(signatures and signatures[0] and all(signature == signatures[0] for signature in signatures[1:]))
        if repeated_parent_cache[parent_key]:
            positions.append(index)
    return positions


def _group_signature(
    group: h5py.Group,
    signature_cache: dict[str, tuple[tuple[str, str, int], ...]],
) -> tuple[tuple[str, str, int], ...]:
    if group.name in signature_cache:
        return signature_cache[group.name]
    schema: list[tuple[str, str, int]] = []
    for name, value in group.items():
        if isinstance(value, h5py.Dataset):
            schema.append((name, str(value.dtype), value.ndim))
        else:
            schema.append((name, "group", -1))
    signature_cache[group.name] = tuple(schema)
    return signature_cache[group.name]


def _selector_parent_path(pattern_parts: list[str], selector_position: int) -> list[str]:
    return list(pattern_parts[:selector_position])


def _iter_datasets(group: h5py.Group, prefix: str = ""):
    for key, value in group.items():
        next_prefix = "/".join(part for part in [prefix, key] if part)
        if isinstance(value, h5py.Dataset):
            yield next_prefix, value
        elif isinstance(value, h5py.Group):
            yield from _iter_datasets(value, next_prefix)


def _materialize_table_rows(handle: h5py.File, table: TableRecord) -> list[list[Any]]:
    rows: list[list[Any]] = []
    dataset_paths = table.matched_dataset_paths or [table.source_path_parts]
    for dataset_path in dataset_paths:
        dataset = handle["/".join(dataset_path)]
        prefix = [dataset_path[index] for index in table.selector_positions]
        rows.extend(_flatten_dataset_rows(dataset, prefix=prefix))
    return rows


def _materialize_table_rows_chunk(
    handle: h5py.File,
    table: TableRecord,
    offset: int,
    limit: int,
) -> list[list[Any]]:
    rows: list[list[Any]] = []
    remaining = limit
    consumed = 0
    dataset_paths = table.matched_dataset_paths or [table.source_path_parts]
    for dataset_path in dataset_paths:
        dataset = handle["/".join(dataset_path)]
        dataset_row_count = max(1, int(np.prod(dataset.shape or (1,))))
        if consumed + dataset_row_count <= offset:
            consumed += dataset_row_count
            continue

        local_offset = max(0, offset - consumed)
        local_limit = min(remaining, dataset_row_count - local_offset)
        prefix = [dataset_path[index] for index in table.selector_positions]
        rows.extend(_flatten_dataset_rows_chunk(dataset, prefix=prefix, offset=local_offset, limit=local_limit))
        remaining -= local_limit
        consumed += dataset_row_count
        if remaining <= 0:
            break
    return rows


def _flatten_dataset_rows(dataset: h5py.Dataset, prefix: list[Any]) -> list[list[Any]]:
    data = dataset[()]
    rows: list[list[Any]] = []
    if dataset.ndim == 0:
        rows.append(prefix + [_to_python_value(data)])
        return rows

    for index in np.ndindex(data.shape):
        value = data[index]
        rows.append(prefix + list(index) + [_to_python_value(value)])
    return rows


def _flatten_dataset_rows_chunk(
    dataset: h5py.Dataset,
    prefix: list[Any],
    offset: int,
    limit: int,
) -> list[list[Any]]:
    rows: list[list[Any]] = []
    data = dataset[()]
    if dataset.ndim == 0:
        if offset == 0 and limit > 0:
            rows.append(prefix + [_to_python_value(data)])
        return rows

    end = offset + limit
    flat_index = 0
    for index in np.ndindex(data.shape):
        if flat_index >= end:
            break
        if flat_index >= offset:
            rows.append(prefix + list(index) + [_to_python_value(data[index])])
        flat_index += 1
    return rows


def _to_python_value(value: Any) -> Any:
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _pattern_expression(parts: list[str], selector_exprs: list[str]) -> str:
    rendered: list[str] = []
    selector_index = 0
    for part in parts:
        if part == "*":
            rendered.append(selector_exprs[selector_index])
            selector_index += 1
        else:
            rendered.append(repr(part))
    return f"[{', '.join(rendered)}]"
