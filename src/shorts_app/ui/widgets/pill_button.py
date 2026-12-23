"""Botón principal: una sola píldora con su texto y su icono dentro.

Es un `QPushButton` normal (mismas señales y métodos); solo cambia cómo se pinta. Una pieza y no
píldora + círculo: así, dos botones juntos parecían cuatro (Rezi, 23 dic).
"""
from __future__ import annotations

from typing import Optional, Tuple

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QEnterEvent, QFocusEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from ..theme import Tone, color, icon_pixmap
from .motion import Motion

NORMAL_HEIGHT, HERO_HEIGHT = 34, 58
_KEYBOARD = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason)


class PillButton(QPushButton):
    def __init__(self, text: str, icon_name: str, hero: bool = False, outlined: bool = False,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("hero" if hero else "primary")    # la letra, en style.qss
        self._icon_name = icon_name
        self._height = HERO_HEIGHT if hero else NORMAL_HEIGHT
        self._icon_size = 22 if hero else 16
        self._outlined = outlined
        self._keyboard_focus = False
        self._glow = Motion(self)              # 0 en reposo, 1 con el ratón encima
        self.setFixedHeight(self._height)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def sizeHint(self) -> QSize:  # noqa: N802 (API de Qt)
        self.ensurePolished()
        return QSize(int(self._content_width()) + 2 * self._padding(), self._height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self._keyboard_focus = event.reason() in _KEYBOARD
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self._keyboard_focus = False
        super().focusOutEvent(event)

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        self._glow.go(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._glow.go(0.0)
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._glow.jump(0.0)          # si se esconde con el ratón encima, que no vuelva encendido
        super().hideEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill, ink, edge = self._colors()
        pill = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self._keyboard_focus:
            painter.setPen(QPen(color(Tone.ACCENT), 2))
        else:
            painter.setPen(QPen(edge, 1.5) if self._outlined else Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)

        room = self.width() - 2 * self._padding()
        left = self._padding() + max((room - self._content_width()) / 2, 0)
        icon_top = (self.height() - self._icon_size) / 2
        painter.setOpacity(ink.alphaF())
        painter.drawPixmap(QPointF(left, icon_top), icon_pixmap(self._icon_name, ink, self._icon_size))
        painter.setOpacity(1)
        painter.setPen(ink)
        text_left = left + self._icon_size + self._gap()
        area = QRectF(text_left, 0, self.width() - self._padding() - text_left + 1, self.height())
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, int(area.width()))
        painter.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)

    # --- privados --------------------------------------------------------------------------
    def _colors(self) -> Tuple[QColor, QColor, QColor]:
        """Fondo, tinta y borde. Con el ratón encima el lleno se enciende y el de contorno se llena."""
        solid, clear = color(Tone.TEXT), color(Tone.TEXT, 0)
        if not self.isEnabled():
            faded = color(Tone.TEXT, 120)
            return (clear if self._outlined else color(Tone.TEXT, 30)), faded, faded
        if self.isDown():
            return color(Tone.BUTTON_DOWN), color(Tone.ON_BUTTON_HOVER), color(Tone.BUTTON_DOWN)
        rest = (clear, solid) if self._outlined else (solid, color(Tone.ON_INK))
        hover = (color(Tone.BUTTON_HOVER), color(Tone.ON_BUTTON_HOVER))
        fill, ink = (_mix(a, b, self._glow.value) for a, b in zip(rest, hover))
        return fill, ink, _mix(solid, hover[0], self._glow.value)

    def _content_width(self) -> float:
        return self._icon_size + self._gap() + self.fontMetrics().horizontalAdvance(self.text())

    def _gap(self) -> int:
        return self._icon_size // 2

    def _padding(self) -> int:
        return self._height // 2


def _mix(start: QColor, end: QColor, amount: float) -> QColor:
    return QColor(*(round(a + (b - a) * amount) for a, b in zip(start.getRgb(), end.getRgb())))
