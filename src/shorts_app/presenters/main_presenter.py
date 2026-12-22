"""Pestaña automática y formulario común (el "controlador"): sin Qt, testeable con fakes.

La vista llama a los métodos `on_*` cuando el usuario hace algo; el presenter decide,
usa los servicios y le dice a la vista qué pintar.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from shorts.config import CLIP_KINDS, DetectionSettings, RenderSettings, ScoringSettings, SelectionSettings
from shorts.rendering import ENCODER_CHOICES
from shorts.sources import find_videos

from ..domain import GenerationRequest, VideoInfo
from ..services.contracts import (AnalysisLocator, AnalysisReuser, PreferencesStore, ShortsRunner, SystemShell,
                                  VideoInspector)
from ..services.engine_command import engine_job, validate
from ..services.report_reader import REPORT_NAME, read_report
from .job_monitor import JobMonitor
from .views import FormValues, MainView

# (vídeo elegido, o None si es una carpeta; carpeta de salida)
ContextListener = Callable[[Optional[Path], Path], None]
# (vídeo, carpeta de salida) → una nota para la línea de estado (o None)
GeneratedListener = Callable[[Path, Path], Optional[str]]
FinishedListener = Callable[[bool], None]        # terminó de generar Shorts (True = bien)

PREFS_SECTION = "general"
DEFAULT_OUTPUT_NAME = "shorts_salida"
DEFAULT_PREFIX = "SHORT"
DEFAULT_BEST_SHORTS = 10   # La app propone solo los 10 mejores por vídeo (el motor, sin --mejores, saca
                           # todos: unos 40 en un vídeo de 2 h, demasiados para subir).


def default_form_values() -> FormValues:
    """Valores por defecto: los del propio motor (sin números mágicos duplicados)."""
    scoring, detection, render = ScoringSettings(), DetectionSettings(), RenderSettings()
    selection = SelectionSettings()
    return FormValues(
        kinds=tuple(CLIP_KINDS), mode=render.mode, zoom=render.zoom,
        clip_duration=scoring.clip_duration, action_clips=scoring.action_clips,
        max_cinematic=detection.cinematic_max_duration, prefix=DEFAULT_PREFIX,
        dry_run=False, audio_only=False, use_gpu=True, encoder=render.encoder,
        best_shorts=DEFAULT_BEST_SHORTS, max_cinematics=selection.max_cinematics,
        max_dialogues=selection.max_dialogues,
    )


class MainPresenter:
    def __init__(self, view: MainView, runner: ShortsRunner, inspector: VideoInspector,
                 preferences: PreferencesStore, shell: SystemShell, reuser: AnalysisReuser,
                 locator: AnalysisLocator) -> None:
        self._view = view
        self._reuser = reuser
        self._locator = locator
        self._inspector = inspector
        self._prefs = preferences
        self._shell = shell
        self._job = JobMonitor(runner, view, self._on_job_finished)
        self._source: Optional[Path] = None
        self._output: Optional[Path] = None
        self._output_chosen = False      # el usuario eligió la salida a mano: no se propone otra
        self._base: Optional[Path] = None   # la carpeta elegida; cada vídeo va en una suya dentro
        self._last_dir: Optional[Path] = None
        self._outputs_dir: Optional[Path] = None   # dónde suele guardar las salidas (se recuerda)
        self._listeners: List[ContextListener] = []
        self._generated_listeners: List[GeneratedListener] = []
        self._finished_listeners: List[FinishedListener] = []
        self._started_listeners: List[Callable[[Path], None]] = []
        self._analyzing = False          # el trabajo en curso solo analiza (no hace Shorts)
        self.shorts_made = 0             # Shorts de la última generación

    def add_context_listener(self, listener: ContextListener) -> None:
        """Avisa cuando cambian el vídeo o la carpeta de salida (lo usa la pestaña de pines)."""
        self._listeners.append(listener)

    def add_finished_listener(self, listener: FinishedListener) -> None:
        """`listener(bien)` al terminar de generar Shorts, después de los «generated» (el botón
        único espera a los montajes que estos lanzan). No se avisa de los análisis."""
        self._finished_listeners.append(listener)

    def add_started_listener(self, listener: Callable[[Path], None]) -> None:
        """Avisa cuando arranca una generación de Shorts de un vídeo (no un análisis ni un lote)."""
        self._started_listeners.append(listener)

    def add_generated_listener(self, listener: GeneratedListener) -> None:
        """Avisa cuando termina BIEN una generación de Shorts de un vídeo (no un análisis ni un lote)."""
        self._generated_listeners.append(listener)

    # --- ciclo de vida (ver CloseGuard) ----------------------------------------------------
    def start(self) -> None:
        stored = self._prefs.load_section(PREFS_SECTION)
        self._view.set_form_values(_form_from_dict(stored.get("opciones", {})))
        if stored.get("ultima_carpeta"):
            self._last_dir = Path(stored["ultima_carpeta"])
        if stored.get("carpeta_salidas"):
            self._outputs_dir = Path(stored["carpeta_salidas"])
        if stored.get("carpeta_base"):
            self._base, self._output_chosen = Path(stored["carpeta_base"]), True
        self._view.set_browse_directory(self._last_dir)
        self._view.set_running(False)
        self._view.set_status("Elige un vídeo o arrástralo a la ventana.")

    def is_busy(self) -> bool:
        return self._job.is_running()

    def cancel(self) -> None:
        self._job.cancel()

    def save_preferences(self) -> None:
        data: Dict[str, Any] = {"opciones": asdict(self._view.form_values())}
        if self._last_dir:
            data["ultima_carpeta"] = str(self._last_dir)
        if self._outputs_dir:
            data["carpeta_salidas"] = str(self._outputs_dir)
        if self._output_chosen and self._base:
            data["carpeta_base"] = str(self._base)
        self._prefs.save_section(PREFS_SECTION, data)

    # --- eventos de la vista -------------------------------------------------------------
    def on_source_selected(self, path: Path) -> None:
        if self.is_busy():
            return
        if path.is_dir():
            videos = find_videos(path)
            if not videos:
                self._view.show_error(f"No hay vídeos en {path}")
                return
            self._set_source(path, is_folder=True, detail=f"{len(videos)} vídeos en la carpeta")
            return
        if not path.is_file() or not find_videos(path):
            self._view.show_error(f"Formato no admitido: {path.name}")
            return
        self._set_source(path, is_folder=False, detail="Leyendo el vídeo…")
        self._inspector.inspect(path, self._on_video_inspected)

    def on_output_selected(self, path: Path) -> None:
        self._base, self._output_chosen = path, True   # se recuerda para la próxima vez
        self._outputs_dir = path.parent
        self.save_preferences()
        self._output = video_output(path, self._source)
        self._view.show_output_dir(self._output)
        self._notify_context()

    def on_generate(self) -> None:
        self._launch(analyze_only=False)

    def on_analyze(self) -> None:
        """Solo analizar: guarda lo que encuentra (para Pines y Capítulos) sin generar vídeos."""
        self._launch(analyze_only=True)

    def _launch(self, analyze_only: bool) -> None:
        if self.is_busy():
            return
        if self._source is None or self._output is None:
            self._view.show_error("Elige primero un vídeo o una carpeta.")
            return
        request = self._build_request(self._source, self._output, analyze_only)
        error = validate(request)
        if error:
            self._view.show_error(error)
            return
        self.save_preferences()
        self._view.show_results([])
        self._view.set_status("Analizando el vídeo… puedes seguir usando el PC." if analyze_only
                              else "Generando… puedes seguir usando el PC.")
        # Antes de arrancar el motor: tiene que encontrar el análisis ya en su carpeta.
        # (El análisis "solo audio" tiene otra huella: no se mezcla.)
        reused = [] if request.audio_only else self._reuser.prepare(request.source, request.output_dir)
        self._analyzing = analyze_only
        self._job.start(engine_job(request), self._output, "Arrancando el motor…")
        for message in reused:
            self._view.append_log(message)
        if not analyze_only and self._source.is_file():
            for listener in self._started_listeners:
                listener(self._source)

    def on_cancel(self) -> None:
        if self.is_busy() and self._view.confirm("¿Cancelar la generación en curso?"):
            self._job.cancel()

    def on_open_clip(self, path: Path) -> None:
        if path.is_file():
            self._shell.open_path(path)
        else:
            self._view.show_error("Ese clip no existe (¿era solo análisis?).")

    def on_open_output(self) -> None:
        if self._output and self._output.is_dir():
            self._shell.open_path(self._output)
        else:
            self._view.show_error("La carpeta de salida todavía no existe.")

    # --- callbacks de los servicios ------------------------------------------------------
    def _on_video_inspected(self, info: Optional[VideoInfo], error: str) -> None:
        if info is None:
            self._view.show_error(f"No se pudo leer el vídeo: {error}")
        elif info.path == self._source:   # el usuario pudo cambiar de vídeo mientras tanto
            self._view.show_video_info(info)

    def _on_job_finished(self, exit_code: int, output_dir: Path) -> None:
        self._notify_context()   # puede haber un análisis nuevo: sugerencias de la pestaña de pines
        analyzing = self._analyzing
        self._finish(exit_code, output_dir)
        if not analyzing:
            for listener in self._finished_listeners:
                listener(exit_code == 0)

    def _finish(self, exit_code: int, output_dir: Path) -> None:
        if exit_code != 0:
            self._view.set_status("Se detuvo o falló: mira el registro.", error=True)
            return
        clips = read_report(output_dir)
        self._view.show_results(clips)
        self.shorts_made = len(clips)
        status = f"Listo: {len(clips)} Shorts." if clips else "Listo: ningún Short de jugadas."
        # Aunque no salga ningún Short: el resumen y los Shorts de bajas y de fails se hacen igual
        # (Apex 75, 22 dic: con 0 Shorts no se creaba nada y la app decía «Hecho»).
        if not self._analyzing and self._source and self._source.is_file():
            notes = [listener(self._source, output_dir) for listener in self._generated_listeners]
            status = " ".join([status] + [note for note in notes if note])
        self._view.set_status(status)

    # --- privados ------------------------------------------------------------------------
    def _set_source(self, path: Path, is_folder: bool, detail: str) -> None:
        self._source = path
        self._last_dir = path if is_folder else path.parent
        self._view.set_browse_directory(self._last_dir)
        self._view.show_source(path, is_folder, detail)
        if not self._output_chosen:
            near = self._outputs_dir if self._outputs_dir and self._outputs_dir.is_dir() else self._last_dir
            self._base = near / DEFAULT_OUTPUT_NAME
        if self._base is not None:
            self._output = video_output(self._base, path if not is_folder else None)
            self._view.show_output_dir(self._output)
        self._view.set_status("Listo para generar.")
        self._notify_context()

    def refresh_results(self) -> None:
        """Vuelve a leer la lista de Shorts de la salida (p. ej. tras editar uno)."""
        if self._output is not None and not self.is_busy():
            self._view.show_results(read_report(self._output))

    def _notify_context(self) -> None:
        if self._output is None:
            return
        video = self._source if self._source and self._source.is_file() else None
        self._show_analysis_status(video)
        self.refresh_results()   # los Shorts que ya hay en esa salida, sin tener que generar
        for listener in self._listeners:
            listener(video, self._output)

    def _show_analysis_status(self, video: Optional[Path]) -> None:
        if video is None:
            self._view.show_analysis_status(None, "Elige un vídeo (no una carpeta) para ver si está analizado.")
            return
        found = self._locator.locate(video, self._output)
        if found is None:
            self._view.show_analysis_status(False, "Este vídeo aún no está analizado.")
        else:
            self._view.show_analysis_status(True, f"Analizado (guardado en {found.name}).")

    def _build_request(self, source: Path, output: Path, analyze_only: bool) -> GenerationRequest:
        v = self._view.form_values()
        kinds = v.kinds or (tuple(CLIP_KINDS) if analyze_only else ())   # analizar no depende de los tipos
        return GenerationRequest(
            source=source, output_dir=output, kinds=kinds, mode=v.mode, zoom=v.zoom,
            clip_duration=v.clip_duration, action_clips=v.action_clips,
            max_cinematic=v.max_cinematic, prefix=v.prefix.strip(), dry_run=analyze_only,
            audio_only=v.audio_only and not analyze_only,   # Pines y Capítulos necesitan la imagen
            use_gpu=v.use_gpu, encoder=v.encoder, best_shorts=v.best_shorts,
            max_cinematics=v.max_cinematics, max_dialogues=v.max_dialogues, scene_mode=v.scene_mode,
            subtitles=v.subtitles, reaction_words=v.reaction_words,
        )


def video_output(base: Path, video: Optional[Path]) -> Path:
    """Dónde van los Shorts de `video`: una carpeta con su nombre dentro de la elegida (Rezi,
    19 dic: «que cree una carpeta nueva con el nombre del vídeo y ahí dentro genere todo»).

    - Sin vídeo (una carpeta de vídeos, en lote): la elegida, como antes.
    - Si la elegida ya es la de ese vídeo («…/gta3 9»), no se anida otra.
    - Si el vídeo ya tenía Shorts o análisis sueltos en la elegida (salidas de antes) y aún no
      tiene carpeta propia, se sigue usando la elegida para no perderlos."""
    if video is None or base.name == video.stem:
        return base
    own = base / video.stem
    if not own.is_dir() and _has_output_of(base, video):
        return base
    return own


def _has_output_of(folder: Path, video: Path) -> bool:
    try:
        if any((folder / ".cache").glob(f"{video.stem}.*")):
            return True
        report = folder / REPORT_NAME
        return report.is_file() and f"{video.name};" in report.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return False


def _form_from_dict(data: Dict[str, Any]) -> FormValues:
    """Mezcla lo guardado con los valores por defecto (ignora claves viejas o rotas)."""
    defaults = asdict(default_form_values())
    merged = {**defaults, **{k: v for k, v in data.items() if k in defaults}}
    merged["kinds"] = tuple(k for k in merged["kinds"] if k in CLIP_KINDS) or tuple(CLIP_KINDS)
    if merged["encoder"] not in ENCODER_CHOICES:
        merged["encoder"] = defaults["encoder"]
    for key in ("best_shorts", "max_cinematics", "max_dialogues"):
        if not isinstance(merged[key], int) or merged[key] < 0:
            merged[key] = defaults[key]
    try:
        return FormValues(**merged)
    except TypeError:
        return FormValues(**defaults)
