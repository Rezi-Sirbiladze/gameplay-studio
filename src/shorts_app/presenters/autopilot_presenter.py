"""Los botones de la pantalla de inicio, sin Qt.

Rezi (13 dic): «súper limpio: subir vídeo y un botón que te genera resumen y Shorts y al
terminar sube todo; la única opción a la vista, el enlace del vídeo si ya está subido».
Rezi (16 dic): mejor dos botones, uno para crear todo y otro para subir todo, para ir
comprobando que los Shorts y el resumen salen bien antes de subirlos.

No hace el trabajo: encadena lo que ya hacen las otras partes de la app (patrón fachada a
través de `AutopilotSteps`, que la raíz de composición conecta con los presenters):

- **Crear todo**: 1. Shorts (como «Generar Shorts»); al terminar, el montaje automático lanza
  el Resumen. 2. Resumen (si se lanzó): se espera a que acabe. Y para: toca revisar.
- **Subir todo**: 3. sube lo que toca de la salida, programado, sin preguntar (pulsar el botón
  ya es la decisión).
- **Preparar borradores** (Rezi, 25 dic): lo que ya subió él a mano y dejó en borrador; la app
  le pone título, descripción, fecha… Ocupa el mismo paso que «Subir», con otro nombre.

Todo lo demás (opciones, pines, capítulos, montajes sueltos, la cuenta de YouTube) está en
la pantalla de configuración.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, List, Optional, Protocol

from ..domain import Progress
from ..domain.plan_overview import PlanOverview

NO_VIDEO = "Elige primero un vídeo (arrástralo aquí o pulsa «Elegir vídeo»)."
NOT_A_FILE = "El botón trabaja con un vídeo: elige uno solo (una carpeta, en Configuración)."
BUSY = "Ya hay algo en marcha (Shorts, montaje o subida desde Configuración): espera a que acabe."
FIX_IN_SETTINGS = "Arréglalo en Configuración › Publicar y vuelve a pulsar «Subir todo» (lo subido no se repite)."
CREATED = "Hecho. Revisa los Shorts y el resumen (Abrir la carpeta) y, si te gustan, pulsa «Subir todo»."
CREATED_NO_SHORTS = ("Hecho, sin Shorts de jugadas (ninguna daba para uno): revisa los montajes "
                     "(Abrir la carpeta) y, si te gustan, pulsa «Subir todo».")
NOTHING_CREATED = ("No se ha creado nada: ninguna jugada daba para un Short y no había nada que montar "
                   "(mira Configuración › Montajes).")
CREATED_NO_SUMMARY = ("Shorts hechos; el resumen no se pudo hacer (mira Configuración › Montajes). "
                      "Si te gustan, pulsa «Subir todo».")


class StepState(str, Enum):
    PENDING = "pendiente"
    RUNNING = "en_curso"
    DONE = "hecho"
    FAILED = "fallo"
    SKIPPED = "saltado"


@dataclass(frozen=True)
class Step:
    label: str
    state: StepState = StepState.PENDING
    note: str = ""


LABELS = ("Shorts", "Resumen", "Subir a YouTube")
SHORTS, SUMMARY, UPLOAD = range(3)
DRAFTS_STEP = "Borradores"     # el tercer paso cuando no se sube: se completa lo subido a mano
DRAFTS_DONE = "Listo: borradores completados y programados en YouTube."
DRAFTS_STOPPED = ("No se completaron todos los borradores (el motivo, en Configuración › Publicar). Lo hecho se "
                  "queda; pulsa otra vez «Preparar borradores» para seguir.")


class HomeView(Protocol):
    """La pantalla de inicio: el vídeo, el enlace, el botón y cómo va."""

    def show_link(self, text: str) -> None: ...
    def set_actions(self, can_create: bool, can_upload: bool) -> None: ...
    def set_running(self, running: bool) -> None: ...
    def show_steps(self, steps: List[Step]) -> None: ...
    def show_progress(self, progress: Progress) -> None: ...
    def show_outcome(self, ok: Optional[bool], text: str) -> None: ...
    def show_plan(self, plan: Optional[PlanOverview]) -> None: ...
    def show_error(self, message: str) -> None: ...
    def confirm(self, question: str) -> bool: ...


class AutopilotSteps(Protocol):
    """Lo que el botón necesita de las otras partes de la app."""

    def generate_shorts(self) -> None: ...
    def montage_running(self) -> bool: ...
    def shorts_made(self) -> int: ...                 # Shorts de la última generación
    def existing_link(self) -> str: ...
    def set_existing_link(self, text: str) -> None: ...
    def upload_all(self) -> Optional[str]: ...        # por qué no se pudo, o None si arrancó
    def prepare_drafts(self, done: Callable[[Optional[str]], None]) -> None: ...   # None = arrancó; "" = no quiso
    def preparing(self) -> str: ...                   # "" = listo para subir; si no, qué falta
    def busy(self) -> bool: ...
    def cancel_all(self) -> None: ...


class AutopilotPresenter:
    def __init__(self, view: HomeView, steps: AutopilotSteps) -> None:
        self._view = view
        self._steps = steps
        self._video: Optional[Path] = None
        self._is_file = False
        self._current: Optional[int] = None          # paso en marcha (None = parado)
        self._states: List[Step] = [Step(label) for label in LABELS]
        self._drafts = False                         # el tercer paso es «Preparar borradores», no subir
        self._plan: Optional[PlanOverview] = None    # lo que haría «Subir todo» (lo manda Publicar)

    # --- estado ------------------------------------------------------------------------------
    def is_running(self) -> bool:
        return self._current is not None

    def start(self) -> None:
        self._view.set_running(False)
        self._view.show_steps(list(self._states))
        self._refresh_button()

    # --- eventos de las otras partes ----------------------------------------------------------
    def on_context_changed(self, video: Optional[Path], _output_dir: Path) -> None:
        if self.is_running():
            return
        changed = video != self._video
        self._video = video
        self._is_file = bool(video and video.is_file())
        if changed:      # el nombre y los datos del vídeo los pinta la ventana (como MainView)
            self._reset()
        self._view.show_link(self._steps.existing_link() if self._is_file else "")
        self._show_plan()
        self._refresh_button()

    def on_shorts_finished(self, ok: bool) -> None:
        if self._current != SHORTS:
            return
        if not ok:
            self._fail(SHORTS, "No se terminaron los Shorts: mira el registro en Configuración.")
            return
        none = self._steps.shorts_made() == 0
        self._set(SHORTS, StepState.DONE, "ninguna jugada daba para un Short" if none else "")
        if self._steps.montage_running():
            self._run(SUMMARY, announce=False)     # el montaje ya ha dicho qué está haciendo
        else:
            self._set(SUMMARY, StepState.SKIPPED, "ya estaba hecho o no había nada que juntar")
            self._end(not none, NOTHING_CREATED if none else CREATED)

    def on_montages_finished(self, made: List[Path]) -> None:
        if self._current != SUMMARY:
            return
        none = self._steps.shorts_made() == 0
        if made:
            self._set(SUMMARY, StepState.DONE)
            self._end(True, CREATED_NO_SHORTS if none else CREATED)
        elif none:
            self._set(SUMMARY, StepState.FAILED, "nada que montar")
            self._end(False, NOTHING_CREATED)
        else:
            self._set(SUMMARY, StepState.FAILED, "no se pudo hacer")
            self._end(True, CREATED_NO_SUMMARY)

    def on_upload_finished(self, ok: bool) -> None:
        if self._current != UPLOAD:
            return
        if self._drafts:
            if ok:
                self._set(UPLOAD, StepState.DONE)
                self._end(True, DRAFTS_DONE)
            else:
                self._fail(UPLOAD, DRAFTS_STOPPED)
        elif ok:
            self._set(UPLOAD, StepState.DONE)
            self._end(True, "Listo: todo subido y programado en YouTube.")
        else:
            self._fail(UPLOAD, "La subida se paró. Lo que ya se subió se queda; pulsa «Subir todo» para seguir.")

    # --- eventos de la vista ------------------------------------------------------------------
    def on_plan_changed(self, plan: Optional[PlanOverview]) -> None:
        """Qué haría «Subir todo» ahora (Rezi, 16 dic: verlo antes de pulsar). Sin vídeo, nada."""
        self._plan = plan
        self._show_plan()

    def on_link_changed(self, text: str) -> None:
        if not self.is_running():
            self._steps.set_existing_link(text)

    def on_create(self) -> None:
        if not self._can_act():
            return
        self._reset()
        self._view.set_running(True)
        self._run(SHORTS)
        self._steps.generate_shorts()
        if not self._steps.busy():       # no arrancó (falta algo): ya lo explicó quien lo lanzaba
            self._fail(SHORTS, "No se pudo empezar.")

    def on_upload(self) -> None:
        """Sube lo que haya en la salida (lo ya subido no se repite). Los otros pasos se quedan
        como estaban: se ve qué se creó en esta sesión."""
        if not self._can_act():
            return
        waiting = self._steps.preparing()
        if waiting:
            self._view.show_error(waiting + " Vuelve a pulsar en unos segundos.")
            return
        self._drafts = False
        self._set(UPLOAD, StepState.PENDING)
        self._view.show_outcome(None, "")
        self._view.set_running(True)
        self._upload()

    def on_prepare_drafts(self) -> None:
        """Busca en el canal los borradores de esta salida y los completa (antes enseña cuáles)."""
        if not self._can_act():
            return
        waiting = self._steps.preparing()
        if waiting:
            self._view.show_error(waiting + " Vuelve a pulsar en unos segundos.")
            return
        self._drafts = True
        self._view.show_outcome(None, "")
        self._view.set_running(True)
        self._run(UPLOAD, announce=False)
        self._view.show_progress(Progress("Buscando tus borradores en YouTube…", None))
        self._steps.prepare_drafts(self._on_drafts)

    def on_cancel(self) -> None:
        if self.is_running() and self._view.confirm("¿Parar? Lo que ya esté hecho o subido se queda."):
            step = self._current
            self._current = None
            self._steps.cancel_all()
            assert step is not None
            self._set(step, StepState.FAILED, "parado")
            self._end(False, "Parado.")

    def _on_drafts(self, problem: Optional[str]) -> None:
        if problem is None or not self.is_running():
            return                       # arrancó: el final llega por `on_upload_finished`
        self._drafts = False
        self._set(UPLOAD, StepState.PENDING)
        self._end(None, "")
        if problem:
            self._view.show_error(problem)

    # --- privados ----------------------------------------------------------------------------
    def _show_plan(self) -> None:
        """Mientras se crea no se enseña: los vídeos de los que habla se están rehaciendo."""
        creating = self._current in (SHORTS, SUMMARY)
        self._view.show_plan(self._plan if self._is_file and not creating else None)

    def _can_act(self) -> bool:
        if self.is_running():
            return False
        if self._steps.busy():       # lanzado desde Configuración: antes el botón no hacía nada
            self._view.show_error(BUSY)
            return False
        if self._video is None:
            self._view.show_error(NO_VIDEO)
            return False
        if not self._is_file:
            self._view.show_error(NOT_A_FILE)
            return False
        return True

    def _upload(self) -> None:
        self._run(UPLOAD)
        problem = self._steps.upload_all()
        waiting = self._steps.preparing()
        if problem and waiting:      # al releer la salida salió algo nuevo que preparar
            self._set(UPLOAD, StepState.PENDING)
            self._end(None, "")
            self._view.show_error(waiting + " Vuelve a pulsar en unos segundos.")
        elif problem:
            self._fail(UPLOAD, f"No se ha subido nada: {problem} {FIX_IN_SETTINGS}")

    def _run(self, step: int, announce: bool = True) -> None:
        self._current = step
        self._show_plan()
        self._set(step, StepState.RUNNING)
        if announce:
            self._view.show_progress(Progress(f"{LABELS[step]}…", None))

    def _fail(self, step: int, text: str) -> None:
        self._set(step, StepState.FAILED)
        self._end(False, text)

    def _end(self, ok: Optional[bool], text: str) -> None:
        self._current = None
        self._view.set_running(False)
        self._view.show_outcome(ok, text)
        self._show_plan()
        self._refresh_button()

    def _set(self, step: int, state: StepState, note: str = "") -> None:
        label = DRAFTS_STEP if step == UPLOAD and self._drafts else LABELS[step]
        self._states[step] = Step(label, state, note)
        self._view.show_steps(list(self._states))

    def _reset(self) -> None:
        self._drafts = False
        self._states = [Step(label) for label in LABELS]
        self._view.show_steps(list(self._states))
        self._view.show_outcome(None, "")

    def _refresh_button(self) -> None:
        idle = self._is_file and not self.is_running()
        self._view.set_actions(idle, idle)
