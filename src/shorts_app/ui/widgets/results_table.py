"""Tabla de Shorts generados. Doble clic abre el clip; clic derecho, verlo o editarlo."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QMenu, QTableWidget, QTableWidgetItem, QWidget

from ..theme import icon

from ...domain import GeneratedClip

_HEADERS = ("Tipo", "Inicio", "Duración", "Archivo")


class _Item(QTableWidgetItem):
    """Celda que ordena por una clave propia (p. ej. segundos) y no por el texto."""

    def __init__(self, text: str, sort_key: object) -> None:
        super().__init__(text)
        self._sort_key = sort_key

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, _Item):
            return self._sort_key < other._sort_key
        return super().__lt__(other)


class ResultsTable(QTableWidget):
    clip_activated = Signal(Path)
    clip_edit_requested = Signal(Path)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(0, len(_HEADERS), parent)
        self.setHorizontalHeaderLabels(_HEADERS)
        self.verticalHeader().setVisible(False)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setAlternatingRowColors(True)
        self.setSortingEnabled(True)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(len(_HEADERS) - 1, QHeaderView.ResizeMode.Stretch)
        self.cellDoubleClicked.connect(self._activated)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.setToolTip("Doble clic: ver el Short · Clic derecho: editar su inicio y su fin")

    def selected_clip(self) -> Optional[Path]:
        item = self.item(self.currentRow(), 0) if self.currentRow() >= 0 else None
        return Path(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def show_clips(self, clips: List[GeneratedClip]) -> None:
        self.setSortingEnabled(False)
        self.setRowCount(len(clips))
        for row, clip in enumerate(clips):
            cells = (
                (clip.kind, clip.kind),
                (clip.start, _seconds(clip.start)),
                (f"{clip.duration_s} s", clip.duration_s),
                (clip.file.name, clip.file.name.lower()),
            )
            for col, (text, key) in enumerate(cells):
                item = _Item(text, key)
                item.setData(Qt.ItemDataRole.UserRole, str(clip.file))
                if not clip.exists:
                    item.setToolTip("No generado (solo análisis)")
                    item.setForeground(Qt.GlobalColor.gray)
                self.setItem(row, col, item)
        self.setSortingEnabled(True)

    def _menu(self, point: QPoint) -> None:
        item = self.itemAt(point)
        if item is None:
            return
        path = Path(item.data(Qt.ItemDataRole.UserRole))
        menu = QMenu(self)
        menu.addAction(icon("play"), "Ver", lambda: self.clip_activated.emit(path))
        edit = menu.addAction(icon("scissors"), "Editar inicio y fin…", lambda: self.clip_edit_requested.emit(path))
        edit.setEnabled(path.is_file())
        menu.exec(self.viewport().mapToGlobal(point))

    def _activated(self, row: int, _column: int) -> None:
        item = self.item(row, 0)
        if item:
            self.clip_activated.emit(Path(item.data(Qt.ItemDataRole.UserRole)))


def _seconds(hms: str) -> int:
    """'1:02:03' -> 3723 (0 si no se entiende)."""
    try:
        total = 0
        for part in hms.split(":"):
            total = total * 60 + int(part)
        return total
    except ValueError:
        return 0
