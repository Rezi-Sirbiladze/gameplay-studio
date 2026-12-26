"""Pantalla de inicio: el vídeo, el enlace (si ya está subido) y los botones: Crear todo, Subir
todo y Preparar borradores (lo que ya se subió a mano). Cumple `HomeView`.

Rezi (13 dic): «súper limpio». Nada más a la vista: el resto está en Configuración.
Rezi (23 dic): «algo loco, limpio». Titular enorme y la pantalla entera se inunda del color de
lo que está pasando (`home_look.py`), desde el botón que se ha pulsado.
No decide nada: avisa de lo que hace el usuario y pinta lo que le pide `AutopilotPresenter`.
"""
from __future__ import annotations

from math import hypot
from pathlib import Path
from typing import List, Optional, Tuple

from PySide6.QtCore import QEasingCurve, QPointF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QPainter, QPaintEvent, QPixmap, QResizeEvent
from PySide6.QtWidgets import (QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QVBoxLayout, QWidget)

from shorts.config import VIDEO_EXTENSIONS

from ...domain import Progress
from ...domain.plan_overview import PlanOverview
from ...presenters.autopilot_presenter import DRAFTS_STEP, Step
from ..home_look import EMPTY, HomeLook, idle_look, running_look, running_step
from ..theme import APP_NAME, color, title_font
from .common import ElidedLabel, icon_button
from .drop_zone import DropZone
from .motion import animations_enabled
from .pill_button import PillButton
from .plan_list import PlanList
from .step_strip import StepStrip
from .theme_button import ThemeButton

_FILTER = "Vídeos ({})".format(" ".join(f"*{ext}" for ext in VIDEO_EXTENSIONS))
_TWO_COLUMNS = 900            # más estrecha que esto, todo va en una columna (Rezi, 20 dic: que encoja)
_NARROWEST = 420              # lo que cabe en la ventana más estrecha, con su barra de scroll
_MARGIN, _MARGIN_NARROW = 40, 18
_GAP, _GAP_NARROW = 28, 14
_HEADLINE_MIN, _HEADLINE_MAX = 30, 88
_FLOOD_MS = 650
_SETTINGS = "Configuración"


class HomePage(QWidget):
    source_selected = Signal(Path)
    link_changed = Signal(str)
    create_requested = Signal()
    upload_requested = Signal()
    drafts_requested = Signal()
    cancel_requested = Signal()
    settings_requested = Signal()
    open_output_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("home")
        self.setAcceptDrops(True)
        self._browse_dir = ""
        self._has_video = False
        self._running = False
        self._wide: Optional[bool] = None       # cómo está colocada (None = aún no se ha colocado)
        self._outcome_ok: Optional[bool] = None
        self._last_step: Optional[int] = None
        self._last_drafts = False               # lo último fue «Preparar borradores»
        self._look: HomeLook = EMPTY
        self._previous_tone = EMPTY.tone
        self._flood = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=_FLOOD_MS)
        self._flood.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._flood.valueChanged.connect(lambda _value: self.update())
        self.theme_button = ThemeButton()       # lo conecta la ventana: cambia la app entera
        self._build_widgets()
        self._build_layout()
        self.refit()             # que ninguna pieza quede suelta hasta que se enseñe
        self._show_look(EMPTY)

    # --- API para la ventana (el vídeo lo pinta como parte de MainView) --------------------
    def show_video(self, name: str, detail: str, thumbnail: Optional[Path] = None) -> None:
        self._has_video = bool(name)
        if name:
            self._drop.show_video(QPixmap(str(thumbnail)) if thumbnail else QPixmap())
        else:
            self._drop.show_empty()
        self._about.setVisible(bool(name))
        self._video_name.setText(name)
        self._video_detail.setText(detail if name else "")
        self._refresh_look()

    def refit(self) -> None:
        """Qt olvida la letra puesta a mano cuando cambia la hoja de estilos (claro ↔ oscuro)."""
        self._fit(self.width())

    # --- HomeView --------------------------------------------------------------------------
    def show_link(self, text: str) -> None:
        self._link.setText(text)

    def set_actions(self, can_create: bool, can_upload: bool) -> None:
        self._create.setEnabled(can_create)
        self._upload.setEnabled(can_upload)
        self._drafts.setEnabled(can_upload)

    def set_running(self, running: bool) -> None:
        """El color no cambia aquí: al acabar, el resultado llega justo después (`show_outcome`)."""
        self._running = running
        self._create.setVisible(not running)
        self._upload.setVisible(not running)
        self._drafts.setVisible(not running)
        self._cancel.setVisible(running)
        self._link.setVisible(not running)
        self._drop.setEnabled(not running)
        if running:
            self._open.setVisible(False)

    def show_steps(self, steps: List[Step]) -> None:
        self._steps.show_steps(steps)
        step = running_step(steps)
        if step is not None:
            self._last_step = step
            self._last_drafts = steps[step].label == DRAFTS_STEP
            self._show_look(running_look(step, steps[step].label))

    def show_progress(self, progress: Progress) -> None:
        percent = "" if progress.percent is None else f"  {progress.percent} %"
        self._stage.setText(progress.stage + percent)
        self._stage.setVisible(True)
        self._steps.set_percent(progress.percent)

    def show_outcome(self, ok: Optional[bool], text: str) -> None:
        self._outcome_ok = ok
        self._outcome.setText(text)
        self._outcome.setVisible(bool(text))
        self._open.setVisible(ok is not None)
        if not self._running:
            self._stage.setText("")
            self._stage.setVisible(False)
        self._refresh_look()

    def show_plan(self, plan: Optional[PlanOverview]) -> None:
        self._plan.show_plan(plan)

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self, APP_NAME, message)

    def confirm(self, question: str) -> bool:
        return QMessageBox.question(self, APP_NAME, question) == QMessageBox.StandardButton.Yes

    def set_browse_directory(self, path: Optional[Path]) -> None:
        self._browse_dir = str(path) if path else ""

    # --- eventos de Qt ---------------------------------------------------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (API de Qt)
        if event.mimeData().hasUrls() and self._drop.isEnabled():
            self._drop.set_dragging(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, _event: QDragLeaveEvent) -> None:  # noqa: N802
        self._drop.set_dragging(False)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self._drop.set_dragging(False)
        urls = [u for u in event.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.source_selected.emit(Path(urls[0].toLocalFile()))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """De ancho nunca pide más que la vista estrecha. Si pidiera lo que ocupan las dos columnas, al
        encoger la ventana de golpe la página no llegaría a encoger y no sabría que toca una."""
        hint = super().minimumSizeHint()
        return QSize(min(hint.width(), _NARROWEST), hint.height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        self._fit(event.size().width())
        super().resizeEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        """El color anterior y, encima, el nuevo: un círculo que crece desde los botones."""
        painter = QPainter(self)
        now = color(self._look.tone)
        if self._flood.state() != QVariantAnimation.State.Running:
            painter.fillRect(self.rect(), now)
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), color(self._previous_tone))
        origin = QPointF(self._actions.mapTo(self, self._actions.rect().center()))
        reach = hypot(max(origin.x(), self.width() - origin.x()), max(origin.y(), self.height() - origin.y()))
        radius = reach * float(self._flood.currentValue())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(now)
        painter.drawEllipse(origin, radius, radius)

    # --- privados --------------------------------------------------------------------------
    def _refresh_look(self) -> None:
        if not self._running:
            self._show_look(idle_look(self._has_video, self._outcome_ok, self._last_step, self._last_drafts))

    def _show_look(self, look: HomeLook) -> None:
        self._headline.setText(look.headline)
        previous, self._look = self._look, look
        if look.tone == previous.tone:
            return
        self._previous_tone = previous.tone
        self._flood.stop()
        if self.isVisible() and animations_enabled():
            self._flood.start()
        self.update()

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Elige el vídeo", self._browse_dir, _FILTER)
        if path:
            self.source_selected.emit(Path(path))

    def _fit(self, width: int) -> None:
        """Dos columnas si cabe; si no, una. El titular crece con la ventana."""
        wide = width >= _TWO_COLUMNS
        if wide != self._wide:
            self._wide = wide
            self._arrange(wide)
        column = width * 0.44 if wide else width - 2 * _MARGIN_NARROW
        self._headline.setFont(title_font(min(max(column / 7.6, _HEADLINE_MIN), _HEADLINE_MAX)))

    def _arrange(self, wide: bool) -> None:
        """Ancha: las palabras y los botones a la izquierda, la imagen a la derecha. Estrecha: en el
        orden en que se usa (titular, vídeo, enlace y botones), con los pasos uno debajo de otro."""
        for part in (self._words, self._picture, self._controls):
            self._hero.removeWidget(part)
        if wide:
            self._hero.addWidget(self._words, 0, 0, Qt.AlignmentFlag.AlignTop)
            self._hero.addWidget(self._controls, 1, 0, Qt.AlignmentFlag.AlignBottom)
            self._hero.addWidget(self._picture, 0, 1, 2, 1)
        else:
            for row, part in enumerate((self._words, self._picture, self._controls)):
                self._hero.addWidget(part, row, 0)
        for row, stretch in enumerate((1, 0, 0) if wide else (0, 1, 0)):
            self._hero.setRowStretch(row, stretch)
        for column, stretch in enumerate((9, 11) if wide else (1, 0)):
            self._hero.setColumnStretch(column, stretch)
        self._hero.setHorizontalSpacing(_MARGIN if wide else 0)
        self._hero.setVerticalSpacing(16 if wide else _GAP_NARROW)

        self._plan.set_wide(wide, _MARGIN if wide else 8)
        for index in range(self._buttons.count() - 1):          # el último es el hueco de la derecha
            self._buttons.setStretch(index, 0 if wide else 1)   # estrecha: a todo lo ancho
        self._buttons.setStretch(self._buttons.count() - 1, 1 if wide else 0)
        self._drafts_row.setStretch(0, 0 if wide else 1)
        self._drafts_row.setStretch(1, 1 if wide else 0)
        self._settings.setText(f" {_SETTINGS}" if wide else "")
        self._steps.set_stacked(not wide)
        self._root.setContentsMargins(*[_MARGIN if wide else _MARGIN_NARROW] * 4)
        self._root.setSpacing(_GAP if wide else _GAP_NARROW)

    def _build_widgets(self) -> None:
        self._headline = QLabel()
        self._drop = DropZone()
        self._drop.show_empty()
        self._drop.clicked.connect(self._choose_file)
        self._video_name = ElidedLabel()
        self._video_name.setObjectName("title")
        self._video_detail = QLabel("")

        self._link = QLineEdit()
        self._link.setObjectName("homeLink")
        self._link.setPlaceholderText("Enlace de YouTube, si ya lo has subido tú")
        self._link.setToolTip("Si lo dejas vacío, el vídeo completo lo sube la app")
        self._link.setClearButtonEnabled(True)
        self._link.editingFinished.connect(lambda: self.link_changed.emit(self._link.text().strip()))

        self._create = PillButton("Crear todo", "wand-sparkles", hero=True)
        self._create.setToolTip("Saca los Shorts y el resumen del vídeo. No sube nada: revísalos y luego "
                                "pulsa «Subir todo».")
        self._create.clicked.connect(self.create_requested)
        self._upload = PillButton("Subir todo", "upload", hero=True, outlined=True)
        self._upload.setToolTip("Sube a YouTube lo que hay en la carpeta de salida, programado (los Shorts al día que elijas "
                                "en Configuración › Publicar, y el resumen), sin preguntar. Lo ya subido no se repite.")
        self._upload.clicked.connect(self.upload_requested)
        self._drafts = PillButton("Preparar borradores", "list-video", hero=True, outlined=True)
        self._drafts.setToolTip("¿Los has subido tú a mano y están en borrador? Les pone título, descripción, etiquetas, "
                                "lista, miniatura y fecha. Los reconoce por el archivo: no les cambies el nombre.")
        self._drafts.clicked.connect(self.drafts_requested)
        self._cancel = PillButton("Parar", "square", hero=True)
        self._cancel.clicked.connect(self.cancel_requested)
        self._cancel.setVisible(False)

        self._stage = QLabel("")
        self._stage.setObjectName("homeStage")
        self._outcome = QLabel("")
        self._outcome.setObjectName("homeOutcome")
        for label in (self._stage, self._outcome):
            label.setWordWrap(True)
            label.setVisible(False)
        self._open = icon_button("Abrir la carpeta", "folder-open")
        self._open.clicked.connect(self.open_output_requested)
        self._open.setVisible(False)

        self._steps = StepStrip()
        self._plan = PlanList()

    def _build_layout(self) -> None:
        wordmark = QLabel(APP_NAME)
        wordmark.setObjectName("wordmark")
        self._settings = icon_button(_SETTINGS, "sliders-horizontal",
                                     tooltip="Configuración: opciones de los Shorts, pines y capítulos, montajes sueltos y la cuenta de YouTube")
        self._settings.setObjectName("flat")
        self._settings.setAccessibleName(_SETTINGS)
        self._settings.clicked.connect(self.settings_requested)
        top = QHBoxLayout()
        top.addWidget(wordmark)
        top.addStretch()
        top.addWidget(self._settings)
        top.addWidget(self.theme_button)

        self._actions, actions = _column(12)
        self._buttons = QHBoxLayout()
        actions.addLayout(self._buttons)
        self._drafts_row = QHBoxLayout()       # debajo: tres en fila no caben en una columna
        self._drafts_row.addWidget(self._drafts)
        self._drafts_row.addStretch()
        actions.addLayout(self._drafts_row)
        self._buttons.setSpacing(12)
        for button in (self._create, self._upload, self._cancel):
            self._buttons.addWidget(button)
        self._buttons.addStretch()

        self._words, words = _column(16)
        words.addWidget(self._headline)
        words.addWidget(self._stage)
        words.addWidget(self._outcome)
        words.addWidget(self._open, alignment=Qt.AlignmentFlag.AlignLeft)
        self._controls, controls = _column(16)
        controls.addWidget(self._link)
        controls.addWidget(self._actions)

        self._about = QWidget()
        about = QHBoxLayout(self._about)
        about.setContentsMargins(0, 0, 0, 0)
        about.addWidget(self._video_name, stretch=1)
        about.addWidget(self._video_detail)
        self._picture, picture = _column(10)
        picture.addWidget(self._drop, stretch=1)
        picture.addWidget(self._about)
        self._about.setVisible(False)        # sin vídeo no hay nada que contar

        self._hero = QGridLayout()        # sus piezas las coloca `_arrange`

        self._root = QVBoxLayout(self)
        self._root.addLayout(top)
        self._root.addLayout(self._hero, stretch=1)
        self._root.addWidget(self._steps)
        self._root.addWidget(self._plan)


def _column(spacing: int) -> Tuple[QWidget, QVBoxLayout]:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    return box, layout
