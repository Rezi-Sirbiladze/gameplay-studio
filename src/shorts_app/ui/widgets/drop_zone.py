"""El hueco grande de la pantalla de inicio: ahí se suelta (o se elige) el vídeo y ahí se ve.

Vacío es un bloque oscuro con un círculo que se hincha al acercarse; con vídeo, su fotograma a
sangre. Toda la zona es un botón (ratón, Intro o Espacio); soltar lo gestiona la página.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QEnterEvent, QPainter, QPainterPath, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from ..theme import Tone, color, icon_pixmap
from .motion import Motion

_RADIUS = 6
_CIRCLE = 0.56            # diámetro del círculo respecto al lado corto; crece al acercarse
_CIRCLE_ACTIVE = 0.66
_ICON = 56
_CAPTION_FROM = 260       # más baja que esto, el círculo se come el texto (ya lo dice el titular)
_SWELL_MS = 420


class DropZone(QAbstractButton):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._picture = QPixmap()
        self._caption = ""
        self._dragging = False
        self._near = False
        self._swell = Motion(self, _SWELL_MS, QEasingCurve.Type.OutBack)     # se pasa un poco y vuelve
        self.setMinimumSize(300, 130)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName("Elegir el vídeo")

    def show_empty(self) -> None:
        self._show(QPixmap(), "Arrástralo o pulsa para elegirlo")

    def show_video(self, picture: QPixmap) -> None:
        """El nombre lo escribe la página debajo, haya fotograma o no."""
        self._show(picture, "")

    def set_dragging(self, dragging: bool) -> None:
        self._dragging = dragging
        self._sync_swell()
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (API de Qt)
        return QSize(800, self.minimumHeight())      # el alto que sobre se lo da la página; no obliga a hacer scroll

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        self._near = True
        self._sync_swell()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._near = False
        self._sync_swell()
        super().leaveEvent(event)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        if event.type() == QEvent.Type.EnabledChange:
            self._sync_swell()
        super().changeEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect())
        shape = QPainterPath()
        shape.addRoundedRect(area, _RADIUS, _RADIUS)
        painter.setClipPath(shape)
        painter.fillRect(area, color(Tone.BLOCK))
        if self._picture.isNull():
            self._paint_circle(painter, area)
        else:
            painter.drawPixmap(area, self._picture, _cover(self._picture, area))
            if self._swell.value > 0:
                self._paint_change(painter, area)
        if self._caption and area.height() >= _CAPTION_FROM:
            painter.setPen(color(Tone.ON_BLOCK))
            font = self.font()
            font.setPointSizeF(12)
            painter.setFont(font)
            text = painter.fontMetrics().elidedText(self._caption, Qt.TextElideMode.ElideMiddle, int(area.width()) - 48)
            painter.drawText(area.adjusted(24, 0, -24, -18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                             text)
        if self.hasFocus():
            painter.setClipping(False)
            painter.setPen(QPen(color(Tone.ACCENT), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(area.adjusted(1.5, 1.5, -1.5, -1.5), _RADIUS, _RADIUS)

    # --- privados --------------------------------------------------------------------------
    def _show(self, picture: QPixmap, caption: str) -> None:
        self._picture, self._caption = picture, caption
        self.setToolTip("Pulsa para elegir otro vídeo" if not picture.isNull() else "")
        self.update()

    def _sync_swell(self) -> None:
        self._swell.go(1.0 if self.isEnabled() and (self._near or self._dragging) else 0.0)

    def _paint_circle(self, painter: QPainter, area: QRectF) -> None:
        size = _CIRCLE + (_CIRCLE_ACTIVE - _CIRCLE) * self._swell.value
        radius = min(area.width(), area.height()) * size / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color(Tone.HIGHLIGHT))
        painter.drawEllipse(area.center(), radius, radius)
        _center_icon(painter, "arrow-down" if self._dragging else "plus", area.center(), _ICON)

    def _paint_change(self, painter: QPainter, area: QRectF) -> None:
        center = QPointF(area.right() - 48, area.bottom() - 48)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color(Tone.HIGHLIGHT))
        painter.drawEllipse(center, 28 * self._swell.value, 28 * self._swell.value)
        painter.setOpacity(min(self._swell.value, 1.0))
        _center_icon(painter, "folder-open", center, 22)
        painter.setOpacity(1)


def _center_icon(painter: QPainter, name: str, center: QPointF, size: int) -> None:
    painter.drawPixmap(center - QPointF(size / 2, size / 2), icon_pixmap(name, color(Tone.ON_HIGHLIGHT), size))


def _cover(picture: QPixmap, area: QRectF) -> QRectF:
    """El trozo central de la imagen que llena `area` sin deformarla."""
    scale = max(area.width() / picture.width(), area.height() / picture.height())
    width, height = area.width() / scale, area.height() / scale
    return QRectF((picture.width() - width) / 2, (picture.height() - height) / 2, width, height)
