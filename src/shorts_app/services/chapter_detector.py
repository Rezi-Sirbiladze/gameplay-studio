"""`ChapterDetector` con el análisis guardado del motor: no vuelve a leer el vídeo.

Usa la MISMA detección que los Shorts automáticos (`shorts.detection.EventDetector`):
combates de jefe (barra de vida), cinemáticas y conversaciones; el resto es explorar.
Los menús y pantallas de carga no son capítulo: se quedan en el tramo de al lado.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from shorts.analysis import VideoSignals
from shorts.config import DetectionSettings
from shorts.detection import EventDetector, split_by_flag

from ..domain.chapters import ChapterKind, Label, VideoChapters, build_chapters
from .contracts import ChapterDetector
from .signals_lookup import find_signals


class SignalsChapterDetector(ChapterDetector):
    def detect(self, video: Path, output_dir: Optional[Path]) -> Optional[VideoChapters]:
        found = find_signals(video, output_dir)
        if found is None:
            return None
        signals = found[0]
        labels = chapter_labels(signals)
        return VideoChapters(signals.duration,
                             tuple(build_chapters(labels, final_attempts=final_attempts(signals, labels))))


# Morir contra un jefe y reintentar: la barra desaparece un rato Y la pantalla se va a NEGRO
# unos segundos (fundido de muerte / carga). El menú de pausa también quita la barra, pero no
# pone la pantalla en negro: no cuenta (Rezi saca el menú en mitad de los combates).
RETRY_MIN_GAP = 5            # s sin barra
RETRY_DARK = 0.05            # brillo medio por debajo de esto = negro
RETRY_DARK_SECONDS = 2       # s de negro seguidos (un fogonazo oscuro de 1 s no es morir)


@dataclass(frozen=True)
class BossAttempts:
    """Intentos de un combate: cuándo empieza cada uno y cuándo murió en los fallidos."""
    starts: List[int]
    deaths: List[int]

    @property
    def last(self) -> int:
        return self.starts[-1]


def boss_attempts(signals: VideoSignals, labels: List[Label],
                  settings: Optional[DetectionSettings] = None) -> Dict[int, BossAttempts]:
    """Nº de combate (como en `labels`) → sus intentos. Estimación con las señales del análisis
    (genérica: barra de jefe + pantalla en negro), no con nada propio de un juego."""
    active = EventDetector(settings or DetectionSettings()).boss_active(signals)
    seconds_by_fight: Dict[int, List[int]] = {}
    for second, (kind, group) in enumerate(labels):
        if kind == ChapterKind.BOSS:        # las cinemáticas a mitad de combate no cuentan
            seconds_by_fight.setdefault(group, []).append(second)
    result: Dict[int, BossAttempts] = {}
    for group, seconds in seconds_by_fight.items():
        starts, deaths, gap = [seconds[0]], [], []
        for second in seconds:
            if second < len(active) and active[second]:
                if len(gap) >= RETRY_MIN_GAP and _went_black(signals, gap):
                    deaths.append(gap[0])
                    starts.append(second)
                gap = []
            else:
                gap.append(second)
        result[group] = BossAttempts(starts, deaths)
    return result


def final_attempts(signals: VideoSignals, labels: List[Label]) -> Dict[int, int]:
    """Nº de combate → segundo en que empieza su último intento (el [❌] de los capítulos)."""
    return {group: attempts.last for group, attempts in boss_attempts(signals, labels).items()}


def _went_black(signals: VideoSignals, gap: List[int]) -> bool:
    run = 0
    for t in gap:
        run = run + 1 if t < len(signals.brightness) and signals.brightness[t] <= RETRY_DARK else 0
        if run >= RETRY_DARK_SECONDS:
            return True
    return False


def chapter_labels(signals: VideoSignals, settings: Optional[DetectionSettings] = None) -> List[Label]:
    """Qué pasa en cada segundo. Prioridad: cinemática/diálogo > jefe > explorar
    (una cinemática a mitad de combate parte el capítulo del jefe, que luego sigue)."""
    detector = EventDetector(settings or DetectionSettings())
    labels: List[Label] = [(ChapterKind.EXPLORE, 0)] * signals.duration
    for number, fight in enumerate(detector.boss_fights(signals), start=1):
        for second in range(fight.start, min(fight.end, signals.duration)):
            labels[second] = (ChapterKind.BOSS, number)
    dialogue = detector.dialogue_seconds(signals)
    # Como los Shorts (`split_by_flag`): una escena solo se parte en cinemática y conversación
    # si cada trozo dura lo de un Short. Segundo a segundo, una cinemática con algo fijo en una
    # esquina (GTA 3) salía en trozos cortos que luego se perdían dentro de «Explorando».
    min_part = (settings or DetectionSettings()).cinematic_min_duration
    for interval in detector.cinematics(signals):
        for talking, part in split_by_flag(interval, dialogue, min_part):
            for second in range(part.start, min(part.end, signals.duration)):
                labels[second] = (ChapterKind.DIALOGUE if talking else ChapterKind.CINEMATIC, 0)
    return labels


def cinematic_openings(signals: VideoSignals, settings: Optional[DetectionSettings] = None) -> List[int]:
    """Dónde empieza cada cinemática detectada, aunque sea demasiado corta para ser capítulo
    (ahí se busca el título de la misión)."""
    return [i.start for i in EventDetector(settings or DetectionSettings()).cinematics(signals)]
