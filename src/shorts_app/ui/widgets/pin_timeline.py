"""Línea de tiempo dibujada a mano: volumen y picos del análisis, barra, posición, pines,
tramo de cada clip y sugerencias.

Encima de la barra, una columna por píxel: gris = volumen; blanco = golpe de sonido (suena
mucho más que lo de alrededor). Debajo, una franja de color por tramo (explorar, jefe, cinemática,
conversación) y calaveras donde se murió contra un jefe. N / B saltan entre los golpes fuertes. Clic o arrastre = saltar a ese momento. Solo pinta y emite `seek_requested`.
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ...domain import bucket_max, format_hms
from ..theme import Palette, icon_pixmap

TRACK = QColor(Palette.RAISED)
PLAYED = QColor(Palette.MUTED)          # lo ya visto, discreto: el ámbar es para el cabezal y los pines
PIN = QColor(Palette.ACCENT)
HANDLE = QColor(Palette.ACCENT)
WINDOW = QColor(Palette.ACCENT)
WINDOW.setAlpha(70)                     # tramo que entrará en el clip de cada pin
VOLUME = QColor("#3d4454")
DEATH = QColor(Palette.TEXT)            # muerte contra un jefe: calavera bajo la franja
DEATH_ICON = 14
PEAK = QColor(Palette.TEXT)             # golpe de sonido: blanco, como el pico de un medidor de audio
MARGIN = 8
WAVE_HEIGHT = 44                        # alto de la zona de volumen y picos
COLUMN = 2                              # px por columna (1 px de barra + 1 de hueco)


class PinTimeline(QWidget):
    seek_requested = Signal(float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(58)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)     # para el tooltip con el tiempo
        self._duration = 0.0
        self._position = 0.0
        self._pins: List[float] = []
        self._windows: List[Tuple[int, int]] = []
        self._suggestions: List[Tuple[int, QColor, str]] = []   # segundo, color, qué es
        self._deaths: List[int] = []
        self._segments: List[Tuple[int, int, QColor, str]] = []   # inicio, fin, color, qué es
        self._volume: Sequence[float] = ()
        self._peaks: Sequence[float] = ()
        self._columns: Tuple[int, List[float], List[float]] = (0, [], [])   # caché por ancho

    def set_duration(self, seconds: float) -> None:
        self._duration = max(seconds, 0.0)
        self.update()

    def set_position(self, seconds: float) -> None:
        self._position = seconds
        self.update()

    def set_pins(self, pins: List[float], windows: List[Tuple[int, int]]) -> None:
        self._pins = list(pins)
        self._windows = list(windows)
        self.update()

    def set_suggestions(self, suggestions: List[Tuple[int, QColor, str]]) -> None:
        """Puntos bajo la barra: (segundo, color, nombre del tipo para el tooltip)."""
        self._suggestions = list(suggestions)
        self.update()

    def set_segments(self, segments: Sequence[Tuple[int, int, QColor, str]]) -> None:
        self._segments = list(segments)
        self.update()

    def set_deaths(self, seconds: Sequence[int]) -> None:
        self._deaths = list(seconds)
        self.update()

    def set_intensity(self, volume: Sequence[float], peaks: Sequence[float]) -> None:
        """Volumen y picos por segundo (0..1). Vacíos = sin análisis: la barra vuelve a ser fina."""
        self._volume, self._peaks = volume, peaks
        self._columns = (0, [], [])
        self.setFixedHeight(58 + (WAVE_HEIGHT + 6 if volume else 0))
        self.update()

    # --- pintar --------------------------------------------------------------------------
    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (API de Qt)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(MARGIN, self.height() - 38, self.width() - 2 * MARGIN, 6)
        painter.setPen(Qt.PenStyle.NoPen)
        if self._volume:
            self._paint_intensity(painter, QRectF(track.left(), track.top() - 8 - WAVE_HEIGHT,
                                                  track.width(), WAVE_HEIGHT))
        painter.setBrush(TRACK)
        painter.drawRoundedRect(track, 3, 3)
        if self._duration <= 0:
            return
        played = QRectF(track.left(), track.top(), track.width() * self._ratio(self._position), track.height())
        painter.setBrush(PLAYED)
        painter.drawRoundedRect(played, 3, 3)

        # Franja de tramos (jefe, cinemática, conversación) justo bajo la barra.
        for start, end, color, _name in self._segments:
            left = track.left() + track.width() * self._ratio(start)
            right = track.left() + track.width() * self._ratio(end)
            painter.setBrush(color)
            painter.drawRect(QRectF(left, track.bottom() + 2, max(right - left, 1.5), 6))

        painter.setBrush(WINDOW)
        for start, end in self._windows:
            left = track.left() + track.width() * self._ratio(start)
            right = track.left() + track.width() * self._ratio(end)
            painter.drawRoundedRect(QRectF(left, track.top() - 4, max(right - left, 2), track.height() + 8), 3, 3)


        # Muertes: una calavera bajo la franja, con una muesca fina que la une a su segundo.
        skull = icon_pixmap("skull", Palette.TEXT, DEATH_ICON)
        for second in self._deaths:
            x = track.left() + track.width() * self._ratio(second)
            painter.setBrush(QColor(Palette.TEXT))
            painter.drawRect(QRectF(x - 0.5, track.bottom() + 8, 1, 3))
            painter.drawPixmap(QPointF(x - DEATH_ICON / 2, track.bottom() + 11), skull)

        painter.setBrush(PIN)
        for pin in self._pins:
            x = track.left() + track.width() * self._ratio(pin)
            painter.drawPolygon(QPolygonF([QPointF(x - 5, 2), QPointF(x + 5, 2), QPointF(x, 12)]))
            painter.drawRect(QRectF(x - 0.75, 12, 1.5, track.top() - 12))

        # Cabezal: línea fina sobre la zona de volumen y círculo en la barra.
        painter.setBrush(HANDLE)
        if self._volume:
            painter.drawRect(QRectF(played.right() - 0.75, track.top() - 8 - WAVE_HEIGHT, 1.5, WAVE_HEIGHT + 8))
        painter.drawEllipse(QPointF(played.right(), track.center().y()), 7, 7)

    def _paint_intensity(self, painter: QPainter, area: QRectF) -> None:
        """Columnas de abajo arriba: el volumen en gris y, encima, la parte que es pico en verde."""
        volume, peaks = self._columns_for(int(area.width()) // COLUMN)
        if not volume:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)   # columnas nítidas, sin halo
        # El vídeo puede durar algo más que el análisis: las columnas cubren solo lo analizado.
        covered = min(len(self._volume) / self._duration, 1.0) if self._duration else 1.0
        step = area.width() * covered / len(volume)
        for i, (vol, peak) in enumerate(zip(volume, peaks)):
            x = area.left() + i * step
            height = max(vol * area.height(), 1.0)
            painter.setBrush(VOLUME)
            painter.drawRect(QRectF(x, area.bottom() - height, max(step - 1, 1), height))
            if peak > 0:
                painter.setBrush(PEAK)
                peak_height = max(peak * area.height(), 2.0)
                painter.drawRect(QRectF(x, area.bottom() - peak_height, max(step - 1, 1), peak_height))
        painter.restore()

    def _columns_for(self, count: int) -> Tuple[List[float], List[float]]:
        if self._columns[0] != count:
            self._columns = (count, bucket_max(self._volume, count), bucket_max(self._peaks, count))
        return self._columns[1], self._columns[2]

    def _ratio(self, seconds: float) -> float:
        return min(max(seconds / self._duration, 0.0), 1.0) if self._duration else 0.0

    # --- ratón ---------------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._seek_to(event.position().x())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._seek_to(event.position().x())
        elif self._duration > 0:
            self.setToolTip(self._describe(self._x_to_seconds(event.position().x())))

    def _describe(self, seconds: float) -> str:
        """Tooltip: el momento y, si hay análisis, qué se oye ahí (en palabras)."""
        text = format_hms(seconds)
        second = int(seconds)
        near = [name for s, _c, name in self._suggestions if abs(s - seconds) <= max(self._duration / 300, 2)]
        near = ["golpe de sonido fuerte (N / B)"] if near else []
        inside = [name for start, end, _c, name in self._segments if start <= seconds < end]
        if inside:
            text += f" · {inside[0]}"
        if near:
            text += f" · sugerencia: {near[0]}"
        if any(abs(d - seconds) <= max(self._duration / 300, 2) for d in self._deaths):
            text += " · muerte contra el jefe"
        if 0 <= second < len(self._volume):
            nearby = range(max(second - 1, 0), min(second + 2, len(self._peaks)))
            if any(self._peaks[t] > 0.3 for t in nearby):
                text += " · golpe de sonido"
            else:
                level = self._volume[second]
                text += " · " + ("suena fuerte" if level > 0.66 else "suena normal" if level > 0.33 else "tranquilo")
        return text

    def _seek_to(self, x: float) -> None:
        if self._duration > 0:
            self.seek_requested.emit(self._x_to_seconds(x))

    def _x_to_seconds(self, x: float) -> float:
        width = max(self.width() - 2 * MARGIN, 1)
        return min(max((x - MARGIN) / width, 0.0), 1.0) * self._duration
