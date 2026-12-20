"""Pantallas negras del vídeo entero, medidas de paso durante el análisis.

Los montajes quitan los negros de los bordes de cada trozo (fundidos entre escenas, el
oscurecimiento tras un golpe de gracia; ver `montage_fx.black_trim`). Antes se buscaban
leyendo otra vez cada trozo del original con `blackdetect` (~45 s en el resumen de nte 1).
Ahora el análisis, que ya tiene el vídeo a 30 fps y en miniatura para los cortes de plano, los
apunta para todo el vídeo en la misma pasada (casi gratis) y se guardan con las señales.

A 30 fps un negro puede empezar hasta 1/30 s antes de lo medido: por eso, al usarlos, cada
tramo se alarga `pad` por los dos lados (como mucho se pierden 2 fotogramas de un trozo,
nunca se cuela uno negro).
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

BlackRun = Tuple[float, float]  # (desde, hasta) en s

BLACK_PIXEL = 0.10      # un píxel es negro por debajo de esto (0-1), como `black_runs` de ffmpeg.py
BLACK_MIN_SECONDS = 0.2  # tramos más cortos no cuentan (un fogonazo oscuro no es un fundido)


class BlackFrameSignal:
    """Rama de filtros de ffmpeg que apunta dónde empieza y acaba cada negro, y su lectura."""

    file_name = "negros.txt"

    def __init__(self, fps: int = 30, pixel: float = BLACK_PIXEL) -> None:
        self.fps = fps
        self.pixel = pixel

    def filter_branch(self, label: str) -> str:
        """Rama que lee de `label` (ya en miniatura y a `fps`). `d=0`: se apuntan todos; la
        duración mínima se aplica al usarlos (dentro de cada trozo, como antes)."""
        return (f"{label}blackdetect=d=0:pix_th={self.pixel:g},"
                f"metadata=mode=print:file={self.file_name},nullsink")

    def runs(self, folder: Path, offset: float = 0.0, length: Optional[float] = None) -> List[BlackRun]:
        """Los negros que ffmpeg dejó en `folder`, en segundos del vídeo. Uno que sigue al
        acabar el trozo se cierra al final del trozo (`length`; sin él, «hasta el final»)."""
        path = folder / self.file_name
        if not path.exists():
            return []
        end = offset + length if length is not None else float("inf")
        return [(start + offset, min(stop + offset, end))
                for start, stop in parse_black_metadata(path.read_text(encoding="utf-8", errors="replace").splitlines())]


def parse_black_metadata(lines: Iterable[str]) -> List[BlackRun]:
    """Lee la salida de `metadata=mode=print` con las claves de `blackdetect`."""
    runs: List[BlackRun] = []
    start: Optional[float] = None
    for line in lines:
        line = line.strip()
        key, _, value = line.partition("=")
        try:
            if key == "lavfi.black_start":
                start = float(value)
            elif key == "lavfi.black_end" and start is not None:
                runs.append((start, float(value)))
                start = None
        except ValueError:
            continue
    if start is not None:
        runs.append((start, float("inf")))
    return runs


def merge_runs(runs: Iterable[BlackRun], gap: float, duration: float) -> List[List[float]]:
    """Los tramos de todos los trozos en orden y unidos si se tocan (un negro partido por el
    borde entre dos trozos del análisis), sin pasar de `duration`. Listas: así se guardan."""
    merged: List[List[float]] = []
    for start, stop in sorted(runs):
        stop = min(stop, float(duration))
        if stop <= start:
            continue
        if merged and start - merged[-1][1] <= gap:
            merged[-1][1] = max(merged[-1][1], stop)
        else:
            merged.append([round(start, 3), round(stop, 3)])
    for run in merged:
        run[1] = round(run[1], 3)
    return merged


def runs_inside(runs: Sequence[Sequence[float]], start: float, length: float, pad: float,
                min_seconds: float = BLACK_MIN_SECONDS) -> List[BlackRun]:
    """Los negros de un trozo [start, start+length), en segundos desde su principio: los que
    duran al menos `min_seconds` DENTRO del trozo (igual que mirarlo con `blackdetect`
    trozo a trozo), alargados `pad` por cada lado."""
    end = start + length
    inside: List[BlackRun] = []
    for a, b in runs:
        a, b = max(a, start), min(b, end)
        if b - a >= min_seconds:
            inside.append((round(max(0.0, a - pad - start), 3), round(min(length, b + pad - start), 3)))
    return inside
