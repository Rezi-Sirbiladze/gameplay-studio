"""Reproductor de vídeo con la línea de tiempo de pines y los controles básicos.

Atajos (con el reproductor enfocado): Espacio = reproducir/pausa, ← / → = 5 s,
Mayús + ← / → = 1 s, , / . = 1 fotograma (pausa antes), [ / ] = más lento / más rápido,
F o doble clic en el vídeo = pantalla completa (Esc para salir).
(P, N y B los pone la pestaña de pines.)
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import QEvent, Qt, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication, QKeyEvent
from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QBoxLayout, QComboBox, QHBoxLayout, QToolTip, QVBoxLayout, QWidget

from ...domain import format_hms
from ...domain.chapters import format_timestamp
from .pin_timeline import PinTimeline
from ..theme import Tone
from ..tinted import set_icon
from .common import icon_button, muted_label

STEP = 5.0
FINE_STEP = 1.0
DEFAULT_FPS = 30.0                   # si el vídeo no dice sus fotogramas por segundo
SPEEDS = (0.25, 0.5, 1.0, 1.5, 2.0)


class VideoPlayer(QWidget):
    pin_requested = Signal()
    next_suggestion_requested = Signal()       # N / B: en pantalla completa los atajos de la
    previous_suggestion_requested = Signal()   # pestaña no llegan, así que los da el reproductor

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._player = QMediaPlayer(self)
        self._audio = QAudioOutput(self)
        self._audio.setVolume(0.6)
        self._player.setAudioOutput(self._audio)
        self._video = QVideoWidget()
        self._video.setMinimumHeight(240)
        self._player.setVideoOutput(self._video)

        self._timeline = PinTimeline()
        self._time = muted_label("0:00:00 / 0:00:00")
        self._play = icon_button("", "play", tooltip="Reproducir / pausa (Espacio)")
        self._back = back = icon_button("5 s", "rotate-ccw", tooltip="Atrás 5 s (←)")
        self._forward = forward = icon_button("5 s", "rotate-cw", tooltip="Adelante 5 s (→)")
        forward.setLayoutDirection(Qt.LayoutDirection.RightToLeft)   # icono a la derecha
        self._frame_back = icon_button("", "step-back", tooltip="1 fotograma atrás (,)")
        self._frame_forward = icon_button("", "step-forward", tooltip="1 fotograma adelante (.)")
        self._speed = QComboBox()
        for speed in SPEEDS:
            self._speed.addItem(f"{speed:g}×", speed)
        self._speed.setCurrentIndex(SPEEDS.index(1.0))
        self._speed.setToolTip("Velocidad de reproducción ([ más lento, ] más rápido)")
        self._speed.currentIndexChanged.connect(lambda i: self._player.setPlaybackRate(self._speed.itemData(i)))
        self._fps = DEFAULT_FPS
        self._pin = icon_button("Pin aquí", "map-pin", primary=True, tooltip="Marca este momento (P)")
        self._copy = icon_button("", "clipboard-copy", tooltip="Copiar el momento actual, p. ej. 1:31:43 (C)")
        self._copy.clicked.connect(self.copy_time)
        self._full = icon_button("", "maximize", tooltip="Pantalla completa (F o doble clic en el vídeo)")
        self._full.clicked.connect(self.toggle_full_screen)
        self._video.installEventFilter(self)   # doble clic en el vídeo
        self._full_window: Optional[QWidget] = None
        self._home: Optional[Tuple[QBoxLayout, int, int]] = None   # dónde volver al salir
        for button in (self._play, back, forward, self._frame_back, self._frame_forward, self._pin, self._speed,
                       self._full, self._copy):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # los atajos siguen en el reproductor

        self._play.clicked.connect(self.toggle_play)
        back.clicked.connect(lambda: self.step(-STEP))
        forward.clicked.connect(lambda: self.step(STEP))
        self._frame_back.clicked.connect(lambda: self.step_frames(-1))
        self._frame_forward.clicked.connect(lambda: self.step_frames(1))
        self._player.metaDataChanged.connect(self._on_metadata)
        self._pin.clicked.connect(self.pin_requested)
        self._timeline.seek_requested.connect(self.seek)
        self._player.positionChanged.connect(self._on_position)
        self._player.durationChanged.connect(self._on_duration)
        self._player.playbackStateChanged.connect(self._on_state)
        self._player.errorOccurred.connect(self._on_error)

        controls = QHBoxLayout()
        controls.addWidget(self._play)
        controls.addWidget(back)
        controls.addWidget(self._frame_back)
        controls.addWidget(self._frame_forward)
        controls.addWidget(forward)
        controls.addWidget(self._speed)
        controls.addSpacing(6)
        controls.addWidget(self._time)
        controls.addWidget(self._copy)
        controls.addStretch()
        controls.addWidget(self._full)
        controls.addWidget(self._pin)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._video, stretch=1)
        layout.addWidget(self._timeline)
        layout.addLayout(controls)
        self.set_enabled_controls(False)

    # --- API -----------------------------------------------------------------------------
    def load(self, path: Optional[Path]) -> None:
        self._player.stop()
        self._fps = DEFAULT_FPS
        self._player.setSource(QUrl.fromLocalFile(str(path)) if path else QUrl())
        self._player.setPlaybackRate(self._speed.currentData())
        self._timeline.set_position(0)
        self.set_enabled_controls(path is not None)

    def position(self) -> float:
        return self._player.position() / 1000

    def seek(self, seconds: float) -> None:
        self._player.setPosition(int(max(seconds, 0) * 1000))

    def step(self, seconds: float) -> None:
        self.seek(self.position() + seconds)

    def toggle_full_screen(self) -> None:
        """Saca el reproductor entero (vídeo, barra y botones) a una ventana a pantalla completa
        y lo devuelve a su sitio al salir."""
        if self._full_window is None:
            layout = self.parentWidget().layout() if self.parentWidget() else None
            if not isinstance(layout, QBoxLayout):
                return
            index = layout.indexOf(self)
            self._home = (layout, index, layout.stretch(index))
            self._full_window = window = _FullScreenWindow(on_close=self.toggle_full_screen)
            window.setWindowTitle("Pines")
            box = QVBoxLayout(window)
            box.setContentsMargins(12, 12, 12, 12)
            box.addWidget(self)
            window.showFullScreen()
            set_icon(self._full, "minimize")
            self._full.setToolTip("Salir de pantalla completa (Esc, F o doble clic)")
        else:
            layout, index, stretch = self._home
            window, self._full_window = self._full_window, None
            layout.insertWidget(index, self, stretch)   # primero devolverlo: cerrar la ventana no lo borra
            window.close()
            window.deleteLater()
            set_icon(self._full, "maximize")
            self._full.setToolTip("Pantalla completa (F o doble clic en el vídeo)")
        self.setFocus()

    def step_frames(self, frames: int) -> None:
        """Fotograma a fotograma: pausa primero (si no, el vídeo sigue y el salto no se ve)."""
        self._player.pause()
        self.seek(self.position() + frames / self._fps)

    def change_speed(self, delta: int) -> None:
        index = min(max(self._speed.currentIndex() + delta, 0), self._speed.count() - 1)
        self._speed.setCurrentIndex(index)

    def toggle_play(self) -> None:
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self._player.play()

    def pause(self) -> None:
        self._player.pause()

    def set_pins(self, pins: List[float], windows: List[Tuple[int, int]]) -> None:
        self._timeline.set_pins(pins, windows)

    def set_suggestions(self, suggestions: List[Tuple[int, Tone, str]]) -> None:
        self._timeline.set_suggestions(suggestions)

    def set_segments(self, segments: Sequence[Tuple[int, int, Tone, str]]) -> None:
        self._timeline.set_segments(segments)

    def copy_time(self) -> None:
        """Copia el momento actual en formato de capítulo de YouTube (04:35 o 01:05:58)."""
        text = format_timestamp(int(self.position()))
        QGuiApplication.clipboard().setText(text)
        QToolTip.showText(self._copy.mapToGlobal(self._copy.rect().bottomLeft()), f"Copiado: {text}", self._copy)

    def set_deaths(self, seconds: Sequence[int]) -> None:
        self._timeline.set_deaths(seconds)

    def set_intensity(self, volume: Sequence[float], peaks: Sequence[float]) -> None:
        self._timeline.set_intensity(volume, peaks)

    def set_enabled_controls(self, enabled: bool) -> None:
        for widget in (self._play, self._back, self._forward, self._frame_back, self._frame_forward,
                       self._speed, self._pin, self._timeline):
            widget.setEnabled(enabled)

    # --- teclado -------------------------------------------------------------------------
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (API de Qt)
        key, shift = event.key(), bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        actions = {
            Qt.Key.Key_Space: self.toggle_play,
            Qt.Key.Key_Left: lambda: self.step(-(FINE_STEP if shift else STEP)),
            Qt.Key.Key_Right: lambda: self.step(FINE_STEP if shift else STEP),
            Qt.Key.Key_Comma: lambda: self.step_frames(-1),
            Qt.Key.Key_Period: lambda: self.step_frames(1),
            Qt.Key.Key_BracketLeft: lambda: self.change_speed(-1),
            Qt.Key.Key_BracketRight: lambda: self.change_speed(1),
            Qt.Key.Key_F: self.toggle_full_screen,
            Qt.Key.Key_C: self.copy_time,
        }
        if self._full_window is not None:   # en pantalla completa también P, N, B y Esc
            actions.update({Qt.Key.Key_Escape: self.toggle_full_screen,
                            Qt.Key.Key_P: self.pin_requested.emit,
                            Qt.Key.Key_N: self.next_suggestion_requested.emit,
                            Qt.Key.Key_B: self.previous_suggestion_requested.emit})
        action = actions.get(key)
        if action:
            action()
        else:
            super().keyPressEvent(event)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (API de Qt)
        if watched is self._video and event.type() == QEvent.Type.MouseButtonDblClick:
            self.toggle_full_screen()
            return True
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus()
        super().mousePressEvent(event)

    # --- señales del reproductor -----------------------------------------------------------
    def _on_position(self, ms: int) -> None:
        self._timeline.set_position(ms / 1000)
        self._time.setText(f"{format_hms(ms / 1000)} / {format_hms(self._player.duration() / 1000)}")

    def _on_duration(self, ms: int) -> None:
        self._timeline.set_duration(ms / 1000)
        self._on_position(self._player.position())

    def _on_metadata(self) -> None:
        fps = self._player.metaData().value(QMediaMetaData.Key.VideoFrameRate)
        try:
            self._fps = float(fps) if fps and float(fps) > 0 else DEFAULT_FPS
        except (TypeError, ValueError):
            self._fps = DEFAULT_FPS

    def _on_state(self, state: QMediaPlayer.PlaybackState) -> None:
        set_icon(self._play, "pause" if state == QMediaPlayer.PlaybackState.PlayingState else "play")

    def _on_error(self, _error, message: str) -> None:
        self._time.setText(f"No se puede reproducir: {message}")


class _FullScreenWindow(QWidget):
    """Ventana negra a pantalla completa. Si se cierra desde el sistema (Alt+F4), avisa para
    que el reproductor vuelva a su sitio en vez de cerrarse con ella."""

    def __init__(self, on_close) -> None:
        super().__init__(None, Qt.WindowType.Window)
        self.setObjectName("fullScreen")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._on_close = on_close

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (API de Qt)
        if self.layout() and self.layout().count():   # aún tiene el reproductor dentro
            self._on_close()
        event.accept()
