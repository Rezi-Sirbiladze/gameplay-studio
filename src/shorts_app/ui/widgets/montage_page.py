"""Pestaña Montajes: elegir qué montaje, revisar sus trozos y crearlo. Cumple `MontageView`.

No decide nada: enseña lo que le pide el presenter y avisa de lo que hace el usuario.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFormLayout, QHBoxLayout,
                               QHeaderView, QMessageBox, QPushButton, QRadioButton, QSpinBox, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ...domain import Progress, format_hms
from ...domain.montage import (HEIGHTS, ORIGINAL_HEIGHT, MAX_PIECE_SECONDS, MAX_TARGET_MINUTES, MIN_PIECE_SECONDS, MIN_TARGET_MINUTES,
                               MontageKind, MontageOptions, MontagePiece)
from ..theme import Tone
from ..tinted import tint_text
from .common import SectionHeader, StatusLine, as_card, as_tooltip, help_icon, icon_button, label_with_help, muted_label
from .progress_panel import ProgressPanel

_HEADERS = ("", "Inicio", "Duración", "Qué es")
_KIND_TONES = {"accion": Tone.KIND_EXPLORE, "cine": Tone.KIND_CINEMATIC, "dialogo": Tone.KIND_DIALOGUE,
               "jefe": Tone.KIND_BOSS}

_FIGHTS_HELP = ("Un montaje a ritmo: abre con unos planos de cinemática y después salta de jugada en jugada "
                "(rachas de golpes de 3 a 6 s) de las peleas contra enemigos normales, con transiciones rápidas, "
                "color marcado y zoom en las mejores. Nunca mete jefes (tienen sus Shorts) ni nada que "
                "ya esté en un Short.")
_STORY_HELP = ("Los momentos más intensos de cada cinemática, en orden y con fundidos rápidos: un tráiler de la "
               "historia del capítulo.")
_SUMMARY_HELP = ("El vídeo entero a cortes, en orden: cada pelea en su mejor jugada (3 a 5 s, hasta el remate), "
                 "cada jefe con su mejor jugada y el golpe de gracia con zoom y destello, y el momento de cada "
                 "cinemática. Aquí sí entra lo que está en Shorts. Dura lo que salga.")
_AUTO_HELP = ("Al terminar de generar los Shorts de un vídeo, la app crea sola el resumen (el que sube el "
              "botón de inicio). Nunca sustituye un montaje que ya exista: para rehacerlo, usa los botones "
              "de abajo.")
_ALL_HELP = ("Crea los tres montajes seguidos (peleas, historia y resumen) con los trozos que propone la app (lo que quites en la lista solo "
             "cuenta para «Crear el montaje»).")

class MontagePage(QWidget):
    options_changed = Signal()
    piece_toggled = Signal(int, bool)
    piece_activated = Signal(int)
    create_requested = Signal()
    create_all_requested = Signal()
    cancel_requested = Signal()
    open_result_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._painting = False          # mientras se pinta la tabla, sus cambios no son del usuario
        self._fights = QRadioButton("Peleas")
        self._story = QRadioButton("Historia (cinemáticas)")
        self._summary_kind = QRadioButton("Resumen (todo el vídeo)")
        self._kind_group = QButtonGroup(self)
        for button in (self._fights, self._story, self._summary_kind):
            self._kind_group.addButton(button)
        self._fights.setChecked(True)
        self._minutes = _spin(MIN_TARGET_MINUTES, MAX_TARGET_MINUTES, " min")
        self._piece = _spin(MIN_PIECE_SECONDS, MAX_PIECE_SECONDS, " s")
        self._dialogue = QCheckBox("Con las conversaciones")
        self._auto = QCheckBox("Crear el resumen solo al generar los Shorts")
        self._height = QComboBox()
        for height in HEIGHTS:
            self._height.addItem(f"{height}p" if height else "La del original", height)
        self._table = QTableWidget(0, len(_HEADERS))
        self._summary = muted_label("")
        self._message = StatusLine()
        self._create = icon_button("Crear el montaje", "film", primary=True)
        self._create_all = icon_button("Crear los tres", "wand-sparkles")
        self._create_all.setToolTip(as_tooltip(_ALL_HELP))
        self._cancel = QPushButton("Cancelar")
        self._cancel.setObjectName("danger")
        self._cancel.setVisible(False)
        self._result = StatusLine()
        self._open = icon_button("Ver el montaje", "play")
        self._open.setVisible(False)
        self._progress = ProgressPanel(title_text="Montaje")

        self._setup_table()
        for signal in (self._kind_group.buttonToggled, self._minutes.valueChanged, self._piece.valueChanged,
                       self._dialogue.toggled, self._height.currentIndexChanged,
                       self._auto.toggled):
            signal.connect(self._on_option_changed)
        self._table.itemChanged.connect(self._on_item_changed)
        self._table.cellDoubleClicked.connect(lambda row, _col: self.piece_activated.emit(row))
        self._create.clicked.connect(self.create_requested)
        self._create_all.clicked.connect(self.create_all_requested)
        self._cancel.clicked.connect(self.cancel_requested)
        self._open.clicked.connect(self.open_result_requested)
        self._build_layout()

    # --- MontageView ---------------------------------------------------------------------
    def montage_options(self) -> MontageOptions:
        return MontageOptions(
            kind=self._kind(),
            reel_minutes=self._minutes.value(), max_cut=self._piece.value(),
            include_dialogue=self._dialogue.isChecked(),
            output_height=int(self._height.currentData() or ORIGINAL_HEIGHT), auto_after_shorts=self._auto.isChecked())

    def set_montage_options(self, options: MontageOptions) -> None:
        self._painting = True
        {MontageKind.FIGHTS: self._fights, MontageKind.STORY: self._story,
         MontageKind.SUMMARY: self._summary_kind}.get(options.kind, self._summary_kind).setChecked(True)
        self._minutes.setValue(options.reel_minutes)
        self._piece.setValue(options.max_cut)
        self._dialogue.setChecked(options.include_dialogue)
        self._auto.setChecked(options.auto_after_shorts)
        index = self._height.findData(options.output_height)
        self._height.setCurrentIndex(max(index, 0))
        self._painting = False
        self._sync_kind()

    def show_pieces(self, pieces: List[MontagePiece], summary: str, message: str) -> None:
        self._painting = True
        self._table.setRowCount(len(pieces))
        for row, piece in enumerate(pieces):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            check.setCheckState(Qt.CheckState.Checked if piece.include else Qt.CheckState.Unchecked)
            kind = QTableWidgetItem(piece.label)
            tint_text(kind, _KIND_TONES.get(piece.kind, Tone.TEXT))
            cells = (check, QTableWidgetItem(format_hms(piece.start)), QTableWidgetItem(f"{piece.duration} s"), kind)
            for column, item in enumerate(cells):
                if column:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    item.setToolTip("Doble clic: verlo en el reproductor (pestaña Pines y capítulos)")
                if not piece.include and column:
                    tint_text(item, Tone.MUTED)
                self._table.setItem(row, column, item)
        self._painting = False
        self._summary.setText(summary)
        self._message.show_status(False if message else None, message)
        self._message.setVisible(bool(message))

    def set_can_create(self, enabled: bool, label: str) -> None:
        self._create.setEnabled(enabled)
        self._create.setText(label)

    def set_can_create_all(self, enabled: bool) -> None:
        self._create_all.setEnabled(enabled)

    def show_result(self, path: Optional[Path], text: str) -> None:
        self._result.show_status(True if path else (False if text else None), text)
        self._open.setVisible(path is not None)

    def set_running(self, running: bool) -> None:
        self._create.setVisible(not running)
        self._create_all.setVisible(not running)
        self._cancel.setVisible(running)
        self._options_card.setEnabled(not running)
        self._table.setEnabled(not running)

    def show_progress(self, progress: Progress) -> None:
        self._progress.show_progress(progress)

    def append_log(self, line: str) -> None:
        self._progress.append_log(line)

    def clear_log(self) -> None:
        self._progress.clear_log()

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self, "Montajes", message)

    def confirm(self, question: str) -> bool:
        return QMessageBox.question(self, "Montajes", question) == QMessageBox.StandardButton.Yes

    # --- privados ------------------------------------------------------------------------
    def _on_option_changed(self, *_args) -> None:
        if self._painting:
            return
        self._sync_kind()
        self.options_changed.emit()

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if not self._painting and item.column() == 0:
            self.piece_toggled.emit(item.row(), item.checkState() == Qt.CheckState.Checked)

    def _kind(self) -> MontageKind:
        if self._story.isChecked():
            return MontageKind.STORY
        if self._summary_kind.isChecked():
            return MontageKind.SUMMARY
        return MontageKind.FIGHTS

    def _sync_kind(self) -> None:
        """Cada tipo enseña solo sus opciones."""
        kind = self._kind()
        for widget in (self._minutes, self._minutes_label):
            widget.setVisible(kind is MontageKind.FIGHTS)
        for widget in (self._piece, self._piece_label):
            widget.setVisible(kind is not MontageKind.STORY)
        self._dialogue.setVisible(kind is MontageKind.STORY)

    def _setup_table(self) -> None:
        table = self._table
        table.setHorizontalHeaderLabels(_HEADERS)
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(len(_HEADERS) - 1, QHeaderView.ResizeMode.Stretch)

    def _build_layout(self) -> None:
        self._options_card = card = QWidget()
        as_card(card)
        kinds = QHBoxLayout()
        kinds.addWidget(self._fights)
        kinds.addWidget(help_icon(_FIGHTS_HELP))
        kinds.addSpacing(16)
        kinds.addWidget(self._story)
        kinds.addWidget(help_icon(_STORY_HELP))
        kinds.addSpacing(16)
        kinds.addWidget(self._summary_kind)
        kinds.addWidget(help_icon(_SUMMARY_HELP))
        kinds.addStretch()
        self._minutes_label = label_with_help("Duración", "Más o menos: se cogen las mejores peleas, de la más "
                                                          "intensa a la menos, hasta llegar a esto.")
        self._piece_label = label_with_help("Jugadas de hasta", "Lo que dura como mucho cada jugada (una racha de "
                                                     "golpes seguidos, de su primer golpe al último).")
        form = QFormLayout()
        form.addRow(self._minutes_label, self._minutes)
        form.addRow(self._piece_label, self._piece)
        form.addRow(label_with_help("Calidad", "Alto del vídeo horizontal. «La del original» no pierde detalle; con "
                                               "menos, tarda y ocupa menos."), self._height)
        auto_row = QHBoxLayout()
        auto_row.addWidget(self._auto)
        auto_row.addWidget(help_icon(_AUTO_HELP))
        auto_row.addStretch()
        layout = QVBoxLayout(card)
        layout.addLayout(auto_row)
        layout.addWidget(SectionHeader("Qué montaje", "Un vídeo horizontal a cortes. Peleas e historia, con lo que "
                                                      "NO sale en ningún Short; el resumen, con todo el vídeo. "
                                                      "Sale en la carpeta de salida, con un .txt que dice de "
                                                      "dónde es cada trozo."))
        layout.addLayout(kinds)
        layout.addLayout(form)
        layout.addWidget(self._dialogue)

        pieces_card = QWidget()
        as_card(pieces_card)
        actions = QHBoxLayout()
        actions.addWidget(self._create)
        actions.addWidget(self._create_all)
        actions.addWidget(self._cancel)
        actions.addStretch()
        result_row = QHBoxLayout()
        result_row.addWidget(self._result, stretch=1)
        result_row.addWidget(self._open)
        pieces_layout = QVBoxLayout(pieces_card)
        title_row = QHBoxLayout()
        title_row.addWidget(SectionHeader("Trozos", "Quita la marca de los que no quieras. Doble clic para "
                                                    "verlo en el reproductor."))
        title_row.addStretch()
        title_row.addWidget(self._summary)
        pieces_layout.addLayout(title_row)
        pieces_layout.addWidget(self._message)
        pieces_layout.addWidget(self._table, stretch=1)
        pieces_layout.addLayout(actions)
        pieces_layout.addLayout(result_row)

        left = QSplitter(Qt.Orientation.Vertical)
        left.addWidget(card)
        left.addWidget(self._progress)
        left.setSizes([250, 420])
        root = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(left)
        root.addWidget(pieces_card)
        root.setSizes([420, 560])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)


def _spin(low: int, high: int, suffix: str) -> QSpinBox:
    box = QSpinBox()
    box.setRange(low, high)
    box.setSuffix(suffix)
    box.setToolTip(as_tooltip(f"Entre {low} y {high}"))
    return box
