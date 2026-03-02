from __future__ import annotations

from pathlib import Path

import msgpack

from ..state.models import ProjectRecord


def save_project(path: Path, project: ProjectRecord) -> None:
    path = path.with_suffix(".pybi")
    packed = msgpack.packb(project.to_dict(), use_bin_type=True)
    path.write_bytes(packed)


def load_project(path: Path) -> ProjectRecord:
    payload = msgpack.unpackb(path.read_bytes(), raw=False)
    return ProjectRecord.from_dict(payload)
