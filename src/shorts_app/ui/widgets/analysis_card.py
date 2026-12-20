"""Tarjeta «Análisis»: dice si el vídeo elegido ya está analizado y deja analizarlo.

Pines (sugerencias y búsqueda del momento) y Capítulos lo necesitan; los Shorts
automáticos lo hacen solos la primera vez.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .common import as_card, StatusLine, icon_button, step_header


class AnalysisCard(QWidget):
    analyze_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        as_card(self)
        self._status = StatusLine()
        self._button = icon_button("Analizar el vídeo", "scan-search")
        self._button.setToolTip("Lee el vídeo una vez (tarda un rato) y guarda lo que encuentra: "
                                "jefes, cinemáticas, volumen… No genera vídeos.")
        self._button.clicked.connect(self.analyze_requested)
        layout = QVBoxLayout(self)
        layout.addWidget(step_header(3, "Análisis", "Hace falta para las sugerencias de Pines y para los "
                                                    "Capítulos. Se hace una sola vez por vídeo."))
        layout.addWidget(self._status)
        layout.addWidget(self._button)

    def show_status(self, ready: Optional[bool], text: str) -> None:
        """ready: True = analizado, False = falta, None = no aplica (sin vídeo o carpeta)."""
        self._status.show_status(ready, text)
        self._button.setVisible(ready is False)
