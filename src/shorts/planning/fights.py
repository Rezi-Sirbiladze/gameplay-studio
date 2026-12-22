"""Peleas por el sonido: tramos en que el juego suena agudo (choques, golpes) mientras se juega.

Lógica pura. Witcher 1 no tiene barra de jefe ni cinemáticas: las peleas solo se notan en el
audio (Rezi, 20 dic: «¿están todas las peleas en el resumen?»; con el volumen y el cambio de
imagen, andar por la ciudad puntuaba más que pelear). Genérico: se compara con lo normal del
propio vídeo, no con un nivel fijo.
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

import numpy as np

from ..config import DetectionSettings


def playing_seconds(dead: Sequence[bool], hud: Sequence[float], settings: DetectionSettings,
                    total: int) -> List[bool]:
    """Segundos jugando: ni muertos (menús, cargas, negro) ni, si el vídeo tiene HUD, sin él
    (pantallas de carga y de diálogo que se mueven)."""
    alive = np.array([not (i < len(dead) and dead[i]) for i in range(total)])
    if hud:
        shown = np.zeros(total)
        shown[:min(total, len(hud))] = np.asarray(hud[:total], dtype=float)
        if (shown > settings.fight_hud).mean() >= settings.video_hud_share:
            alive &= shown > settings.fight_hud
    return alive.tolist()


def shootouts(shots: Sequence[int], playing: Sequence[bool],
              settings: DetectionSettings) -> List[Tuple[int, int]]:
    """Los tiroteos `(desde, hasta)`: segundos jugando con ráfagas de golpes secos (disparos),
    unidos si están cerca, con algún segundo de ráfaga y bastantes golpes. [] sin la señal
    (cachés antiguas). Rezi (22 dic, Apex): «quiero que el resumen sea cuando yo estoy disparando»."""
    total = min(len(shots), len(playing))
    runs: List[List[int]] = []
    for second in range(total):
        if playing[second] and shots[second] >= settings.shot_second:
            if runs and second - runs[-1][1] <= settings.shot_join:
                runs[-1][1] = second + 1
            else:
                runs.append([second, second + 1])
    return [(a, b) for a, b in runs
            if max(shots[a:b]) >= settings.shot_peak and sum(shots[a:b]) >= settings.shot_total]


def sharp_fights(sharp: Sequence[float], playing: Sequence[bool],
                 settings: DetectionSettings, shots: Sequence[int] = ()) -> List[Tuple[int, int]]:
    """Las peleas `(desde, hasta)`: la media de agudos (jugando) por encima de
    `fight_sharp_ratio` × la mediana del vídeo, unidas si están cerca, con bastantes
    segundos agudos y, si hay señal de golpes (`shots`), con golpes de verdad dentro.
    [] sin señal de agudos (cachés antiguas o vídeo sin audio)."""
    return [(a, b) for a, b, _ in _fight_runs(sharp, playing, settings, shots)]


def fighting_seconds(sharp: Sequence[float], playing: Sequence[bool],
                     settings: DetectionSettings, shots: Sequence[int] = ()) -> List[Tuple[int, int]]:
    """Dentro de las peleas, solo los ratos en que de verdad suena a pelea (sin las pausas de
    hasta `fight_join` s que unen una pelea). Witcher 1 (22 dic): un Short de 53:34 pillaba 13 s
    de «pelea» y era andar y saquear tras ella; los segundos agudos eran 9."""
    return [run for _, _, runs in _fight_runs(sharp, playing, settings, shots) for run in runs]


def _fight_runs(sharp: Sequence[float], playing: Sequence[bool], settings: DetectionSettings,
                shots: Sequence[int] = ()):
    """(desde, hasta, rachas agudas dentro) de cada pelea."""
    total = min(len(sharp), len(playing))
    if total == 0:
        return []
    live = np.asarray(playing[:total], dtype=bool)
    values = np.asarray(sharp[:total], dtype=float)
    if live.sum() == 0:
        return []
    base = float(np.median(values[live]))
    if base <= 0:
        return []
    window = np.ones(max(1, settings.fight_sharp_window))
    summed = np.convolve(np.where(live, values, 0.0), window, "same")
    counted = np.convolve(live.astype(float), window, "same")
    mean = summed / np.maximum(counted, 1e-9)
    flags = live & (counted >= settings.fight_live_share * len(window)) & (mean > settings.fight_sharp_ratio * base)
    runs: List[list] = []          # [desde, hasta, segundos agudos, rachas seguidas]
    for second in np.flatnonzero(flags):
        second = int(second)
        if runs and second - runs[-1][1] <= settings.fight_join:
            if second == runs[-1][1]:
                runs[-1][3][-1] = (runs[-1][3][-1][0], second + 1)
            else:
                runs[-1][3].append((second, second + 1))
            runs[-1][1] = second + 1
            runs[-1][2] += 1
        else:
            runs.append([second, second + 1, 1, [(second, second + 1)]])
    return [(a, b, inside) for a, b, count, inside in runs
            if count >= settings.fight_min_sharp and _has_hits(shots, a, b, settings.fight_hit_share)]


def _has_hits(shots: Sequence[int], start: int, end: int, share: float) -> bool:
    """¿Suenan golpes secos en al menos `share` de los segundos? Una pelea se oye a golpes; un
    motor o la lluvia, agudos pero seguidos. Sin la señal no se puede saber: vale."""
    if not shots:
        return True
    window = shots[start:end]
    return bool(window) and sum(1 for v in window if v > 0) >= share * len(window)
