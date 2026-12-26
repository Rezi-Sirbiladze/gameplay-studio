"""Lógica de la pestaña Montajes, sin Qt.

Propone los trozos (peleas o historia, siempre fuera de los Shorts, o el resumen del vídeo entero) con el análisis guardado, deja
quitar los que no gusten y lanza `shorts_app.montage_maker` en segundo plano para unirlos en
un vídeo horizontal dentro de la carpeta de salida.

Lo principal es automático (Rezi, 13 dic): al terminar de generar los Shorts de un vídeo se
crea solo el resumen, uno detrás de otro, con los trozos que propone la app. A mano
se puede rehacer uno quitando trozos de la lista.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from shorts.sources import chapter_of

from ..domain import MontageRequest, Progress, format_hms
from ..domain.chapters import VideoChapters
from ..domain.deaths import all_deaths
from ..domain.matches import is_match_video
from ..domain.montage import (ALL_KINDS, AUTO_KINDS, MIN_MONTAGE_SECONDS, SHORT_KINDS, MontageKind, named_pieces, MontageOptions, MontagePiece, included, Range, montage_file_name, split_shorts, toggled,
                              total_seconds)
from ..services.contracts import (BackgroundTasks, DeathReader, MissionReader, MontageSource, PreferencesStore, ShortsRunner,
                                  SystemShell)
from ..services.engine_command import montage_job
from ..services.report_reader import REPORT_NAME
from .job_monitor import JobMonitor
from .views import FormValues, MontageView

PREFS_SECTION = "montaje"
NO_VIDEO = "Elige primero un vídeo (no una carpeta) en la columna de la izquierda."
NO_ANALYSIS = "Este vídeo aún no está analizado: pulsa «Analizar el vídeo» (a la izquierda)."
NOTHING = {
    MontageKind.FIGHTS: "No quedan peleas fuera de los jefes, las escenas y los Shorts de esta carpeta.",
    MontageKind.STORY: "No quedan cinemáticas fuera de los Shorts de esta carpeta.",
    MontageKind.SUMMARY: "No se ha encontrado nada que resumir en este vídeo.",
    MontageKind.DEATHS: "No se han encontrado muertes ni fallos en este vídeo (o muy pocos).",
    MontageKind.KILLS: "Este juego no anuncia tus bajas (o hay muy pocas).",
}

SEARCHING_DEATHS = "Buscando tus muertes y fallos en el vídeo para el resumen (solo la primera vez, unos minutos)…"
# Lo que se ve en la barra mientras la tanda espera a una búsqueda (minutos sin otra señal de vida).
STAGE_SEARCHING = "Buscando en el vídeo lo que falta para el resumen (unos minutos)…"
STAGE_CHAPTERS = "Preparando el resumen…"
TOO_SHORT = "Solo sale {}: muy poco para un vídeo (puedes crearlo igualmente)."

KIND_NAMES = {MontageKind.FIGHTS: "Peleas", MontageKind.STORY: "Historia", MontageKind.SUMMARY: "Resumen",
              MontageKind.DEATHS: "Short de muertes", MontageKind.KILLS: "Short de bajas"}

Context = Tuple[Optional[Path], Path]
ChaptersSource = Callable[[], Optional[VideoChapters]]   # los capítulos del vídeo elegido


@dataclass(frozen=True)
class _Part:
    """Un vídeo que hay que montar: el montaje entero, o uno de los Shorts en que se reparte."""
    target: Path
    kind: MontageKind
    pieces: List[MontagePiece]
    height: int
    status: str


@dataclass
class _Batch:
    """Varios montajes seguidos (los automáticos o «Crear los tres»)."""
    auto: bool                               # lanzado solo: nunca pregunta ni sustituye nada
    queue: List[MontageKind]
    total: int
    parts: List[_Part] = field(default_factory=list)       # los que faltan del montaje en marcha
    made: List[Path] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    @property
    def number(self) -> int:
        return self.total - len(self.queue)


class MontagePresenter:
    def __init__(self, view: MontageView, runner: ShortsRunner, source: MontageSource,
                 preferences: PreferencesStore, shell: SystemShell, render_options: Callable[[], FormValues],
                 show_in_player: Callable[[float], None],
                 chapters: ChaptersSource = lambda: None,
                 on_made: Callable[[], None] = lambda: None,
                 deaths: Optional[DeathReader] = None, tasks: Optional[BackgroundTasks] = None,
                 notices: Callable[[Path], List[int]] = lambda video: [],
                 on_scanned: Callable[[Path], None] = lambda video: None,
                 when_chapters_ready: Callable[[Callable[[], None]], None] = lambda then: then(),
                 missions: Optional[MissionReader] = None) -> None:
        self._view = view
        self._notices = notices
        self._on_scanned = on_scanned            # carteles y menús ya buscados (de ahí salen las partidas)
        self._when_chapters_ready = when_chapters_ready   # el resumen va por actos: espera a las partidas
        # Las muertes (carteles «Wasted», «You died»…) van al final del resumen. Buscarlas
        # cuesta minutos: se hace una vez por vídeo, en segundo plano, antes del resumen.
        self._deaths = deaths if deaths is not None and deaths.available and tasks is not None else None
        self._missions = missions if self._deaths is not None else None    # se leen tras los carteles
        self._tasks = tasks
        self._scans: Dict[Path, List[Callable[[], None]]] = {}   # búsquedas de carteles en marcha
        self._source = source
        self._prefs = preferences
        self._shell = shell
        self._render_options = render_options     # prefijo y codificador: los del formulario común
        self._show_in_player = show_in_player
        self._chapters = chapters                 # nombres de jefe y escenas para el índice
        self._on_made = on_made                   # hay montajes nuevos (Publicar los programa)
        self._job = JobMonitor(runner, view, self._on_job_finished)
        self._video: Optional[Path] = None
        self._output: Optional[Path] = None
        self._pending: Optional[Context] = None
        self._pieces: List[MontagePiece] = []
        self._result: Optional[Path] = None     # el montaje hecho (o la carpeta, si son varios)
        self._target: Optional[Path] = None     # el que se está haciendo
        self._batch: Optional[_Batch] = None
        self._batch_listeners: List[Callable[[List[Path]], None]] = []
        self._analyzed = False                  # el vídeo elegido tiene análisis guardado

    def add_batch_listener(self, listener: Callable[[List[Path]], None]) -> None:
        """`listener(hechos)` al acabar una tanda de montajes (la automática o «Crear los tres»)."""
        self._batch_listeners.append(listener)

    # --- ciclo de vida (ver CloseGuard) ----------------------------------------------------
    def start(self) -> None:
        self._view.set_montage_options(options_from_dict(self._prefs.load_section(PREFS_SECTION)))
        self._view.set_running(False)
        self._view.show_result(None, "")
        self._replan()

    def is_busy(self) -> bool:
        return self._job.is_running()

    def is_working(self) -> bool:
        """Montando, o con una tanda a medias (buscando aún los carteles para el resumen)."""
        return self._job.is_running() or self._batch is not None

    def cancel(self) -> None:
        if self._job.is_running():
            self._job.cancel()               # al terminar, `_on_job_finished` cierra la tanda
        elif self._batch is not None:        # aún buscando carteles: la tanda se cierra aquí
            self._batch.queue.clear()
            self._batch.notes.append("parado")
            self._finish_batch()

    def save_preferences(self) -> None:
        options = self._view.montage_options()
        self._prefs.save_section(PREFS_SECTION, {**asdict(options), "kind": options.kind.value})

    # --- contexto ------------------------------------------------------------------------
    def on_context_changed(self, video: Optional[Path], output_dir: Path) -> None:
        """Otro vídeo, otra salida o Shorts nuevos (se avisa al terminar de generar)."""
        if self.is_busy():
            self._pending = (video, output_dir)
            return
        if video != self._video:
            self._view.show_result(None, "")
        self._video, self._output = video, output_dir
        self._replan()

    # --- eventos de la vista -------------------------------------------------------------
    def on_options_changed(self) -> None:
        self._replan()

    def on_chapters_changed(self) -> None:
        """Nombres de jefe nuevos (leídos o escritos): la lista y el índice los usan. Solo
        cambian los nombres: lo que el usuario desmarcó sigue desmarcado."""
        if self._pieces:
            self._pieces = self._named(self._pieces)
            self._show()

    def on_piece_toggled(self, index: int, include: bool) -> None:
        if 0 <= index < len(self._pieces) and self._pieces[index].include != include:
            self._pieces = toggled(self._pieces, index, include)
            self._show()

    def on_piece_activated(self, index: int) -> None:
        if 0 <= index < len(self._pieces):
            self._show_in_player(float(self._pieces[index].start))

    def on_create(self) -> None:
        """El montaje de la lista, con los trozos que el usuario dejó marcados."""
        if self.is_busy() or self._video is None or self._output is None:
            return
        chosen = included(self._pieces)
        if not chosen:
            self._view.show_error("Marca al menos un trozo.")
            return
        options = self._view.montage_options().normalized()
        target = self._target_for(options.kind)
        if target.exists() and not self._view.confirm(f"Ya hay un montaje {target.name}. ¿Sustituirlo?"):
            return
        self.save_preferences()
        self._view.show_result(None, "")
        parts = self._parts(options.kind, chosen, options.output_height, f"Preparando {len(chosen)} trozos…")
        self._batch = _Batch(auto=False, queue=[], total=1, parts=parts[1:]) if len(parts) > 1 else None
        self._launch(parts[0])

    def on_create_all(self) -> None:
        """Los tres montajes seguidos, con los trozos que propone la app."""
        if self.is_busy() or self._video is None or self._output is None:
            return
        existing = [k for k in ALL_KINDS if self._target_for(k).exists()]
        if existing and not self._view.confirm(
                "Ya hay montajes de " + ", ".join(KIND_NAMES[k] for k in existing) + ". ¿Sustituirlos?"):
            return
        self._start_batch(auto=False)

    def on_shorts_generated(self, video: Path, output_dir: Path) -> Optional[str]:
        """Acaban de salir los Shorts de un vídeo: los montajes se crean solos (si está activado).
        Devuelve una nota para la línea de estado de la ventana."""
        if self.is_busy() or not self._view.montage_options().auto_after_shorts:
            return None
        self._video, self._output = video, output_dir
        self._start_batch(auto=True)
        return "Creando los montajes (pestaña Montajes)…" if self.is_busy() else None

    def on_cancel(self) -> None:
        if self.is_busy() and self._view.confirm("¿Cancelar el montaje en curso?"):
            self._job.cancel()

    def on_open_result(self) -> None:
        if self._result and self._result.exists():
            self._shell.open_path(self._result)
        else:
            self._view.show_error("El montaje ya no existe.")

    # --- callbacks -----------------------------------------------------------------------
    def _on_job_finished(self, exit_code: int, _output: Path) -> None:
        done = exit_code == 0 and self._target is not None and self._target.is_file()
        if done:
            self._on_made()
        if self._batch is not None:
            if self._batch_step_finished(done):   # arrancó el siguiente montaje de la tanda
                return
        elif done:
            self._result = self._target
            self._view.show_result(self._result, f"Hecho: {self._result.name}")
        else:
            self._view.show_result(None, "No se terminó el montaje: mira el registro.")
        if self._pending:
            pending, self._pending = self._pending, None
            self.on_context_changed(*pending)
        else:
            self._show()

    # --- privados ------------------------------------------------------------------------
    def _parts(self, kind: MontageKind, pieces: List[MontagePiece], height: int, status: str) -> List[_Part]:
        """Los de bajas y fails van en los Shorts que hagan falta; los demás montajes son un vídeo."""
        shares = split_shorts(pieces) if kind in SHORT_KINDS else [pieces]
        return [_Part(self._target_for(kind, number), kind, share, height,
                      status if len(shares) == 1 else f"{status} Short {number} de {len(shares)}.")
                for number, share in enumerate(shares, start=1)]

    def _target_for(self, kind: MontageKind, part: int = 1) -> Path:
        assert self._video is not None and self._output is not None
        prefix = self._render_options().prefix.strip() or "SHORT"
        return self._output / montage_file_name(prefix, chapter_of(self._video), kind, part)

    def _made_from_these_shorts(self, target: Path) -> bool:
        """El montaje existe y es posterior a los Shorts de la salida. Uno anterior es de otra
        generación (otra versión de la app, otros Shorts): el automático lo rehace, porque si no
        se queda un montaje viejo con efectos ya quitados (Rezi, 16 dic: «¿no habíamos quitado la
        cámara lenta?»). Sustituir es seguro: el motor escribe a `.parcial.mp4` y renombra."""
        assert self._output is not None
        if not target.exists():
            return False
        report = self._output / REPORT_NAME
        return not report.exists() or target.stat().st_mtime >= report.stat().st_mtime

    def _launch(self, part: _Part) -> None:
        assert self._video is not None and self._output is not None
        form = self._render_options()
        request = MontageRequest(video=self._video, output_dir=self._output, file_name=part.target.name,
                                 pieces=tuple(part.pieces), height=part.height, style=part.kind.value,
                                 encoder="libx264" if not form.use_gpu else form.encoder)
        self._target = part.target
        self._job.start(montage_job(request), self._output, part.status)

    def _named(self, pieces: List[MontagePiece], kind: Optional[MontageKind] = None) -> List[MontagePiece]:
        chapters = self._chapters()
        if not pieces or chapters is None:
            return pieces
        return named_pieces(pieces, [(c.start, c.kind.value, c.title, c.icon) for c in chapters.chapters],
                            by_act=kind is MontageKind.SUMMARY and len(chapters.chapters) >= 2)

    def _proposed(self, options: MontageOptions) -> Optional[List[MontagePiece]]:
        chapters = self._chapters()
        starts = [c.start for c in chapters.chapters] if chapters is not None else []
        deaths = (self._deaths.known(self._video) if self._deaths is not None and self._video else None) or []
        menus = self._deaths.menus(self._video) if self._deaths is not None and self._video else []
        notices = self._notices(self._video) if self._video is not None else []
        results = self._deaths.results(self._video) if self._deaths is not None and self._video else []
        by_matches = chapters is not None and is_match_video(chapters.chapters)
        wins = self._deaths.wins(self._video) if by_matches and self._deaths is not None and self._video else []
        passes: List[int] = []
        skipped: List[Range] = []
        if self._missions is not None and self._video is not None and not by_matches:
            deaths = all_deaths(deaths, self._missions.fails(self._video))
            passes, skipped = self._missions.passes(self._video), self._missions.skipped(self._video)
        return self._source.pieces(self._video, self._output, options, starts, deaths, menus, notices, results, wins,
                                   passes, skipped)

    def _searched(self, video: Path) -> bool:
        """¿Está ya buscado en el vídeo todo lo que necesitan el resumen y los fails?"""
        assert self._deaths is not None
        return self._deaths.known(video) is not None and (self._missions is None or self._missions.ready(video))

    def _start_batch(self, auto: bool) -> None:
        self.save_preferences()
        kinds = AUTO_KINDS if auto else ALL_KINDS
        self._batch = _Batch(auto=auto, queue=list(kinds), total=len(kinds))
        self._view.show_result(None, "")
        if {MontageKind.SUMMARY, MontageKind.DEATHS} & set(kinds) and self._deaths is not None and self._video is not None \
                and not self._searched(self._video):
            self._view.show_result(None, SEARCHING_DEATHS)
            self._view.show_progress(Progress(STAGE_SEARCHING, None))
            video, batch = self._video, self._batch
            self._scan(video, lambda: self._after_scan(video, batch))
            return
        if self._video is None:
            self._next_in_batch()
            return
        self._after_scan(self._video, self._batch)

    def _after_scan(self, video: Path, batch: _Batch) -> None:
        """Ya buscados los carteles: faltan los capítulos (si aún se están leyendo, se espera)."""
        if self._batch is batch:
            self._view.show_progress(Progress(STAGE_CHAPTERS, None))
        self._when_chapters_ready(lambda: self._after_deaths(video, batch))

    def on_generation_started(self, video: Path) -> None:
        """Mientras el motor hace los Shorts, se buscan ya los carteles y menús (lo lento del
        resumen): al terminar los Shorts el resumen sale sin esperar otros 10-15 min."""
        if self._deaths is not None and self._deaths.available and not self._searched(video):
            self._scan(video, lambda: None)

    def _scan(self, video: Path, then: Callable[[], None]) -> None:
        """Busca carteles y menús de `video` una sola vez aunque lo pidan varios a la vez."""
        waiting = self._scans.get(video)
        if waiting is not None:
            waiting.append(then)
            return
        self._scans[video] = [then]
        deaths, missions, tasks = self._deaths, self._missions, self._tasks
        assert deaths is not None and tasks is not None

        def search() -> None:
            deaths.read(video)
            if missions is not None:
                missions.read(video)

        def done(_found: object, _error: str) -> None:
            self._on_scanned(video)
            for callback in self._scans.pop(video, []):
                callback()
        tasks.run(search, done)

    def _after_deaths(self, video: Path, batch: _Batch) -> None:
        """Ya buscadas (o falló la búsqueda: el resumen sale sin ellas) y con los capítulos listos (Apex
        76: salió con «Jefe 1» y «Explorando» porque las partidas se leyeron después). Sigue la tanda.
        Si mientras tanto se eligió otro vídeo, la tanda se cierra: si no, quedaba abierta para
        siempre y «Crear todo» se quedaba en «Resumen…» sin acabar nunca."""
        if self._batch is not batch:
            return
        if self._video != video:
            batch.queue.clear()
            batch.notes.append("se cambió de vídeo antes de empezar")
            self._finish_batch()
            return
        self._view.show_result(None, "")
        self._next_in_batch()

    def _next_in_batch(self) -> bool:
        """Lanza el siguiente montaje de la tanda que tenga trozos (True); si no queda, la cierra."""
        batch = self._batch
        assert batch is not None and self._video is not None
        if batch.parts:
            self._launch(batch.parts.pop(0))
            return True
        base = self._view.montage_options().normalized()
        while batch.queue:
            kind = batch.queue.pop(0)
            name = KIND_NAMES[kind]
            target = self._target_for(kind)
            if batch.auto and self._made_from_these_shorts(target):   # ya hecho con estos Shorts
                batch.notes.append(f"{name}: ya estaba hecho")
                continue
            options = replace(base, kind=kind)
            pieces = self._named(self._proposed(options) or [], kind)
            if not pieces:
                batch.notes.append(f"{name}: nada que juntar")
                continue
            if kind not in SHORT_KINDS and total_seconds(included(pieces)) < MIN_MONTAGE_SECONDS:
                batch.notes.append(f"{name}: solo {format_hms(total_seconds(included(pieces)))}, muy poco")
                continue
            first, *batch.parts = self._parts(kind, pieces, options.output_height,
                                              f"Montaje {batch.number} de {batch.total} ({name}): {len(pieces)} trozos…")
            self._launch(first)
            return True
        self._finish_batch()
        return False

    def _batch_step_finished(self, done: bool) -> bool:
        """True si arrancó el siguiente montaje."""
        batch = self._batch
        assert batch is not None and self._target is not None
        if done:
            batch.made.append(self._target)
            return self._next_in_batch()
        batch.notes.append(f"{self._target.name}: no se terminó (mira el registro)")
        batch.queue.clear()
        batch.parts.clear()                       # falló o se canceló: no se sigue con los demás
        self._finish_batch()
        return False

    def _finish_batch(self) -> None:
        batch, self._batch = self._batch, None
        assert batch is not None
        made = ", ".join(p.name for p in batch.made)
        text = "; ".join(([f"Hechos: {made}"] if made else ["No se hizo ningún montaje"]) + batch.notes)
        if len(batch.made) == 1:
            self._result = batch.made[0]
        else:
            self._result = self._output if batch.made else None
        self._view.show_result(self._result, ("Montajes automáticos. " if batch.auto else "") + text)
        for listener in self._batch_listeners:
            listener(list(batch.made))

    def _replan(self) -> None:
        if self._video is None:
            self._pieces, self._analyzed = [], False
            self._show(NO_VIDEO)
            return
        options = self._view.montage_options()
        found = self._proposed(options)
        self._pieces, self._analyzed = self._named(found or [], options.kind), found is not None
        if found is None:
            self._show(NO_ANALYSIS)
        elif not found:
            self._show(NOTHING[options.kind])
        elif total_seconds(included(self._pieces)) < MIN_MONTAGE_SECONDS:
            self._show(TOO_SHORT.format(format_hms(total_seconds(included(self._pieces)))))
        else:
            self._show()

    def _show(self, message: str = "") -> None:
        chosen = included(self._pieces)
        summary = (f"{len(chosen)} de {len(self._pieces)} trozos · {format_hms(total_seconds(self._pieces))}"
                   if self._pieces else "")
        self._view.show_pieces(list(self._pieces), summary, message)
        if chosen and self._video and self._output:
            self._view.set_can_create(True, f"Crear el montaje ({format_hms(total_seconds(self._pieces))})")
        else:
            self._view.set_can_create(False, "Crear el montaje")
        self._view.set_can_create_all(self._analyzed and self._output is not None)


def options_from_dict(data: Dict[str, Any]) -> MontageOptions:
    """Lo guardado, con los valores por defecto para lo que falte o no valga."""
    defaults = MontageOptions()
    known = {k: v for k, v in data.items() if k in asdict(defaults) and k != "kind"}
    try:
        kind = MontageKind(data.get("kind", defaults.kind.value))
        options = MontageOptions(kind=kind, **known)
    except (TypeError, ValueError):
        return defaults
    for flag in ("include_dialogue", "auto_after_shorts"):
        if not isinstance(getattr(options, flag), bool):
            return defaults
    return options.normalized()
