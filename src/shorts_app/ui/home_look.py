"""Qué aspecto tiene la pantalla de inicio en cada momento: titular y color. Sin Qt, con test.

El color (un tono de `palette.py`, con su versión clara y oscura) no adorna: desde el otro lado de la habitación se sabe cómo va (creando = rosa,
subiendo = azul, hecho = verde, parado = coral, quieto = piedra).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from ..presenters.autopilot_presenter import DRAFTS_STEP, SHORTS, SUMMARY, UPLOAD, Step, StepState
from .palette import Tone


@dataclass(frozen=True)
class HomeLook:
    headline: str
    tone: Tone


EMPTY = HomeLook("Suelta aquí\ntu partida", Tone.STAGE_IDLE)
READY = HomeLook("Partida\nlista", Tone.STAGE_IDLE)
RUNNING = {SHORTS: HomeLook("Creando\nlos Shorts", Tone.STAGE_CREATING),
           SUMMARY: HomeLook("Montando\nel resumen", Tone.STAGE_CREATING),
           UPLOAD: HomeLook("Subiendo\na YouTube", Tone.STAGE_UPLOADING)}
CREATED = HomeLook("Hecho,\nrevísalo", Tone.STAGE_DONE)
UPLOADED = HomeLook("Todo\nsubido", Tone.STAGE_DONE)
DRAFTS_RUNNING = HomeLook("Preparando\nborradores", Tone.STAGE_UPLOADING)
DRAFTS_DONE = HomeLook("Borradores\nlistos", Tone.STAGE_DONE)
STOPPED = HomeLook("Se ha\nparado", Tone.STAGE_STOPPED)


def running_step(steps: Sequence[Step]) -> Optional[int]:
    return next((i for i, step in enumerate(steps) if step.state == StepState.RUNNING), None)


def running_look(step: int, label: str) -> HomeLook:
    return DRAFTS_RUNNING if label == DRAFTS_STEP else RUNNING[step]


def idle_look(has_video: bool, outcome: Optional[bool], last_step: Optional[int], drafts: bool = False) -> HomeLook:
    """Sin nada en marcha: cómo acabó lo último (`outcome` None = no hay resultado que contar)."""
    if outcome is None:
        return READY if has_video else EMPTY
    if not outcome:
        return STOPPED
    if drafts:
        return DRAFTS_DONE
    return UPLOADED if last_step == UPLOAD else CREATED
