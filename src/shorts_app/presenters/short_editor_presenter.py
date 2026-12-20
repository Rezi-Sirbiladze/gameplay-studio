"""Lógica del editor de Shorts, sin Qt.

Desde la lista de Shorts (automáticos o de pines) se abre un Short: se ve el vídeo original
alrededor de él, se mueven su inicio y su fin, y al guardar se lanza `shorts_app.short_editor`
en segundo plano, que lo vuelve a cortar en el mismo archivo y actualiza el informe.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Callable, List, Optional

from ..domain import GeneratedClip, RecutRequest
from ..domain.chapters import parse_timestamp
from ..domain.short_edit import ShortEdit, check, length_note
from ..services.contracts import ShortOriginals, ShortsRunner
from ..services.engine_command import recut_job
from .job_monitor import JobMonitor
from .views import FormValues, ShortEditorView

UPLOADED = "Este Short ya está subido a YouTube: editarlo aquí no cambiaría el de allí."
ClipReader = Callable[[Path], List[GeneratedClip]]   # los Shorts del informe de una carpeta


class ShortEditorPresenter:
    def __init__(self, view: ShortEditorView, runner: ShortsRunner, clips: ClipReader,
                 render_options: Callable[[], FormValues], on_saved: Callable[[Path], None],
                 originals: ShortOriginals, is_uploaded: Callable[[Path], bool] = lambda _file: False) -> None:
        self._view = view
        self._is_uploaded = is_uploaded           # ya en YouTube: editarlo aquí no cambiaría el de allí
        self._originals = originals
        self._clips = clips
        self._render_options = render_options     # formato y zoom: los del formulario común
        self._on_saved = on_saved                 # para que las listas lean el informe nuevo
        self._job = JobMonitor(runner, view, self._on_job_finished)
        self._video: Optional[Path] = None        # el vídeo elegido a la izquierda
        self._clip: Optional[GeneratedClip] = None
        self._source: Optional[Path] = None       # el vídeo original del Short abierto
        self._original: Optional[ShortEdit] = None
        self._edit: Optional[ShortEdit] = None

    # --- ciclo de vida (ver CloseGuard) ----------------------------------------------------
    def is_busy(self) -> bool:
        return self._job.is_running()

    def cancel(self) -> None:
        self._job.cancel()

    def save_preferences(self) -> None:
        """Nada que guardar: está para cumplir el contrato del cierre."""

    def on_context_changed(self, video: Optional[Path], _output_dir: Path) -> None:
        self._video = video

    # --- eventos -------------------------------------------------------------------------
    def on_edit(self, path: Path) -> None:
        """Abrir el editor con el Short `path` (doble clic o menú en una lista de Shorts)."""
        if self.is_busy():
            self._view.show_error("Espera a que termine de guardarse el Short anterior.")
            return
        clip = next((c for c in self._clips(path.parent) if c.file.name == path.name), None)
        if clip is None or not clip.exists:
            self._view.show_error("Ese Short ya no está en su carpeta (o no está en su informe).")
            return
        if self._is_uploaded(clip.file):
            self._view.show_error(UPLOADED)
            return
        source = self._source_video(clip)
        if source is None:
            self._view.show_error(f"No encuentro el vídeo original de este Short ({clip.video}). "
                                  "Elige ese vídeo en la columna de la izquierda y vuelve a abrirlo.")
            return
        start, end = parse_timestamp(clip.start), parse_timestamp(clip.end)
        if start is None or end is None or end <= start:
            self._view.show_error("El informe no dice bien dónde empieza y acaba este Short.")
            return
        self._clip, self._source = clip, source
        self._original = self._edit = ShortEdit(start, end, clip.parts)
        self._view.clear_log()
        self._view.set_running(False)
        self._view.open_editor(source, clip.file.name, start, end)
        self._show()

    def on_start_here(self) -> None:
        self._set_start(int(self._view.player_position()))

    def on_end_here(self) -> None:
        self._set_end(int(round(self._view.player_position())))

    def on_start_changed(self, second: int) -> None:
        self._set_start(second)

    def on_end_changed(self, second: int) -> None:
        self._set_end(second)

    def on_reset(self) -> None:
        if self._original is not None:
            self._edit = self._original
            self._show()

    def on_restore(self) -> None:
        """Volver al Short como lo hizo el motor (antes de la primera edición)."""
        if self.is_busy() or self._clip is None or not self._originals.has_original(self._clip.file):
            return
        if not self._view.confirm("¿Volver al Short original (el de antes de editarlo)?"):
            return
        try:
            self._originals.restore(self._clip.file)
        except OSError as exc:
            self._view.show_error(f"No se pudo volver al original ({exc}). Si el Short está abierto en un "
                                  "reproductor, ciérralo y vuelve a intentarlo.")
            return
        self._view.close_editor()
        self._on_saved(self._clip.file)

    def on_save(self) -> None:
        if self.is_busy() or self._edit is None or self._clip is None or self._source is None:
            return
        problem = check(self._edit)
        if problem:
            self._view.show_error(problem)
            return
        if self._edit == self._original:
            self._view.close_editor()
            return
        form = self._render_options()
        request = RecutRequest(video=self._source, clip=self._clip.file, segments=self._edit.segments,
                               mode=form.mode_for(self._clip.kind), zoom=form.zoom,
                               encoder="libx264" if not form.use_gpu else form.encoder,
                               subtitles=form.subtitles)
        self._job.start(recut_job(request), self._clip.file.parent, "Cortando el Short otra vez…")

    def on_close_requested(self) -> bool:
        """¿Se puede cerrar la ventana del editor? Si está guardando, pregunta antes de cancelar."""
        if not self.is_busy():
            return True
        if self._view.confirm("Se está guardando el Short. ¿Cancelar?"):
            self._job.cancel()
            return True
        return False

    # --- callbacks -----------------------------------------------------------------------
    def _on_job_finished(self, exit_code: int, _output: Path) -> None:
        if exit_code != 0 or self._clip is None:
            return   # el registro de la ventana dice qué pasó; el Short anterior sigue igual
        self._original = self._edit
        self._view.close_editor()
        self._on_saved(self._clip.file)

    # --- privados ------------------------------------------------------------------------
    def _source_video(self, clip: GeneratedClip) -> Optional[Path]:
        """El vídeo original: el elegido si es ese; si no, uno con ese nombre junto a él."""
        if self._video is None:
            return None
        if not clip.video or clip.video == self._video.name:
            return self._video if self._video.is_file() else None
        sibling = self._video.parent / clip.video
        return sibling if sibling.is_file() else None

    def _set_start(self, second: int) -> None:
        if self._edit is not None:
            self._edit = replace(self._edit, start=max(0, second))
            self._show()

    def _set_end(self, second: int) -> None:
        if self._edit is not None:
            self._edit = replace(self._edit, end=max(0, second))
            self._show()

    def _show(self) -> None:
        if self._edit is None:
            return
        problem = check(self._edit) or ""
        self._view.show_edit(self._edit.start, self._edit.end, length_note(self._edit), problem,
                             self._edit != self._original)
        self._view.show_can_restore(self._clip is not None and self._originals.has_original(self._clip.file))
