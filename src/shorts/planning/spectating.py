"""Ratos mirando jugar a otro en un juego por partidas (has caído y ves a un compañero).

Lógica pura. El modo espectador pone una franja fija de lado a lado («LIVE / SUMMARY» en Apex) que
el análisis ve como una barra de jefe, y tapa parte de tu HUD con la ficha del otro. Apex 76: con
eso salían 3 «jefes» que eran compañeros jugando, y 3 bajas suyas contaban como tuyas; el nivel
fijo de HUD no lo separaba (0,49-0,55 mirando, 0,51 en alguna baja propia de Apex 75).
Solo tiene sentido en juegos que anuncian tus bajas: en los demás, una barra fija es un jefe.
"""
from __future__ import annotations

from dataclasses import replace
from typing import List, Sequence, Tuple

from ..analysis.signals import VideoSignals
from ..config import DetectionSettings
from ..detection import EventDetector, find_intervals
from .kills import Kill, Notices

Range = Tuple[int, int]
USUAL_HUD = 0.75           # tu HUD jugando: el valor que supera la cuarta parte más alta del vídeo
WATCHING_HUD = 0.8         # mirando a otro se ve menos que esta parte de él
HUD_LOST = 0.35            # por debajo, tu HUD ha desaparecido: es el momento en que caes


def spectating(signals: VideoSignals, settings: DetectionSettings) -> List[Range]:
    """Los tramos `(desde, hasta)` con una barra fija seguida y el HUD a medias."""
    hud = signals.hud
    if not hud or not signals.boss_bar:
        return []
    limit = sorted(hud)[int(USUAL_HUD * (len(hud) - 1))] * WATCHING_HUD
    runs = find_intervals(EventDetector.boss_active(signals), settings.boss_max_gap, settings.boss_min_run)
    found: List[Range] = []
    for run in runs:
        seen = hud[run.start:run.end]
        if not seen or sum(seen) / len(seen) >= limit:
            continue
        start, end = run.start, run.end          # la barra tarda unos segundos en reconocerse
        fallen = False
        while start > 0 and hud[start - 1] < (HUD_LOST if fallen else limit):
            start -= 1
            fallen = hud[start] < HUD_LOST       # antes de caer jugabas tú (Apex 75, 15:14: una baja tuya)
        while end < len(hud) and hud[end] < limit:
            end += 1
        if found and start <= found[-1][1]:
            found[-1] = (found[-1][0], max(end, found[-1][1]))
        else:
            found.append((start, end))
    return found


DOWN_REACH = 10            # s: te tumban y, si nadie te levanta, pasas a mirar: esa caída es tuya


def played_notices(notices: Notices, watched: Sequence[Range]) -> Notices:
    """Los avisos tuyos, sin los que salen mirando a otro."""
    return replace(notices, kills=tuple(played_kills(notices.kills, watched)),
                   assists=notices.assists and tuple(played_kills(notices.assists, watched)),
                   downs=notices.downs and tuple(t for t in notices.downs
                                                 if not any(a + DOWN_REACH <= t < b for a, b in watched)))


def played_kills(kills: Sequence[Kill], watched: Sequence[Range]) -> List[Kill]:
    """Las bajas que no salen mirando a otro."""
    return [k for k in kills if not any(a <= k.second < b for a, b in watched)]
