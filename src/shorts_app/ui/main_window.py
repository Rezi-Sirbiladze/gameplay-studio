"""Ventana principal: compone los widgets y cumple el contrato `MainView`.

Dos pantallas (Rezi, 13 dic: «súper limpio»): **Inicio**, con el vídeo, el enlace y un solo
botón (`HomePage`), y **Configuración**, con todo lo demás (opciones, pines y capítulos,
montajes sueltos y Publicar).

No decide nada: reenvía lo que hace el usuario como señales y pinta lo que le pide
el presenter.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QCloseEvent, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QPushButton, QScrollArea, QSplitter, QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

from ..domain import GeneratedClip, Progress, VideoInfo, format_hms, format_size
from ..presenters import FormValues
from .widgets import (AnalysisCard, ChaptersPage, HomePage, MontagePage, OptionsForm, PinsPage, ProgressPanel,
                      PublishPage, ResultsTable, ShortEditorDialog, VideoPanel)
from .theme import APP_NAME, Tone, apply_colors, icon, is_dark
from .tinted import retint
from .widgets.common import SectionHeader, as_card, as_tooltip, icon_button, step_header
from .widgets.motion import animations_enabled
from .widgets.theme_button import ThemeButton
from .widgets.theme_reveal import ThemeReveal

LEFT_WIDTH = 336
# La ventana se puede hacer pequeña (Rezi, 20 dic): lo que no cabe hace scroll en vez de
# obligar a un mínimo enorme (antes ~1490 × 860, lo que pedía Configuración).
MIN_WIDTH, MIN_HEIGHT = 460, 380
OPEN_SIZE = QSize(MIN_WIDTH, 2 * MIN_WIDTH)     # Rezi, 23 dic: abrir a lo estrecho, el doble de alta que de ancha
_TITLE_BAR = 40
_TAB_ICONS = ("wand-sparkles", "map-pin", "film", "upload")
PINS_TAB = 1
MONTAGE_TAB = 2
PUBLISH_TAB = 3

# Qué hace cada pestaña y cuándo usarla: sale al pasar el ratón por la pestaña.
_INTROS = {
    "auto": "El programa busca solo los mejores momentos (jefes, cinemáticas, conversaciones y acción) "
            "y saca un Short vertical de cada uno.",
    "pins": "Ves el vídeo y marcas con P los momentos buenos que el programa no encuentra solo "
            "(algo gracioso, una jugada); «Recortar» saca un Short de cada pin.<br><br>"
            "A la derecha, los capítulos para la descripción de YouTube: salen solos del análisis, "
            "tú escribes los nombres mientras ves el vídeo y copias el texto.",
    "montage": "Junta en un vídeo horizontal lo que no va en los Shorts: las mejores peleas contra enemigos "
               "normales, o todas las cinemáticas seguidas (la historia del capítulo).",
    "publish": "Sube a tu canal de YouTube el vídeo completo (con los capítulos en la descripción) y sus "
               "Shorts, y los deja programados: varios Shorts al día (el último a las 20:00) desde el primer día libre.",
}


class MainWindow(QMainWindow):
    source_selected = Signal(Path)
    output_selected = Signal(Path)
    generate_requested = Signal()
    cancel_requested = Signal()
    clip_open_requested = Signal(Path)
    clip_edit_requested = Signal(Path)   # desde cualquier lista de Shorts (automáticos o de pines)
    open_output_requested = Signal()
    analyze_requested = Signal()
    theme_toggle_requested = Signal()
    publish_shown = Signal()          # se enseña la pestaña Publicar: hay que releer Shorts y capítulos

    def __init__(self, title: str) -> None:
        super().__init__()
        self.setWindowTitle(title)
        self.setAcceptDrops(True)
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)
        self._grown_for_settings = False
        self._close_guard: Callable[[], bool] = lambda: True

        self._theme_button = ThemeButton()       # el de Configuración; Inicio tiene el suyo
        self._home = HomePage()
        self._video = VideoPanel()
        self._options = OptionsForm()
        self._progress = ProgressPanel()
        self._results = ResultsTable()
        self._pins = PinsPage()
        self._analysis = AnalysisCard()
        self._chapters = ChaptersPage()
        self._publish = PublishPage()
        self._montage = MontagePage()
        self._editor = ShortEditorDialog(self)
        self._edit_clip = icon_button("Editar inicio y fin", "scissors",
                                      tooltip="Mueve el inicio o el fin del Short elegido y vuelve a cortarlo")
        self._output = QLineEdit()
        self._output.setReadOnly(True)
        self._generate = icon_button("Generar Shorts", "scissors", primary=True)
        self._cancel = QPushButton("Cancelar")
        self._cancel.setObjectName("danger")
        self._open_output = icon_button("Abrir la carpeta", "folder-open")

        self._video.source_selected.connect(self.source_selected)
        self._home.source_selected.connect(self.source_selected)
        self._home.settings_requested.connect(self.show_settings)
        self._home.open_output_requested.connect(self.open_output_requested)
        self._results.clip_activated.connect(self.clip_open_requested)
        self._results.clip_edit_requested.connect(self.clip_edit_requested)
        self._pins.results_table.clip_edit_requested.connect(self.clip_edit_requested)
        self._edit_clip.clicked.connect(self._edit_selected)
        self.clip_edit_requested.connect(lambda _path: self._pins.pause())   # que no suenen dos vídeos
        self._generate.clicked.connect(self.generate_requested)
        self._cancel.clicked.connect(self.cancel_requested)
        self._open_output.clicked.connect(self.open_output_requested)
        self._analysis.analyze_requested.connect(self.analyze_requested)
        for button in self._theme_buttons():
            button.clicked.connect(self.theme_toggle_requested)

        self.setCentralWidget(self._build_layout())
        self.statusBar().showMessage("")
        self.statusBar().setVisible(False)

    @property
    def home_page(self) -> HomePage:
        """La pantalla de inicio cumple su propio contrato (`HomeView`)."""
        return self._home

    def open(self) -> None:
        """Estrecha y alta, en el centro de la pantalla (menos alta si la pantalla no da para tanto)."""
        screen = self.screen().availableGeometry()
        self.resize(OPEN_SIZE.boundedTo(QSize(screen.width(), screen.height() - _TITLE_BAR)))
        frame = self.rect()
        frame.moveCenter(screen.center())
        self.move(frame.left(), max(frame.top() - _TITLE_BAR // 2, screen.top()))
        self.show()

    def show_settings(self) -> None:
        """Son columnas de trabajo y no caben a lo estrecho: si hace falta, la ventana se agranda, y
        vuelve a como estaba al volver a inicio."""
        if self.isVisible() and not self.isMaximized() and self.width() < self._settings.minimumSizeHint().width():
            self._grown_for_settings = True
            self.showMaximized()
        self.statusBar().setVisible(True)
        self._screens.setCurrentWidget(self._settings_screen)

    def show_home(self) -> None:
        self._pins.pause()   # que no siga sonando el vídeo de Pines
        if self._grown_for_settings:
            self._grown_for_settings = False
            if self.isMaximized():
                self.showNormal()
        self._screens.setCurrentWidget(self._home_screen)
        self.statusBar().setVisible(False)   # inicio ya dice cómo va, y su color llega hasta abajo

    # --- ThemeView -----------------------------------------------------------------------
    def show_theme(self, dark: bool) -> None:
        for button in self._theme_buttons():
            button.show_dark(dark)
        if dark == is_dark():
            return
        reveal = ThemeReveal(self, self._theme_origin()) if self.isVisible() and animations_enabled() else None
        app = QApplication.instance()
        apply_colors(app, dark)
        retint(self.findChildren(QWidget))      # la ventana y sus diálogos
        self._paint_tab_icons()
        self._pins.refresh_colors()
        self._home.refit()
        if reveal:
            reveal.start()

    def _theme_buttons(self) -> Tuple[ThemeButton, ThemeButton]:
        return self._home.theme_button, self._theme_button

    def _theme_origin(self) -> QPoint:
        """De dónde sale el color nuevo: del botón que se ve, que es el que se ha pulsado."""
        button = next((b for b in self._theme_buttons() if b.isVisible()), self._home.theme_button)
        return button.mapTo(self, button.rect().center())

    @property
    def pins_page(self) -> PinsPage:
        """La pestaña de pines cumple su propio contrato (`PinsView`)."""
        return self._pins

    @property
    def chapters_page(self) -> ChaptersPage:
        """La pestaña de capítulos cumple su propio contrato (`ChaptersView`)."""
        return self._chapters

    @property
    def montage_page(self) -> MontagePage:
        """La pestaña Montajes cumple su propio contrato (`MontageView`)."""
        return self._montage

    @property
    def short_editor(self) -> ShortEditorDialog:
        """La ventana del editor de Shorts cumple su propio contrato (`ShortEditorView`)."""
        return self._editor

    @property
    def publish_page(self) -> PublishPage:
        """La pestaña Publicar cumple su propio contrato (`PublishView`)."""
        return self._publish

    def show_in_player(self, seconds: float) -> None:
        """Lleva el reproductor (pestaña Pines y capítulos) a ese momento y enseña esa pestaña."""
        self.show_settings()
        self._tabs.setCurrentIndex(PINS_TAB)
        self._pins.seek(seconds)

    def set_close_guard(self, guard: Callable[[], bool]) -> None:
        """Función que decide si se puede cerrar (la aporta el presenter)."""
        self._close_guard = guard

    # --- MainView ------------------------------------------------------------------------
    def form_values(self) -> FormValues:
        return self._options.values()

    def set_form_values(self, values: FormValues) -> None:
        self._options.set_values(values)

    def show_source(self, path: Path, is_folder: bool, detail: str) -> None:
        self._video.show_source(path, is_folder, detail)
        self._home.show_video(path.name, detail)

    def show_video_info(self, info: VideoInfo) -> None:
        self._video.show_video_info(info)
        self._home.show_video(info.path.name, f"{format_hms(info.duration_s)}  ·  {format_size(info.size_bytes)}",
                              info.thumbnail)

    def show_output_dir(self, path: Path) -> None:
        self._output.setText(str(path))

    def set_browse_directory(self, path: Optional[Path]) -> None:
        self._video.set_browse_directory(path)
        self._home.set_browse_directory(path)

    def set_running(self, running: bool) -> None:
        self._generate.setVisible(not running)
        self._cancel.setVisible(running)
        for widget in (self._video, self._options, self._change_output, self._analysis):
            widget.setEnabled(not running)

    def show_analysis_status(self, ready: Optional[bool], text: str) -> None:
        self._analysis.show_status(ready, text)

    def show_progress(self, progress: Progress) -> None:
        self._progress.show_progress(progress)

    def append_log(self, line: str) -> None:
        self._progress.append_log(line)

    def clear_log(self) -> None:
        self._progress.clear_log()

    def show_results(self, clips: List[GeneratedClip]) -> None:
        self._results.show_clips(clips)
        self._results_title.setText(f"Shorts ({len(clips)})" if clips else "Shorts")

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self, APP_NAME, message)

    def confirm(self, question: str) -> bool:
        answer = QMessageBox.question(self, APP_NAME, question)
        return answer == QMessageBox.StandardButton.Yes

    def set_status(self, message: str, error: bool = False) -> None:
        self.statusBar().setProperty("error", error)
        self.statusBar().style().polish(self.statusBar())
        self.statusBar().showMessage(message)

    # --- eventos de Qt -------------------------------------------------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (API de Qt)
        if event.mimeData().hasUrls() and self._video.isEnabled():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        (self._home if self._screens.currentWidget() is self._home_screen else self._video).dropEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._close_guard():
            event.accept()
        else:
            event.ignore()

    # --- construcción --------------------------------------------------------------------
    def _build_layout(self) -> QWidget:
        self._settings = self._build_settings()
        self._home_screen = _scrollable_both(self._home)
        self._settings_screen = _scrollable_both(self._settings)
        self._screens = QStackedWidget()
        self._screens.addWidget(self._home_screen)
        self._screens.addWidget(self._settings_screen)
        self._screens.setCurrentWidget(self._home_screen)
        return self._screens

    def _build_settings(self) -> QWidget:
        """Configuración: todo lo que no es el botón de inicio, como estaba."""
        back = icon_button("Inicio", "arrow-left", tooltip="Volver a la pantalla del botón")
        back.setObjectName("flat")
        back.clicked.connect(self.show_home)
        title = QLabel("Configuración")
        title.setObjectName("screenTitle")
        bar = QHBoxLayout()
        bar.addWidget(back)
        bar.addSpacing(8)
        bar.addWidget(title)
        bar.addStretch()
        bar.addWidget(self._theme_button)
        root = QSplitter(Qt.Orientation.Horizontal)
        self._left = self._build_left()
        root.addWidget(self._left)
        root.addWidget(self._build_tabs())
        root.setSizes([LEFT_WIDTH, 1320 - LEFT_WIDTH])
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 10, 8, 4)
        layout.setSpacing(8)
        layout.addLayout(bar)
        layout.addWidget(root, stretch=1)
        return page

    def _build_left(self) -> QWidget:
        """Lo que comparten las pestañas: el vídeo, dónde se guarda y si está analizado."""
        output_card = QWidget()
        as_card(output_card)
        self._change_output = QPushButton("Cambiar…")
        self._change_output.clicked.connect(self._choose_output)
        output_row = QHBoxLayout()
        output_row.addWidget(self._output, stretch=1)
        output_row.addWidget(self._change_output)
        output_layout = QVBoxLayout(output_card)
        output_layout.addWidget(step_header(2, "Dónde se guardan",
                                            "Los Shorts, los recortes de pines y el análisis van a esta carpeta."))
        output_layout.addLayout(output_row)
        output_layout.addWidget(self._open_output)

        column = QWidget()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._video)
        layout.addWidget(output_card)
        layout.addWidget(self._analysis)
        layout.addStretch()
        return _scrollable(column, LEFT_WIDTH)

    def _build_tabs(self) -> QTabWidget:
        tabs = QTabWidget()
        tabs.setIconSize(QSize(18, 18))
        pages = (("auto", self._build_automatic(), "Shorts automáticos"),
                 ("pins", self._build_pins_and_chapters(), "Pines y capítulos"),
                 ("montage", self._montage, "Montajes"),
                 ("publish", self._publish, "Publicar"))
        for index, (key, page, title) in enumerate(pages):
            tabs.addTab(_padded(page), title)
            tabs.setTabToolTip(index, as_tooltip(_INTROS[key]))   # qué hace: al pasar el ratón
        tabs.currentChanged.connect(self._on_tab_changed)
        self._tabs = tabs
        self._paint_tab_icons()
        return tabs

    def _build_automatic(self) -> QWidget:
        actions = QHBoxLayout()
        actions.addWidget(self._generate)
        actions.addWidget(self._cancel)
        self._cancel.setVisible(False)
        options = QWidget()
        options_layout = QVBoxLayout(options)
        options_layout.setContentsMargins(0, 0, 0, 0)
        options_layout.addWidget(_scrollable(self._options), stretch=1)
        options_layout.addLayout(actions)

        results_card = QWidget()
        as_card(results_card)
        self._results_title = SectionHeader("Shorts", "Doble clic en un Short para verlo. Para cambiar dónde "
                                                      "empieza o acaba, elígelo y pulsa «Editar inicio y fin» "
                                                      "(o clic derecho).")
        results_header = QHBoxLayout()
        results_header.addWidget(self._results_title, stretch=1)
        results_header.addWidget(self._edit_clip)
        results_layout = QVBoxLayout(results_card)
        results_layout.addLayout(results_header)
        results_layout.addWidget(self._results, stretch=1)

        output = QSplitter(Qt.Orientation.Vertical)
        output.addWidget(self._progress)
        output.addWidget(results_card)
        output.setSizes([300, 440])

        page = QSplitter(Qt.Orientation.Horizontal)
        page.addWidget(options)
        page.addWidget(output)
        page.setSizes([460, 520])
        return page

    def _paint_tab_icons(self) -> None:
        """La pestaña activa va en tinta: su icono, del color de su texto."""
        for index, name in enumerate(_TAB_ICONS):
            tone = Tone.ON_INK if index == self._tabs.currentIndex() else Tone.MUTED
            self._tabs.setTabIcon(index, icon(name, tone))

    def _build_pins_and_chapters(self) -> QSplitter:
        """Pines y capítulos en la misma pantalla: se trabajan a la vez mientras se ve el vídeo."""
        page = QSplitter(Qt.Orientation.Horizontal)
        page.addWidget(self._pins)
        page.addWidget(self._chapters)
        page.setStretchFactor(0, 3)
        page.setStretchFactor(1, 2)
        return page

    def _on_tab_changed(self, index: int) -> None:
        self._paint_tab_icons()
        if index == PUBLISH_TAB:
            self.publish_shown.emit()
        if not self._pins.isVisible():
            self._pins.pause()   # que no siga sonando el vídeo en una pestaña oculta

    def _edit_selected(self) -> None:
        path = self._results.selected_clip()
        if path is None:
            self.show_error("Elige primero un Short de la lista.")
        else:
            self.clip_edit_requested.emit(path)

    def _choose_output(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Carpeta donde guardar los Shorts", self._output.text())
        if path:
            self.output_selected.emit(Path(path))


def _padded(content: QWidget) -> QWidget:
    """La página de una pestaña, con un poco de aire alrededor."""
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 6, 0, 0)
    layout.addWidget(content, stretch=1)
    return page


def _scrollable_both(content: QWidget) -> QScrollArea:
    """Una pantalla entera: si la ventana es más pequeña que lo que pide, hace scroll."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidget(content)
    return scroll


def _scrollable(content: QWidget, min_width: int = 0) -> QScrollArea:
    """En pantallas bajas, el contenido hace scroll en vez de aplastarse."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(content)
    if min_width:
        scroll.setMinimumWidth(min_width)
    return scroll
