"""Ventana del editor de Shorts: el vídeo original alrededor del Short y su inicio y fin.

Cumple `ShortEditorView`: solo reproduce, pinta y avisa. Atajos: Espacio = reproducir/pausa,
← / → = 1 s, I = el inicio aquí, O = el fin aquí. Al reproducir, se para sola al llegar al
final del Short (para ver cómo acaba sin pasarse).
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QValidator
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy,
                               QSpinBox, QVBoxLayout, QWidget)

from ...domain import Progress, format_hms
from ..theme import Palette
from .common import StatusLine, icon_button, muted_label, set_button_icon
from .progress_panel import ProgressPanel

CONTEXT = 30          # s de vídeo que se enseñan antes y después del Short en la barra
STEP = 1.0
LOG_HEIGHT = 90


class ShortEditorDialog(QDialog):
    start_here_requested = Signal()
    end_here_requested = Signal()
    start_changed = Signal(int)
    end_changed = Signal(int)
    reset_requested = Signal()
    restore_requested = Signal()
    save_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Editar el Short")
        self.setModal(True)
        self.resize(980, 760)
        self._can_close: Callable[[], bool] = lambda: True
        self._closing = False           # cierre pedido por el presenter (ya decidido)
        self._painting = False
        self._end = 0

        self._player = QMediaPlayer(self)
        self._audio = QAudioOutput(self)
        self._audio.setVolume(0.6)
        self._player.setAudioOutput(self._audio)
        self._video = QVideoWidget()
        self._video.setMinimumHeight(300)
        self._player.setVideoOutput(self._video)
        self._bar = _RangeBar()
        self._time = muted_label("0:00:00")
        self._play = icon_button("", "play", tooltip="Reproducir / pausa (Espacio)")
        self._from_start = icon_button("Desde el inicio", "step-back", tooltip="Ver el Short desde el principio")
        self._near_end = icon_button("El final", "step-forward", tooltip="Ver los últimos 5 s del Short")
        self._start = _TimeSpin()
        self._end_box = _TimeSpin()
        self._start_here = icon_button("Inicio aquí", "arrow-down", tooltip="El Short empieza en este momento (I)")
        self._end_here = icon_button("Fin aquí", "arrow-down", tooltip="El Short acaba en este momento (O)")
        self._note = muted_label("")
        self._problem = StatusLine()
        self._save = icon_button("Guardar y volver a cortar", "scissors", primary=True)
        self._reset = icon_button("Deshacer cambios", "undo-2")
        self._restore = icon_button("Volver al original", "rotate-ccw",
                                    tooltip="Deja el Short como lo hizo el programa, antes de la primera edición")
        self._close = QPushButton("Cerrar")
        self._progress = ProgressPanel(title_text="Guardando", log_max_height=LOG_HEIGHT)
        self._progress.setVisible(False)
        for button in (self._play, self._from_start, self._near_end, self._start_here, self._end_here):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._player.positionChanged.connect(self._on_position)
        self._player.playbackStateChanged.connect(
            lambda state: set_button_icon(self._play, "pause" if state == QMediaPlayer.PlaybackState.PlayingState
                                          else "play"))
        self._bar.seek_requested.connect(self._seek)
        self._play.clicked.connect(self._toggle_play)
        self._from_start.clicked.connect(lambda: self._play_from(self._start.value()))
        self._near_end.clicked.connect(lambda: self._play_from(max(self._start.value(), self._end - 5)))
        self._start_here.clicked.connect(self.start_here_requested)
        self._end_here.clicked.connect(self.end_here_requested)
        self._start.valueChanged.connect(lambda v: None if self._painting else self.start_changed.emit(v))
        self._end_box.valueChanged.connect(lambda v: None if self._painting else self.end_changed.emit(v))
        self._save.clicked.connect(self.save_requested)
        self._reset.clicked.connect(self.reset_requested)
        self._restore.clicked.connect(self.restore_requested)
        self._close.clicked.connect(self.close)
        self._build_layout()

    def set_close_guard(self, guard: Callable[[], bool]) -> None:
        self._can_close = guard

    # --- ShortEditorView -----------------------------------------------------------------
    def open_editor(self, video: Path, title: str, start: int, end: int) -> None:
        self.setWindowTitle(f"Editar {title}")
        self._player.setSource(QUrl.fromLocalFile(str(video)))
        self._bar.set_window(max(0, start - CONTEXT), end + CONTEXT)
        self._progress.setVisible(False)
        self._seek(start)
        self.show()
        self.raise_()

    def show_edit(self, start: int, end: int, note: str, problem: str, changed: bool) -> None:
        self._painting = True
        self._start.setValue(start)
        self._end_box.setValue(end)
        self._painting = False
        self._end = end
        low, high = self._bar.window()
        if start < low or end > high:   # se movió fuera de lo que se veía: se amplía la barra
            self._bar.set_window(max(0, min(start, low) - CONTEXT // 2), max(end, high) + CONTEXT // 2)
        self._bar.set_range(start, end)
        self._note.setText(note)
        self._problem.show_status(False if problem else None, problem)
        self._save.setEnabled(changed and not problem)
        self._reset.setEnabled(changed)

    def show_can_restore(self, enabled: bool) -> None:
        self._restore.setVisible(enabled)

    def player_position(self) -> float:
        return self._player.position() / 1000

    def close_editor(self) -> None:
        self._closing = True
        self.close()

    def set_running(self, running: bool) -> None:
        if running:
            self._player.pause()
            self._progress.setVisible(True)
        for widget in (self._save, self._reset, self._restore, self._start, self._end_box, self._start_here,
                       self._end_here):
            widget.setEnabled(not running)
        self._close.setText("Cancelar" if running else "Cerrar")

    def show_progress(self, progress: Progress) -> None:
        self._progress.show_progress(progress)

    def append_log(self, line: str) -> None:
        self._progress.append_log(line)

    def clear_log(self) -> None:
        self._progress.clear_log()

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self.parentWidget() or self, "Editar el Short", message)

    def confirm(self, question: str) -> bool:
        return QMessageBox.question(self, "Editar el Short", question) == QMessageBox.StandardButton.Yes

    # --- Qt ------------------------------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (API de Qt)
        if self._closing or self._can_close():
            self._closing = False
            self._player.stop()
            self._player.setSource(QUrl())   # suelta el vídeo original
            event.accept()
        else:
            event.ignore()

    def reject(self) -> None:   # Esc: lo mismo que cerrar (pasa por la pregunta si está guardando)
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        actions = {
            Qt.Key.Key_Space: self._toggle_play,
            Qt.Key.Key_Left: lambda: self._seek(self.player_position() - STEP),
            Qt.Key.Key_Right: lambda: self._seek(self.player_position() + STEP),
            Qt.Key.Key_I: self.start_here_requested.emit,
            Qt.Key.Key_O: self.end_here_requested.emit,
        }
        action = actions.get(event.key())
        if action and not self._start.hasFocus() and not self._end_box.hasFocus():
            action()
        else:
            super().keyPressEvent(event)

    # --- privados ------------------------------------------------------------------------
    def _toggle_play(self) -> None:
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self._player.play()

    def _play_from(self, second: float) -> None:
        self._seek(second)
        self._player.play()

    def _seek(self, second: float) -> None:
        self._player.setPosition(int(max(second, 0) * 1000))

    def _on_position(self, ms: int) -> None:
        second = ms / 1000
        previous = self._bar.position()
        self._bar.set_position(second)
        self._time.setText(format_hms(second, tenths=True))
        playing = self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        if playing and previous < self._end <= second < self._end + 1:
            self._player.pause()   # al llegar al final del Short: así se ve cómo acaba

    def _build_layout(self) -> None:
        controls = QHBoxLayout()
        controls.addWidget(self._play)
        controls.addWidget(self._from_start)
        controls.addWidget(self._near_end)
        controls.addStretch()
        controls.addWidget(self._time)

        times = QFormLayout()
        start_row = QHBoxLayout()
        start_row.addWidget(self._start)
        start_row.addWidget(self._start_here)
        start_row.addStretch()
        end_row = QHBoxLayout()
        end_row.addWidget(self._end_box)
        end_row.addWidget(self._end_here)
        end_row.addStretch()
        times.addRow("Empieza", start_row)
        times.addRow("Acaba", end_row)

        buttons = QHBoxLayout()
        buttons.addWidget(self._save)
        buttons.addWidget(self._reset)
        buttons.addWidget(self._restore)
        buttons.addStretch()
        buttons.addWidget(self._close)

        layout = QVBoxLayout(self)
        layout.addWidget(self._video, stretch=1)
        layout.addWidget(self._bar)
        layout.addLayout(controls)
        layout.addLayout(times)
        layout.addWidget(self._note)
        layout.addWidget(self._problem)
        layout.addWidget(self._progress)
        layout.addLayout(buttons)
        hint = QLabel("Espacio: reproducir · ← →: 1 s · I: inicio aquí · O: fin aquí. "
                      "El Short anterior se guarda en la carpeta .ediciones de la salida.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)


class _TimeSpin(QSpinBox):
    """Segundos escritos como h:mm:ss (también acepta solo segundos)."""

    def __init__(self) -> None:
        super().__init__()
        self.setRange(0, 24 * 3600)
        self.setKeyboardTracking(False)   # cambia al pulsar Intro o salir, no con cada tecla
        self.setMinimumWidth(110)

    def textFromValue(self, value: int) -> str:  # noqa: N802 (API de Qt)
        return format_hms(value)

    def valueFromText(self, text: str) -> int:  # noqa: N802
        total = 0
        try:
            for part in text.strip().split(":"):
                total = total * 60 + int(part)
        except ValueError:
            return self.value()
        return total

    def validate(self, text: str, pos: int):  # noqa: D401 (API de Qt)
        cleaned = text.replace(":", "")
        state = QValidator.State.Acceptable if cleaned.isdigit() else (
            QValidator.State.Intermediate if not cleaned else QValidator.State.Invalid)
        return state, text, pos


class _RangeBar(QWidget):
    """Barra con un trozo del vídeo: el tramo del Short en ámbar y el cabezal. Clic = saltar."""

    seek_requested = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._low, self._high = 0, 1
        self._start, self._end = 0, 0
        self._position = 0.0

    def window(self):
        return self._low, self._high

    def set_window(self, low: int, high: int) -> None:
        self._low, self._high = low, max(high, low + 1)
        self.update()

    def set_range(self, start: int, end: int) -> None:
        self._start, self._end = start, end
        self.update()

    def position(self) -> float:
        return self._position

    def set_position(self, second: float) -> None:
        self._position = second
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (API de Qt)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(8, 16, self.width() - 16, self.height() - 22)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(Palette.RAISED))
        painter.drawRoundedRect(track, 4, 4)
        selected = QColor(Palette.ACCENT)
        selected.setAlpha(150)
        x0, x1 = self._x(self._start, track), self._x(self._end, track)
        painter.setBrush(selected)
        painter.drawRect(QRectF(x0, track.top(), max(x1 - x0, 1), track.height()))
        painter.setBrush(QColor(Palette.TEXT))
        x = self._x(self._position, track)
        painter.drawRect(QRectF(x - 1, 12, 2, self.height() - 14))
        painter.setPen(QColor(Palette.MUTED))
        painter.drawText(QRectF(8, 0, 120, 14), Qt.AlignmentFlag.AlignLeft, format_hms(self._low))
        painter.drawText(QRectF(self.width() - 128, 0, 120, 14), Qt.AlignmentFlag.AlignRight, format_hms(self._high))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        track_width = max(self.width() - 16, 1)
        ratio = min(max((event.position().x() - 8) / track_width, 0.0), 1.0)
        self.seek_requested.emit(self._low + ratio * (self._high - self._low))

    def _x(self, second: float, track: QRectF) -> float:
        ratio = (second - self._low) / (self._high - self._low)
        return track.left() + min(max(ratio, 0.0), 1.0) * track.width()
