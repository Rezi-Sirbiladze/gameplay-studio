"""Botón para pasar de claro a oscuro: enseña el modo al que lleva. No cambia nada él solo."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QPushButton, QWidget

from ..tinted import set_icon

_ICON_SIZE = 18


class ThemeButton(QPushButton):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("themeButton")
        self.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_dark(False)

    def show_dark(self, dark: bool) -> None:
        set_icon(self, "sun" if dark else "moon", size=_ICON_SIZE)
        text = "Modo claro" if dark else "Modo oscuro"
        self.setToolTip(text)
        self.setAccessibleName(text)
