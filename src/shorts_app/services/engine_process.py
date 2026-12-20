"""`ShortsRunner` con QProcess: cada trabajo corre en un proceso aparte.

Así la UI nunca se congela, el motor no comparte estado con la app y se puede
cancelar de verdad (matando el proceso y sus ffmpeg).
"""
from __future__ import annotations

import subprocess
import sys

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment

from ..domain import EngineJob
from .contracts import ShortsRunner
from .engine_command import SRC_DIR, engine_program


class QProcessShortsRunner(ShortsRunner):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__()
        self._process = QProcess(parent)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._process.readyReadStandardOutput.connect(self._read_output)
        self._process.finished.connect(self._finished)
        self._process.errorOccurred.connect(self._error)
        self._buffer = ""

    def start(self, job: EngineJob) -> None:
        if self.is_running():
            raise RuntimeError("Ya hay un trabajo en marcha.")
        program, fixed = engine_program(job.engine)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUNBUFFERED", "1")
        self._buffer = ""
        self._process.setProcessEnvironment(env)
        self._process.setWorkingDirectory(str(SRC_DIR))
        self._process.start(program, [*fixed, *job.args])

    def cancel(self) -> None:
        if not self.is_running():
            return
        # Matar el árbol entero: si no, los ffmpeg hijos seguirían trabajando.
        pid = self._process.processId()
        if sys.platform == "win32" and pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return
        if pid:
            subprocess.run(["pkill", "-KILL", "-P", str(pid)], capture_output=True)
        self._process.kill()

    def is_running(self) -> bool:
        return self._process.state() != QProcess.ProcessState.NotRunning

    def _read_output(self) -> None:
        data = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
        self._buffer += data.replace("\r\n", "\n")
        *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            self.on_output(line)

    def _finished(self, exit_code: int, status: QProcess.ExitStatus) -> None:
        if self._buffer:
            self.on_output(self._buffer)
            self._buffer = ""
        crashed = status == QProcess.ExitStatus.CrashExit
        self.on_finished(exit_code if not crashed else -1)

    def _error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.on_output(f"No se pudo lanzar el motor: {self._process.errorString()}")
            self.on_finished(-1)


