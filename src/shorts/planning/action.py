"""Puntuación de tramos de acción (volumen + intensidad sostenida + cambio de imagen).

Lógica pura, testeable. Favorece la acción SOSTENIDA frente a picos aislados.
"""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import replace
from typing import List, Sequence, Tuple

import numpy as np

from ..config import ScoringSettings
from .models import Clip, ClipKind


class ActionScorer:
    def __init__(self, settings: ScoringSettings) -> None:
        self._s = settings

    def best(self, loudness_db: Sequence[float], scene: Sequence[float],
             count: int, taken: Sequence[Clip] = (), dead: Sequence[bool] = (),
             cuts: Sequence[float] = (), voice: Sequence[float] = (),
             exclaimed: Sequence[bool] = (), extra: int = 0, kills: Sequence[int] = (),
             fired: Sequence[float] = (), fights: Sequence[Tuple[int, int]] = ()) -> List[Clip]:
        """Los `count` mejores tramos que no se solapen entre sí ni con `taken`.

        `dead` marca los segundos muertos (menús, avisos, cargas): un tramo con más de
        `action_max_dead` no vale. `cuts` son los cortes de plano: jugando, la cámara es un
        plano continuo; un tramo con más de `action_max_cuts` está montado (cinemática).
        Tampoco vale un tramo con un rato parado: más de `action_max_calm` s seguidos con
        la imagen casi quieta (`scene` < `action_calm_scene`), el personaje sin hacer nada.
        `voice` (vídeo comentado): suma si reaccionas en el tramo (`reaction_seconds`), y
        `exclaimed` si dices una de tus palabras de reacción. Después de los `count` mejores,
        hasta `extra` más (los siguientes mejores). `kills`: los segundos de tus bajas; si el
        juego las anuncia (`kills_min` o más), solo valen los tramos con una racha (`kills_short`).
        `fired`: segundos disparando (1/0); si se da, puntúa eso en vez del cambio de imagen
        (Apex 75: atravesar un portal cambia mucho la imagen y no es acción). `fights`: las
        peleas por el sonido; si hay, un tramo tiene que pillar `fight_overlap` s de pelea (o
        llevar `fight_free_words` exclamaciones tuyas).
        """
        chosen: List[Clip] = []
        windows = sorted(self.score_windows(loudness_db, scene, dead, cuts, voice, exclaimed, kills, fired, fights),
                         key=lambda c: c.score, reverse=True)
        top = windows[0].score if windows else 0.0
        if fights:
            windows = [c for c in windows if self._in_a_fight(c, fights, exclaimed)]
        whole = _join(fights, self._s.fight_same)
        # En un vídeo corto no hay de dónde repartir
        by_noise = not fights and len(kills) < self._s.kills_min and len(loudness_db) > 2 * self._s.action_window
        for clip in windows:
            if len(chosen) >= count + max(extra, 0):
                break
            if len(chosen) >= count and len(kills) < self._s.kills_min and not self._worth_extra(clip, top, exclaimed) \
                    and not self._new_fight(clip, fights, (*taken, *chosen)):
                continue
            if any(self._same_fight(clip, other, whole) for other in chosen):
                continue                 # una pelea, un Short (el mejor rato): mejor pocos y buenos
            if by_noise and self._crowded(clip, chosen, exclaimed):
                continue
            if len(kills) >= self._s.kills_min:
                clip = whole_streak(clip, kills, self._s, len(loudness_db))
            if not any(clip.overlaps(other, self._s.min_gap) for other in (*taken, *chosen)):
                chosen.append(clip)
        return chosen

    def _crowded(self, clip: Clip, chosen: Sequence[Clip], exclaimed: Sequence[bool]) -> bool:
        """¿Hay ya `action_per_window` Shorts de ese rato? Repetir una misión hace mucho ruido cada
        vez y salían todos de ella. Los que llevan mucha reacción tuya no son «otro igual»."""
        def reacted(c: Clip) -> bool:
            return sum(1 for i in range(c.start, min(c.end, len(exclaimed))) if exclaimed[i]) >= self._s.fight_free_words
        near = [c for c in chosen if abs(c.start - clip.start) < self._s.action_window and not reacted(c)]
        return not reacted(clip) and len(near) >= self._s.action_per_window

    @staticmethod
    def _same_fight(clip: Clip, other: Clip, fights: Sequence[Tuple[int, int]]) -> bool:
        return any(min(clip.end, b) > max(clip.start, a) and min(other.end, b) > max(other.start, a)
                   for a, b in fights)

    def _new_fight(self, clip: Clip, fights: Sequence[Tuple[int, int]], shown: Sequence[Clip]) -> bool:
        """¿Es de una pelea que aún no tiene Short? Entonces no es relleno (Witcher 1: la pelea
        con el caballero, 52:48, puntuaba bajo y se quedaba fuera)."""
        fought = sum(max(0, min(clip.end, b) - max(clip.start, a)) for a, b in fights)
        if fought < min(self._s.fight_overlap, clip.duration):
            return False
        for a, b in _join(fights, self._s.fight_same):       # la pelea entera, no cada racha
            if min(clip.end, b) > max(clip.start, a):
                return not any(min(o.end, b) > max(o.start, a) for o in shown)
        return False

    def _in_a_fight(self, clip: Clip, fights: Sequence[Tuple[int, int]], exclaimed: Sequence[bool]) -> bool:
        fought = sum(max(0, min(clip.end, b) - max(clip.start, a)) for a, b in fights)
        said = sum(1 for i in range(clip.start, min(clip.end, len(exclaimed))) if exclaimed[i])
        return fought >= min(self._s.fight_overlap, clip.duration) or said >= self._s.fight_free_words

    def _worth_extra(self, clip: Clip, top: float, exclaimed: Sequence[bool]) -> bool:
        """Un Short de más (para llenar en un vídeo comentado) tiene que destacar de verdad:
        cerca del mejor, o con varias exclamaciones tuyas. Rezi (19 dic, gta3 9): los de relleno
        flojos «no aportan nada» (esperar a que te atropellen, un choque suelto); el backflip,
        con «ostras» y «backflip», sí."""
        said = sum(1 for i in range(clip.start, min(clip.end, len(exclaimed))) if exclaimed[i])
        return clip.score >= self._s.extra_min_share * top or said >= self._s.words_full

    def score_windows(self, loudness_db: Sequence[float], scene: Sequence[float],
                      dead: Sequence[bool] = (), cuts: Sequence[float] = (),
                      voice: Sequence[float] = (), exclaimed: Sequence[bool] = (),
                      kills: Sequence[int] = (), fired: Sequence[float] = (),
                      fights: Sequence[Tuple[int, int]] = ()) -> List[Clip]:
        """`fights`: ratos que suenan a pelea. Un tramo con `fight_overlap` s de ellos vale
        aunque tenga ratos parados: en una pelea se espera, se esquiva, se habla (Witcher 1, la
        pelea con el caballero a 52:48; Rezi la quería)."""
        total, window = len(loudness_db), self._s.clip_duration
        if total < window:
            return []
        first = min(self._s.skip_start, total - window)
        last = max(total - self._s.skip_end - window, first)

        percentiles = percentile_ranks(loudness_db)
        intense = [1.0 if p >= self._s.intense_percentile else 0.0 for p in percentiles]
        measured = min(len(scene), total)  # sin señal de imagen no se sabe si está parado
        scene = list(scene)[:total] + [0.0] * max(total - len(scene), 0)

        moving = (list(fired)[:total] + [0.0] * max(total - len(fired), 0)) if fired else scene
        dead_flags = [1.0 if i < len(dead) and dead[i] else 0.0 for i in range(total)]
        cut_counts = list(cuts)[:total] + [0.0] * max(total - len(cuts), 0)
        calm_ends = _long_run_ends([i < measured and v < self._s.action_calm_scene for i, v in enumerate(scene)],
                                   self._s.action_max_calm + 1)

        reactions = [1.0 if r else 0.0 for r in reaction_seconds(voice, self._s)][:total]
        reactions += [0.0] * (total - len(reactions))
        exclamations = [1.0 if e else 0.0 for e in exclaimed][:total]
        exclamations += [0.0] * (total - len(exclamations))
        killed = [0.0] * total
        for second in kills:
            if 0 <= second < total:
                killed[second] += 1.0
        needs_kill = len(kills) >= self._s.kills_min
        lead = min(self._s.kill_lead, window - 1)
        tail = min(self._s.kill_tail, window - 1 - lead)
        fighting = [0.0] * total
        for a, b in fights:
            for second in range(max(0, a), min(total, b)):
                fighting[second] = 1.0
        loud_sum, intense_sum, scene_sum, dead_sum, cut_sum, calm_sum, reaction_sum, said_sum, kill_sum, fight_sum = map(
            _prefix_sums, (percentiles, intense, moving, dead_flags, cut_counts, calm_ends, reactions, exclamations,
                           killed, fighting))
        in_fight = min(self._s.fight_overlap, window)
        calm_run = self._s.action_max_calm  # una racha que acaba en i empezó en i - calm_run
        raw = [(start,
                (loud_sum[start + window] - loud_sum[start]) / window,
                (intense_sum[start + window] - intense_sum[start]) / window,
                scene_sum[start + window] - scene_sum[start],
                reaction_sum[start + window] - reaction_sum[start],
                said_sum[start + window] - said_sum[start],
                kill_sum[start + window - tail] - kill_sum[start + lead])
               for start in range(first, last + 1)
               if dead_sum[start + window] - dead_sum[start] <= self._s.action_max_dead
               and cut_sum[start + window] - cut_sum[start] <= self._s.action_max_cuts
               and (calm_sum[start + window] - calm_sum[min(start + calm_run, start + window)] == 0
                    or (fights and fight_sum[start + window] - fight_sum[start] >= in_fight))
               and (not needs_kill
                    or kill_sum[start + window - tail] - kill_sum[start + lead] >= self._s.kills_short)]

        max_scene = max((r[3] for r in raw), default=0.0) or 1.0
        return [
            Clip(ClipKind.ACTION, start, start + window, round(
                self._s.weight_loudness * loud
                + self._s.weight_sustained * sustained
                + self._s.weight_scenes * (scene_total / max_scene)
                + self._s.weight_reaction * min(1.0, reacted / max(self._s.reaction_full, 1))
                + self._s.weight_words * min(1.0, said / max(self._s.words_full, 1))
                + self._s.weight_kill * min(1.0, killed / max(self._s.kills_full, 1)), 4))
            for start, loud, sustained, scene_total, reacted, said, killed in raw
        ]


def whole_streak(clip: Clip, kills: Sequence[int], settings: ScoringSettings, total: int) -> Clip:
    """El tramo alargado para que se vean también las bajas de antes y de después de la misma racha."""
    s, ordered = settings, sorted(kills)
    start, end = clip.start, clip.end
    shown = [k for k in ordered if start <= k < end]
    if not shown:
        return clip
    first, last = shown[0], shown[-1]
    start, end = min(start, max(0, first - s.kill_lead)), max(end, min(total, last + s.kill_tail + 1))
    for kill in (k for k in ordered if k > last):
        longer = max(end, min(total, kill + s.kill_tail + 1))
        if kill - last > s.streak_gap or longer - start > s.streak_max:
            break
        last, end = kill, longer
    for kill in (k for k in reversed(ordered) if k < first):
        sooner = min(start, max(0, kill - s.kill_lead))
        if first - kill > s.streak_gap or end - sooner > s.streak_max:
            break
        first, start = kill, sooner
    return replace(clip, start=start, end=end)


def keep_kills(clip: Clip, whole: Clip, kills: Sequence[int], seen: int = 2) -> Clip:
    """`clip` es `whole` sin los menús de los bordes: que no se lleven por delante una baja (con `seen` s
    para verla). Apex 78, 35:29: el HUD se va un segundo después."""
    shown = [k for k in kills if whole.start <= k < whole.end]
    if not shown:
        return clip
    return replace(clip, start=max(whole.start, min(clip.start, min(shown) - seen)),
                   end=min(whole.end, max(clip.end, max(shown) + 1 + seen)))


SPEAKING_DB = -50.0     # la voz suena (igual que `analysis.audio.SOUND_DB`)


def reaction_seconds(voice: Sequence[float], settings: ScoringSettings) -> List[bool]:
    """Segundos en que la voz sube `reaction_db` sobre cómo hablas ese rato (mediana de los
    segundos con voz a ±`reaction_window`): gritos y sorpresas, no hablar alto en general."""
    if not voice:
        return []
    db = np.asarray(voice, dtype=float)
    speaking = db > SPEAKING_DB
    half = settings.reaction_window
    flags = []
    for i, value in enumerate(db):
        if not speaking[i]:
            flags.append(False)
            continue
        around = db[max(0, i - half):i + half + 1]
        around = around[around > SPEAKING_DB]
        flags.append(bool(value >= np.median(around) + settings.reaction_db))
    return flags


def avoid_cutting_speech(clip: Clip, voice: Sequence[float], snap: int, total: int) -> Clip:
    """Mueve los bordes del clip (hasta `snap` s, hacia fuera) al primer silencio de la voz:
    un Short comentado que empieza o acaba a media frase suena cortado."""
    if not voice or snap <= 0:
        return clip
    def silent(second: int) -> bool:
        return not (0 <= second < len(voice)) or voice[second] <= SPEAKING_DB
    start = next((s for s in range(clip.start, clip.start - snap - 1, -1) if s >= 0 and silent(s)), clip.start)
    # el clip acaba en `end` (excluido): el último segundo que suena es end - 1
    end = next((e for e in range(clip.end, min(clip.end + snap, total) + 1) if silent(e - 1) or silent(e)), clip.end)
    return replace(clip, start=start, end=end)


WORD_PAUSE = 0.5        # s de silencio que hacen falta junto al corte (entre frases, no en medio)


def avoid_cutting_words(clip: Clip, words: Sequence[Tuple[float, float]], snap: int, total: int,
                        pause: float = WORD_PAUSE) -> Clip:
    """Como `avoid_cutting_speech`, con lo que dices palabra a palabra (Whisper), más fino que el
    volumen del micro por segundo: un borde no cae dentro de una palabra, el Short no acaba justo
    cuando empiezas a hablar ni empieza nada más acabar de hablar. Se mueve hacia fuera, hasta
    `snap` s; si no hay pausa tan cerca, se queda donde estaba. (gta3 9: «aguanto un cohetazo»
    empezaba en el segundo exacto en que acababa el Short de 4:02.)"""
    if not words or snap <= 0:
        return clip
    near = [(a, b) for a, b in words if b > clip.start - snap - pause and a < clip.end + snap + pause]

    def crossed(t: float) -> bool:
        return any(a < t < b for a, b in near)

    def free_end(t: int) -> bool:
        return not crossed(t) and not any(t <= a < t + pause for a, _ in near)

    def free_start(t: int) -> bool:
        return not crossed(t) and not any(t - pause < b <= t for _, b in near)

    end = next((e for e in range(clip.end, min(clip.end + snap, total) + 1) if free_end(e)), clip.end)
    start = next((t for t in range(clip.start, max(clip.start - snap, 0) - 1, -1) if free_start(t)), clip.start)
    return replace(clip, start=start, end=end)


def _join(runs: Sequence[Tuple[int, int]], gap: int) -> List[Tuple[int, int]]:
    joined: List[Tuple[int, int]] = []
    for a, b in sorted(runs):
        if joined and a - joined[-1][1] <= gap:
            joined[-1] = (joined[-1][0], max(b, joined[-1][1]))
        else:
            joined.append((a, b))
    return joined


def _long_run_ends(flags: Sequence[bool], length: int) -> List[float]:
    """1.0 en cada segundo que cierra una racha de al menos `length` segundos marcados."""
    ends, run = [], 0
    for flag in flags:
        run = run + 1 if flag else 0
        ends.append(1.0 if run >= length else 0.0)
    return ends


def _prefix_sums(values: Sequence[float]) -> List[float]:
    sums = [0.0]
    for v in values:
        sums.append(sums[-1] + v)
    return sums


def percentile_ranks(values: Sequence[float]) -> List[float]:
    """Percentil (0-1) de cada valor dentro del propio vídeo: independiente del volumen general."""
    if not values:
        return []
    ordered = sorted(values)
    n = len(ordered)
    return [bisect_left(ordered, v) / max(n - 1, 1) for v in values]
