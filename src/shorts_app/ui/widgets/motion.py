"""Movimiento corto que responde al usuario: un valor que va de donde esté a donde se le pida.

Lo usan los widgets que se pintan a mano (el hueco del vídeo, los botones, los pasos). Si Windows
tiene las animaciones quitadas, o el widget no se ve, llega de golpe.
"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, Qt, QVariantAnimation
from PySide6.QtWidgets import QApplication, QWidget


def animations_enabled() -> bool:
    return QApplication.isEffectEnabled(Qt.UIEffect.UI_General)


class Motion(QVariantAnimation):
    def __init__(self, widget: QWidget, duration: int = 200,
                 curve: QEasingCurve.Type = QEasingCurve.Type.OutCubic) -> None:
        super().__init__(widget)
        self._widget = widget
        self._value = 0.0
        self._target = 0.0
        self.setDuration(duration)
        self.setEasingCurve(curve)
        self.valueChanged.connect(self._move)

    @property
    def value(self) -> float:
        return self._value

    def go(self, target: float) -> None:
        """Sale de donde esté ahora: a mitad de camino, da la vuelta sin saltos."""
        if target == self._target:
            return
        if not self._widget.isVisible() or not animations_enabled():
            self.jump(target)
            return
        self._target = target
        self.stop()
        self.setStartValue(self._value)
        self.setEndValue(target)
        self.start()

    def jump(self, target: float) -> None:
        self.stop()
        self._target = self._value = target
        self._widget.update()

    def _move(self, value: float) -> None:
        self._value = float(value)
        self._widget.update()
