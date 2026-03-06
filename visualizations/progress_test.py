from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget


class ProgressTestWidget(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        self.status = QLabel("Idle")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.status.setStyleSheet("color:#E2E8F0;font-size:13px;")
        layout.addWidget(self.status)


def name() -> str:
    return "Progress Test"


def icon() -> str:
    return """
    <svg width="64" height="64" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="8" y="8" width="48" height="48" rx="10" fill="#142033"/>
      <circle cx="32" cy="32" r="14" stroke="#5EEAD4" stroke-width="4"/>
      <path d="M32 20V32L40 36" stroke="#F8FAFC" stroke-width="4" stroke-linecap="round"/>
    </svg>
    """.strip()


def props() -> dict:
    return {
        "name": "Progress Test",
        "steps": 20,
        "delay_ms": 120,
        "note_text": "",
        "enabled": True,
        "sample_binding": None,
    }


def editor_tabs() -> list[dict]:
    return [
        {
            "name": "Load Test",
            "fields": [
                {"key": "steps", "label": "Steps", "type": "int", "min": 2, "max": 400, "default": 20},
                {"key": "delay_ms", "label": "Delay (ms)", "type": "int", "min": 10, "max": 2000, "default": 120},
                {"key": "note_text", "label": "Note", "type": "str"},
                {"key": "sample_binding", "label": "Data Input", "type": "column"},
                {"key": "enabled", "label": "Enabled", "type": "bool"},
            ],
        }
    ]


def size_hints() -> dict:
    return {"min_cols": 5, "min_rows": 4, "default_cols": 7, "default_rows": 5}


def create_widget():
    return ProgressTestWidget()


def compute_widget_data(props: dict, data: dict, report_progress, is_cancelled=None) -> dict:
    enabled = bool(props.get("enabled", True))
    steps = max(2, int(props.get("steps", 20)))
    delay_ms = max(10, int(props.get("delay_ms", 120)))
    note_text = str(props.get("note_text", "")).strip()
    values = data.get("sample_binding") or []
    report_progress(5)
    if not enabled:
        report_progress(100)
        return {
            "steps": steps,
            "delay_ms": delay_ms,
            "note_text": note_text,
            "enabled": enabled,
            "sample_count": len(values),
        }
    for step in range(steps):
        if callable(is_cancelled) and is_cancelled():
            return {
                "steps": steps,
                "delay_ms": delay_ms,
                "note_text": note_text,
                "enabled": enabled,
                "sample_count": len(values),
                "cancelled": True,
            }
        time.sleep(delay_ms / 1000.0)
        report_progress(5 + int(((step + 1) / steps) * 95))
    return {
        "steps": steps,
        "delay_ms": delay_ms,
        "note_text": note_text,
        "enabled": enabled,
        "sample_count": len(values),
        "cancelled": False,
    }


def render_widget(widget: ProgressTestWidget, props: dict, payload: dict, width: int, height: int) -> None:
    widget.resize(max(1, width), max(1, height))
    steps = payload.get("steps", 0)
    delay_ms = payload.get("delay_ms", 0)
    enabled = bool(payload.get("enabled", True))
    note_text = str(payload.get("note_text", ""))
    sample_count = int(payload.get("sample_count", 0))
    cancelled = bool(payload.get("cancelled", False))
    total_s = (steps * delay_ms) / 1000.0
    if cancelled:
        widget.status.setText("Cancelled")
        return
    if not enabled:
        widget.status.setText(
            f"Disabled\nData rows: {sample_count}\n{note_text or '(no note)'}"
        )
        return
    widget.status.setText(
        f"Finished\n{steps} steps @ {delay_ms}ms\nTotal ~ {total_s:.2f}s\n"
        f"Data rows: {sample_count}\n{note_text or '(no note)'}"
    )

