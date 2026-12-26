"""Raíz de composición: crea los servicios, la vista y los presenters, y los conecta.

Es el único sitio que conoce las implementaciones concretas (como un ServiceProvider).
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from PySide6.QtCore import QLibraryInfo, QTranslator
from PySide6.QtWidgets import QApplication

from . import __version__
from .domain import Progress
from .domain.publishing import DEFAULT_HOUR, DEFAULT_SHORTS_PER_DAY, DEFAULT_TIMEZONE, Schedule
from .presenters.autopilot_presenter import AutopilotPresenter
from .presenters import (ChaptersPresenter, CloseGuard, MainPresenter, MontagePresenter, PinsPresenter, PublishPresenter,
                         ShortEditorPresenter, ThemePresenter)
from .services.analysis_reuse import CacheAnalysisLocator, CacheAnalysisReuser
from .services.chapter_detector import SignalsChapterDetector
from .services.background import QtBackgroundTasks
from .services.boss_name_reader import CachedBossNameReader, OcrBossNameReader
from .services.death_reader import CachedDeathReader, OcrDeathReader
from .services.match_reader import OcrMatchReader
from .services.mission_reader import OcrMissionReader
from .services.zone_name_reader import CachedZoneNameReader, OcrZoneNameReader
from .services.engine_process import QProcessShortsRunner
from .services.preferences import (JsonChapterStore, JsonPinStore, JsonPreferencesStore, JsonPublishDraftStore,
                                   app_data_dir)
from .services.long_thumbnail_maker import QtLongThumbnailMaker
from .services.summary_thumbnail_maker import QtSummaryThumbnailMaker
from .services.montage_reader import read_montages
from .services.montage_source import SignalsMontageSource
from .services.short_backups import ShortBackups
from .services.report_reader import read_all_clips, read_short_candidates
from .services.thumbnails import FFmpegThumbnails
from .services.upload_plan import PlanFileJobFactory
from .services.upload_registry import REGISTRY_FILE, JsonUploadRegistry
from .services.contracts import YouTubeAccount
from .services.unavailable_account import UnavailableYouTubeAccount
from .services.suggestion_provider import CachedSignalsSuggestionProvider
from .services.enemy_reader import CachedEnemyReader, OcrEnemyReader
from .services.speaker_reader import CachedSpeakerReader, OcrSpeakerReader
from .services.system_shell import DesktopShell
from .services.text_reader import default_recognizer
from .services.video_inspector import FFmpegVideoInspector
from .ui import MainWindow
from .ui.theme import APP_NAME, app_icon, apply_theme
from .uploader import UPLOADS_DIR, YOUTUBE_DIR



class _ProgressTee:
    """Decorador de una vista: además de su barra, pinta el progreso en la pantalla de inicio
    mientras trabaja el botón único (así se ve cómo va sin abrir Configuración)."""

    def __init__(self, view: Any, home_progress: Callable[[Progress], None], active: Callable[[], bool]) -> None:
        self._view = view
        self._home_progress = home_progress
        self._active = active

    def show_progress(self, progress: Progress) -> None:
        self._view.show_progress(progress)
        if self._active():
            self._home_progress(progress)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._view, name)


class _AutopilotSteps:
    """Adaptador: lo que el botón único necesita, hecho por los presenters de siempre."""

    def __init__(self, main: MainPresenter, montage: MontagePresenter, publish: PublishPresenter) -> None:
        self._main, self._montage, self._publish = main, montage, publish

    def generate_shorts(self) -> None:
        self._main.on_generate()

    def montage_running(self) -> bool:
        return self._montage.is_working()

    def shorts_made(self) -> int:
        return self._main.shorts_made

    def existing_link(self) -> str:
        return self._publish.existing_link()

    def set_existing_link(self, text: str) -> None:
        self._publish.set_existing_link(text)

    def upload_all(self) -> Optional[str]:
        return self._publish.upload_without_asking()

    def prepare_drafts(self, done: Callable[[Optional[str]], None]) -> None:
        self._publish.prepare_drafts(done)

    def preparing(self) -> str:
        return self._publish.preparing()

    def busy(self) -> bool:
        return self._main.is_busy() or self._montage.is_busy() or self._publish.is_busy()

    def cancel_all(self) -> None:
        for part in (self._main, self._publish):
            if part.is_busy():
                part.cancel()
        if self._montage.is_working():      # también con la tanda esperando a los carteles
            self._montage.cancel()


@dataclass
class App:
    window: MainWindow
    autopilot: AutopilotPresenter
    main: MainPresenter
    pins: PinsPresenter
    chapters: ChaptersPresenter
    publish: PublishPresenter
    montage: MontagePresenter
    editor: ShortEditorPresenter
    theme: ThemePresenter      # quien no se guarde aquí se pierde, y sus botones dejan de responder


def build_app(data_dir: Path) -> App:
    """Crea la ventana y todo lo que necesita. `data_dir`: preferencias y pines guardados."""
    window = MainWindow(f"{APP_NAME} {__version__}")
    home = window.home_page
    autopilot_running = [lambda: False]     # se conecta al final (el botón se crea después)

    def tee(view: Any) -> Any:
        return _ProgressTee(view, home.show_progress, lambda: autopilot_running[0]())

    preferences = JsonPreferencesStore(data_dir / "preferencias.json")
    theme = ThemePresenter(window, preferences)
    window.theme_toggle_requested.connect(theme.toggle)
    shell = DesktopShell()
    main = MainPresenter(
        view=tee(window),
        runner=QProcessShortsRunner(window),
        inspector=FFmpegVideoInspector(),
        preferences=preferences,
        shell=shell,
        reuser=CacheAnalysisReuser(),
        locator=CacheAnalysisLocator(),
    )
    recognizer = default_recognizer()     # un solo lector de texto (carga su modelo una vez)
    deaths_reader = CachedDeathReader(OcrDeathReader(recognizer), data_dir / "capitulos" / "muertes.json")
    pins = PinsPresenter(
        view=window.pins_page,
        runner=QProcessShortsRunner(window),
        pins=JsonPinStore(data_dir / "pines"),
        preferences=preferences,
        shell=shell,
        render_options=window.form_values,
        suggestions=CachedSignalsSuggestionProvider(deaths_reader),
    )
    zones = CachedZoneNameReader(OcrZoneNameReader(recognizer), data_dir / "capitulos" / "zonas_leidas.json")
    missions = OcrMissionReader(recognizer, deaths_reader, data_dir / "capitulos" / "misiones.json")
    chapters = ChaptersPresenter(
        view=window.chapters_page,
        detector=SignalsChapterDetector(),
        store=JsonChapterStore(data_dir / "capitulos"),
        player_position=window.pins_page.current_position,
        names=CachedBossNameReader(OcrBossNameReader(recognizer), data_dir / "capitulos" / "nombres_leidos.json"),
        tasks=QtBackgroundTasks(),
        zones=zones,
        matches=OcrMatchReader(recognizer, deaths_reader, data_dir / "capitulos" / "partidas.json"),
        missions=missions,
    )
    uploads = JsonUploadRegistry(data_dir / UPLOADS_DIR / REGISTRY_FILE)
    publish = PublishPresenter(
        view=tee(window.publish_page),
        account=_youtube_account(data_dir / YOUTUBE_DIR),
        tasks=QtBackgroundTasks(),
        drafts=JsonPublishDraftStore(data_dir / "publicar"),
        registry=uploads,
        runner=QProcessShortsRunner(window),
        jobs=PlanFileJobFactory(data_dir / UPLOADS_DIR, data_dir),
        shorts_reader=read_short_candidates,
        chapters=chapters.current,
        schedule=Schedule(DEFAULT_HOUR, ZoneInfo(DEFAULT_TIMEZONE), per_day=DEFAULT_SHORTS_PER_DAY),
        clock=lambda: datetime.now(timezone.utc),
        shell=shell,
        thumbnails=FFmpegThumbnails(),
        speakers=CachedSpeakerReader(OcrSpeakerReader(recognizer), data_dir / "personajes" / "leidos.json"),
        enemies=CachedEnemyReader(OcrEnemyReader(recognizer), data_dir / "personajes" / "enemigos.json"),
        editor=window.clip_edit_requested.emit,   # el mismo camino que las otras listas de Shorts
        covers=QtLongThumbnailMaker(),
        summary_covers=QtSummaryThumbnailMaker(),
        preferences=preferences,
        montages_reader=read_montages,
        missions=missions,
    )
    montage = MontagePresenter(
        view=tee(window.montage_page),
        runner=QProcessShortsRunner(window),
        source=SignalsMontageSource(read_short_candidates),
        preferences=preferences,
        shell=shell,
        render_options=window.form_values,
        show_in_player=window.show_in_player,
        chapters=chapters.current,
        on_made=publish.refresh,            # los montajes nuevos se programan con los Shorts
        deaths=deaths_reader,
        tasks=QtBackgroundTasks(),
        notices=zones.notices,              # los avisos de misión ya leídos, unos segundos en el resumen
        when_chapters_ready=chapters.when_matches_known,
        on_scanned=chapters.on_signs_found,    # juego en línea: los capítulos son las partidas
        missions=missions,
    )

    def after_edit(clip: Path) -> None:   # las listas y Publicar leen el informe ya cambiado
        main.refresh_results()
        pins.refresh_results()
        publish.on_short_changed(clip)
        montage.on_options_changed()

    editor = ShortEditorPresenter(
        view=window.short_editor,
        runner=QProcessShortsRunner(window),
        clips=read_all_clips,
        render_options=window.form_values,
        on_saved=after_edit,
        originals=ShortBackups(),
        is_uploaded=lambda file: uploads.get(file) is not None,
    )
    autopilot = AutopilotPresenter(home, _AutopilotSteps(main, montage, publish))
    autopilot_running[0] = autopilot.is_running
    _connect_main(window, main)
    _connect_pins(window, main, pins)
    _connect_chapters(window, main, chapters)
    _connect_publish(window, main, publish)
    _connect_montage(window, main, montage)
    _connect_editor(window, main, editor)
    _connect_autopilot(window, main, montage, publish, autopilot)   # al final: lee lo que ya cargó Publicar
    chapters.add_change_listener(publish.refresh)   # nombres de jefe nuevos → títulos de los Shorts
    chapters.add_change_listener(montage.on_chapters_changed)   # y nombres en la lista e índice del montaje
    window.set_close_guard(CloseGuard(window.confirm, [main, pins, publish, montage, editor]).can_close)
    theme.start()          # antes de enseñar la ventana: que no se vea el cambio
    pins.start()
    chapters.start()
    publish.start()
    montage.start()
    main.start()
    autopilot.start()
    publish.on_shown()   # inicio enseña el plan de subida: Publicar lee nombres y hace miniaturas ya
    return App(window, autopilot, main, pins, chapters, publish, montage, editor, theme)


def _youtube_account(directory: Path) -> YouTubeAccount:
    """Con las librerías de Google si están; si no, la app abre igual y explica qué instalar.
    Solo se comprueba que estén: se importan al primer uso, en segundo plano (~1 s menos al abrir)."""
    import importlib.util
    try:
        missing = any(importlib.util.find_spec(name) is None
                      for name in ("googleapiclient", "google_auth_oauthlib", "google.oauth2", "httplib2"))
    except (ImportError, ValueError):
        missing = True
    if missing:
        return UnavailableYouTubeAccount()
    from .services.youtube.account import GoogleYouTubeAccount
    return GoogleYouTubeAccount(directory)


def main() -> int:
    _own_taskbar_entry()
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName(APP_NAME)
    _speak_spanish(qt_app)
    qt_app.setWindowIcon(app_icon())    # ventana, barra de tareas y Alt+Tab
    apply_theme(qt_app)
    app = build_app(app_data_dir())
    app.window.open()
    return qt_app.exec()


def _speak_spanish(app: QApplication) -> None:
    """Los textos que pone Qt (Sí / No, Cancelar…), en el idioma de la app."""
    translator = QTranslator(app)
    if translator.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)


def _own_taskbar_entry() -> None:
    """Sin esto Windows agrupa la ventana con «pythonw.exe» y enseña el icono de Python en la
    barra de tareas, no el de la app."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GameplayStudio.App")
    except (AttributeError, OSError):
        pass


def _connect_autopilot(window: MainWindow, main: MainPresenter, montage: MontagePresenter,
                      publish: PublishPresenter, autopilot: AutopilotPresenter) -> None:
    home = window.home_page
    home.create_requested.connect(autopilot.on_create)
    home.upload_requested.connect(autopilot.on_upload)
    home.drafts_requested.connect(autopilot.on_prepare_drafts)
    home.cancel_requested.connect(autopilot.on_cancel)
    home.link_changed.connect(autopilot.on_link_changed)
    main.add_context_listener(autopilot.on_context_changed)
    main.add_finished_listener(autopilot.on_shorts_finished)
    montage.add_batch_listener(autopilot.on_montages_finished)
    publish.add_finished_listener(autopilot.on_upload_finished)
    publish.add_plan_listener(autopilot.on_plan_changed)
    main.add_generated_listener(lambda _video, _output: publish.refresh())   # los Shorts nuevos, al plan


def _connect_main(window: MainWindow, presenter: MainPresenter) -> None:
    window.source_selected.connect(presenter.on_source_selected)
    window.output_selected.connect(presenter.on_output_selected)
    window.generate_requested.connect(presenter.on_generate)
    window.cancel_requested.connect(presenter.on_cancel)
    window.clip_open_requested.connect(presenter.on_open_clip)
    window.open_output_requested.connect(presenter.on_open_output)
    window.analyze_requested.connect(presenter.on_analyze)


def _connect_pins(window: MainWindow, main: MainPresenter, pins: PinsPresenter) -> None:
    page = window.pins_page
    page.pin_requested.connect(pins.on_add_pin)
    page.pin_removed.connect(pins.on_remove_pin)
    page.pins_cleared.connect(pins.on_clear_pins)
    page.pin_activated.connect(pins.on_jump_to_pin)
    page.options_changed.connect(pins.on_options_changed)
    page.next_suggestion_requested.connect(pins.on_next_suggestion)
    page.previous_suggestion_requested.connect(pins.on_previous_suggestion)
    page.cut_requested.connect(pins.on_cut)
    page.cancel_requested.connect(pins.on_cancel)
    page.clip_open_requested.connect(pins.on_open_clip)
    main.add_context_listener(pins.on_context_changed)


def _connect_chapters(window: MainWindow, main: MainPresenter, chapters: ChaptersPresenter) -> None:
    page = window.chapters_page
    page.title_edited.connect(chapters.on_title_edited)
    page.time_edited.connect(chapters.on_time_edited)
    page.icon_changed.connect(chapters.on_icon_changed)
    page.add_requested.connect(chapters.on_add)
    page.remove_requested.connect(chapters.on_remove)
    page.detect_requested.connect(chapters.on_detect_again)
    page.copy_requested.connect(chapters.on_copy)
    page.read_names_requested.connect(chapters.on_read_names)
    page.jump_requested.connect(window.show_in_player)
    main.add_context_listener(chapters.on_context_changed)


def _connect_montage(window: MainWindow, main: MainPresenter, montage: MontagePresenter) -> None:
    page = window.montage_page
    page.options_changed.connect(montage.on_options_changed)
    page.piece_toggled.connect(montage.on_piece_toggled)
    page.piece_activated.connect(montage.on_piece_activated)
    page.create_requested.connect(montage.on_create)
    page.create_all_requested.connect(montage.on_create_all)
    page.cancel_requested.connect(montage.on_cancel)
    page.open_result_requested.connect(montage.on_open_result)
    main.add_context_listener(montage.on_context_changed)
    main.add_generated_listener(montage.on_shorts_generated)
    main.add_started_listener(montage.on_generation_started)    # carteles y menús, mientras tanto   # lo principal es automático


def _connect_editor(window: MainWindow, main: MainPresenter, editor: ShortEditorPresenter) -> None:
    dialog = window.short_editor
    window.clip_edit_requested.connect(editor.on_edit)
    dialog.start_here_requested.connect(editor.on_start_here)
    dialog.end_here_requested.connect(editor.on_end_here)
    dialog.start_changed.connect(editor.on_start_changed)
    dialog.end_changed.connect(editor.on_end_changed)
    dialog.reset_requested.connect(editor.on_reset)
    dialog.restore_requested.connect(editor.on_restore)
    dialog.save_requested.connect(editor.on_save)
    dialog.set_close_guard(editor.on_close_requested)
    main.add_context_listener(editor.on_context_changed)


def _connect_publish(window: MainWindow, main: MainPresenter, publish: PublishPresenter) -> None:
    page = window.publish_page
    page.client_secret_chosen.connect(publish.on_client_secret_chosen)
    page.connect_requested.connect(publish.on_connect)
    page.disconnect_requested.connect(publish.on_disconnect)
    page.read_calendar_requested.connect(publish.on_read_calendar)
    page.follow_channel_requested.connect(publish.on_follow_channel)
    page.first_day_changed.connect(publish.on_first_day_changed)
    page.timing_changed.connect(publish.on_timing_changed)
    page.long_source_changed.connect(publish.on_long_source_changed)
    page.existing_link_changed.connect(publish.on_existing_link_changed)
    page.long_title_changed.connect(publish.on_long_title_changed)
    page.intro_changed.connect(publish.on_intro_changed)
    page.tags_changed.connect(publish.on_tags_changed)
    page.playlist_changed.connect(publish.on_playlist_changed)
    page.per_day_changed.connect(publish.on_per_day_changed)
    page.link_toggled.connect(publish.on_link_toggled)
    page.set_thumbnail_toggled.connect(publish.on_set_thumbnail_toggled)
    page.open_thumbnail_requested.connect(publish.on_open_thumbnail)
    page.title_edited.connect(publish.on_title_edited)
    page.include_toggled.connect(publish.on_include_toggled)
    page.move_requested.connect(publish.on_move)
    page.upload_requested.connect(publish.on_upload)
    page.cancel_requested.connect(publish.on_cancel)
    page.preview_requested.connect(publish.on_preview)
    page.edit_requested.connect(publish.on_edit)
    window.publish_shown.connect(publish.on_shown)
    main.add_context_listener(publish.on_context_changed)
