"""Pantalla de inicio: el vídeo, el enlace (si ya está subido) y dos botones, Crear todo y
Subir todo. Cumple `HomeView`.

Rezi (13 dic): «súper limpio». Nada más a la vista: el resto está en Configuración.
No decide nada: avisa de lo que hace el usuario y pinta lo que le pide `AutopilotPresenter`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QPixmap
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from shorts.config import VIDEO_EXTENSIONS

from ...domain import Progress
from ...presenters.autopilot_presenter import Step, StepState
from ..theme import APP_NAME, Palette, icon, icon_pixmap
from .common import as_card, muted_label

_FILTER = "Vídeos ({})".format(" ".join(f"*{ext}" for ext in VIDEO_EXTENSIONS))
_CONTENT_WIDTH = 620
_MIN_CONTENT_WIDTH = 380
_STEP_ICONS: Dict[StepState, tuple] = {
    StepState.PENDING: ("circle", Palette.MUTED),
    StepState.RUNNING: ("loader-circle", Palette.ACCENT),
    StepState.DONE: ("circle-check", Palette.PROPOSAL),
    StepState.FAILED: ("circle-x", Palette.WARNING),
    StepState.SKIPPED: ("circle-minus", Palette.MUTED),
}


class HomePage(QWidget):
    source_selected = Signal(Path)
    link_changed = Signal(str)
    create_requested = Signal()
    upload_requested = Signal()
    cancel_requested = Signal()
    settings_requested = Signal()
    open_output_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("home")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAcceptDrops(True)
        self._browse_dir = ""

        self._drop = QLabel("Arrastra aquí el vídeo\no pulsa para elegirlo")
        self._drop.setObjectName("homeDrop")
        self._drop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drop.setMinimumHeight(110)
        self._drop.setCursor(Qt.CursorShape.PointingHandCursor)
        self._drop.mousePressEvent = lambda _event: self._choose_file()   # toda la zona es el botón
        self._video_detail = muted_label("")
        self._video_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._link = QLineEdit()
        self._link.setPlaceholderText("Enlace del vídeo en YouTube, si ya lo has subido tú (si no, lo sube la app)")
        self._link.addAction(icon("link", Palette.MUTED), QLineEdit.ActionPosition.LeadingPosition)
        self._link.setClearButtonEnabled(True)
        self._link.editingFinished.connect(lambda: self.link_changed.emit(self._link.text().strip()))

        self._create = QPushButton("  Crear todo")
        self._create.setObjectName("hero")
        self._create.setIcon(icon("wand-sparkles", Palette.ON_ACCENT, 20))
        self._create.setToolTip("Saca los Shorts y el resumen del vídeo. No sube nada: revísalos y luego "
                                "pulsa «Subir todo».")
        self._create.clicked.connect(self.create_requested)
        self._upload = QPushButton("  Subir todo")
        self._upload.setObjectName("heroSecondary")
        self._upload.setIcon(icon("upload", Palette.TEXT, 20))
        self._upload.setToolTip("Sube a YouTube lo que hay en la carpeta de salida, programado (los Shorts al día que elijas "
                                "en Configuración › Publicar, y el resumen), sin preguntar. Lo ya subido no se repite.")
        self._upload.clicked.connect(self.upload_requested)
        self._cancel = QPushButton("Parar")
        self._cancel.setObjectName("danger")
        self._cancel.clicked.connect(self.cancel_requested)
        self._cancel.setVisible(False)

        self._steps = QWidget()
        self._steps.setObjectName("plain")
        self._step_rows: List[tuple] = []
        steps_layout = QHBoxLayout(self._steps)
        steps_layout.setContentsMargins(0, 0, 0, 0)
        steps_layout.setSpacing(18)
        steps_layout.addStretch()
        for _ in range(3):
            pic, text = QLabel(), QLabel()
            pic.setObjectName("icon")
            steps_layout.addWidget(pic)
            steps_layout.addWidget(text)
            self._step_rows.append((pic, text))
        steps_layout.addStretch()

        self._stage = muted_label("")
        self._stage.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._bar = QProgressBar()
        self._bar.setTextVisible(False)
        self._bar.setVisible(False)
        self._outcome = QLabel("")
        self._outcome.setWordWrap(True)
        self._outcome.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._plan_title = QLabel("Al pulsar «Subir todo»")
        self._plan_title.setObjectName("homePlanTitle")
        self._plan = QLabel("")
        self._plan.setObjectName("homePlan")
        self._plan.setWordWrap(True)
        self._plan.setTextFormat(Qt.TextFormat.PlainText)
        for widget in (self._plan_title, self._plan):
            widget.setVisible(False)
        self._open = QPushButton("Abrir la carpeta")
        self._open.setObjectName("flat")
        self._open.setIcon(icon("folder-open", Palette.MUTED))
        self._open.clicked.connect(self.open_output_requested)
        self._open.setVisible(False)

        settings = QPushButton("Configuración")
        settings.setObjectName("flat")
        settings.setIcon(icon("sliders-horizontal", Palette.MUTED))
        settings.setToolTip("Opciones de los Shorts, pines y capítulos, montajes sueltos y la cuenta de YouTube")
        settings.clicked.connect(self.settings_requested)
        self._build_layout(settings)

    # --- API para la ventana (el vídeo lo pinta como parte de MainView) --------------------
    def show_video(self, name: str, detail: str, thumbnail: Optional[Path] = None) -> None:
        self._drop.setPixmap(QPixmap())
        if not name:
            self._drop.setText("Arrastra aquí el vídeo\no pulsa para elegirlo")
            self._video_detail.setText("")
            return
        self._drop.setToolTip("Pulsa para elegir otro vídeo")
        self._video_detail.setText(f"{name}  ·  {detail}" if detail else name)
        pixmap = QPixmap(str(thumbnail)) if thumbnail else QPixmap()
        if pixmap.isNull():
            self._drop.setText(name)
            return
        self._drop.setPixmap(pixmap.scaled(self._drop.width() - 8, self._drop.height() - 8,
                                           Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation))

    # --- HomeView --------------------------------------------------------------------------
    def show_link(self, text: str) -> None:
        self._link.setText(text)

    def set_actions(self, can_create: bool, can_upload: bool) -> None:
        self._create.setEnabled(can_create)
        self._upload.setEnabled(can_upload)

    def set_running(self, running: bool) -> None:
        self._create.setVisible(not running)
        self._upload.setVisible(not running)
        self._cancel.setVisible(running)
        self._link.setEnabled(not running)
        self._drop.setEnabled(not running)
        self._bar.setVisible(running)
        if running:
            self._open.setVisible(False)

    def show_steps(self, steps: List[Step]) -> None:
        for (pic, text), step in zip(self._step_rows, steps):
            name, color = _STEP_ICONS[step.state]
            pic.setPixmap(icon_pixmap(name, color, 18))
            text.setText(step.label)
            text.setToolTip(step.note)
            text.setStyleSheet(f"color: {color if step.state != StepState.PENDING else Palette.MUTED};")

    def show_progress(self, progress: Progress) -> None:
        self._stage.setText(progress.stage)
        if progress.percent is None:
            self._bar.setRange(0, 0)
        else:
            self._bar.setRange(0, 100)
            self._bar.setValue(progress.percent)

    def show_outcome(self, ok: Optional[bool], text: str) -> None:
        self._outcome.setText(text)
        self._outcome.setObjectName("ok" if ok else "warning" if ok is False else "")
        self._outcome.style().polish(self._outcome)
        self._open.setVisible(ok is not None)
        if ok is not None:
            self._stage.setText("")

    def show_plan(self, lines: List[str]) -> None:
        self._plan.setText("\n".join(f"•  {line}" for line in lines))
        for widget in (self._plan_title, self._plan):
            widget.setVisible(bool(lines))

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self, APP_NAME, message)

    def confirm(self, question: str) -> bool:
        return QMessageBox.question(self, APP_NAME, question) == QMessageBox.StandardButton.Yes

    def set_browse_directory(self, path: Optional[Path]) -> None:
        self._browse_dir = str(path) if path else ""

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (API de Qt)
        if event.mimeData().hasUrls() and self._drop.isEnabled():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        urls = [u for u in event.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.source_selected.emit(Path(urls[0].toLocalFile()))

    # --- privados --------------------------------------------------------------------------
    def _choose_file(self) -> None:
        if not self._drop.isEnabled():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Elige el vídeo", self._browse_dir, _FILTER)
        if path:
            self.source_selected.emit(Path(path))

    def _build_layout(self, settings: QPushButton) -> None:
        title = QLabel(APP_NAME)
        title.setObjectName("homeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top = QHBoxLayout()
        top.addStretch()
        top.addWidget(settings)

        card = QWidget()
        as_card(card)
        card.setMaximumWidth(_CONTENT_WIDTH)      # se encoge con la ventana (Rezi, 20 dic)
        card.setMinimumWidth(_MIN_CONTENT_WIDTH)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self._create)
        buttons.addWidget(self._upload)
        buttons.addWidget(self._cancel)
        buttons.addStretch()
        inner = QVBoxLayout(card)
        inner.setContentsMargins(28, 24, 28, 24)
        inner.setSpacing(14)
        inner.addWidget(self._drop)
        inner.addWidget(self._video_detail)
        inner.addWidget(self._link)
        inner.addSpacing(6)
        inner.addLayout(buttons)
        inner.addWidget(self._steps)
        inner.addWidget(self._bar)
        inner.addWidget(self._stage)
        inner.addWidget(self._outcome)
        inner.addWidget(self._open, alignment=Qt.AlignmentFlag.AlignCenter)
        inner.addSpacing(4)
        inner.addWidget(self._plan_title)
        inner.addWidget(self._plan)

        centered = QHBoxLayout()
        centered.addStretch()
        centered.addWidget(card)
        centered.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.addLayout(top)
        layout.addStretch(1)
        layout.addWidget(title)
        layout.addSpacing(18)
        layout.addLayout(centered)
        layout.addStretch(2)
