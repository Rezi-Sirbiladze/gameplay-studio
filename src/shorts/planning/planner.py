"""Decide qué clips sacar de un vídeo: jefes, cinemáticas y acción.

Orden de prioridad:
  1. Combates contra jefes: TODOS, un clip por combate, terminado en el golpe de
     gracia y saltando los menús de pausa (ver `boss.BossClipBuilder`).
  2. Cinemáticas: TODAS. Las largas se parten en trozos de hasta el máximo,
     cortando en cambios de plano. Las conversaciones dentro del juego (con los botones
     del diálogo en pantalla) salen como su propio tipo, `dialogo`.
  3. Acción: los N mejores tramos restantes que no se solapen con lo anterior
     (ni con ningún combate de jefe) y casi sin segundos muertos (menús, avisos).

Las cinemáticas y los diálogos se puntúan (`scenes.SceneScorer`) y, si hay un máximo
de Shorts por vídeo, `selection.ClipSelector` se queda solo con los mejores.

Las cinemáticas y la acción no empiezan ni terminan en segundos muertos
(ver `dead_time.DeadTime`).
"""
from __future__ import annotations

import math
from typing import FrozenSet, List, Optional, Sequence, Tuple

from ..analysis import VideoSignals
from ..config import DetectionSettings, ScoringSettings, SelectionSettings
from ..detection import EventDetector, Interval, split_by_flag
from .action import ActionScorer, avoid_cutting_speech, avoid_cutting_words, keep_kills, percentile_ranks
from .boss import BossClipBuilder
from .dead_time import DeadTime, lit_change
from .fights import fighting_seconds, playing_seconds
from .models import Clip, ClipKind
from .scenes import SceneContext, SceneScorer
from .selection import ClipSelector

WORD_EXTRA_SNAP = 2     # con palabras se busca la pausa un poco más lejos: sabemos dónde acaba cada frase


class ClipPlanner:
    def __init__(self, detection: DetectionSettings, scoring: ScoringSettings,
                 kinds: FrozenSet[str], selection: Optional[SelectionSettings] = None) -> None:
        self._d = detection
        self._s = scoring
        self._kinds = kinds
        self._events = EventDetector(detection)
        self._action = ActionScorer(scoring)
        self._boss = BossClipBuilder(detection, scoring.clip_duration)
        self._dead_time = DeadTime(detection)
        self._scenes = SceneScorer(scoring)
        self._selector = ClipSelector(selection or SelectionSettings())

    def plan(self, signals: VideoSignals, exclaimed: Sequence[bool] = (),
             kills: Sequence[int] = (), words: Sequence[Tuple[float, float]] = ()) -> List[Clip]:
        """`exclaimed`: segundos en que dices una palabra de reacción (`speech.exclamation_seconds`);
        `kills`: segundos de tus bajas (`planning.kills`); `words`: (inicio, fin) de cada palabra
        que dices, si se pasó la voz a texto (para no cortar frases)."""
        clips: List[Clip] = []
        # Un juego que anuncia tus bajas no tiene jefes ni escenas: lo que lo parece es mirar jugar a
        # otro, la sala o el podio (Apex 76: 3 «jefes» y una «conversación», los 4 falsos).
        by_kills = len(kills) >= self._s.kills_min
        dead = self._dead_time.seconds(signals)
        fades = [e and not d for e, d in zip(self._dead_time.edge_seconds(signals), dead)]   # fundidos a negro
        fights = self._events.boss_fights(signals) if signals.boss_bar and not by_kills else []
        if ClipKind.BOSS.value in self._kinds:
            active = self._events.boss_active(signals)
            clips += [self._boss.build(fight, active, signals) for fight in fights]
        scene_kinds = {ClipKind.CINEMATIC.value, ClipKind.DIALOGUE.value} & self._kinds
        if scene_kinds and signals.letterbox and not by_kills:
            dialogue = self._events.dialogue_seconds(signals)
            loudness_ranks = percentile_ranks(signals.loudness_db)
            motion_ranks = percentile_ranks(signals.scene)
            for found in self._events.cinematics(signals):
                for scene in free_parts(found, clips):
                    for is_dialogue, part in split_by_flag(scene, dialogue, self._d.cinematic_min_duration):
                        kind = ClipKind.DIALOGUE if is_dialogue else ClipKind.CINEMATIC
                        if kind.value not in self._kinds:
                            continue
                        for clip in self._cinematic_clips(part, signals.scene, kind):
                            context = scene_context(clip, found)
                            clip = self._dead_time.trim_edges(clip, dead)
                            clip = self._scenes.rate(clip, context, loudness_ranks, motion_ranks)
                            clip = self._dead_time.trim_edges(clip, fades)   # el fundido, sin cambiar la nota
                            if clip.duration < self._d.cinematic_min_duration:
                                continue  # tras quitar el fundido/menú del borde ya no compensa
                            if not any(clip.overlaps(other) for other in clips):
                                clips.append(clip)
        if ClipKind.ACTION.value in self._kinds and self._s.action_clips > 0:
            # La acción no repite un combate de jefe: se evita el combate entero, no solo su clip.
            avoid = clips + [Clip(ClipKind.BOSS, f.start, f.end) for f in fights]
            lit = lit_change(signals.scene, signals.brightness, self._d.dark_reference)
            fired: List[float] = []
            if by_kills:
                dead = [d or (t < len(signals.hud) and signals.hud[t] < self._s.kill_hud_gone)
                        for t, d in enumerate(dead)]
                fired = [1.0 if v >= self._d.shot_second else 0.0 for v in signals.shots]
            # Peleas por el sonido (Witcher 1): con bajas anunciadas ya mandan las rachas.
            brawls = [] if fired else fighting_seconds(signals.sharp, playing_seconds(dead, signals.hud, self._d,
                                                                                       signals.duration), self._d,
                                                       signals.shots)
            best = self._action.best(signals.loudness_db, lit, self._s.action_clips, avoid, dead,
                                     signals.cuts, signals.voice_db, exclaimed,
                                     self._room(clips, exclaimed, kills), kills, fired, brawls)
            best = [avoid_cutting_speech(clip, signals.voice_db, self._s.speech_snap, signals.duration)
                    for clip in best]
            best = [avoid_cutting_words(clip, words, self._s.speech_snap + WORD_EXTRA_SNAP, signals.duration)
                    for clip in best]
            trim = [d or (t < len(fades) and fades[t]) for t, d in enumerate(dead)]
            clips += [keep_kills(self._dead_time.trim_edges(clip, trim), clip, kills if by_kills else ())
                      for clip in best]
        return self._selector.select(clips)

    def _room(self, clips: List[Clip], exclaimed: Sequence[bool], kills: Sequence[int] = ()) -> int:
        """Huecos que quedan hasta el máximo de Shorts tras jefes, escenas y la acción normal:
        en un vídeo comentado se llenan con más acción (tus reacciones la hacen fiable), y en uno
        con tus bajas también."""
        if len(kills) < self._s.kills_min and not (self._s.fill_when_commented and any(exclaimed)):
            return 0
        return max(0, self._selector.room(clips) - self._s.action_clips)

    # --- cinemáticas -----------------------------------------------------------------
    def _cinematic_clips(self, scene: Interval, change: Sequence[float],
                         kind: ClipKind = ClipKind.CINEMATIC) -> List[Clip]:
        """La cinemática entera; si pasa del máximo, en trozos iguales cortados en cambios de plano."""
        longest = self._d.cinematic_max_duration
        parts = max(1, math.ceil(scene.duration / longest))
        cuts = [scene.start]
        for i in range(1, parts):
            ideal = scene.start + round(scene.duration * i / parts)
            lo = max(cuts[-1] + self._d.cinematic_min_duration, ideal - self._d.cinematic_cut_search)
            hi = min(cuts[-1] + longest, ideal + self._d.cinematic_cut_search)
            candidates = [s for s in range(lo, hi + 1) if s < len(change)] or [min(hi, ideal)]
            cuts.append(max(candidates, key=lambda s: change[s] if s < len(change) else 0.0))
        cuts.append(scene.end)
        clips = []
        for start, end in zip(cuts, cuts[1:]):
            end = min(end, start + longest)
            if end - start >= self._d.cinematic_min_duration:
                clips.append(Clip(kind, start, end))
        return clips


def scene_context(clip: Clip, scene: Interval, slack: int = 2) -> SceneContext:
    """¿El clip es la escena entera, su principio o un trozo de en medio? (`slack` s de margen)."""
    starts_it = clip.start <= scene.start + slack
    if starts_it and clip.end >= scene.end - slack:
        return SceneContext.WHOLE
    return SceneContext.OPENING if starts_it else SceneContext.MIDDLE


def free_parts(scene: Interval, taken: Sequence[Clip]) -> List[Interval]:
    """Lo que queda de `scene` quitando los clips ya elegidos (p. ej. una cinemática que
    empieza con el golpe de gracia del jefe: el remate va en el jefe y el resto, aquí)."""
    parts = [(scene.start, scene.end)]
    for clip in taken:
        parts = [piece for start, end in parts
                 for piece in ((start, min(end, clip.start)), (max(start, clip.end), end))
                 if piece[1] > piece[0]]
    return [Interval(start, end) for start, end in parts]
