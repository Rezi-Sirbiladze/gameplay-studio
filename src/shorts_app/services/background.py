"""`BackgroundTasks` con el QThreadPool de Qt (mismo puente que `video_inspector`)."""
from __future__ import annotations

from typing import Callable, Optional, TypeVar

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from .contracts import BackgroundTasks, PublishError

T = TypeVar("T")


class _Bridge(QObject):
    """Devuelve el resultado al hilo de la UI (las señales de Qt cruzan hilos de forma segura)."""

    done = Signal(object, object, str)


class _Task(QRunnable):
    def __init__(self, work: Callable[[], T], bridge: _Bridge, on_done: Callable[[Optional[T], str], None]) -> None:
        super().__init__()
        self._work, self._bridge, self._on_done = work, bridge, on_done

    def run(self) -> None:
        try:
            result = (self._work(), "")
        except PublishError as exc:
            result = (None, str(exc))
        except Exception as exc:   # noqa: BLE001 — cualquier fallo de red o librería se enseña, no tumba la app
            result = (None, f"{type(exc).__name__}: {exc}")
        try:
            self._bridge.done.emit(self._on_done, *result)
        except RuntimeError:
            pass   # la app se cerró mientras tanto: ya no hay a quién avisar


class QtBackgroundTasks(BackgroundTasks):
    def __init__(self) -> None:
        self._pool = QThreadPool.globalInstance()
        self._bridge = _Bridge()
        self._bridge.done.connect(lambda on_done, result, error: on_done(result, error))

    def run(self, work: Callable[[], T], on_done: Callable[[Optional[T], str], None]) -> None:
        self._pool.start(_Task(work, self._bridge, on_done))
