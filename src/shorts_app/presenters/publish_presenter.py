"""Lógica de la pestaña Publicar, sin Qt.

Junta lo que ya hace la app (el vídeo largo, sus capítulos y los Shorts de la salida) en un
plan de subida: qué se sube, con qué título y qué día. El calendario sigue desde el último
Short programado en el canal (varios Shorts al día, cuántos lo elige el usuario). La subida la hace otro
proceso (`shorts_app.uploader`), igual que el motor: la ventana nunca se congela y se puede
cancelar; lo ya subido queda apuntado y no se repite.
"""
from __future__ import annotations

import re

from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from ..domain.chapters import VideoChapters, format_timestamp
from ..domain.long_thumbnail import ThumbnailPlan, plan_thumbnail, thumbnail_file_name
from ..domain.enemies import ENEMY_KINDS
from ..domain.matches import is_match_video
from ..domain.speakers import SPEAKER_KINDS
from ..domain.publishing import (MONTAGE_FRAME_SECOND, ChannelDraft, DraftMatches, match_drafts, clamp_per_day, thumbnail_second, ExistingVideo, LongSource, PlaylistTarget, LongTiming, MontageCandidate, PublishDraft, Schedule, ScheduledVideo,
                                 ShortCandidate, UploadItem, UploadKind, build_plan, earliest_day, first_free_day,
                                 format_day, chapter_number, summary_caption, is_unnamed_boss, montage_title, title_base, move, borrowed_title, game_of, next_long_title, ordered_shorts, parse_video_id, plan_problems,
                                 propose_short_titles, repeated_moments, short_boss, youtube_url)
from ..services.contracts import (BackgroundTasks, LongThumbnailMaker, SummaryThumbnailMaker, PreferencesStore, PublishDraftStore, PublishError, ShortsRunner, SystemShell,
                                  EnemyReader, MissionReader, NameReader, SpeakerReader, ThumbnailProvider, UploadJobFactory, UploadRegistry, YouTubeAccount)
from ..services.upload_progress import UploadProgressParser
from ..domain.plan_overview import PlanContext, PlanOverview, plan_overview
from .summary_cover import SummaryCover
from .job_monitor import JobMonitor
from .views import AccountState, PublishRow, PublishSettings, PublishView

MONTAGE_LABEL = "Montaje"
KIND_LABELS = {"jefe": "Jefe", "cine": "Cinemática", "dialogo": "Conversación", "accion": "Acción", "pin": "Pin", "fails": "Fails", "bajas": "Bajas"}
LONG_LABEL = "Vídeo completo"
NO_VIDEO = "Elige un vídeo (no una carpeta) en la columna de la izquierda."
NO_SHORTS = "No hay Shorts de este vídeo en la carpeta de salida: genéralos o recorta pines antes."
READING_NAMES = "Leyendo en el vídeo los nombres de personajes y enemigos de los Shorts…"
NEED_CREDENTIALS = ("Falta el archivo de credenciales de Google Cloud. Sigue la guía (icono ?) y "
                    "elígelo con «Elegir archivo…».")

PREFS_SECTION = "publicar"
LAST_TITLE = "ultimo_titulo"            # hasta la 0.79: uno para todos los juegos
TITLES_BY_GAME = "titulos_por_juego"
SHORTS_PER_DAY = "shorts_al_dia"
SUMMARY_KIND = "resumen"        # el montaje que lleva la miniatura de la serie con «RESUMEN #N»

NO_DRAFTS = ("No hay en tu canal ningún borrador de este vídeo. Sube a mano los archivos de la carpeta de salida sin "
             "cambiarles el nombre, déjalos en borrador y vuelve a pulsar.")
DRAFTS_SHOWN = 15               # títulos que caben en la pregunta; los demás, «y N más»

ShortsReader = Callable[[Path, Path], List[ShortCandidate]]          # (salida, vídeo) → Shorts
MontagesReader = Callable[[Path, Path], List[MontageCandidate]]      # (salida, vídeo) → montajes hechos
ChaptersSource = Callable[[], Optional[VideoChapters]]               # capítulos que se ven ahora


class PublishPresenter:
    def __init__(self, view: PublishView, account: YouTubeAccount, tasks: BackgroundTasks,
                 drafts: PublishDraftStore, registry: UploadRegistry, runner: ShortsRunner,
                 jobs: UploadJobFactory, shorts_reader: ShortsReader, chapters: ChaptersSource,
                 schedule: Schedule, clock: Callable[[], datetime], shell: SystemShell,
                 thumbnails: ThumbnailProvider, speakers: Optional[SpeakerReader] = None,
                 editor: Optional[Callable[[Path], None]] = None,
                 covers: Optional[LongThumbnailMaker] = None,
                 preferences: Optional[PreferencesStore] = None,
                 montages_reader: Optional[MontagesReader] = None,
                 summary_covers: Optional[SummaryThumbnailMaker] = None,
                 enemies: Optional[EnemyReader] = None,
                 missions: Optional[MissionReader] = None) -> None:
        self._view = view
        self._account = account
        self._tasks = tasks
        self._drafts = drafts
        self._registry = registry
        self._jobs = jobs
        self._read_shorts = shorts_reader
        self._chapters = chapters
        self._prefs = preferences                       # último título usado y Shorts al día (de todo el canal)
        self._schedule = schedule.with_per_day(self._saved_per_day(schedule.per_day))
        self._now = clock
        self._shell = shell
        self._thumbnails = thumbnails
        self._editor = editor                           # abre el editor de Shorts con un archivo
        self._covers = covers                           # hace la miniatura del vídeo largo
        self._summary_cover = (SummaryCover(tasks, account, summary_covers, self._show)   # la del resumen
                               if summary_covers else None)
        self._read_montages = montages_reader or (lambda _output, _video: [])
        self._montages: List[MontageCandidate] = []
        self._cover: Optional[Path] = None              # la miniatura hecha para el vídeo de ahora
        self._cover_key: Optional[tuple] = None         # de qué (vídeo, salida, momento y texto) es
        self._cover_busy = False
        self._cover_note = ""
        self._thumbs: Dict[Path, Optional[Path]] = {}   # Short → su fotograma (None = aún no / no se pudo)
        self._name_readers = _readers_by_kind({SPEAKER_KINDS: speakers, ENEMY_KINDS: enemies})
        self._missions = missions                       # misiones ya leídas en sus carteles
        self._names: Dict[Path, List[str]] = {}        # Short → quién habla o el enemigo (por ruta:
                                                         # otras salidas tienen Shorts con el mismo nombre)
        self._shown = False                             # hasta abrir la pestaña no se lee nada
        self._names_asked: Set[Path] = set()         # Shorts ya pedidos (leídos o leyéndose)
        self._reading_names = False
        self._job = JobMonitor(runner, view, self._on_upload_finished, UploadProgressParser)
        self._video: Optional[Path] = None
        self._output: Optional[Path] = None
        self._draft = PublishDraft()
        self._shorts: List[ShortCandidate] = []
        self._channel: str = ""                    # nombre del canal conectado ("" = no conectado)
        self._channel_day: Optional[date] = None   # primer día libre según el canal
        self._existing: Optional[ExistingVideo] = None   # vídeo completo ya subido a mano (leído del canal)
        self._previous: Optional[ExistingVideo] = None   # capítulo anterior de la serie (su lista y etiquetas)
        self._previous_for = ""                          # título con el que se buscó
        self._previous_note = ""
        self._previous_busy = False
        self._existing_busy = False
        self._existing_status = ""
        self._looking: Optional[object] = None           # búsqueda de borradores en marcha (None = ninguna)
        self._finished_listeners: List[Callable[[bool], None]] = []
        self._plan_listeners: List[Callable[[Optional[PlanOverview]], None]] = []

    def add_plan_listener(self, listener: Callable[[Optional[PlanOverview]], None]) -> None:
        """`listener(plan)` con lo que haría «Subir todo» cada vez que cambia (pantalla de inicio)."""
        self._plan_listeners.append(listener)

    def add_finished_listener(self, listener: Callable[[bool], None]) -> None:
        """`listener(bien)` al terminar una subida."""
        self._finished_listeners.append(listener)

    # --- ciclo de vida (ver CloseGuard) ------------------------------------------------------
    def start(self) -> None:
        self._view.set_running(False)
        if not self._account.has_client_secret():
            self._view.show_account(AccountState.NO_CREDENTIALS, NEED_CREDENTIALS)
        elif self._account.is_authorized():
            self._view.show_account(AccountState.WORKING, "Comprobando el canal…")
            self._tasks.run(self._account.channel_name, self._on_connected)
        else:
            self._view.show_account(AccountState.DISCONNECTED, "Sin conectar. Pulsa «Conectar con YouTube».")
        self._show()

    def is_busy(self) -> bool:
        return self._job.is_running() or self._looking is not None

    def cancel(self) -> None:
        self._looking = None          # lo que llegue de una búsqueda parada se ignora
        self._job.cancel()

    def save_preferences(self) -> None:
        self._save_draft()

    # --- contexto ----------------------------------------------------------------------------
    def on_context_changed(self, video: Optional[Path], output_dir: Path) -> None:
        if video != self._video:
            self._save_draft()
            self._draft = self._drafts.load(video) if video else PublishDraft()
            if video and self._needs_title(video.stem):
                self._draft = replace(self._draft, long_title=next_long_title(self._last_title(video.stem), video.stem))
            self._existing, self._existing_status, self._existing_busy = None, "", False
            self._video, self._output = video, output_dir
            self._fetch_existing()
            self._fetch_previous()
        self._video, self._output = video, output_dir
        self.refresh()

    def on_shown(self) -> None:
        """Se abrió la pestaña: a partir de ahora se lee quién habla (OCR, lento) cuando haga falta."""
        self._shown = True
        self.refresh()

    def refresh(self) -> None:
        """Vuelve a leer los Shorts de la salida y los capítulos."""
        self._shorts = self._read_shorts(self._output, self._video) if self._video and self._output else []
        self._montages = self._read_montages(self._output, self._video) if self._video and self._output else []
        for montage in self._montages:
            if montage.file not in self._thumbs:
                self._thumbs[montage.file] = None
                self._thumbnails.request(montage.file, MONTAGE_FRAME_SECOND, self._on_thumbnail)
        for short in self._shorts:
            if short.file not in self._thumbs:
                self._thumbs[short.file] = None
                self._thumbnails.request(short.file, thumbnail_second(short), self._on_thumbnail)
        self._read_names()
        self._make_cover()
        self._show()
        if self._channel:
            self._check_still_uploaded()

    def on_edit(self, key: str) -> None:
        """Editar el inicio y el fin de un Short de la lista (si aún no se ha subido)."""
        short = next((s for s in self._shorts if s.file.name == key), None)
        if short is None or self._editor is None:
            return
        if short.file in self._uploaded():
            self._view.show_error("Este Short ya está subido: editarlo aquí no cambiaría el de YouTube.")
            return
        self._editor(short.file)

    def on_short_changed(self, file: Path) -> None:
        """Un Short se volvió a cortar (editor): su miniatura, su momento y sus nombres son otros."""
        self._thumbs.pop(file, None)
        self._names.pop(file, None)
        self._names_asked.discard(file)
        self.refresh()

    # --- miniatura del vídeo largo (automática) ----------------------------------------------
    def on_set_thumbnail_toggled(self, enabled: bool) -> None:
        self._change(set_thumbnail=enabled)

    def on_open_thumbnail(self) -> None:
        if self._cover and self._cover.is_file():
            self._shell.open_path(self._cover)

    def _make_cover(self) -> None:
        """Hace (en segundo plano) la miniatura que toca; solo si cambió el momento o el texto
        (p. ej. se escribió el nombre del jefe). Una a la vez: al terminar se mira si hace falta otra."""
        if (self._covers is None or self._video is None or self._output is None or self._cover_busy
                or not self._shown):     # hasta abrir Publicar no se escribe nada en la salida
            return
        plan = plan_thumbnail(self._shorts, self._chapter_list().chapters)
        key = (self._video, self._output, plan)
        if key == self._cover_key:
            return
        self._cover_key = key
        if plan is None:
            self._cover, self._cover_note = None, ""
            return
        self._cover_busy = True
        self._cover_note = "Haciendo la miniatura…"
        video, destination = self._video, self._output / thumbnail_file_name(self._video.stem)
        covers = self._covers
        self._tasks.run(lambda: covers.make(video, plan, destination), lambda image, error: self._on_cover(key, image, error))

    def _on_cover(self, key: tuple, image: Optional[Path], error: str) -> None:
        self._cover_busy = False
        if key == self._cover_key:
            self._cover = image
            reason = re.sub(r"^\w+Error: ", "", error)    # sin el nombre técnico del error
            self._cover_note = (_cover_note(key[2]) if image else f"No se pudo hacer la miniatura: {reason}")
        self._make_cover()            # el vídeo o los nombres pudieron cambiar mientras tanto
        self._show()

    def on_preview(self, key: str) -> None:
        """Ver el Short (o el vídeo completo) con el reproductor del sistema."""
        files = {s.file.name: s.file for s in self._shorts}
        files.update({m.file.name: m.file for m in self._montages})
        if self._video:
            files.setdefault(self._video.name, self._video)
        file = files.get(key)
        if file and file.is_file():
            self._shell.open_path(file)

    # --- quién habla y contra quién se lucha (lector de texto, en segundo plano y en disco) ----
    def _read_names(self) -> None:
        """Una sola tarea de fondo para todos los Shorts con lector de nombres que falten."""
        if self._reading_names or self._video is None or not self._shown:
            return
        skip = ENEMY_KINDS if is_match_video(self._chapter_list().chapters) else ()   # ver `_enemies`
        pending = [s for s in self._shorts if s.kind in self._name_readers and s.kind not in skip
                   and s.file not in self._names_asked]
        if not pending:
            return
        self._names_asked.update(s.file for s in pending)
        self._reading_names = True
        video, readers = self._video, self._name_readers
        self._tasks.run(lambda: {s.file: readers[s.kind].read(video, s.start, s.end) for s in pending},
                        self._on_names)

    def _on_names(self, found: Optional[Dict[Path, List[str]]], error: str) -> None:
        self._reading_names = False
        self._names.update({file: names for file, names in (found or {}).items() if names})
        self._read_names()         # por si llegaron Shorts nuevos mientras tanto
        self._show()

    def _on_thumbnail(self, video: Path, image: Optional[Path]) -> None:
        if video in self._thumbs and image is not None:
            self._thumbs[video] = image
            self._show()

    # --- canal -------------------------------------------------------------------------------
    def on_client_secret_chosen(self, path: Path) -> None:
        try:
            self._account.install_client_secret(path)
        except (PublishError, OSError) as exc:
            self._view.show_error(str(exc))
            return
        self._view.show_account(AccountState.DISCONNECTED, "Credenciales listas. Pulsa «Conectar con YouTube».")

    def on_connect(self) -> None:
        if not self._account.has_client_secret():
            self._view.show_error(NEED_CREDENTIALS)
            return
        self._view.show_account(AccountState.WORKING, "Da permiso en el navegador que se ha abierto…")
        self._tasks.run(self._account.connect, self._on_connected)

    def on_disconnect(self) -> None:
        if self.is_busy() or not self._view.confirm("¿Desconectar el canal de YouTube en este PC?"):
            return
        self._channel, self._channel_day = "", None
        self._view.show_account(AccountState.WORKING, "Retirando el permiso…")
        self._tasks.run(self._account.disconnect, self._on_disconnected)

    def _on_disconnected(self, _result: object, error: str) -> None:
        text = "Sin conectar. Pulsa «Conectar con YouTube»." if not error else f"Desconectado en este PC ({error})."
        self._view.show_account(AccountState.DISCONNECTED, text)
        self._show()

    def on_read_calendar(self) -> None:
        """Mira en el canal cuál es el último Short programado."""
        if not self._channel:
            self._view.show_error("Conecta antes el canal de YouTube.")
            return
        self._view.show_calendar_note("Mirando el calendario del canal…")
        self._tasks.run(self._account.scheduled_videos, self._on_scheduled)

    # --- opciones ----------------------------------------------------------------------------
    def on_long_title_changed(self, title: str) -> None:
        self._remember_title(title)
        self._change(long_title=title)
        self._fetch_previous()

    def on_long_source_changed(self, value: str) -> None:
        try:
            self._change(long_source=LongSource(value))
        except ValueError:
            return
        self._fetch_existing()

    def on_existing_link_changed(self, text: str) -> None:
        """El enlace del vídeo completo que ya está en YouTube (subido a mano)."""
        video_id = parse_video_id(text)
        if text.strip() and not video_id:
            self._view.show_error(f"«{text.strip()}» no parece un enlace de YouTube (p. ej. https://youtu.be/…).")
            self._show()
            return
        if video_id != self._draft.existing_long_id:
            self._existing, self._existing_status, self._existing_busy = None, "", False
            self._change(existing_long_id=video_id)
            self._fetch_existing()

    def on_intro_changed(self, text: str) -> None:
        self._change(intro=text)

    def on_tags_changed(self, text: str) -> None:
        self._change(tags=text)

    def on_playlist_changed(self, text: str) -> None:
        self._change(playlist=text.strip())

    def on_per_day_changed(self, value: int) -> None:
        """Cuántos Shorts al día: es del canal, no de un vídeo (se recuerda para los siguientes)."""
        per_day = clamp_per_day(value)
        if per_day == self._schedule.per_day:
            return
        self._schedule = self._schedule.with_per_day(per_day)
        self._save_pref(SHORTS_PER_DAY, per_day)
        self._show()

    def on_link_toggled(self, enabled: bool) -> None:
        self._change(link_in_shorts=enabled)

    def on_timing_changed(self, value: str) -> None:
        try:
            self._change(timing=LongTiming(value))
        except ValueError:
            pass

    def on_first_day_changed(self, day: date) -> None:
        self._change(first_day=None if day == self._channel_day else day)

    def on_follow_channel(self) -> None:
        """Vuelve a empezar el día que toca según el canal (olvida el día elegido a mano)."""
        self._change(first_day=None)
        self.on_read_calendar()

    # --- tabla -------------------------------------------------------------------------------
    def on_title_edited(self, key: str, title: str) -> None:
        if self._video and key == self._video.name:
            self._remember_title(title)
            self._change(long_title=title)
        elif any(s.file.name == key for s in self._shorts):
            proposed = self._proposed_titles().get(key, "")
            self._set_draft(self._draft.with_choice(key, title="" if title.strip() == proposed else title))
        elif montage := self._montage(key):
            proposed = montage_title(self._title_base(), montage.kind)
            self._set_draft(self._draft.with_choice(key, title="" if title.strip() == proposed else title))

    def on_include_toggled(self, key: str, include: bool) -> None:
        if self._video and key == self._video.name and self._draft.long_source != LongSource.YOUTUBE:
            self._change(long_source=LongSource.APP if include else LongSource.NONE)
        elif any(s.file.name == key for s in self._shorts) or self._montage(key):
            self._set_draft(self._draft.with_choice(key, include=include))

    def on_move(self, key: str, offset: int) -> None:
        names = tuple(s.file.name for s in ordered_shorts(self._shorts, self._draft.order))
        self._change(order=move(names, key, offset))

    # --- el botón único (pantalla de inicio) -------------------------------------------------
    def existing_link(self) -> str:
        """El enlace del vídeo completo si ya está en YouTube ("" si lo sube la app)."""
        if self._draft.long_source != LongSource.YOUTUBE or not self._draft.existing_long_id:
            return ""
        return f"https://youtu.be/{self._draft.existing_long_id}"

    def set_existing_link(self, text: str) -> None:
        """Con enlace: el vídeo completo ya está en YouTube. Sin él: lo sube la app."""
        if not text.strip():
            if self._draft.long_source == LongSource.YOUTUBE:
                self._change(long_source=LongSource.APP)
            return
        if self._draft.long_source != LongSource.YOUTUBE:
            self._change(long_source=LongSource.YOUTUBE)
        self.on_existing_link_changed(text)

    def preparing(self) -> str:
        """Qué falta por preparar antes de subir (títulos con nombres, miniaturas, el capítulo
        anterior…), o "" si ya está todo. Subir antes dejaría títulos o miniaturas a medias."""
        waiting = [what for what, busy in (
            ("los nombres de personajes y enemigos", self._reading_names),
            ("la miniatura del vídeo completo", self._cover_busy),
            ("la miniatura del resumen", bool(self._summary_cover and self._summary_cover.busy)),
            ("el capítulo anterior", self._previous_busy),
            ("el vídeo completo en YouTube", self._existing_busy)) if busy]
        return ("Un momento: aún se está preparando " + ", ".join(waiting) + ".") if waiting else ""

    def upload_without_asking(self) -> Optional[str]:
        """Sube y programa todo lo que toca sin preguntar (Rezi lo pidió así para el botón
        único: «al terminar sube todo»). Devuelve por qué no se pudo, o None si arrancó."""
        if self.is_busy():
            return "Ya hay una subida en marcha."
        self.refresh()
        waiting = self.preparing()      # releer la salida pudo traer Shorts nuevos que preparar
        if waiting:
            return waiting
        items = self._plan()
        problems = self._blockers(items)
        if problems:
            return " ".join(problems)
        self._start_upload(items)
        return None

    # --- borradores subidos a mano (tercer botón de inicio) ------------------------------------
    def prepare_drafts(self, done: Callable[[Optional[str]], None]) -> None:
        """Completa y programa los vídeos de esta salida que ya están en el canal en borrador
        (Rezi, 25 dic: subirlos a mano va mucho más rápido). Mirar el canal tarda: `done(None)` si
        ha arrancado, `done("")` si el usuario dijo que no, o `done(por qué no se pudo)`."""
        if self.is_busy():
            done("Ya hay una subida en marcha.")
            return
        self.refresh()
        problem = self.preparing() or " ".join(self._setup_problems())
        if problem:
            done(problem)
            return
        looking = self._looking = object()
        video = self._video
        ids = [i for i in (self._registry_id(f) for f in self._uploaded()) if i]

        def look() -> tuple:
            return self._account.scheduled_videos(), self._account.missing_videos(ids), self._account.channel_drafts()

        def found(result: Optional[tuple], error: str) -> None:
            if looking is not self._looking:
                return                             # se paró mientras tanto
            self._looking = None
            if result is None:
                done(f"No se pudo mirar el canal: {error}")
            elif video != self._video:
                done("Has cambiado de vídeo mientras se miraba el canal: vuelve a pulsar.")
            else:
                scheduled, missing, drafts = result
                self._on_missing(missing, "")      # borrado en Studio y vuelto a subir a mano: ya no cuenta como subido
                self._on_scheduled(scheduled, "")
                done(self._complete_drafts(drafts))
        self._tasks.run(look, found)

    def _complete_drafts(self, drafts: Sequence[ChannelDraft]) -> Optional[str]:
        matches = match_drafts({i.file: i.file.stat().st_size for i in self._plan() if i.file.is_file()}, drafts)
        notes = self._draft_notes(matches, drafts)
        if not matches.found:
            return "\n\n".join([NO_DRAFTS, *notes])
        items = [replace(i, video_id=matches.found[i.file].video_id) for i in self._plan(only=matches.found)]
        problems = plan_problems(items, self._now())
        if problems:
            return "\n".join(problems)
        if not self._view.confirm(self._drafts_question(items, notes)):
            return ""
        self._start_upload(items)
        return None

    def _draft_notes(self, matches: DraftMatches, drafts: Sequence[ChannelDraft]) -> List[str]:
        notes = []
        if matches.repeated:
            names = ", ".join(f.name for f in matches.repeated)
            notes.append(f"Están más de una vez en borrador y no se tocan: {names}. Borra las copias en YouTube Studio.")
        unknown = sum(1 for d in drafts if not d.file_name)
        if unknown:
            notes.append(f"YouTube aún no dice de qué archivo {_are(unknown)}. Si acabas de "
                         "subirlos, vuelve a pulsar en unos minutos.")
        long_missing = (self._draft.long_source == LongSource.APP and self._draft.link_in_shorts and self._video
                        and self._video not in matches.found and self._video not in self._uploaded())
        if matches.found and long_missing:
            notes.append("Ojo: saldrán sin el enlace del vídeo completo, que aún no está en YouTube. Si ya lo has "
                         "subido, pega antes su enlace en inicio.")
        return notes

    def _drafts_question(self, items: Sequence[UploadItem], notes: Sequence[str]) -> str:
        one = len(items) == 1
        lines = [f"Se va{'' if one else 'n'} a completar {len(items)} borrador{'' if one else 'es'} de tu canal "
                 f"«{self._channel}»:"]
        lines += [f"• {i.title}: {format_day(i.publish_at, self._schedule)}" for i in items[:DRAFTS_SHOWN]]
        if len(items) > DRAFTS_SHOWN:
            lines.append(f"• y {len(items) - DRAFTS_SHOWN} más")
        lines.append("\nSe cambian el título, la descripción, las etiquetas, la lista, la miniatura y la fecha: lo que "
                     "tengan escrito ahora se sustituye. Los demás vídeos del canal no se tocan.")
        lines += [f"\n{note}" for note in notes]
        lines.append(f"\n¿Completar{'lo' if one else 'los'} y programar{'lo' if one else 'los'}?")
        return "\n".join(lines)

    # --- subir -------------------------------------------------------------------------------
    def on_upload(self) -> None:
        if self.is_busy():
            return
        items = self._plan()
        problems = self._blockers(items)
        if problems:
            self._view.show_error("\n".join(problems))
            return
        if not self._view.confirm(self._summary(items)):
            return
        self._start_upload(items)

    def _start_upload(self, items: Sequence[UploadItem]) -> None:
        self._save_draft()
        self._remember_title(self._draft.long_title)
        self._job.start(self._jobs.job_for(items, self._long_video(), self._playlist_target()), self._output or Path.cwd(),
                        "Conectando con YouTube…")

    def on_cancel(self) -> None:
        if self.is_busy() and self._view.confirm(
                "¿Parar la subida? Lo que ya esté subido se queda; el vídeo a medias se empezará de nuevo."):
            self._job.cancel()

    # --- callbacks ---------------------------------------------------------------------------
    def _on_connected(self, channel: Optional[str], error: str) -> None:
        if channel is None:
            self._channel = ""
            self._view.show_account(AccountState.DISCONNECTED, f"No se pudo conectar: {error}")
            self._show()
            return
        self._channel = channel
        self._view.show_account(AccountState.CONNECTED, f"Conectado: {channel}")
        self.on_read_calendar()
        self._fetch_existing()
        self._fetch_previous()

    def _fetch_existing(self) -> None:
        """Lee del canal el título y la fecha del vídeo completo subido a mano."""
        video_id = self._draft.existing_long_id
        if self._draft.long_source != LongSource.YOUTUBE or not video_id or not self._channel:
            return
        if self._existing and self._existing.video_id == video_id:
            return
        self._existing_status = "Leyendo el vídeo en YouTube…"
        self._existing_busy = True
        self._show()
        self._tasks.run(lambda: self._account.existing_video(video_id),
                        lambda video, error: self._on_existing(video_id, video, error))

    def _title_base(self) -> str:
        return title_base(self._draft, self._existing)

    def _series_title(self) -> str:
        """El título que dice la serie y el capítulo: el del vídeo completo en YouTube si ya está
        (lo puso Rezi), si no el que se va a usar al subirlo."""
        if self._draft.long_source == LongSource.YOUTUBE and self._existing:
            return self._existing.title.strip()
        return self._draft.long_title.strip()

    def _fetch_previous(self) -> None:
        """Busca en el canal el capítulo anterior de la serie («NTE #1» para «NTE #2»): de él
        salen la lista y las etiquetas si no se escriben (Rezi, 16 dic)."""
        title = self._series_title()
        if not self._channel or title == self._previous_for:
            return
        self._previous_for, self._previous = title, None
        found = chapter_number(title)
        if found is None or found[1] <= 1:      # el primer capítulo: lista y etiquetas las pone Rezi
            self._previous_note, self._previous_busy = "", False
            self._show()
            return
        self._previous_note = "Buscando el capítulo anterior en el canal…"
        self._previous_busy = True
        self._show()
        self._tasks.run(lambda: self._account.previous_chapter(title),
                        lambda video, error: self._on_previous(title, video, error))

    def _on_previous(self, title: str, video: Optional[ExistingVideo], error: str) -> None:
        if title != self._previous_for:
            return   # el título cambió mientras tanto (sigue ocupado: la búsqueda nueva está en marcha)
        self._previous_busy = False
        self._previous = video
        if error:
            self._previous_note = f"No se pudo buscar el capítulo anterior: {error}"
        elif video is None:
            self._previous_note = (f"No hay un capítulo anterior de «{title}» en el canal: lista y etiquetas, "
                                   "las de aquí (o súbelo tú con ellas).")
        else:
            self._previous_note = f"Lista y etiquetas de «{video.title}», el capítulo anterior."
        self._show()

    def _on_existing(self, video_id: str, video: Optional[ExistingVideo], error: str) -> None:
        if video_id != self._draft.existing_long_id:
            return   # el usuario pegó otro enlace (o cambió de vídeo) mientras tanto: sigue la otra lectura
        self._existing_busy = False
        self._existing = video
        if video is None:
            self._existing_status = f"No se pudo leer: {error}"
        else:
            when = (f"se publica el {format_day(video.publish_at, self._schedule)}" if video.publish_at
                    else "privado y sin fecha")
            self._existing_status = f"«{video.title}», {when}."
        self._fetch_previous()          # la serie y el número salen del título del vídeo de YouTube
        self._show()

    def _on_scheduled(self, videos: Optional[List[ScheduledVideo]], error: str) -> None:
        if videos is None:
            self._view.show_calendar_note(f"No se pudo leer el calendario del canal: {error}")
            self._show()
            return
        self._channel_day = first_free_day(videos, self._now(), self._schedule)
        shorts = [v.publish_at for v in videos if v.is_short]
        last = format_day(max(shorts), self._schedule) if shorts else ""
        self._view.show_calendar_note(
            (f"Último Short programado en el canal: {last}. " if last else "No hay Shorts programados. ")
            + f"El primer día libre es el {format_day(self._schedule.at(self._channel_day), self._schedule)}.")
        self._show()
        self._check_still_uploaded()      # recién conectado: lo que ya estaba en la lista

    def _check_still_uploaded(self) -> None:
        """Lo que el registro da por subido de esta salida, ¿sigue en el canal? Si se borró en
        YouTube Studio, se olvida y se vuelve a subir (NTE, 20 dic: se borraron los vídeos viejos,
        se rehicieron los Shorts idénticos y solo se subió 1 de 10)."""
        ids = [i for i in (self._registry_id(f) for f in self._uploaded()) if i]
        if not ids:
            return
        self._tasks.run(lambda: self._account.missing_videos(ids), self._on_missing)

    def _registry_id(self, file: Path) -> str:
        record = self._registry.get(file)
        return record.video_id if record else ""

    def _on_missing(self, missing: Optional[List[str]], _error: str) -> None:
        if missing and self._registry.forget(missing):
            self._view.show_calendar_note(f"{len(missing)} vídeo(s) del registro ya no están en el canal "
                                          "(borrados en YouTube): se volverán a subir.")
            self._show()

    def _on_upload_finished(self, exit_code: int, _output: Path) -> None:
        self._show()
        for listener in self._finished_listeners:
            listener(exit_code == 0)
        if self._channel:
            self._tasks.run(self._account.scheduled_videos, self._on_scheduled)   # el calendario cambió

    # --- privados ----------------------------------------------------------------------------
    def _playlist_target(self) -> PlaylistTarget:
        long_id = self._existing.video_id if (self._draft.long_source == LongSource.YOUTUBE and self._existing) else ""
        return PlaylistTarget(self._draft.playlist, long_id, self._previous.video_id if self._previous else "")

    def _change(self, **changes) -> None:
        self._set_draft(replace(self._draft, **changes))

    def _set_draft(self, draft: PublishDraft) -> None:
        self._draft = draft
        self._save_draft()
        self._show()

    def _save_draft(self) -> None:
        if self._video:
            self._drafts.save(self._video, self._draft)

    def _montage(self, key: str) -> Optional[MontageCandidate]:
        return next((m for m in self._montages if m.file.name == key), None)

    def _needs_title(self, video_stem: str) -> bool:
        title = self._draft.long_title
        return not title or borrowed_title(title, self._shared_title(), video_stem)

    def _last_title(self, video_stem: str) -> str:
        """El último título usado con ese juego (cada juego sigue su propia serie)."""
        saved = self._titles_by_game().get(game_of(video_stem))
        if saved:
            return str(saved)
        shared = self._shared_title()
        return shared if game_of(shared) == game_of(video_stem) else ""

    def _titles_by_game(self) -> Dict[str, str]:
        saved = self._prefs.load_section(PREFS_SECTION).get(TITLES_BY_GAME) if self._prefs else None
        return saved if isinstance(saved, dict) else {}

    def _shared_title(self) -> str:
        return str(self._prefs.load_section(PREFS_SECTION).get(LAST_TITLE, "")) if self._prefs else ""

    def _remember_title(self, title: str) -> None:
        """El título que el usuario escribe o con el que sube: de ahí sale el del próximo vídeo del
        mismo juego."""
        if title.strip() and self._video:
            self._save_pref(TITLES_BY_GAME, {**self._titles_by_game(), game_of(self._video.stem): title.strip()})

    def _saved_per_day(self, default: int) -> int:
        """Lo elegido la última vez; si nunca se eligió, el del calendario que se le dio."""
        saved = self._prefs.load_section(PREFS_SECTION).get(SHORTS_PER_DAY) if self._prefs else None
        return default if saved is None else clamp_per_day(saved)

    def _save_pref(self, key: str, value: object) -> None:
        if self._prefs:
            self._prefs.save_section(PREFS_SECTION, {**self._prefs.load_section(PREFS_SECTION), key: value})

    def _long_video(self) -> Optional[Path]:
        return self._video

    def _manual_day(self) -> Optional[date]:
        """El primer día elegido a mano, si aún vale (un día ya pasado se ignora)."""
        day = self._draft.first_day
        return day if day and day >= earliest_day(self._now(), self._schedule) else None

    def _first_day(self) -> Optional[date]:
        """El elegido a mano o el primer libre del canal. Este se calculó al leer el calendario:
        con la app abierta desde ayer sería hoy (horas ya pasadas), así que como pronto, mañana."""
        if self._manual_day():
            return self._manual_day()
        if self._channel_day is None:
            return None
        return max(self._channel_day, earliest_day(self._now(), self._schedule))

    def _included_shorts(self) -> List[ShortCandidate]:
        uploaded = self._uploaded()
        return [s for s in self._shorts if self._draft.choice(s.file.name).include and s.file not in uploaded]

    def _stale_montages(self) -> Tuple[str, ...]:
        uploaded = self._uploaded()
        return tuple(m.kind for m in self._montages if m.stale and m.file not in uploaded)

    def _uploaded(self) -> Dict[Path, str]:
        files = ([s.file for s in self._shorts] + [m.file for m in self._montages]
                 + ([self._video] if self._video else []))
        return {f: record.url for f in files if (record := self._registry.get(f))}

    def _names_of(self, kinds: Sequence[str]) -> Dict[str, List[str]]:
        """Los nombres leídos en los Shorts de ESTA salida de esos tipos, por nombre de archivo
        (como el borrador): quién habla (`SPEAKER_KINDS`) o el enemigo (`ENEMY_KINDS`)."""
        return {s.file.name: self._names[s.file] for s in self._shorts
                if s.kind in kinds and s.file in self._names}

    def _enemies(self) -> Dict[str, List[str]]:
        """En una partida en línea, ninguno: sería el apodo de otra persona en un título público."""
        return {} if is_match_video(self._chapter_list().chapters) else self._names_of(ENEMY_KINDS)

    def _mission_names(self) -> List[str]:
        return [m.name for m in self._missions.missions(self._video)] if self._missions and self._video else []

    def _chapter_list(self) -> VideoChapters:
        return self._chapters() or VideoChapters(0, ())

    def _proposed_titles(self) -> Dict[str, str]:
        ordered = ordered_shorts(self._shorts, self._draft.order)
        return propose_short_titles(self._title_base(), ordered, self._chapter_list().chapters,
                                    self._names_of(SPEAKER_KINDS), self._enemies(), self._mission_names())

    def _plan(self, only: Optional[Collection[Path]] = None) -> List[UploadItem]:
        """Lo que falta por subir; con `only`, solo esos archivos (con el título y el número que les
        toca entre todos, y las fechas seguidas)."""
        day = self._first_day()
        if self._video is None or day is None:
            return []
        chapters = self._chapter_list()
        skip = set(self._uploaded())
        if only is not None:
            skip |= {self._video, *(s.file for s in self._shorts), *(m.file for m in self._montages)} - set(only)
        items = build_plan(self._draft, self._video, chapters.text, self._shorts, chapters.chapters, day,
                           self._schedule, uploaded=skip, existing_long=self._existing,
                           speakers=self._names_of(SPEAKER_KINDS), enemies=self._enemies(),
                           missions=self._mission_names(),
                           montages=self._montages, previous=self._previous)
        summary = self._summary_cover.image if self._summary_cover else None
        long_cover = self._cover if self._draft.set_thumbnail else None
        return [replace(i, thumbnail=long_cover) if i.kind == UploadKind.LONG and long_cover
                else replace(i, thumbnail=summary) if i.kind == UploadKind.MONTAGE and i.clip_kind == SUMMARY_KIND and summary
                else i for i in items]

    def _update_summary_cover(self) -> None:
        """Resumen: la imagen de la serie (la del vídeo completo en YouTube o, si no, la del
        capítulo anterior) con «RESUMEN #N»."""
        if self._summary_cover is None:
            return
        source = self._existing if (self._draft.long_source == LongSource.YOUTUBE and self._existing) else self._previous
        has_summary = any(m.kind == SUMMARY_KIND and not m.stale for m in self._montages)
        self._summary_cover.update(source.video_id if source and has_summary and self._channel else "",
                                   source.title if source else "", summary_caption(self._series_title()),
                                   self._output, self._video)

    def _setup_problems(self) -> List[str]:
        """Lo que hace falta antes de mirar ningún plan: el vídeo, el canal y el vídeo completo."""
        if self._video is None:
            return [NO_VIDEO]
        if not self._channel:
            return ["Conecta antes el canal de YouTube."]
        if self._draft.long_source == LongSource.YOUTUBE:
            if not self._draft.existing_long_id:
                return ["Pega el enlace del vídeo completo que ya está en YouTube."]
            if self._existing is None:
                return [self._existing_status or "Falta leer el vídeo completo en YouTube."]
        return []

    def _blockers(self, items: Sequence[UploadItem]) -> List[str]:
        problems = self._setup_problems()
        if problems:
            return problems
        if self._first_day() is None:
            return ["Aún no se sabe qué día toca: pulsa «Mirar en el canal» o elige el primer día."]
        if not items:
            return ["Ya está todo subido (o no hay nada marcado para subir)."]
        return plan_problems(items, self._now())

    def _plan_context(self) -> PlanContext:
        existing = self._existing if self._draft.long_source == LongSource.YOUTUBE else None
        if self._draft.playlist:
            playlist = f"«{self._draft.playlist}»"
        elif existing:
            playlist = "la del vídeo completo" + (f" (o la de «{self._previous.title}»)" if self._previous else "")
        elif self._previous:
            playlist = f"la de «{self._previous.title}», el capítulo anterior"
        else:
            playlist = ""
        summary = self._summary_cover.image if self._summary_cover else None
        return PlanContext(existing.title if existing else "", playlist,
                           summary_caption(self._series_title()) if summary else "",
                           shorts_ready=bool(self._shorts),
                           stale_montages=self._stale_montages(),
                           repeated=tuple(repeated_moments(self._included_shorts())))

    def _summary(self, items: Sequence[UploadItem]) -> str:
        lines = [f"Se van a subir {len(items)} vídeos al canal «{self._channel}»:"]
        long_items = [i for i in items if i.kind == UploadKind.LONG]
        lines += [f"• {line}" for line in plan_overview(items, self._schedule, self._plan_context()).as_lines()]
        lines.append("\nQuedan privados y YouTube los publica solo en su fecha.")
        chapter_problems = self._chapter_list().problems if long_items else []
        if chapter_problems:
            lines.append("\nOjo, YouTube no enseñará los capítulos: " + " ".join(chapter_problems))
        lines.append("\n¿Subir ahora?")
        return "\n".join(lines)

    def _show(self) -> None:
        self._update_summary_cover()
        day = self._first_day()
        self._view.show_settings(PublishSettings(
            has_long_video=self._video is not None, long_title=self._draft.long_title,
            long_source=self._draft.long_source.value,
            existing_link=youtube_url(self._draft.existing_long_id) if self._draft.existing_long_id else "",
            existing_status=self._existing_status, intro=self._draft.intro,
            link_in_shorts=self._draft.link_in_shorts, timing=self._draft.timing.value, first_day=day,
            follows_channel=self._manual_day() is None, thumbnail=self._cover, thumbnail_note=self._cover_note,
            set_thumbnail=self._draft.set_thumbnail, tags=self._draft.tags, playlist=self._draft.playlist,
            shorts_per_day=self._schedule.per_day,
            series_note="\n".join(n for n in (self._previous_note,
                                               self._summary_cover.note if self._summary_cover else "") if n)))
        items = self._plan()                       # una vez por repintado (lee el registro de subidas)
        self._view.show_rows(self._rows(items))
        if self._plan_listeners:
            overview = plan_overview(items, self._schedule, self._plan_context()) if self._video else None
            for listener in self._plan_listeners:
                listener(overview)
        problems = plan_problems(items, self._now()) if items else []
        if self._video is None:
            problems = [NO_VIDEO]
        elif not self._shorts:
            problems = [NO_SHORTS, *problems]
        reading = [READING_NAMES] if self._reading_names else []
        self._view.show_problems(problems + self._unnamed_bosses() + reading)
        ready = bool(items) and not self._blockers(items) and not self.is_busy()
        label = f"Subir y programar {len(items)} vídeo{'' if len(items) == 1 else 's'}" if items else "Subir y programar"
        self._view.set_can_upload(ready, label)

    def _unnamed_bosses(self) -> List[str]:
        """Aviso (no impide subir): Shorts de jefe que saldrían con «Jefe N» en el título."""
        chapters = self._chapter_list().chapters
        uploaded = self._uploaded()
        pending = []
        for short in self._shorts:
            choice = self._draft.choice(short.file.name)
            boss = short_boss(chapters, short) if short.kind == "jefe" else ""
            if boss and is_unnamed_boss(boss) and choice.include and not choice.title and short.file not in uploaded:
                pending.append(f"{boss} ({format_timestamp(short.start)})")
        if not pending:
            return []
        return [f"Sin nombre: {', '.join(pending)}. Escríbelo en «Pines y capítulos» (se cambia aquí solo) "
                "o cambia el título con doble clic."]

    def _rows(self, items: Sequence[UploadItem]) -> List[PublishRow]:
        if self._video is None:
            return []
        uploaded = self._uploaded()
        planned = {item.file: item for item in items}
        rows = [replace(self._long_row(planned, uploaded), thumbnail=self._cover)]
        titles = self._proposed_titles()
        for short in ordered_shorts(self._shorts, self._draft.order):
            choice = self._draft.choice(short.file.name)
            row = self._row(short.file, KIND_LABELS.get(short.kind, short.kind.capitalize()),
                            choice.title or titles.get(short.file.name, ""), choice.include, planned, uploaded)
            rows.append(replace(row, moment=format_timestamp(short.start), thumbnail=self._thumbs.get(short.file)))
        for montage in self._montages:
            choice = self._draft.choice(montage.file.name)
            title = choice.title or montage_title(self._title_base(), montage.kind)
            row = self._row(montage.file, MONTAGE_LABEL, title, choice.include, planned, uploaded)
            if montage.stale and montage.file not in uploaded:
                row = replace(row, when=STALE_MONTAGE)
            summary = self._summary_cover.image if self._summary_cover and montage.kind == SUMMARY_KIND else None
            rows.append(replace(row, thumbnail=summary or self._thumbs.get(montage.file)))
        return rows

    def _long_row(self, planned: Dict[Path, UploadItem], uploaded: Dict[Path, str]) -> PublishRow:
        source = self._draft.long_source
        if source != LongSource.YOUTUBE:
            return self._row(self._video, LONG_LABEL, self._draft.long_title, source == LongSource.APP,
                             planned, uploaded, is_long=True)
        if self._existing is None:
            when = "Falta el enlace" if not self._draft.existing_long_id else "Leyendo en YouTube…"
            return PublishRow(self._video.name, LONG_LABEL, "", when, True, "", is_long=True)
        when = (f"En YouTube · {format_day(self._existing.publish_at, self._schedule)}"
                if self._existing.publish_at else "En YouTube · sin fecha")
        return PublishRow(self._video.name, LONG_LABEL, self._existing.title, when, True, self._existing.url,
                          is_long=True)

    def _row(self, file: Path, kind: str, title: str, include: bool, planned: Dict[Path, UploadItem],
             uploaded: Dict[Path, str], is_long: bool = False) -> PublishRow:
        record = self._registry.get(file) if file in uploaded else None
        if record:
            when = f"Subido · {format_day(record.publish_at, self._schedule)}"
            title = record.title or title
        elif not include:
            when = "No se sube"
        elif file in planned:
            when = format_day(planned[file].publish_at, self._schedule)
        else:
            when = "Falta saber el día"
        return PublishRow(file.name, kind, title, when, include, uploaded.get(file, ""), is_long)


STALE_MONTAGE = "No se sube: es de unos Shorts anteriores"


def _readers_by_kind(readers: Mapping[Sequence[str], Optional[NameReader]]) -> Dict[str, NameReader]:
    """Tipo de Short → quién lee sus nombres (sin los lectores que no están instalados)."""
    return {kind: reader for kinds, reader in readers.items() if reader is not None and reader.available
            for kind in kinds}


def _are(count: int) -> str:
    return "es 1 borrador" if count == 1 else f"son {count} borradores"


def _cover_note(plan: ThumbnailPlan) -> str:
    moment = format_timestamp(plan.second)
    if plan.caption:
        return f"Miniatura: {plan.caption} ({moment}). Sale en la carpeta de salida."
    return (f"Miniatura sin texto ({moment}): pon el nombre del jefe en «Pines y capítulos» y saldrá "
            "con él. Sale en la carpeta de salida.")

