"""Lógica de la pestaña de pines, sin Qt.

El usuario ve el vídeo, marca momentos (pines) y pide recortar: se lanza
`shorts_app.pin_cutter` en segundo plano y se enseñan los clips que salen.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from ..domain import PinOptions, PinRequest, plan_pin_segments
from ..services.contracts import PinStore, PreferencesStore, ShortsRunner, SuggestionProvider, SystemShell
from ..services.engine_command import pins_job
from ..services.report_reader import PINS_REPORT_NAME, read_report
from .job_monitor import JobMonitor
from .views import FormValues, PinsView

PREFS_SECTION = "pines"
MIN_PIN_DISTANCE = 1.0      # dos pines a menos de esto (s) son el mismo
SUGGESTION_LEAD = 5         # al saltar a una sugerencia, empezar estos segundos antes
NO_VIDEO = "Elige primero un vídeo (no una carpeta)."
NO_ANALYSIS = "Sin análisis: pulsa «Analizar el vídeo» (paso 3, a la izquierda) para ver qué pasa en cada tramo."
NO_PEAKS = "El análisis no muestra picos claros: toca ver el vídeo a mano."

Context = Tuple[Optional[Path], Path]   # (vídeo, carpeta de salida)


class PinsPresenter:
    def __init__(self, view: PinsView, runner: ShortsRunner, pins: PinStore, preferences: PreferencesStore,
                 shell: SystemShell, render_options: Callable[[], FormValues],
                 suggestions: SuggestionProvider) -> None:
        self._view = view
        self._store = pins
        self._prefs = preferences
        self._shell = shell
        self._render_options = render_options   # formato, zoom y prefijo: los del formulario común
        self._suggester = suggestions
        self._job = JobMonitor(runner, view, self._on_job_finished)
        self._video: Optional[Path] = None
        self._output: Optional[Path] = None
        self._pending: Optional[Context] = None  # cambio de vídeo que llegó durante un recorte
        self._pins: List[float] = []
        self._suggestions: List[int] = []

    # --- ciclo de vida (ver CloseGuard) ----------------------------------------------------
    def start(self) -> None:
        self._view.set_pin_options(_options_from_dict(self._prefs.load_section(PREFS_SECTION)))
        self._view.set_running(False)
        self._refresh()

    def is_busy(self) -> bool:
        return self._job.is_running()

    def cancel(self) -> None:
        self._job.cancel()

    def save_preferences(self) -> None:
        self._prefs.save_section(PREFS_SECTION, asdict(self._view.pin_options()))

    # --- contexto (vídeo y salida elegidos en el formulario común) -------------------------
    def on_context_changed(self, video: Optional[Path], output_dir: Path) -> None:
        if self.is_busy():
            self._pending = (video, output_dir)   # se aplica al terminar el recorte
            return
        video_changed = video != self._video
        if video_changed:
            self._video = video
            self._pins = self._store.load(video) if video else []
            self._view.load_video(video)
        if video_changed or output_dir != self._output:
            # Los clips de pines de ESA carpeta (cada salida tiene su propio informe).
            self._view.show_results(read_report(output_dir, PINS_REPORT_NAME) if video else [])
        self._output = output_dir
        self._load_suggestions()   # también si solo cambió la salida o hay un análisis nuevo
        self._refresh()

    def refresh_results(self) -> None:
        """Vuelve a leer los clips de pines de la salida (p. ej. tras editar uno)."""
        if self._output is not None and self._video is not None and not self.is_busy():
            self._view.show_results(read_report(self._output, PINS_REPORT_NAME))

    # --- eventos de la vista -------------------------------------------------------------
    def on_add_pin(self) -> None:
        if self._video is None:
            self._view.show_error(NO_VIDEO)
            return
        second = round(self._view.current_position(), 1)
        if any(abs(second - p) < MIN_PIN_DISTANCE for p in self._pins):
            return
        self._pins = sorted([*self._pins, second])
        self._persist()

    def on_remove_pin(self, index: int) -> None:
        if 0 <= index < len(self._pins):
            del self._pins[index]
            self._persist()

    def on_clear_pins(self) -> None:
        if self._pins and self._view.confirm("¿Quitar todos los pines de este vídeo?"):
            self._pins = []
            self._persist()

    def on_jump_to_pin(self, index: int) -> None:
        if 0 <= index < len(self._pins):
            before = self._view.pin_options().before
            self._view.seek(max(0.0, self._pins[index] - before))   # para ver el clip entero

    def on_next_suggestion(self) -> None:
        # Las sugerencias se ven desde SUGGESTION_LEAD s antes: se compara con ese punto.
        anchor = self._view.current_position() + SUGGESTION_LEAD
        upcoming = [s for s in self._suggestions if s > anchor + 0.5]
        if upcoming:
            self._view.seek(max(0.0, upcoming[0] - SUGGESTION_LEAD))

    def on_previous_suggestion(self) -> None:
        anchor = self._view.current_position() + SUGGESTION_LEAD
        earlier = [s for s in self._suggestions if s < anchor - 0.5]
        if earlier:
            self._view.seek(max(0.0, earlier[-1] - SUGGESTION_LEAD))

    def on_options_changed(self) -> None:
        self._refresh()

    def on_cut(self) -> None:
        if self.is_busy() or self._video is None or self._output is None or not self._pins:
            return
        form = self._render_options()
        request = PinRequest(video=self._video, output_dir=self._output, pins=tuple(self._pins),
                             options=self._view.pin_options(), mode=form.mode, zoom=form.zoom,
                             prefix=form.prefix.strip() or "SHORT",
                             encoder="libx264" if not form.use_gpu else form.encoder,
                             subtitles=form.subtitles)
        self.save_preferences()
        self._view.show_results([])
        self._job.start(pins_job(request), self._output, "Preparando los recortes…")

    def on_cancel(self) -> None:
        if self.is_busy() and self._view.confirm("¿Cancelar los recortes en curso?"):
            self._job.cancel()

    def on_open_clip(self, path: Path) -> None:
        if path.is_file():
            self._shell.open_path(path)
        else:
            self._view.show_error("Ese clip ya no existe.")

    # --- callbacks -----------------------------------------------------------------------
    def _on_job_finished(self, exit_code: int, output_dir: Path) -> None:
        if exit_code == 0:
            self._view.show_results(read_report(output_dir, PINS_REPORT_NAME))
        if self._pending:
            pending, self._pending = self._pending, None
            self.on_context_changed(*pending)
        else:
            self._refresh()

    # --- privados ------------------------------------------------------------------------
    def _load_suggestions(self) -> None:
        overview = self._suggester.overview(self._video, self._output) if self._video else None
        found = overview.suggestions if overview else None
        self._suggestions = [s.second for s in found] if found else []
        if overview:
            self._view.show_intensity(overview.profile, overview.deaths, overview.segments)
        else:
            self._view.show_intensity(None)
        if self._video is None:
            message = ""
        elif found is None:
            message = NO_ANALYSIS
        elif not found:
            message = NO_PEAKS
        else:
            message = f"{len(found)} golpes de sonido fuertes: N / B para saltar al siguiente / anterior"
        self._view.show_suggestions(list(found or []), message)

    def _persist(self) -> None:
        if self._video:
            self._store.save(self._video, self._pins)
        self._refresh()

    def _refresh(self) -> None:
        options = self._view.pin_options()
        # Vista previa con ventana fija: la búsqueda del momento y los cortes se aplican al recortar.
        windows = plan_pin_segments(self._pins, options.before, options.after)
        self._view.show_pins(list(self._pins), windows)
        n = len(self._pins)
        label = f"Recortar {n} pin{'es' if n != 1 else ''}" if n else "Pon al menos un pin para recortar"
        self._view.set_can_cut(bool(n and self._video and self._output), label)


def _options_from_dict(data: dict) -> PinOptions:
    known = asdict(PinOptions())
    try:
        return PinOptions(**{k: v for k, v in data.items() if k in known})
    except TypeError:
        return PinOptions()
