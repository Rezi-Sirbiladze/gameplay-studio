"""Lógica de la pestaña de capítulos, sin Qt.

Al elegir un vídeo se cargan sus capítulos guardados o, si no hay, se proponen a partir del
análisis del motor. El usuario cambia títulos, iconos y tiempos; cada cambio se guarda al
momento y el texto para YouTube se vuelve a escribir, con avisos si incumple sus reglas.

En un juego que escribe el título de cada misión entre comillas, los capítulos son las misiones:
salen de los carteles que ya se buscan para los fails, y entonces no se leen zonas (tarda mucho más).

En un juego por partidas los capítulos son las partidas: se mira lo primero, y ya no se leen
jefes ni zonas. El resumen espera a saberlo (`when_matches_known`).

Los jefes nacen como «Jefe N» y los tramos de explorar como «Explorando». Si hay lector de
texto, la primera vez que se abre un vídeo se leen de la pantalla en segundo plano, primero
los nombres de los jefes (rápido) y luego los carteles de zona (minutos), y se ponen solos
(solo en los que aún tienen el título de serie: lo escrito a mano no se toca). Con el botón
se puede volver a intentar.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set

from ..domain.boss_names import apply_boss_names, unnamed_fights
from ..domain.matches import Match, is_match_video, match_chapters
from ..domain.missions import title_events, without_skipped
from ..domain.zone_names import ZoneEvent, apply_place_names, has_unnamed_explore
from ..domain.chapters import ICONS, Chapter, ChapterKind, VideoChapters, parse_timestamp, rename_boss
from ..services.contracts import BackgroundTasks, BossNameReader, ChapterDetector, ChapterStore, MatchReader, MissionReader, ZoneNameReader
from .views import ChaptersView

NO_VIDEO = "Elige un vídeo (no una carpeta) en la columna de la izquierda."
NO_ANALYSIS = ("No hay análisis de este vídeo: analízalo antes en la pestaña Automático "
               "(basta con «Solo analizar»).")
NEW_TITLE = "Nuevo capítulo"
NEW_GAP = 60          # sin posición del reproductor: el nuevo capítulo va este rato después
READING = "Leyendo en el vídeo el nombre de los jefes…"
READING_ZONES = "Buscando en el vídeo carteles de zona y títulos de misión (tarda unos minutos)…"
NOTHING_TO_READ = "Todos los jefes tienen ya nombre."
NO_ZONES = "No se vio ningún cartel de zona ni título de misión."


class ChaptersPresenter:
    def __init__(self, view: ChaptersView, detector: ChapterDetector, store: ChapterStore,
                 player_position: Callable[[], float], names: Optional[BossNameReader] = None,
                 tasks: Optional[BackgroundTasks] = None, zones: Optional[ZoneNameReader] = None,
                 matches: Optional[MatchReader] = None, missions: Optional[MissionReader] = None) -> None:
        self._view = view
        self._detector = detector
        self._store = store
        self._position = player_position      # segundo que se ve en el reproductor (pestaña Pines)
        self._names = names if names is not None and names.available and tasks is not None else None
        self._zones = zones if zones is not None and zones.available and tasks is not None else None
        self._matches = matches if tasks is not None else None
        self._missions = missions
        self._by_themselves: Dict[Path, VideoChapters] = {}   # los últimos puestos sin tocar nada a mano
        self._tasks = tasks
        self._video: Optional[Path] = None
        self._output: Optional[Path] = None
        self._chapters: Optional[VideoChapters] = None
        self._reading = False
        self._names_tried: Set[Path] = set()   # vídeos cuyos nombres ya se intentaron leer solos
        self._listeners: List[Callable[[], None]] = []
        self._matching: Optional[object] = None      # la búsqueda de partidas en marcha
        self._signs_late = False                     # los carteles llegaron mientras se buscaban
        self._waiting: List[Callable[[], None]] = []

    def start(self) -> None:
        self._view.show_names(self._can_read, False, "")
        self._show()

    def add_change_listener(self, listener: Callable[[], None]) -> None:
        """Avisa cuando cambian los capítulos (la pestaña Publicar saca de ahí los títulos)."""
        self._listeners.append(listener)

    def current(self) -> Optional[VideoChapters]:
        """Los capítulos que se ven ahora (los usa la pestaña Publicar para la descripción)."""
        return self._chapters

    # --- contexto (vídeo y salida elegidos en el formulario común) -------------------------
    def on_context_changed(self, video: Optional[Path], output_dir: Path) -> None:
        reload = video != self._video or self._chapters is None
        self._video, self._output = video, output_dir
        if reload:
            self._chapters = self._store.load(video) if video else None
            if self._chapters is None and video:
                self._chapters = self._detector.detect(video, output_dir)
                self._remember()
        self._show()
        if video and self._chapters is not None and video not in self._names_tried:
            self._names_tried.add(video)
            self._read_names(quiet=True)

    # --- eventos de la vista -------------------------------------------------------------
    def on_detect_again(self) -> None:
        if self._video is None:
            return
        if self._chapters and not self._view.confirm("¿Empezar de cero? Se perderán los nombres que hayas escrito."):
            return
        detected = self._detector.detect(self._video, self._output)
        if detected is None:
            self._view.show_error(NO_ANALYSIS)
            return
        self._set(detected)
        self._remember()
        self._read_names(quiet=True)

    def on_signs_found(self, video: Path) -> None:
        """Ya se buscaron los carteles y menús del vídeo (lo pide el resumen): si es un juego de
        partidas, los capítulos son las partidas; si se leyeron títulos de misión, las misiones. Los
        que hayas tocado a mano no se cambian."""
        if video == self._video and self._matches is None:
            self._name_missions()
        if video != self._video or not self._untouched():
            return
        if self._matching is not None:
            self._signs_late = True
        else:
            self._read_matches()

    def when_matches_known(self, then: Callable[[], None]) -> None:
        """Llama a `then` cuando se sepa si el vídeo va por partidas (ya mismo si no se está mirando)."""
        if self._matching is None:
            then()
        else:
            self._waiting.append(then)

    def on_read_names(self) -> None:
        self._read_names(quiet=False)

    def on_title_edited(self, index: int, title: str) -> None:
        if self._valid(index):
            self._set(self._chapters.with_chapters(rename_boss(self._chapters.chapters, index, title)))

    def on_icon_changed(self, index: int, icon: str) -> None:
        if self._valid(index) and icon in ICONS:
            self._update(index, icon=icon)

    def on_time_edited(self, index: int, text: str) -> None:
        if not self._valid(index):
            return
        second = parse_timestamp(text)
        if second is None or not 0 <= second < self._chapters.duration:
            self._view.show_error(f"«{text}» no es un tiempo válido del vídeo (p. ej. 04:35 o 1:05:58).")
            self._show()   # vuelve a enseñar el tiempo bueno
            return
        self._update(index, start=second)

    def on_add(self) -> None:
        if self._chapters is None:
            return
        position = int(self._position())
        taken = {c.start for c in self._chapters.chapters}
        if position <= 0 or position in taken:
            position = max(taken, default=0) + NEW_GAP
        position = min(position, max(self._chapters.duration - 1, 0))
        if position in taken:
            return
        new = Chapter(position, "", NEW_TITLE, ChapterKind.EXPLORE)
        self._set(self._chapters.with_chapters([*self._chapters.chapters, new]))

    def on_remove(self, index: int) -> None:
        if self._valid(index):
            chapters = [c for i, c in enumerate(self._chapters.chapters) if i != index]
            self._set(self._chapters.with_chapters(chapters))

    def on_copy(self) -> None:
        if self._chapters and self._chapters.chapters:
            self._view.copy_to_clipboard(self._chapters.text)

    # --- nombres de los jefes (lector de texto, en segundo plano) --------------------------
    def _read_names(self, quiet: bool) -> None:
        """`quiet`: lanzado solo (al abrir el vídeo); sin jefes que leer no dice nada."""
        if self._video is None or self._chapters is None:
            return
        self._name_missions()
        if not self._can_read or self._reading:
            return
        if self._matches is not None and self._untouched():
            self._read_matches(lambda: self._read_boss_names(quiet))
        else:
            self._read_boss_names(quiet)

    def _read_boss_names(self, quiet: bool) -> None:
        if self._reading or self._video is None or self._chapters is None or self._by_matches():
            return
        if self._names is None or not unnamed_fights(self._chapters.chapters):
            before = [NOTHING_TO_READ] if self._names is not None and not quiet else []
            if before:
                self._view.show_names(True, False, NOTHING_TO_READ)
            self._read_place_names(quiet, before)
            return
        self._reading = True
        self._view.show_names(True, True, READING)
        video, output, chapters = self._video, self._output, self._chapters
        self._tasks.run(lambda: self._names.read(video, output, chapters, force=not quiet),
                        lambda names, error: self._on_names(video, names, error, quiet))

    def _on_names(self, video: Path, names: Optional[Dict[int, str]], error: str, quiet: bool) -> None:
        self._reading = False
        if video != self._video or self._chapters is None or self._by_matches():
            self._view.show_names(True, False, "")
            return
        if error:
            self._view.show_names(True, False, f"No se pudieron leer los nombres: {error}")
            return
        chapters, renamed = apply_boss_names(self._chapters.chapters, names or {})
        if renamed:
            untouched = self._by_themselves.get(video) == self._chapters
            self._set(self._chapters.with_chapters(chapters))
            if untouched:
                self._remember()
        missing = unnamed_fights(self._chapters.chapters)
        message = _names_message(names or {}, renamed, missing)
        self._view.show_names(True, False, message)
        self._read_place_names(quiet, [message])

    # --- partidas (juegos en línea) ---------------------------------------------------------
    def _read_matches(self, otherwise: Callable[[], None] = lambda: None) -> None:
        """Un capítulo por partida si el vídeo va por partidas; si no, `otherwise`. No espera a los
        nombres de jefe o de zona que se estén leyendo (tardan minutos y el resumen espera a esto)."""
        if self._matches is None:
            otherwise()
            return
        search = self._matching = object()
        self._signs_late = False
        video, output = self._video, self._output

        def done(matches: Optional[List[Match]], _error: str) -> None:
            if self._matching is not search:         # ya se está mirando otro vídeo
                return
            self._matching = None
            if video == self._video and self._chapters is not None:
                if self._signs_late:                 # se miró sin los carteles: otra vez
                    self._read_matches(otherwise)
                    return
                chapters = match_chapters(matches or [])
                if chapters and self._untouched():
                    self._set(self._chapters.with_chapters(chapters))
                    self._remember()
                    self._view.show_names(self._can_read, False, f"{len(matches or [])} partidas.")
                else:
                    self._name_missions()
                    otherwise()
            waiting, self._waiting = self._waiting, []
            for then in waiting:
                then()
        self._tasks.run(lambda: self._matches.read(video, output), done)

    # --- nombres de las zonas (carteles al entrar en un sitio nuevo) ------------------------
    def _read_place_names(self, quiet: bool, before: List[str]) -> None:
        """Después de los jefes. `before`: lo que se dijo de los jefes (se sigue enseñando)."""
        if self._zones is None or self._reading or self._video is None or self._chapters is None:
            return
        if not has_unnamed_explore(self._chapters.chapters) or self._by_missions():
            return
        self._reading = True
        self._view.show_names(True, True, " ".join([*before, READING_ZONES]))
        video, output, chapters = self._video, self._output, self._chapters
        self._tasks.run(lambda: self._zones.read(video, output, chapters, force=not quiet),
                        lambda events, error: self._on_zones(video, events, error, before))

    def _on_zones(self, video: Path, events: Optional[List[ZoneEvent]], error: str, before: List[str]) -> None:
        self._reading = False
        if video != self._video or self._chapters is None or self._by_matches():
            self._view.show_names(True, False, "")
            return
        if self._by_missions():             # ya están puestas; lo leído aquí a medias sobra
            self._view.show_names(True, False, self._missions_message())
            return
        if error:
            self._view.show_names(True, False, " ".join([*before, f"No se pudieron leer las zonas: {error}"]))
            return
        c = self._chapters
        chapters, used = apply_place_names(c.chapters, events or [], c.duration)
        if used:
            untouched = self._by_themselves.get(video) == c
            self._set(c.with_chapters(chapters))
            if untouched:
                self._remember()
        zones = ("Zonas y misiones: " + ", ".join(used) + ".") if used else NO_ZONES
        self._view.show_names(True, False, " ".join([*before, zones]))

    # --- misiones (títulos entre comillas, de los carteles ya leídos) -------------------------
    def _name_missions(self) -> None:
        """Un capítulo por misión en los que aún tienen el título de serie. Rápido: no lee el vídeo."""
        if self._chapters is None or self._by_matches() or not self._by_missions():
            return
        if self._zones is not None and self._reading:
            self._zones.stop()              # tarda mucho y sus nombres ya no hacen falta
        c, untouched = self._chapters, self._untouched()
        # La que se dejó enseguida se pudo poner antes de saberlo (falta buscar dónde se superan).
        base = without_skipped(c.chapters, self._missions.skipped(self._video)) if untouched else list(c.chapters)
        chapters, _ = apply_place_names(base, title_events(self._missions.missions(self._video)), c.duration)
        if chapters == list(c.chapters):
            return
        self._set(c.with_chapters(chapters))
        if untouched:
            self._remember()
        self._view.show_names(self._can_read, self._reading, self._missions_message())

    def _by_missions(self) -> bool:
        return self._missions is not None and self._video is not None and bool(self._missions.missions(self._video))

    def _missions_message(self) -> str:
        return "Misiones: " + ", ".join(m.name for m in self._missions.missions(self._video)) + "."

    # --- privados ------------------------------------------------------------------------
    @property
    def _can_read(self) -> bool:
        return self._names is not None or self._zones is not None

    def _untouched(self) -> bool:
        """¿Los capítulos son los que puso la app, sin cambios a mano?"""
        return self._chapters is not None and self._by_themselves.get(self._video) == self._chapters

    def _by_matches(self) -> bool:
        return self._chapters is not None and is_match_video(self._chapters.chapters)

    def _valid(self, index: int) -> bool:
        return self._chapters is not None and 0 <= index < len(self._chapters.chapters)

    def _update(self, index: int, **changes) -> None:
        chapters = list(self._chapters.chapters)
        chapters[index] = replace(chapters[index], **changes)
        self._set(self._chapters.with_chapters(chapters))

    def _remember(self) -> None:
        if self._video and self._chapters is not None:
            self._by_themselves[self._video] = self._chapters

    def _set(self, chapters: VideoChapters) -> None:
        self._chapters = chapters
        if self._video:
            self._store.save(self._video, chapters)
        self._show()
        for listener in self._listeners:
            listener()

    def _show(self) -> None:
        if self._video is None:
            self._view.show_chapters([], "", [], NO_VIDEO)
        elif self._chapters is None:
            self._view.show_chapters([], "", [], NO_ANALYSIS)
        else:
            c = self._chapters
            n = len(c.chapters)
            message = f"{n} capítulo{'' if n == 1 else 's'}" + (f" de {self._video.name}" if self._video else "")
            self._view.show_chapters(list(c.chapters), c.text, c.problems, message)


def _names_message(names: Dict[int, str], renamed: List[int], missing: List[int]) -> str:
    parts = []
    if renamed:
        parts.append("Leídos: " + ", ".join(names[g] for g in renamed) + ".")
    if missing:
        parts.append("Sin leer: " + ", ".join(f"jefe {g}" for g in missing)
                     + " (escríbelo a mano con doble clic).")
    return " ".join(parts) or NOTHING_TO_READ
