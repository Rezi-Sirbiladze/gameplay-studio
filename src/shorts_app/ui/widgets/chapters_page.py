"""Pestaña de capítulos: tabla editable (tiempo, icono, título) y el texto para YouTube.
Cumple el contrato `ChaptersView`; no decide nada (ver `ChaptersPresenter`)."""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QMessageBox,
                               QPlainTextEdit, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ...domain.chapters import ICONS, Chapter, format_timestamp
from .common import SectionHeader, as_card, StatusLine, icon_button, muted_label, section_label

_HEADERS = ("Tiempo", "Icono", "Título")
_TIME, _ICON, _TITLE = range(3)


class ChaptersPage(QWidget):
    title_edited = Signal(int, str)
    time_edited = Signal(int, str)
    icon_changed = Signal(int, str)
    add_requested = Signal()
    remove_requested = Signal(int)
    detect_requested = Signal()
    read_names_requested = Signal()
    copy_requested = Signal()
    jump_requested = Signal(float)     # ver ese momento en el reproductor (pestaña Pines)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._starts: List[int] = []
        self._message = muted_label("")
        self._table = QTableWidget(0, len(_HEADERS))
        self._table.setHorizontalHeaderLabels(_HEADERS)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                    | QAbstractItemView.EditTrigger.EditKeyPressed)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(_TIME, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(_ICON, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(_TITLE, QHeaderView.ResizeMode.Stretch)
        self._table.itemChanged.connect(self._on_item_changed)

        self._add = icon_button("Añadir aquí", "plus",
                                tooltip="Añade un capítulo en el momento del reproductor (pestaña Pines)")
        # Iconos solos (con su explicación al pasar el ratón): la columna es estrecha.
        self._remove = icon_button("", "trash-2", tooltip="Quitar el capítulo elegido")
        self._jump = icon_button("", "eye", tooltip="Ver en el vídeo el capítulo elegido")
        self._detect = icon_button("", "undo-2",
                                   tooltip="Vuelve a proponer los capítulos desde el análisis "
                                           "(se pierden los nombres escritos)")
        self._read_names = icon_button("", "scan-text",
                                       tooltip="Lee en el vídeo el nombre de los jefes que aún se llaman "
                                               "«Jefe N» (el texto junto a su barra de vida) y el de "
                                               "las zonas en los capítulos «Explorando» (el cartel "
                                               "que sale al entrar en un sitio nuevo)")
        self._names_message = muted_label("")
        self._names_message.setWordWrap(True)
        self._copy = icon_button("Copiar para YouTube", "clipboard-copy", primary=True)
        self._text = QPlainTextEdit()
        self._text.setReadOnly(True)
        self._problems = StatusLine()

        self._add.clicked.connect(self.add_requested)
        self._remove.clicked.connect(lambda: self._emit_for_row(self.remove_requested.emit))
        self._jump.clicked.connect(self._jump_to_selected)
        self._detect.clicked.connect(self.detect_requested)
        self._read_names.clicked.connect(self.read_names_requested)
        self._copy.clicked.connect(self.copy_requested)
        self._build_layout()

    # --- ChaptersView --------------------------------------------------------------------
    def show_chapters(self, chapters: List[Chapter], text: str, problems: List[str], message: str) -> None:
        selected = self._table.currentRow()
        self._starts = [c.start for c in chapters]
        self._table.blockSignals(True)   # repintar no es editar
        self._table.setRowCount(len(chapters))
        for row, chapter in enumerate(chapters):
            self._table.setItem(row, _TIME, QTableWidgetItem(format_timestamp(chapter.start)))
            self._set_icon(row, chapter.icon)
            self._table.setItem(row, _TITLE, QTableWidgetItem(chapter.title))
        self._table.blockSignals(False)
        if 0 <= selected < len(chapters):
            self._table.selectRow(selected)
        self._text.setPlainText(text)
        if problems:
            self._problems.show_status(False, "\n".join(problems))
        else:
            self._problems.show_status(True if chapters else None,
                                       "Cumple las reglas de YouTube." if chapters else "")
        self._message.setText(message)
        for widget in (self._add, self._remove, self._jump, self._copy):
            widget.setEnabled(bool(chapters))

    def show_names(self, available: bool, busy: bool, message: str) -> None:
        self._read_names.setVisible(available)
        self._read_names.setEnabled(not busy)
        self._names_message.setText(message)
        self._names_message.setVisible(bool(message))

    def copy_to_clipboard(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self._message.setText("Copiado: pégalo en la descripción del vídeo de YouTube.")

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self, "Capítulos", message)

    def confirm(self, question: str) -> bool:
        return QMessageBox.question(self, "Capítulos", question) == QMessageBox.StandardButton.Yes

    # --- privados ------------------------------------------------------------------------
    def _set_icon(self, row: int, icon: str) -> None:
        """Cada fila conserva su desplegable (se crea una vez): recrearlo mientras avisa de un
        cambio lo dejaría huérfano y pintado encima de la tabla."""
        box = self._table.cellWidget(row, _ICON)
        if not isinstance(box, QComboBox):
            box = QComboBox()
            for option in ICONS:
                box.addItem(option or "—", option)
            box.currentIndexChanged.connect(lambda i, r=row, b=box: self.icon_changed.emit(r, b.itemData(i)))
            self._table.setCellWidget(row, _ICON, box)
        box.blockSignals(True)
        box.setCurrentIndex(ICONS.index(icon) if icon in ICONS else 0)
        box.blockSignals(False)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == _TITLE:
            self.title_edited.emit(item.row(), item.text())
        elif item.column() == _TIME:
            self.time_edited.emit(item.row(), item.text())

    def _emit_for_row(self, emit) -> None:
        row = self._table.currentRow()
        if row >= 0:
            emit(row)

    def _jump_to_selected(self) -> None:
        row = self._table.currentRow()
        if 0 <= row < len(self._starts):
            self.jump_requested.emit(float(self._starts[row]))

    def _build_layout(self) -> None:
        buttons = QHBoxLayout()
        for button in (self._add, self._remove, self._jump, self._read_names, self._detect):
            buttons.addWidget(button)
        buttons.addStretch()

        table_card = QWidget()
        as_card(table_card)
        table_layout = QVBoxLayout(table_card)
        table_layout.addWidget(SectionHeader("Capítulos", "Doble clic en el tiempo, el icono o el título para "
                                                           "cambiarlo. Se guarda solo.<br><br>«Añadir aquí» "
                                                           "pone uno en el momento del vídeo de al lado."))
        table_layout.addWidget(self._message)
        table_layout.addWidget(self._table, stretch=1)
        table_layout.addWidget(self._names_message)
        table_layout.addLayout(buttons)

        text_card = QWidget()
        as_card(text_card)
        copy_row = QHBoxLayout()
        copy_row.addWidget(section_label("Texto para la descripción"))
        copy_row.addStretch()
        copy_row.addWidget(self._copy)
        text_layout = QVBoxLayout(text_card)
        text_layout.addLayout(copy_row)
        text_layout.addWidget(self._text, stretch=1)
        text_layout.addWidget(self._problems)

        # En columna, al lado del reproductor: la tabla arriba y el texto para YouTube abajo.
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(table_card)
        split.addWidget(text_card)
        split.setSizes([480, 300])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(split)
