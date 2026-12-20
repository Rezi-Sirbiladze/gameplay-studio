"""Sigue un trabajo en segundo plano y lo refleja en la vista: log, etapa y barra.

Lo comparten las pestañas (automática, pines y publicar) para no repetir el mismo ciclo
"arrancar → leer líneas → terminar" en cada presenter.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, Protocol

from ..domain import EngineJob, Progress
from ..services.contracts import ShortsRunner
from ..services.progress_parser import ProgressParser


class LineParser(Protocol):
    def feed(self, line: str) -> Optional[Progress]: ...


class JobView(Protocol):
    def set_running(self, running: bool) -> None: ...
    def show_progress(self, progress: Progress) -> None: ...
    def append_log(self, line: str) -> None: ...
    def clear_log(self) -> None: ...


# (código de salida, carpeta de salida del trabajo)
FinishedCallback = Callable[[int, Path], None]


class JobMonitor:
    def __init__(self, runner: ShortsRunner, view: JobView, on_finished: FinishedCallback,
                 parser_factory: Callable[[], LineParser] = ProgressParser) -> None:
        self._runner = runner
        self._view = view
        self._on_finished = on_finished
        self._parser_factory = parser_factory   # cómo leer el progreso de ese programa
        self._parser: LineParser = parser_factory()
        self._output: Optional[Path] = None
        runner.on_output = self._output_line
        runner.on_finished = self._finished

    def is_running(self) -> bool:
        return self._runner.is_running()

    def start(self, job: EngineJob, output_dir: Path, first_stage: str) -> None:
        """La carpeta de salida se fija al empezar: si el usuario la cambia durante el
        trabajo, los resultados se siguen leyendo de la buena."""
        self._parser = self._parser_factory()
        self._output = output_dir
        self._view.clear_log()
        self._view.set_running(True)
        self._view.show_progress(Progress(first_stage, None))
        self._runner.start(job)

    def cancel(self) -> None:
        self._runner.cancel()

    def _output_line(self, line: str) -> None:
        self._view.append_log(line)
        progress = self._parser.feed(line)
        if progress:
            self._view.show_progress(progress)

    def _finished(self, exit_code: int) -> None:
        self._view.set_running(False)
        self._view.show_progress(Progress("Terminado", 100) if exit_code == 0
                                 else Progress("Detenido: mira el registro", 0))
        assert self._output is not None
        self._on_finished(exit_code, self._output)
