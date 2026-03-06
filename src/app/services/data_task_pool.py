from __future__ import annotations

import traceback
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThread, QThreadPool, Signal


class _TaskSignals(QObject):
    completed = Signal(object)
    failed = Signal(str)


class _TaskRunnable(QRunnable):
    def __init__(self, fn: Callable[[], object]):
        super().__init__()
        self.fn = fn
        self.signals = _TaskSignals()

    def run(self) -> None:
        try:
            self.signals.completed.emit(self.fn())
        except Exception as exc:  # pragma: no cover - UI error path
            detail = str(exc).strip() or exc.__class__.__name__
            self.signals.failed.emit(f"{detail}\n\n{traceback.format_exc()}")


class DataTaskPool(QObject):
    _instance: "DataTaskPool | None" = None

    def __init__(self):
        super().__init__()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max(2, QThread.idealThreadCount() - 1))
        self._active: set[_TaskRunnable] = set()

    @classmethod
    def instance(cls) -> "DataTaskPool":
        if cls._instance is None:
            cls._instance = DataTaskPool()
        return cls._instance

    def submit(
        self,
        fn: Callable[[], object],
        on_success: Callable[[object], None],
        on_failed: Callable[[str], None] | None = None,
    ) -> None:
        task = _TaskRunnable(fn)
        self._active.add(task)

        def _cleanup() -> None:
            self._active.discard(task)

        def _handle_completed(result: object) -> None:
            _cleanup()
            on_success(result)

        def _handle_failed(message: str) -> None:
            _cleanup()
            if on_failed is not None:
                on_failed(message)

        task.signals.completed.connect(_handle_completed)
        task.signals.failed.connect(_handle_failed)
        self._pool.start(task)
