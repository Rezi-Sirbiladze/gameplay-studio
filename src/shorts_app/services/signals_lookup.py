"""Busca el análisis guardado por el motor (`<salida>/.cache`) para un vídeo. Solo lee.

Mira primero en la salida elegida y después en las otras salidas: junto al vídeo (hasta dos
niveles: `shorts_salida_v18/.cache`, `Shorts/shorts_salida_v20/.cache`) y junto a la salida
elegida, de la más reciente a la más antigua. La caché del motor
solo se acepta si el vídeo y los ajustes de análisis no cambiaron, así que no hay riesgo
de usar la de otro vídeo.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from shorts.analysis import VideoSignals
from shorts.cache import AnalysisCache
from shorts.config import AnalysisSettings
from shorts.sources import find_videos


def find_signals(video: Path, output_dir: Optional[Path]) -> Optional[Tuple[VideoSignals, Path]]:
    """(señales, carpeta de salida donde estaban) o None si no hay análisis válido."""
    for directory in _cache_dirs(video, output_dir):
        try:
            signals = AnalysisCache(directory, AnalysisSettings()).load(video)
        except OSError:
            return None   # el vídeo ya no está (movido o borrado con la app abierta)
        if signals is not None:
            return signals, directory.parent
    return None


def find_black_runs(video: Path, output_dir: Optional[Path]) -> Optional[List[List[float]]]:
    """Las pantallas negras que apuntó el análisis de `video` (el primero que las tenga, en el
    mismo orden que `find_signals`), o None si ninguno las buscó (análisis anteriores al 16 dic)."""
    for directory in _cache_dirs(video, output_dir):
        try:
            signals = AnalysisCache(directory, AnalysisSettings()).load(video)
        except OSError:
            return None
        if signals is not None and signals.blacks is not None:
            return signals.blacks
    return None


def audio_track_for(video: Path, output_dir: Optional[Path]) -> int:
    """La pista de audio que llevan los clips de `video` (0 = la mezcla), según su análisis."""
    found = find_signals(video, output_dir)
    return found[0].audio_track if found else 0


def reuse_analysis(source: Path, output_dir: Path) -> List[str]:
    """Copia a `<salida>/.cache` el análisis que ya exista en otra salida junto al vídeo.

    El motor solo mira su propia carpeta de salida: sin esto, generar en una carpeta nueva
    vuelve a leer el vídeo entero (~30 min con uno de 2 h). Solo lee de las otras salidas;
    escribe en la elegida con el formato y la huella del propio motor (`AnalysisCache`).
    Devuelve un mensaje por vídeo reutilizado.
    """
    target = AnalysisCache(output_dir / ".cache", AnalysisSettings())
    messages = []
    for video in find_videos(source):
        if target.load(video) is not None:
            continue   # ya está en la salida elegida
        found = find_signals(video, None)
        if found is None:
            continue
        signals, origin = found
        target.save(video, signals)
        messages.append(f"Reutilizando el análisis de {video.name} guardado en {origin.name}: "
                        f"se salta la lectura del vídeo.")
    return messages


# Dónde buscar salidas con análisis, respecto al vídeo y a la salida elegida. Dos niveles
# junto al vídeo cubren `Videos/Shorts/shorts_salida_v20` con el vídeo en `Videos/`.
_NEAR_VIDEO = ("*/.cache", "*/*/.cache")
_NEAR_OUTPUT = (".cache", "*/.cache")   # la carpeta que la contiene (salidas de antes, todo junto)
                                        # y las hermanas (otros vídeos, cada uno en su carpeta)


def _cache_dirs(video: Path, output_dir: Optional[Path]) -> List[Path]:
    preferred = [output_dir / ".cache"] if output_dir else []
    others: List[Path] = []
    places = [(video.parent, _NEAR_VIDEO)] + ([(output_dir.parent, _NEAR_OUTPUT)] if output_dir else [])
    for base, patterns in places:
        for pattern in patterns:
            try:
                others += [d for d in base.glob(pattern) if d.is_dir()]
            except OSError:
                continue
    unique = list(dict.fromkeys(d.resolve() for d in others))
    preferred_resolved = {d.resolve() for d in preferred}
    unique = [d for d in unique if d not in preferred_resolved]
    unique.sort(key=_mtime, reverse=True)
    return [*preferred, *unique]


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0
