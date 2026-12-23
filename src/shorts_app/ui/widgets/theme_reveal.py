"""El cambio de modo entra como los colores de inicio: un círculo que crece desde el botón.

Tapa la ventana con una foto de cómo estaba y le abre un agujero que crece; debajo ya está todo
pintado con los colores nuevos.
"""
from __future__ import annotations

from math import hypot

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QPainter, QPainterPath, QPaintEvent
from PySide6.QtWidgets import QWidget

_MS = 520


class ThemeReveal(QWidget):
    def __init__(self, window: QWidget, origin: QPoint) -> None:
        """Hace la foto: crearlo antes de cambiar los colores y llamar después a `start`."""
        super().__init__(window)
        self._before = window.grab()
        self._origin = QPointF(origin)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setGeometry(window.rect())
        window.installEventFilter(self)
        self._growth = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=_MS)
        self._growth.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._growth.valueChanged.connect(lambda _value: self.update())
        self._growth.finished.connect(self.finish)
        self.show()
        self.raise_()

    def start(self) -> None:
        self._growth.start()

    def finish(self) -> None:
        self._growth.stop()
        self.hide()
        self.deleteLater()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (API de Qt)
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self.finish()       # la foto ya no encaja
        return super().eventFilter(watched, event)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        x, y = self._origin.x(), self._origin.y()
        radius = hypot(max(x, self.width() - x), max(y, self.height() - y)) * float(self._growth.currentValue() or 0.0)
        covered = QPainterPath()
        covered.addRect(QRectF(self.rect()))
        hole = QPainterPath()
        hole.addEllipse(self._origin, radius, radius)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(covered.subtracted(hole))
        painter.drawPixmap(0, 0, self._before)
