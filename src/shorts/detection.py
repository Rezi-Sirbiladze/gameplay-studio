"""Convierte señales por segundo en eventos con inicio y fin.

Lógica pura (sin ffmpeg), testeable.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np

from .analysis import VideoSignals
from .config import DetectionSettings


@dataclass(frozen=True)
class Interval:
    start: int
    end: int   # exclusivo
    row: Optional[int] = None  # combates: fila de la pantalla donde está la barra

    @property
    def duration(self) -> int:
        return self.end - self.start


def find_intervals(active: Sequence[bool], max_gap: int, min_duration: int) -> List[Interval]:
    """Agrupa segundos activos en intervalos, uniendo huecos cortos y descartando los breves."""
    raw: List[List[int]] = []
    for second, on in enumerate(active):
        if not on:
            continue
        if raw and second - raw[-1][1] <= max_gap:
            raw[-1][1] = second + 1
        else:
            raw.append([second, second + 1])
    return [Interval(s, e) for s, e in raw if e - s >= min_duration]


class EventDetector:
    def __init__(self, settings: DetectionSettings) -> None:
        self._s = settings

    def cinematics(self, signals: VideoSignals) -> List[Interval]:
        return find_intervals(self.cinematic_seconds(signals), self._s.cinematic_max_gap,
                              self._s.cinematic_min_duration)

    def cinematic_seconds(self, signals: VideoSignals) -> List[bool]:
        """Segundos de cinemática: con bandas negras, o sin HUD y MONTADOS (con cortes de plano).

        Muchas cinemáticas no llevan bandas (o solo en algunos planos). Jugando, el HUD deja
        bordes fijos en pantalla; en un menú casi todo está fijo; en una cinemática casi nada.
        Pero muchos juegos esconden el HUD al explorar o conducir: lo que delata entonces a
        la cinemática es el montaje, un corte de plano cada pocos segundos.
        """
        letterbox = [v >= 0.5 for v in signals.letterbox]
        length = max(len(letterbox), len(signals.fixed_edges))
        letterbox += [False] * (length - len(letterbox))
        if not signals.fixed_edges or not signals.cuts:  # caché antigua o ffmpeg sin scdet
            return letterbox
        result = list(letterbox)
        s = self._s
        # Sin HUD y montada; o con algo fijo (subtítulos que se quedan, botones de un diálogo,
        # planos lentos) pero muy montada: jugando con HUD casi nunca hay tantos cortes.
        tiers = ((s.cinematic_fixed_max, s.cinematic_min_cuts),
                 (s.cinematic_ui_fixed_max, s.cinematic_ui_min_cuts))
        for fixed_max, min_cuts in tiers:
            for piece in self._edited_pieces(self._hudless_seconds(signals, fixed_max), signals, min_cuts):
                for second in range(piece.start, piece.end):
                    result[second] = True
        for piece in self._hud_gone(signals):
            for second in range(piece.start, min(piece.end, length)):
                result[second] = True
        return result

    def _hud_gone(self, signals: VideoSignals) -> List[Interval]:
        """Tramos en que desaparece el HUD de un vídeo que lo tiene casi siempre: cinemáticas
        aunque no tengan bandas ni cortes detectables. Sin los negros de los bordes; un menú
        (imagen quieta), una barra de jefe o una barra de botones fija en una esquina (modo
        foto, editor de repeticiones: el HUD se va pero la cámara la mueve el jugador) no cuentan.
        Tampoco el juego en pausa o en un menú (`_paused`)."""
        s, hud = self._s, signals.hud
        if not hud or float(np.median(hud)) < s.cinematic_hud_video_min:
            return []
        smooth = rolling_median(hud, s.cinematic_smooth)
        bar = signals.boss_bar
        gone = [v < s.cinematic_hud_max and not (i < len(bar) and bar[i] >= 0.5) for i, v in enumerate(smooth)]
        dark = [i < len(signals.brightness) and signals.brightness[i] < s.dead_black for i in range(len(gone))]
        pieces = []
        for stretch in find_intervals(gone, s.cinematic_max_gap, 1):
            start, end = stretch.start, stretch.end
            while start < end and dark[start]:
                start += 1
            while end > start and dark[end - 1]:
                end -= 1
            scene, corner = signals.scene[start:end], signals.corner_ui[start:end]
            if (end - start >= s.cinematic_min_duration and scene
                    and float(np.median(scene)) >= s.cinematic_hud_scene_min
                    and not (corner and float(np.median(corner)) >= s.dialogue_ui_min)
                    and not self._paused(signals, start, end)):
                pieces.append(Interval(start, end))
        return pieces

    def _paused(self, signals: VideoSignals, start: int, end: int) -> bool:
        """¿Es el juego en pausa o un menú? En pausa no suena nada (aunque muevas el mapa); en un
        menú hay unos segundos con la imagen entera congelada. Una cinemática suena y se mueve."""
        s = self._s
        loudness = signals.loudness_db[start:end]
        if loudness and float(np.median(loudness)) <= s.cinematic_silence_db:
            return True
        frozen = [edges >= s.cinematic_frozen_edges and change < s.dead_scene
                  for edges, change in zip(signals.fixed_edges[start:end], signals.scene[start:end])]
        return bool(find_intervals(frozen, 0, s.cinematic_frozen))

    def _hudless_seconds(self, signals: VideoSignals, fixed_max: float) -> List[bool]:
        """Pocos bordes fijos (< `fixed_max`: sin HUD ni menú), imagen cambiante y sin barra de jefe."""
        window = self._s.cinematic_smooth
        fixed = rolling_median(signals.fixed_edges, window)
        scene = rolling_median(signals.scene, window)
        bar = signals.boss_bar
        return [f < fixed_max and sc >= self._s.cinematic_scene_min
                and not (i < len(bar) and bar[i] >= 0.5)
                for i, (f, sc) in enumerate(zip(fixed, scene))]

    def _edited_pieces(self, hudless: Sequence[bool], signals: VideoSignals,
                       min_cuts: float) -> List[Interval]:
        """Trozos de los tramos sin HUD que están montados como una cinemática.

        Cada tramo se parte donde pasan más de `cinematic_max_shot` s sin un corte (eso es un
        plano continuo de juego). Un trozo vale si, contando `cinematic_shot_margin` s antes
        del primer corte y después del último, tiene `min_cuts` cortes cada 30 s (y nunca
        menos de `min_cuts`). Sus bordes, en `_piece_bounds`.
        """
        s, cuts = self._s, signals.cuts
        pieces: List[Interval] = []
        for stretch in find_intervals(hudless, s.cinematic_max_gap, 1):
            for index, group in enumerate(_cut_groups(stretch, cuts, s.cinematic_max_shot)):
                start = max(stretch.start, group[0] - s.cinematic_shot_margin)
                end = min(stretch.end, group[-1] + 1 + s.cinematic_shot_margin)
                count = sum(cuts[t] for t in group)
                if count * 30 >= min_cuts * max(end - start, 30):
                    pieces.append(self._piece_bounds(stretch, group, index == 0, signals))
        return pieces

    def _piece_bounds(self, stretch: Interval, group: Sequence[int], first: bool,
                      signals: VideoSignals) -> Interval:
        """Dónde empieza y acaba de verdad la cinemática dentro del tramo sin HUD.

        Inicio: el del tramo si es su primer grupo de cortes y el HUD desapareció con una
        transición (un corte o un negro a ± `cinematic_transition` s); si no, el juego siguió
        un rato sin HUD (explorar,
        conducir) y empieza `cinematic_lead` s antes del primer corte. Final: el último
        corte suele ser la vuelta al juego, y lo que queda del tramo es juego mientras el
        HUD reaparece; solo si el tramo acaba a ≤ `cinematic_transition` s se usa su final.
        """
        s = self._s
        window = s.cinematic_transition
        if first and self._transition_at(stretch.start, signals):
            start = stretch.start
        else:
            start = max(stretch.start, group[0] - s.cinematic_lead)
        end = stretch.end if stretch.end - group[-1] <= window else group[-1] + 1
        return Interval(start, end)

    def _transition_at(self, second: int, signals: VideoSignals) -> bool:
        window = self._s.cinematic_transition
        cut = any(signals.cuts[t] > 0 for t in range(max(0, second - window),
                                                     min(len(signals.cuts), second + window + 1)))
        black = any(signals.brightness[t] < self._s.dead_black
                    for t in range(max(0, second - window), min(len(signals.brightness), second + 1)))
        return cut or black

    def dialogue_seconds(self, signals: VideoSignals) -> List[bool]:
        """Segundos con los botones de un diálogo fijos en una esquina: conversación in-engine.

        Con bandas negras siempre es cinemática (el borde de la banda no son botones).
        Una caché sin `corner_ui` no marca nada: todo sigue siendo cinemática.
        """
        if not signals.corner_ui:
            return [False] * signals.duration
        smooth = rolling_median(signals.corner_ui, self._s.dialogue_smooth)
        letterbox = list(signals.letterbox) + [0.0] * (len(smooth) - len(signals.letterbox))
        return [v >= self._s.dialogue_ui_min and lb < 0.5 for v, lb in zip(smooth, letterbox)]

    @staticmethod
    def boss_active(signals: VideoSignals) -> List[bool]:
        """Segundos con barra de jefe. En las cinemáticas no hay HUD: ahí una "barra" es falsa."""
        letterbox = list(signals.letterbox) + [0.0] * (len(signals.boss_bar) - len(signals.letterbox))
        return [bar >= 0.5 and lb < 0.5 for bar, lb in zip(signals.boss_bar, letterbox)]

    def boss_fights(self, signals: VideoSignals) -> List[Interval]:
        active = self.boss_active(signals)
        pieces = find_intervals(active, self._s.boss_max_gap, 1)
        rows = list(signals.boss_row)
        groups = merge_same_bar(pieces, [_dominant_row(p, rows) for p in pieces],
                                self._s.boss_merge_gap)
        fights = []
        for group in groups:
            # Un combate dura al menos `boss_min_duration` segundos CON barra (sin contar huecos).
            if sum(p.duration for p in group) < self._s.boss_min_duration:
                continue
            if max(p.duration for p in group) < self._s.boss_min_run:
                continue    # solo ratos sueltos: algo del HUD o del fondo que parece una barra
            row = _dominant_row(Interval(group[0].start, group[-1].end), rows)
            if self._mostly_still(group[0].start, group[-1].end, signals.scene):
                continue    # una «barra» en una pantalla quieta: un mapa o un menú, no un combate
            if self._without_hud(group, active, signals.hud):
                continue    # la «barra» sale cuando el HUD del jugador no está: un menú, no un combate
            fights.append(Interval(group[0].start, group[-1].end, row))
        return [self._extend_with_sightings(f, signals, nxt.start if nxt else signals.duration)
                for f, nxt in zip(fights, [*fights[1:], None])]

    def _mostly_still(self, start: int, end: int, scene: Sequence[float]) -> bool:
        """Más de `boss_max_still` de los segundos con la imagen quieta (Witcher 1: el borde del
        mapa y la lista de partidas guardadas parecían barras de vida; en NTE, ≤ 23 %)."""
        values = list(scene[start:end])
        still = sum(1 for v in values if v < self._s.boss_static_scene)
        return bool(values) and still > self._s.boss_max_still * len(values)

    def _without_hud(self, group: Sequence[Interval], active: Sequence[bool], hud: Sequence[float]) -> bool:
        """El vídeo tiene HUD y en los segundos con «barra» casi no se ve (`boss_min_hud`)."""
        s = self._s
        if not hud or sum(1 for v in hud if v > s.fight_hud) < s.video_hud_share * len(hud):
            return False
        shown = [hud[t] > s.fight_hud for p in group for t in range(p.start, min(p.end, len(hud))) if active[t]]
        return bool(shown) and sum(shown) < s.boss_min_hud * len(shown)

    def _extend_with_sightings(self, fight: Interval, signals: VideoSignals, limit: int) -> Interval:
        """Alarga el combate mientras la barra se siga VIENDO en su fila, aunque sea de pasada.

        Tras un menú de pausa largo el combate continúa: la barra reaparece unos segundos
        (a veces menos de lo que exige la persistencia) y el jefe muere. Se para al llegar
        al siguiente combate, a una cinemática o tras `boss_seen_gap` s sin ver la barra.
        """
        seen = signals.boss_seen_row
        if fight.row is None or not seen:
            return fight
        end = fight.end
        for second in range(fight.end, min(limit, len(seen))):
            if second - end > self._s.boss_seen_gap:
                break
            if second < len(signals.letterbox) and signals.letterbox[second] >= 0.5:
                break
            if seen[second] >= 0 and abs(seen[second] - fight.row) <= 1:
                end = second + 1
        return Interval(fight.start, end, fight.row)


def merge_same_bar(pieces: Sequence[Interval], rows: Sequence[Optional[int]],
                   max_gap: int) -> List[List[Interval]]:
    """Agrupa tramos consecutivos con la barra en la misma fila (±1) y huecos de hasta `max_gap` s.

    Un mismo combate se corta por pantallas de carga, reintentos o cinemáticas cortas;
    la barra del jefe vuelve a aparecer en el mismo sitio. Si no se conoce la fila
    (señales antiguas), se une solo por cercanía en el tiempo.
    """
    groups: List[List[Interval]] = []
    last_row: Optional[int] = None
    for piece, row in zip(pieces, rows):
        if groups:
            gap = piece.start - groups[-1][-1].end
            same = row is None or last_row is None or abs(row - last_row) <= 1
            if gap <= max_gap and same:
                groups[-1].append(piece)
                last_row = row if row is not None else last_row
                continue
        groups.append([piece])
        last_row = row
    return groups


def split_by_flag(interval: Interval, flags: Sequence[bool], min_part: int) -> List[Tuple[bool, Interval]]:
    """Parte un intervalo en tramos seguidos con la misma marca (p. ej. diálogo / cinemática).

    Un tramo de menos de `min_part` s no compensa como Short aparte: el más corto se une a
    su vecino más largo (y toma su marca), hasta que no queda ninguno corto.
    """
    runs: List[List] = []  # [marca, inicio, fin]
    for second in range(interval.start, interval.end):
        flag = second < len(flags) and flags[second]
        if runs and runs[-1][0] == flag:
            runs[-1][2] = second + 1
        else:
            runs.append([flag, second, second + 1])
    while len(runs) > 1:
        index = min(range(len(runs)), key=lambda i: runs[i][2] - runs[i][1])
        if runs[index][2] - runs[index][1] >= min_part:
            break
        neighbours = [i for i in (index - 1, index + 1) if 0 <= i < len(runs)]
        host = max(neighbours, key=lambda i: runs[i][2] - runs[i][1])
        first, second = sorted((index, host))
        runs[first:second + 1] = [[runs[host][0], runs[first][1], runs[second][2]]]
        runs = _join_equal(runs)
    return [(flag, Interval(start, end)) for flag, start, end in runs]


def _join_equal(runs: List[List]) -> List[List]:
    joined: List[List] = []
    for run in runs:
        if joined and joined[-1][0] == run[0]:
            joined[-1][2] = run[2]
        else:
            joined.append(list(run))
    return joined


def _cut_groups(stretch: Interval, cuts: Sequence[float], max_shot: int) -> List[List[int]]:
    """Segundos con corte dentro del tramo, agrupados si entre uno y otro hay ≤ `max_shot` s."""
    groups: List[List[int]] = []
    for t in range(stretch.start, min(stretch.end, len(cuts))):
        if cuts[t] <= 0:
            continue
        if groups and t - groups[-1][-1] <= max_shot:
            groups[-1].append(t)
        else:
            groups.append([t])
    return groups


def rolling_median(values: Sequence[float], window: int) -> List[float]:
    """Mediana centrada de `window` segundos: quita picos sueltos de una señal."""
    half = window // 2
    out = []
    for i in range(len(values)):
        chunk = sorted(values[max(0, i - half): i + half + 1])
        out.append(chunk[len(chunk) // 2])
    return out


def _dominant_row(piece: Interval, rows: Sequence[int]) -> Optional[int]:
    seen = Counter(r for r in rows[piece.start:piece.end] if r >= 0)
    return seen.most_common(1)[0][0] if seen else None
