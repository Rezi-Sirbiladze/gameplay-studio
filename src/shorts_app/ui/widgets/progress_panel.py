"""Etapa actual, barra de progreso y registro del motor."""
from __future__ import annotations

from typing import Optional

from PySide6.QtGui import QFontDatabase, QTextCursor
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QProgressBar, QVBoxLayout, QWidget

from ...domain import Progress
from .common import as_card, section_label

MAX_LOG_LINES = 5000


class ProgressPanel(QWidget):
    def __init__(self, parent: Optional[QWidget] = None, title_text: str = "Progreso",
                 log_max_height: Optional[int] = None) -> None:
        super().__init__(parent)
        as_card(self)
        title = section_label(title_text)
        self._stage = QLabel("Sin nada en marcha")
        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(MAX_LOG_LINES)
        self._log.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self._log.setPlaceholderText("Aquí verás paso a paso lo que va haciendo el programa.")
        if log_max_height:
            self._log.setMaximumHeight(log_max_height)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(self._stage)
        layout.addWidget(self._bar)
        layout.addWidget(self._log, stretch=1)

    def show_progress(self, progress: Progress) -> None:
        self._stage.setText(progress.stage)
        if progress.percent is None:
            self._bar.setRange(0, 0)          # barra "ocupada" (indeterminada)
        else:
            self._bar.setRange(0, 100)
            self._bar.setValue(progress.percent)

    def append_log(self, line: str) -> None:
        self._log.appendPlainText(line)
        self._log.moveCursor(QTextCursor.MoveOperation.End)

    def clear_log(self) -> None:
        self._log.clear()
