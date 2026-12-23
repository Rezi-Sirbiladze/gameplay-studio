"""Pestaña de pines: reproductor arriba; abajo la lista de pines con sus opciones y,
al lado, el progreso y los clips recortados. Cumple el contrato `PinsView`."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QHBoxLayout, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget)

from ...domain import SEARCH_SECONDS, GeneratedClip, IntensityProfile, PinOptions, Progress, Suggestion, format_hms
from .progress_panel import ProgressPanel
from .results_table import ResultsTable
from .video_player import VideoPlayer
from ..theme import Tone, color
from ..tinted import set_item_icon
from .common import SectionHeader, as_card, as_tooltip, help_icon, icon_button, icon_label, muted_label

LOG_HEIGHT = 90


# Tono y nombre de cada tipo de tramo (lo da el análisis, como en Capítulos).
_KIND_LOOK = {
    "jefe": (Tone.KIND_BOSS, "combate de jefe"),
    "cine": (Tone.KIND_CINEMATIC, "cinemática"),
    "dialogo": (Tone.KIND_DIALOGUE, "conversación"),
    "explorar": (Tone.KIND_EXPLORE, "explorando"),
}


def _mark(tone: Tone, glyph: str) -> str:
    return f'<span style="color:{color(tone).name()}; font-size:12pt">{glyph}</span>'


def _legend() -> str:
    """Qué es cada cosa de encima y debajo de la barra, con los colores que usa ahora PinTimeline."""
    kinds = "<br>".join(f"&nbsp;&nbsp;{_mark(tone, '&#9679;')} {name.capitalize()}"
                        for tone, name in _KIND_LOOK.values())
    return as_tooltip(
        f"{_mark(Tone.VOLUME, '&#9646;')} Las barras grises son lo fuerte que suena el vídeo en cada momento.<br>"
        f"{_mark(Tone.TEXT, '&#9646;')} Lo que destaca encima es un golpe de sonido (un grito, una explosión): "
        "suena mucho más que justo antes y después, y ahí suele pasar algo.<br><br>"
        "La franja de color bajo la barra dice qué pasa en cada tramo:<br>"
        f"{kinds}<br><br>"
        "N / B saltan a los golpes de sonido más fuertes.<br><br>"
        "Las calaveras son muertes contra un jefe (la pantalla se va a negro y el "
        "combate vuelve a empezar). El menú de pausa no cuenta.<br><br>"
        "Pasa el ratón por la barra para ver el minuto y qué se oye.")


_SHORTCUTS = ("Espacio: reproducir / pausa\nP: poner un pin\nN / B: golpe de sonido fuerte siguiente / anterior\n"
              "← / →: 5 s\nMayús + ← / →: 1 s\n, / .: 1 fotograma atrás / adelante\n"
              "[ / ]: más lento / más rápido\nC: copiar el momento (para los capítulos)\nF o doble clic en el vídeo: pantalla completa (Esc para salir)")


class PinsPage(QWidget):
    pin_requested = Signal()
    pin_removed = Signal(int)
    pins_cleared = Signal()
    pin_activated = Signal(int)
    options_changed = Signal()
    next_suggestion_requested = Signal()
    previous_suggestion_requested = Signal()
    cut_requested = Signal()
    cancel_requested = Signal()
    clip_open_requested = Signal(Path)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._player = VideoPlayer()
        self._pins = QListWidget()
        self._pins.setToolTip("Doble clic: ir al pin · Supr: quitarlo")
        self._before = _seconds(0, 120)
        self._after = _seconds(0, 120)
        self._search = QCheckBox(f"Afinar: buscar lo más intenso cerca del pin (±{SEARCH_SECONDS} s)")
        self._search.setToolTip(as_tooltip("Si no clavaste el segundo exacto, centra el Short en el pico de ruido o "
                                "acción más cercano y lo alarga si la acción sigue. Necesita el análisis."))
        self._snap = QCheckBox("Empezar y acabar en un cambio de plano")
        self._snap.setToolTip(as_tooltip("Mueve el inicio y el final hasta ±3 s para no cortar a mitad de una toma. "
                              "Necesita el análisis."))
        self._cut = icon_button("Recortar", "scissors", primary=True)
        self._cancel = QPushButton("Cancelar")
        self._cancel.setObjectName("danger")
        self._cancel.setVisible(False)
        self._remove = icon_button("Quitar", "trash-2")
        self._clear = QPushButton("Quitar todos")
        self._progress = ProgressPanel(title_text="Recortes", log_max_height=LOG_HEIGHT)
        self._results = ResultsTable()

        self._player.pin_requested.connect(self.pin_requested)
        self._player.next_suggestion_requested.connect(self.next_suggestion_requested)
        self._player.previous_suggestion_requested.connect(self.previous_suggestion_requested)
        self._suggestions = muted_label("")
        self._legend = help_icon(_legend())
        self._legend.setVisible(False)
        self._prev_suggestion = icon_button("Anterior", "chevron-left", tooltip="Golpe de sonido fuerte anterior (B)")
        self._next_suggestion = icon_button("Siguiente", "chevron-right", tooltip="Golpe de sonido fuerte siguiente (N)")
        self._next_suggestion.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        for button in (self._prev_suggestion, self._next_suggestion):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._prev_suggestion.clicked.connect(self.previous_suggestion_requested)
        self._next_suggestion.clicked.connect(self.next_suggestion_requested)
        self._pins.itemDoubleClicked.connect(lambda item: self.pin_activated.emit(self._pins.row(item)))
        self._remove.clicked.connect(self._remove_selected)
        self._clear.clicked.connect(self.pins_cleared)
        self._cut.clicked.connect(self.cut_requested)
        self._cancel.clicked.connect(self.cancel_requested)
        self._results.clip_activated.connect(self.clip_open_requested)
        self._before.valueChanged.connect(self.options_changed)
        self._after.valueChanged.connect(self.options_changed)
        delete = QShortcut(QKeySequence(Qt.Key.Key_Delete), self._pins)
        delete.activated.connect(self._remove_selected)
        # P / N / B funcionan en toda la pestaña, no solo con el reproductor enfocado.
        for key, signal in ((Qt.Key.Key_P, self.pin_requested), (Qt.Key.Key_N, self.next_suggestion_requested),
                            (Qt.Key.Key_B, self.previous_suggestion_requested)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(signal)

        self._build_layout()

    @property
    def results_table(self) -> ResultsTable:
        """La lista de clips de pines (la ventana conecta su «Editar inicio y fin»)."""
        return self._results

    def refresh_colors(self) -> None:
        """Al cambiar de claro a oscuro: la leyenda lleva los colores escritos dentro."""
        self._legend.setToolTip(_legend())

    # --- PinsView ------------------------------------------------------------------------
    def load_video(self, path: Optional[Path]) -> None:
        self._player.load(path)
        self._hint.setText(path.name if path else
                           "Elige un vídeo (no una carpeta) en la columna de la izquierda.")

    def pause(self) -> None:
        self._player.pause()

    def current_position(self) -> float:
        return self._player.position()

    def seek(self, seconds: float) -> None:
        self._player.seek(seconds)
        self._player.setFocus()

    def show_pins(self, pins: List[float], windows: List[Tuple[int, int]]) -> None:
        self._pins.clear()
        for pin in pins:
            item = QListWidgetItem(format_hms(pin, tenths=True))
            set_item_icon(item, "map-pin", Tone.ACCENT)
            self._pins.addItem(item)
        self._player.set_pins(pins, windows)
        self._pins_title.setText(f"Pines ({len(pins)})")

    def show_suggestions(self, suggestions: List[Suggestion], message: str) -> None:
        self._player.set_suggestions([(s.second, *_KIND_LOOK.get(s.kind, _KIND_LOOK["explorar"]))
                                      for s in suggestions])
        self._suggestions.setText(message)
        for button in (self._prev_suggestion, self._next_suggestion):
            button.setVisible(bool(suggestions))

    def show_intensity(self, profile: Optional[IntensityProfile], deaths: Sequence[int] = (),
                       segments: Sequence[Tuple[int, int, str]] = ()) -> None:
        self._player.set_intensity(profile.volume if profile else (), profile.peaks if profile else ())
        self._player.set_deaths(deaths)
        look = _KIND_LOOK
        self._player.set_segments([(start, end, *look.get(kind, look["explorar"])) for start, end, kind in segments])
        self._legend.setVisible(profile is not None)

    def pin_options(self) -> PinOptions:
        return PinOptions(before=self._before.value(), after=self._after.value(), snap=self._snap.isChecked(),
                          search=self._search.isChecked())

    def set_pin_options(self, options: PinOptions) -> None:
        self._before.setValue(options.before)
        self._after.setValue(options.after)
        self._snap.setChecked(options.snap)
        self._search.setChecked(options.search)

    def set_running(self, running: bool) -> None:
        self._cut.setVisible(not running)
        self._cancel.setVisible(running)
        for widget in (self._remove, self._clear, self._before, self._after, self._snap, self._search):
            widget.setEnabled(not running)

    def set_can_cut(self, enabled: bool, label: str) -> None:
        self._cut.setEnabled(enabled)
        self._cut.setText(label)

    def show_progress(self, progress: Progress) -> None:
        self._progress.show_progress(progress)

    def append_log(self, line: str) -> None:
        self._progress.append_log(line)

    def clear_log(self) -> None:
        self._progress.clear_log()

    def show_results(self, clips: List[GeneratedClip]) -> None:
        self._results.show_clips(clips)

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self, "Pines", message)

    def confirm(self, question: str) -> bool:
        return QMessageBox.question(self, "Pines", question) == QMessageBox.StandardButton.Yes

    # --- privados ------------------------------------------------------------------------
    def _remove_selected(self) -> None:
        row = self._pins.currentRow()
        if row >= 0:
            self.pin_removed.emit(row)

    def _build_layout(self) -> None:
        self._hint = muted_label("Elige un vídeo (no una carpeta) en la columna de la izquierda.")
        keys = icon_label("Atajos de teclado", "keyboard")
        keys.setToolTip(_SHORTCUTS)
        header = QHBoxLayout()
        header.addWidget(self._hint, stretch=1)
        header.addWidget(keys)

        player_card = QWidget()
        as_card(player_card)
        player_layout = QVBoxLayout(player_card)
        player_layout.addLayout(header)
        player_layout.addWidget(self._player, stretch=1)
        suggestions_row = QHBoxLayout()
        suggestions_row.addWidget(self._suggestions)
        suggestions_row.addWidget(self._legend)
        suggestions_row.addStretch()
        suggestions_row.addWidget(self._prev_suggestion)
        suggestions_row.addWidget(self._next_suggestion)
        player_layout.addLayout(suggestions_row)

        pins_card = QWidget()
        as_card(pins_card)
        self._pins_title = SectionHeader("Pines (0)", "Pulsa P (o «Pin aquí») mientras ves el vídeo. "
                                                      "Doble clic en un pin para volver a él; Supr para quitarlo.")
        form = QFormLayout()
        form.addRow("Antes del pin", self._before)
        form.addRow("Después del pin", self._after)
        list_buttons = QHBoxLayout()
        list_buttons.addWidget(self._remove)
        list_buttons.addWidget(self._clear)
        actions = QHBoxLayout()
        actions.addWidget(self._cut)
        actions.addWidget(self._cancel)
        pins_layout = QVBoxLayout(pins_card)
        pins_layout.addWidget(self._pins_title)
        pins_layout.addWidget(self._pins, stretch=1)
        pins_layout.addLayout(list_buttons)
        pins_layout.addLayout(form)
        pins_layout.addLayout(_with_help(self._search))
        pins_layout.addLayout(_with_help(self._snap))
        pins_layout.addLayout(actions)

        results_card = QWidget()
        as_card(results_card)
        results_layout = QVBoxLayout(results_card)
        self._progress.setContentsMargins(0, 0, 0, 0)            # ya va dentro de una tarjeta
        self._progress.layout().setContentsMargins(0, 0, 0, 0)
        results_layout.addWidget(self._progress)
        results_layout.addWidget(self._results, stretch=1)

        bottom = QSplitter(Qt.Orientation.Horizontal)
        bottom.addWidget(pins_card)
        bottom.addWidget(results_card)
        bottom.setSizes([280, 420])

        root = QSplitter(Qt.Orientation.Vertical)
        root.addWidget(player_card)
        root.addWidget(bottom)
        root.setSizes([400, 370])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(root)


def _with_help(box: QCheckBox) -> QHBoxLayout:
    """La casilla con un icono «?» que enseña su explicación (la misma que su tooltip)."""
    row = QHBoxLayout()
    row.setSpacing(6)
    row.addWidget(box)
    row.addWidget(help_icon(box.toolTip()))
    row.addStretch()
    return row


def _seconds(low: int, high: int) -> QSpinBox:
    box = QSpinBox()
    box.setRange(low, high)
    box.setSuffix(" s")
    return box
