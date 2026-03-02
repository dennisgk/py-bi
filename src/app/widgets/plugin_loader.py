from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType


@dataclass(slots=True)
class VisualizationPlugin:
    plugin_id: str
    name: str
    icon_svg: str
    props: dict
    size_hints: dict
    path: Path


def load_plugin_module(path: Path) -> ModuleType | None:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    if spec is None or spec.loader is None:
        return None

    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:
        return None
    return module


def discover_visualizations(directory: Path) -> list[VisualizationPlugin]:
    plugins: list[VisualizationPlugin] = []
    if not directory.exists():
        return plugins

    for path in sorted(directory.glob("*.py")):
        if path.name.startswith("_"):
            continue

        module = load_plugin_module(path)
        if module is None:
            continue

        icon_fn = getattr(module, "icon", None)
        props_fn = getattr(module, "props", None)
        size_hints_fn = getattr(module, "size_hints", None)
        name_fn = getattr(module, "name", None)
        if not callable(icon_fn) or not callable(props_fn):
            continue

        plugin_name = name_fn() if callable(name_fn) else path.stem.replace("_", " ").title()
        size_hints = size_hints_fn() if callable(size_hints_fn) else {}
        plugins.append(
            VisualizationPlugin(
                plugin_id=path.stem,
                name=plugin_name,
                icon_svg=icon_fn(),
                props=props_fn(),
                size_hints=size_hints,
                path=path,
            )
        )

    return plugins
