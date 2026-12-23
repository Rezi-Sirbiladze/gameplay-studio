"""Los pasos del botón único, escritos en grande: la propia palabra es la barra de progreso.

Solo el contorno = pendiente; se rellena de izquierda a derecha según avanza; rellena = hecha;
el contorno tachado = falló; a media tinta = no hacía falta. El motivo sale al pasar el ratón.
En la ventana estrecha van una debajo de otra (`set_stacked`), que en una línea no se leen.
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QFontMetricsF, QPainter, QPainterPath, QPaintEvent, QPen, QResizeEvent
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from ...presenters.autopilot_presenter import Step, StepState
from ..theme import Tone, color, title_font
from .motion import Motion

_BASE = 100                     # tamaño con el que se miden las palabras; luego se escalan al ancho
_MAX_PIXELS = 104
_MAX_STACKED = 40               # apiladas: que las tres quepan sin comerse la pantalla
_GAP = 0.45                     # hueco entre palabras, en alturas de letra
_LINE = 1.15                    # alto del widget, en alturas de letra
_SWEEP_MS = 1600
_FILL_MS = 500                  # lo que tarda la palabra en llegar al porcentaje nuevo
_BAND = 0.35                    # ancho de la franja que recorre la palabra si no se sabe el porcentaje


class StepStrip(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._steps: List[Step] = []
        self._percent: Optional[int] = None
        self._stacked = False
        self._fill = Motion(self, _FILL_MS)
        self._sweep = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=_SWEEP_MS, loopCount=-1)
        self._sweep.valueChanged.connect(lambda _value: self.update())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def show_steps(self, steps: Sequence[Step]) -> None:
        self._steps = list(steps)
        self._percent = None
        self._fill.jump(0.0)
        self.setAccessibleName(", ".join(f"{s.label}: {s.state.value.replace('_', ' ')}" for s in steps))
        self._sync_sweep()
        self._fit_height()
        self.update()

    def set_percent(self, percent: Optional[int]) -> None:
        self._percent = percent
        if percent is not None:
            self._fill.go(percent / 100)
        self._sync_sweep()
        self.update()

    def set_stacked(self, stacked: bool) -> None:
        self._stacked = stacked
        self._fit_height()
        self.update()

    # --- Qt --------------------------------------------------------------------------------
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (API de Qt)
        self._fit_height()
        super().resizeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        self._sync_sweep()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._sweep.stop()
        super().hideEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            note = next((s.note for s, area in self._layout() if s.note and area.contains(QPointF(event.pos()))), "")
            QToolTip.showText(event.globalPos(), note, self)
            return True
        return super().event(event)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = title_font(self._pixels(self.width()))
        ascent = QFontMetricsF(font).ascent() * 0.98
        ink = color(Tone.TEXT)
        for step, area in self._layout():
            baseline = area.top() + ascent
            word = QPainterPath()
            word.addText(area.left(), baseline, font, step.label)
            word = word.simplified()          # sin las líneas de letras que se tocan («Tu»)
            painter.setPen(QPen(ink, 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(word)
            if step.state == StepState.RUNNING:
                painter.save()
                painter.setClipRect(self._running_area(area))
                painter.fillPath(word, ink)
                painter.restore()
            elif step.state == StepState.DONE:
                painter.fillPath(word, ink)
            elif step.state == StepState.SKIPPED:
                painter.fillPath(word, color(Tone.TEXT, 60))
            if step.state == StepState.FAILED:
                thick = max(font.pixelSize() * 0.09, 2)
                middle = baseline - QFontMetricsF(font).xHeight() * 0.5
                painter.fillRect(QRectF(area.left(), middle - thick / 2, area.width(), thick), ink)

    # --- privados --------------------------------------------------------------------------
    def _fit_height(self) -> None:
        self.setFixedHeight(int(self._pixels(self.width()) * _LINE * self._rows()) + 2)

    def _sync_sweep(self) -> None:
        unknown = self._percent is None and any(s.state == StepState.RUNNING for s in self._steps)
        if unknown and self.isVisible():
            if self._sweep.state() != QVariantAnimation.State.Running:
                self._sweep.start()
        else:
            self._sweep.stop()

    def _running_area(self, area: QRectF) -> QRectF:
        if self._percent is not None:
            return QRectF(area.left(), area.top(), area.width() * self._fill.value, area.height())
        start = float(self._sweep.currentValue() or 0.0) * (1 + _BAND) - _BAND
        return QRectF(area.left() + area.width() * start, area.top(), area.width() * _BAND, area.height())

    def _measure(self) -> Tuple[List[float], float]:
        """Ancho de cada palabra y de la línea entera, con la letra a `_BASE` píxeles."""
        metrics = QFontMetricsF(title_font(_BASE))
        widths = [metrics.horizontalAdvance(step.label) for step in self._steps]
        return widths, sum(widths) + _GAP * _BASE * max(len(widths) - 1, 0)

    def _rows(self) -> int:
        return max(len(self._steps), 1) if self._stacked else 1

    def _pixels(self, width: int) -> float:
        widths, total = self._measure()
        if self._stacked:
            return min(_BASE * width / max(widths), _MAX_STACKED) if widths else _MAX_STACKED
        return min(_BASE * width / total, _MAX_PIXELS) * 0.99 if total else _MAX_PIXELS * 0.5

    def _layout(self) -> List[Tuple[Step, QRectF]]:
        pixels = self._pixels(self.width())
        scale = pixels / _BASE
        if self._stacked:
            line = pixels * _LINE
            return [(step, QRectF(0, row * line, width * scale, line))
                    for row, (step, width) in enumerate(zip(self._steps, self._measure()[0]))]
        left, areas = 0.0, []
        for step, width in zip(self._steps, self._measure()[0]):
            areas.append((step, QRectF(left, 0, width * scale, self.height())))
            left += (width + _GAP * _BASE) * scale
        return areas
