"""Lo que sube «Subir todo», de un vistazo: una fila por cosa, con su fecha enfrente.

Lo que solo se consulta (títulos, miniaturas, lista, etiquetas) sale en el «?» del título; los avisos
sí se ven. No decide nada: pinta el `PlanOverview` que le llega.
"""
from __future__ import annotations

from html import escape
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...domain.plan_overview import PlanOverview, PlanRow
from ..theme import Tone
from ..tinted import set_icon
from .common import ICON_SIZE, help_icon

_TITLE = "Qué se publica y cuándo"      # vale antes de subir y mientras sube
_PRIVATE = "Se sube en privado y YouTube lo publica solo en su fecha."
_COLUMN_GAP = 20
_ROW_GAP = 7


class PlanList(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._shown: Optional[PlanOverview] = None
        title = QLabel(_TITLE)
        title.setObjectName("homePlanTitle")
        self._help = help_icon("")
        heading = QWidget()
        line = QHBoxLayout(heading)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(title)
        line.addWidget(self._help)
        line.addStretch()
        self._body = QWidget()
        self._layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addWidget(heading, alignment=Qt.AlignmentFlag.AlignTop)
        self._layout.addWidget(self._body)
        self.setVisible(False)

    def show_plan(self, plan: Optional[PlanOverview]) -> None:
        """None = no hay nada que contar ahora."""
        self.setVisible(plan is not None)
        if plan is None or plan == self._shown:
            return
        self._shown = plan
        self._help.setVisible(bool(plan.details))
        self._help.setToolTip("".join(f"<p>{escape(line)}</p>" for line in (_PRIVATE, *plan.details)))
        body = _body(plan)
        self._layout.replaceWidget(self._body, body)
        self._body.hide()
        self._body.deleteLater()
        self._body = body

    def set_wide(self, wide: bool, gap: int) -> None:
        """Ancha: el título a la izquierda y las filas a la derecha. Estrecha: debajo."""
        self._layout.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
        self._layout.setSpacing(gap)
        for index, stretch in enumerate((9, 11) if wide else (0, 0)):
            self._layout.setStretch(index, stretch)


def _body(plan: PlanOverview) -> QWidget:
    body = QWidget()
    layout = QVBoxLayout(body)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(_ROW_GAP)
    if plan.message:
        layout.addWidget(_text(plan.message))
    if plan.rows:
        grid = QGridLayout()
        grid.setHorizontalSpacing(_COLUMN_GAP)
        grid.setVerticalSpacing(_ROW_GAP)
        grid.setColumnStretch(1, 1)
        for index, row in enumerate(plan.rows):
            _add_row(grid, index * 2, row)
        layout.addLayout(grid)
    if plan.warnings:
        layout.addSpacing(_ROW_GAP)
    for warning in plan.warnings:
        layout.addWidget(_warning(warning))
    layout.addStretch()
    return body


def _add_row(grid: QGridLayout, line: int, row: PlanRow) -> None:
    rule = QFrame()
    rule.setObjectName("homePlanRule")
    rule.setFixedHeight(1)
    grid.addWidget(rule, line, 0, 1, 2)
    what = QLabel(row.what)
    what.setObjectName("homePlanWhat")
    grid.addWidget(what, line + 1, 0, Qt.AlignmentFlag.AlignTop)
    grid.addWidget(_text(f"{row.when}\n{row.note}" if row.note else row.when), line + 1, 1)


def _warning(text: str) -> QWidget:
    box = QWidget()
    icon = QLabel()
    icon.setObjectName("icon")
    set_icon(icon, "triangle-alert", Tone.TEXT, ICON_SIZE)
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
    layout.addWidget(_text(text), stretch=1)
    return box


def _text(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("homePlan")
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label
