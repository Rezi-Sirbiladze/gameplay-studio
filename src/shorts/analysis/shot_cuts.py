"""Cortes de plano: dónde la imagen salta de golpe a otra toma.

Es la señal que mejor separa una cinemática de un rato de juego sin HUD: la cinemática
está montada (un corte cada pocos segundos) y el juego es un solo plano continuo que sigue
al personaje, aunque la cámara gire o se conduzca deprisa.

A 2 fotogramas/s un giro de cámara y un corte se parecen; por eso se miden en una rama
aparte del mismo ffmpeg, a `fps` más alto y en miniatura, con el filtro `scdet`. ffmpeg
escribe en un archivo los fotogramas donde detecta un cambio de plano; aquí se lee ese
archivo y se cuenta un corte por segundo como mucho cada `merge` s (un fundido o un
destello dan varias detecciones seguidas que son un solo corte).
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Tuple

CutEvent = Tuple[float, float]  # (segundo, puntuación de scdet)
SMALL_SIZE = "160:90"            # miniatura en la que se buscan los cortes (y los negros)


class ShotCutSignal:
    """Construye la rama de filtros de ffmpeg y convierte su salida en cortes por segundo."""

    file_name = "cortes.txt"

    def __init__(self, fps: int = 30, threshold: float = 10.0, merge: float = 1.0) -> None:
        self.fps = fps
        self.threshold = threshold
        self.merge = merge

    def filter_branch(self, already_at_fps: bool = False) -> str:
        """Rama de `-filter_complex` (entrada `[cuts_in]`). Escribe en `file_name` (ruta relativa:
        ffmpeg se lanza en la carpeta temporal y así no hay que escapar rutas de Windows).

        `already_at_fps`: la entrada ya llega a `fps` (el analizador la baja una sola vez antes de
        repartirla); así no se repite el filtro."""
        return f"[cuts_in]{self.shrink(already_at_fps)},{self.detect_branch('')}"

    def shrink(self, already_at_fps: bool = False) -> str:
        """Filtros que dejan el vídeo a `fps` y en miniatura (lo que necesita `scdet`)."""
        rate = "" if already_at_fps else f"fps={self.fps},"
        return f"{rate}scale={SMALL_SIZE}"

    def detect_branch(self, label: str) -> str:
        """La detección, leyendo de `label` (ya en miniatura y a `fps`)."""
        return (f"{label}scdet=threshold={self.threshold}:sc_pass=1,"
                f"metadata=mode=print:file={self.file_name},nullsink")

    def read(self, folder: Path, length: int) -> List[float]:
        return self.per_second(self.events(folder), length)

    def events(self, folder: Path, offset: float = 0.0) -> List[CutEvent]:
        """Las detecciones que ffmpeg dejó en `folder`, en segundos del vídeo (`offset` = dónde
        empieza el trozo analizado en esa carpeta)."""
        path = folder / self.file_name
        if not path.exists():
            return []
        events = parse_scdet_metadata(path.read_text(encoding="utf-8", errors="replace").splitlines())
        return [(time + offset, score) for time, score in events]

    def per_second(self, events: Iterable[CutEvent], length: int) -> List[float]:
        return cuts_per_second(events, length, self.merge)


def parse_scdet_metadata(lines: Iterable[str]) -> List[CutEvent]:
    """Lee la salida de `metadata=mode=print`: una línea `frame:… pts_time:T` y luego sus claves."""
    events: List[CutEvent] = []
    time = None
    for line in lines:
        line = line.strip()
        if line.startswith("frame:"):
            time = _value_after(line, "pts_time:")
        elif line.startswith("lavfi.scd.score=") and time is not None:
            try:
                events.append((time, float(line.split("=", 1)[1])))
            except ValueError:
                pass
    return events


def cuts_per_second(events: Iterable[CutEvent], length: int, merge: float) -> List[float]:
    """Número de cortes que empiezan en cada segundo; detecciones a menos de `merge` s se unen."""
    counts = [0.0] * length
    last = None
    for time, _score in sorted(events):
        if last is not None and time - last <= merge:
            continue
        last = time
        second = int(time)
        if 0 <= second < length:
            counts[second] += 1
    return counts


def _value_after(line: str, key: str):
    start = line.find(key)
    if start < 0:
        return None
    try:
        return float(line[start + len(key):].split()[0])
    except (IndexError, ValueError):
        return None
