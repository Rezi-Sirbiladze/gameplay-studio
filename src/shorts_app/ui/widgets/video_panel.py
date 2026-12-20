"""Tarjeta del vídeo: zona para soltar, miniatura, datos y botones para elegir."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QPixmap
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from shorts.config import VIDEO_EXTENSIONS

from ...domain import VideoInfo, format_hms, format_size
from ..theme import Palette, icon_pixmap
from .common import as_card, icon_button, muted_label, step_header

_FILTER = "Vídeos ({})".format(" ".join(f"*{ext}" for ext in VIDEO_EXTENSIONS))


class VideoPanel(QWidget):
    source_selected = Signal(Path)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        as_card(self)
        self.setAcceptDrops(True)
        self._browse_dir = ""

        self._thumbnail = QLabel("Arrastra aquí un vídeo\no una carpeta")
        self._thumbnail.setObjectName("dropZone")
        self._thumbnail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._thumbnail.setMinimumHeight(200)
        self._kind_icon = QLabel()
        self._kind_icon.setObjectName("icon")
        self._kind_icon.setVisible(False)
        self._name = QLabel("Ningún vídeo elegido")
        self._name.setObjectName("title")
        self._name.setWordWrap(True)
        self._detail = muted_label("")

        pick_file = icon_button("Un vídeo…", "file-video", tooltip="Elige el vídeo con el que trabajar")
        pick_folder = icon_button("Varios vídeos…", "folder",
                                  tooltip="Elige una carpeta: los Shorts automáticos se sacan de TODOS sus vídeos")
        pick_file.clicked.connect(self._choose_file)
        pick_folder.clicked.connect(self._choose_folder)

        buttons = QHBoxLayout()
        buttons.addWidget(pick_file)
        buttons.addWidget(pick_folder)
        layout = QVBoxLayout(self)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.addWidget(self._kind_icon, alignment=Qt.AlignmentFlag.AlignTop)
        name_row.addWidget(self._name, stretch=1)
        layout.addWidget(step_header(1, "Vídeo", "«Un vídeo» para trabajar con una partida (las tres pestañas). "
                                                 "«Varios vídeos» es elegir una carpeta para sacar los Shorts "
                                                 "automáticos de todos sus vídeos de una vez; Pines y Capítulos "
                                                 "necesitan un solo vídeo. También puedes arrastrar aquí el "
                                                 "vídeo o la carpeta."))
        layout.addWidget(self._thumbnail)
        layout.addLayout(name_row)
        layout.addWidget(self._detail)
        layout.addLayout(buttons)

    # --- API para la ventana -------------------------------------------------------------
    def set_browse_directory(self, path: Optional[Path]) -> None:
        self._browse_dir = str(path) if path else ""

    def show_source(self, path: Path, is_folder: bool, detail: str) -> None:
        self._kind_icon.setPixmap(icon_pixmap("folder" if is_folder else "film", Palette.ACCENT, 18))
        self._kind_icon.setVisible(True)
        self._name.setText(path.name)
        self._name.setToolTip(str(path))
        self._detail.setText(detail)
        self._thumbnail.setPixmap(QPixmap())
        self._thumbnail.setText("Carpeta de vídeos" if is_folder else "Cargando miniatura…")

    def show_video_info(self, info: VideoInfo) -> None:
        self._detail.setText(f"{format_hms(info.duration_s)}  ·  {format_size(info.size_bytes)}")
        pixmap = QPixmap(str(info.thumbnail)) if info.thumbnail else QPixmap()
        if pixmap.isNull():
            self._thumbnail.setText("Sin miniatura")
            return
        self._thumbnail.setPixmap(pixmap.scaled(
            self._thumbnail.width(), self._thumbnail.height(),
            Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    # --- arrastrar y soltar ----------------------------------------------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (API de Qt)
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        urls = [u for u in event.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.source_selected.emit(Path(urls[0].toLocalFile()))

    # --- diálogos --------------------------------------------------------------------------
    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Elige un vídeo", self._browse_dir, _FILTER)
        if path:
            self.source_selected.emit(Path(path))

    def _choose_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Elige una carpeta con vídeos", self._browse_dir)
        if path:
            self.source_selected.emit(Path(path))
