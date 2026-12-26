"""`MontageSource` con el análisis guardado del motor: no vuelve a leer el vídeo.

Usa las mismas piezas que los Shorts automáticos para que «pelea», «jefe» y «escena»
signifiquen lo mismo en toda la app: las zonas de pelea (`ActionScorer`), los combates de jefe
y las escenas (`EventDetector`), los segundos muertos (`DeadTime`) y los picos por segundo de
las sugerencias de pines (`moment_scores`), que es donde se corta.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from shorts.analysis import VideoSignals
from shorts.analysis.kill_reader import saved_notices
from shorts.config import DetectionSettings, KillSettings, ScoringSettings
from shorts.detection import EventDetector, Interval, split_by_flag
from shorts.planning.action import ActionScorer
from shorts.planning.boss import BossClipBuilder
from shorts.planning.dead_time import DeadTime, away_ranges, lit_change
from shorts.planning.fights import playing_seconds, sharp_fights, shootouts
from shorts.planning.kills import Notices, hud_shown
from shorts.planning.spectating import played_notices, spectating

from shorts.speech import exclamation_seconds, saved_words

from .chapter_detector import boss_attempts, chapter_labels
from ..domain.deaths import SAME_DEATH, all_deaths, death_pieces, deaths_short, fall_moments
from ..domain.highlights import (INTRO_SEARCH, DARK_LEVEL, outro_piece, with_outro, with_reactions, BossFight, fight_cuts, intro_shots, scripted_summary, story_cuts,
                                 snap_to_words, summary_cuts)
from ..domain.match_montage import KILL_KIND, Magazine, Moment, fall, fights_with, match_pieces, quiet_acts, to_the_fall, win, with_assists_before, with_firing
from ..domain.matches import real_menus
from ..domain.missions import with_passes, without
from ..domain.montage import AUTO_KINDS, MIN_DEATHS_SHORT, MIN_LOST_MATCHES_SHORT, MontageKind, MontageOptions, MontagePiece, Range, dead_ranges, subtract, trim_away
from ..domain.suggestions import moment_scores
from ..domain.publishing import ShortCandidate
from .contracts import MontageSource
from .signals_lookup import find_signals

FIGHT_ZONE_SECONDS = 12          # tramos de pelea en los que se busca el golpe de cada corte

ShortsReader = Callable[[Path, Path], List[ShortCandidate]]
SignalsFinder = Callable[[Path, Optional[Path]], Optional[Tuple[VideoSignals, Path]]]


# Sus Shorts entran enteros en el resumen (NTE 1: con solo un trozo por jefe, sus combates casi
# no salían). Las escenas, no: cada una abre su acto con unos segundos.
FEATURED_KINDS = ("accion", "pin", "jefe")


class SignalsMontageSource(MontageSource):
    def __init__(self, shorts_reader: ShortsReader, finder: SignalsFinder = find_signals,
                 detection: Optional[DetectionSettings] = None, scoring: Optional[ScoringSettings] = None) -> None:
        self._shorts = shorts_reader
        self._find = finder
        self._d = detection or DetectionSettings()
        self._scoring = scoring or ScoringSettings()
        # Lo caro (detectar escenas y jefes) se guarda por vídeo: cambiar una opción no lo repite.
        self._memo: Dict[Tuple[Path, Optional[Path]], _Analysis] = {}

    def pieces(self, video: Path, output_dir: Optional[Path], options: MontageOptions,
               chapters: Sequence[int] = (), deaths: Sequence[int] = (),
               menus: Sequence[Range] = (), notices: Sequence[int] = (),
               results: Sequence[int] = (), wins: Sequence[int] = (), passes: Sequence[int] = (),
               skipped: Sequence[Range] = ()) -> Optional[List[MontagePiece]]:
        analysis = self._analysis(video, output_dir)
        if analysis is None:
            return None
        options = options.normalized()
        menus = real_menus(menus, analysis.signals.hud, self._d.fight_hud)
        scores, dead = analysis.scores(), [*analysis.dead_runs(), *menus]   # los menús, como pantallas muertas
        found = self._notices(analysis, output_dir, video)
        kills = [k.second for k in found.kills]
        if len(kills) >= self._scoring.kills_min and options.kind in AUTO_KINDS:      # por partidas: manda lo que anuncia
            return self._match_montage(analysis, options.kind, found, chapters, results, wins, dead)
        away = subtract(away_ranges(analysis.signals, self._d), [(a, b) for a, b, _ in analysis.scenes])
        dead = [*dead, *away]
        if options.kind in (MontageKind.SUMMARY, MontageKind.DEATHS):   # carteles y reintentos contra jefes
            deaths = all_deaths(deaths, analysis.boss_deaths(self._d))
            falls = fall_moments(results, analysis.signals.hud)   # cuando caes, no el cartel
            deaths, results = sorted(falls.get(d, d) for d in deaths), list(falls.values())
        setbacks = lambda deaths: death_pieces(deaths, len(scores), results)
        if options.kind is MontageKind.KILLS:
            return []                   # con menos de `kills_min` bajas no hay Short
        if options.kind is MontageKind.DEATHS:
            return trim_away(deaths_short(deaths, len(scores), analysis.dead, results), away) if len(deaths) >= MIN_DEATHS_SHORT else []
        if output_dir is not None:      # lo que tú celebras («ostras», «backflip») también cuenta
            scores = with_reactions(scores, self._exclaimed(analysis, output_dir, video))
        if options.kind is MontageKind.SUMMARY and len(chapters) >= 2:   # con capítulos: por actos
            featured = [part for s in (self._shorts(output_dir, video) if output_dir else [])
                        if s.kind in FEATURED_KINDS for part in (s.parts or ((s.start, s.end),))]
            blocked = [*dead, *analysis.not_playing()] if kills else dead
            shooting = analysis.shootouts(self._d, blocked) if kills else []
            zones = [] if shooting else analysis.fight_zones(self._scoring)   # con tiroteos: solo disparando
            acts = scripted_summary(scores, analysis.signals.loudness_db, zones,
                                    analysis.boss_fights(self._d, self._scoring), analysis.bosses, analysis.scenes,
                                    blocked, chapters, analysis.black(self._d), featured,
                                    shooting if kills else analysis.sharp_fights(self._d, menus), notices, kills)
            acts = with_passes(_with_deaths(without(acts, skipped), setbacks(deaths)), passes, len(scores))
            pieces = with_outro(acts, self._outro(analysis, output_dir, video, blocked, bool(kills)))
            return self._clean_cuts(trim_away(pieces, away), output_dir, video, len(scores), blocked)
        if options.kind is MontageKind.SUMMARY:       # el vídeo entero: aquí sí entra lo de los Shorts
            cuts = summary_cuts(scores, analysis.signals.loudness_db, analysis.fight_zones(self._scoring),
                                analysis.boss_fights(self._d, self._scoring), analysis.bosses, analysis.scenes,
                                dead, options.max_cut, analysis.black(self._d))
            cuts = with_passes(_with_deaths(without(cuts, skipped), setbacks(deaths)), passes, len(scores))
            pieces = with_outro(cuts, self._outro(analysis, output_dir, video, dead))
            return self._clean_cuts(trim_away(pieces, away), output_dir, video, len(scores), dead)
        used: List[Range] = []
        if output_dir is not None:      # siempre: los montajes son para lo que NO va en Shorts
            used = [(a, max(b, a + 1)) for s in self._shorts(output_dir, video)   # cada tramo: el Short de
                    for a, b in (s.parts or ((s.start, s.end),))]                  # muertes va de 3:00 a 78:00
        if options.kind is MontageKind.STORY:
            scenes = [(start, end, kind) for scene_start, scene_end, kind in analysis.scenes
                      if options.include_dialogue or kind != "dialogo"
                      for start, end in subtract([(scene_start, scene_end)], used)]
            return story_cuts(scores, scenes)
        blocked = [*analysis.bosses, *((s[0], s[1]) for s in analysis.scenes), *used, *dead]
        plays = fight_cuts(scores, analysis.fight_zones(self._scoring), blocked, options.reel_minutes * 60,
                           options.max_cut)
        free_cine = [(start, end, kind) for scene_start, scene_end, kind in analysis.scenes
                     for start, end in subtract([(scene_start, scene_end)], used)]
        return intro_shots(scores, free_cine) + plays if plays else []

    def _notices(self, analysis: "_Analysis", output_dir: Optional[Path], video: Path) -> Notices:
        """Lo que el juego anunció de ti, sin lo que sale mirando a otro."""
        found = (saved_notices(output_dir, video) if output_dir else None) or Notices()
        return played_notices(found, analysis.spectating(self._d)) if found.kills else found

    def _match_montage(self, analysis: "_Analysis", kind: MontageKind, notices: Notices, chapters: Sequence[int],
                       results: Sequence[int], wins: Sequence[int], dead: Sequence[Range]) -> List[MontagePiece]:
        """Resumen, bajas o fails de un juego por partidas: sin jefes ni escenas (lo que lo parece es
        mirar a otro, la sala o el podio) y con cada pelea entera."""
        signals, watched = analysis.signals, analysis.spectating(self._d)
        shots = with_firing(signals.shots, notices.firing or ())
        stops = [*dead, *watched, *dead_ranges([v < self._d.fight_hud for v in signals.hud])]
        hurting = Magazine(hits=notices.hits)
        total = len(analysis.scores())
        falls = fall_moments(results, signals.hud, watched=watched)
        signs = [fall(min(at, sign), sign) for sign, at in falls.items()]
        downs = notices.downs or ()     # lo que dice el juego manda: el HUD tarda en irse (Apex 77: 13 s en el suelo)
        lost = [m for m in signs if not any(0 <= m.second - t <= SAME_DEATH for t in downs)]
        lost += [fall(t, next((s for s in falls if t <= s), 0)) for t in downs]
        if kind is MontageKind.KILLS:
            own = [Moment(t, KILL_KIND) for t in with_assists_before(
                [k.second for k in notices.kills], [a.second for a in notices.assists or ()])]
            return fights_with(to_the_fall(own, lost), shots, stops, total,
                               Magazine(notices.firing or (), notices.still, notices.hits))
        if kind is MontageKind.DEATHS:
            return fights_with(lost, shots, stops, total, hurting) if len(lost) >= MIN_LOST_MATCHES_SHORT else []
        moments = [*(Moment(k.second) for k in (*notices.kills, *(notices.assists or ()))), *lost, *signs, *map(win, wins)]
        fights = analysis.shootouts(self._d, [*dead, *watched, *analysis.not_playing()])
        moments += quiet_acts(chapters, moments, fights, shots)
        return match_pieces(moments, shots, stops, total, magazine=hurting)

    @staticmethod
    def _clean_cuts(pieces: List[MontagePiece], output_dir: Optional[Path], video: Path, total: int,
                    blocked: Sequence[Range]) -> List[MontagePiece]:
        """En un vídeo comentado, sin partir palabras en los bordes de los trozos."""
        words = [(w.start, w.end) for w in saved_words(output_dir, video)] if output_dir else []
        return snap_to_words(pieces, words, total, blocked)

    def _outro(self, analysis: "_Analysis", output_dir: Optional[Path], video: Path,
               blocked: Sequence[Range], by_matches: bool = False) -> List[MontagePiece]:
        """Tu despedida al final del vídeo (de la transcripción; si no hay, los últimos 10 s)."""
        words = [(w.start, w.text) for w in saved_words(output_dir, video)] if output_dir else []
        return outro_piece(words, len(analysis.scores()), blocked,
                           analysis.black(self._d), by_matches)

    def _exclaimed(self, analysis: "_Analysis", output_dir: Path, video: Path) -> List[bool]:
        """Tus exclamaciones (de la transcripción que guardó el motor; ninguna si no hay)."""
        if analysis.exclaimed is None:
            s = self._scoring
            analysis.exclaimed = exclamation_seconds(saved_words(output_dir, video), s.reaction_words,
                                                     analysis.signals.duration, s.exclamation_max_words,
                                                     s.exclamation_pause)
        return analysis.exclaimed

    def _analysis(self, video: Path, output_dir: Optional[Path]) -> Optional["_Analysis"]:
        found = self._find(video, output_dir)
        if found is None:
            return None
        signals = found[0]
        key = (video, output_dir)
        cached = self._memo.get(key)
        if cached is None or cached.signals != signals:   # otro análisis (p. ej. repetido)
            cached = _Analysis.build(signals, self._d)
            self._memo = {key: cached}     # solo el vídeo actual: no crece
        return cached


class _Analysis:
    """Lo que el montaje necesita de las señales, calculado una vez por vídeo."""

    def __init__(self, signals: VideoSignals, bosses: List[Range],
                 scenes: List[Tuple[int, int, str]], dead: Sequence[bool],
                 fights: Sequence[Interval] = ()) -> None:
        self.signals = signals
        self.bosses = bosses
        self._fights = list(fights)
        self._boss_fights: Optional[List[BossFight]] = None
        self.scenes = scenes
        self.dead = dead
        self._scores: Optional[List[float]] = None
        self.exclaimed: Optional[List[bool]] = None
        self._boss_deaths: Optional[List[int]] = None
        self._dead_runs: Optional[List[Range]] = None
        self._spectating: Optional[List[Range]] = None
        self._zones: Optional[List[Tuple[int, int, float]]] = None

    def boss_deaths(self, detection: DetectionSettings) -> List[int]:
        """Dónde mueres contra un jefe (la barra se va y la pantalla se pone en negro): las
        muertes que no tienen cartel (NTE 1: tres en el 4.º jefe)."""
        if self._boss_deaths is None:
            labels = chapter_labels(self.signals, detection)
            self._boss_deaths = [d for a in boss_attempts(self.signals, labels, detection).values() for d in a.deaths]
        return self._boss_deaths

    def scores(self) -> List[float]:
        """Por segundo: cuánto destaca (pico de volumen + cambio de imagen). Una vez por vídeo."""
        if self._scores is None:
            self._scores = moment_scores(self.signals.loudness_db, self.signals.scene)
        return self._scores

    def fight_zones(self, base: ScoringSettings) -> List[Tuple[int, int, float]]:
        """Tramos de pelea (los de los Shorts de acción, en ventanas cortas). Una vez por vídeo."""
        if self._zones is None:
            s = self.signals
            scorer = ActionScorer(fight_scoring(base, FIGHT_ZONE_SECONDS))
            self._zones = [(c.start, c.end, c.score)
                           for c in scorer.score_windows(s.loudness_db, getattr(self, "lit", s.scene),
                                                         self.dead, s.cuts)]
        return self._zones

    def black(self, detection: DetectionSettings) -> List[bool]:
        """Segundos negros (fundidos, cargas), que no se ponen en un montaje: oscuros y quietos,
        o negro puro. Una pelea en un sitio oscuro se mueve (Witcher 1, el hospital a brillo
        0,05: el Short de la emboscada se quedaba en 5 s porque todo contaba como negro)."""
        s = self.signals
        lit = getattr(self, "lit", s.scene)
        return [b < detection.dead_pure_black or (b < DARK_LEVEL and (i >= len(lit) or lit[i] < detection.dead_scene))
                for i, b in enumerate(s.brightness)]

    def shootouts(self, detection: DetectionSettings, blocked: Sequence[Range]) -> List[Range]:
        """Los tiroteos (ráfagas de disparos mientras juegas, fuera de `blocked`). [] si la caché
        no tiene la señal."""
        total = len(self.signals.shots)
        playing = [True] * total
        for a, b in blocked:
            for s in range(max(0, a), min(total, b)):
                playing[s] = False
        return shootouts(self.signals.shots, playing, detection)

    def sharp_fights(self, detection: DetectionSettings, menus: Sequence[Range]) -> List[Range]:
        """Las peleas por el sonido (agudos del juego mientras se juega; sin los menús)."""
        total = len(self.signals.sharp)
        dead = list(self.dead[:total]) + [False] * max(0, total - len(self.dead))
        for a, b in menus:
            for s in range(max(0, a), min(total, b)):
                dead[s] = True
        return sharp_fights(self.signals.sharp, playing_seconds(dead, self.signals.hud, detection, total), detection,
                            self.signals.shots)

    def boss_fights(self, detection: DetectionSettings, scoring: ScoringSettings) -> List[BossFight]:
        """Los combates como los ven los Shorts de jefe: trozos de pelea y fin del golpe de
        gracia (`BossClipBuilder`, el mismo código que los Shorts). Una vez por vídeo."""
        if self._boss_fights is None:
            builder = BossClipBuilder(detection, scoring.clip_duration)
            active = EventDetector.boss_active(self.signals)
            found = []
            for fight in self._fights:
                runs = builder.fight_runs(fight, active, self.signals)
                if runs:
                    found.append(BossFight(tuple(runs), builder.finisher_end(runs[-1][1], self.signals)))
            self._boss_fights = found
        return self._boss_fights

    def spectating(self, detection: DetectionSettings) -> List[Range]:
        """Los ratos mirando jugar a otro (solo vale en juegos que anuncian tus bajas)."""
        if self._spectating is None:
            self._spectating = spectating(self.signals, detection)
        return self._spectating

    def not_playing(self) -> List[Range]:
        """Ratos sin tu HUD (elegir personaje, mirar a otro, el inventario): en un juego que
        anuncia tus bajas no son relleno del resumen."""
        s, hud = KillSettings(), self.signals.hud
        runs = dead_ranges([hud_shown(hud, t, s.hud_around) < s.min_hud for t in range(len(hud))])
        return [(max(a, INTRO_SEARCH), b) for a, b in runs if b > INTRO_SEARCH]   # la presentación, sí

    def dead_runs(self) -> List[Range]:
        if self._dead_runs is None:
            self._dead_runs = dead_ranges(self.dead)
        return self._dead_runs

    @classmethod
    def build(cls, signals: VideoSignals, settings: DetectionSettings) -> "_Analysis":
        detector = EventDetector(settings)
        fights = detector.boss_fights(signals) if signals.boss_bar else []
        bosses = [(f.start, f.end) for f in fights]
        scenes: List[Tuple[int, int, str]] = []
        if signals.letterbox:
            dialogue = detector.dialogue_seconds(signals)
            for interval in detector.cinematics(signals):
                for is_dialogue, part in split_by_flag(interval, dialogue, settings.cinematic_min_duration):
                    scenes.append((part.start, part.end, "dialogo" if is_dialogue else "cine"))
        analysis = cls(signals, bosses, scenes, DeadTime(settings).seconds(signals), fights)
        analysis.lit = lit_change(signals.scene, signals.brightness, settings.dark_reference)
        return analysis

def fight_scoring(base: ScoringSettings, seconds: int) -> ScoringSettings:
    """Las reglas de la acción de los Shorts, pero para tramos de `seconds`: los topes de
    segundos muertos y de cortes de plano se reparten en proporción (están pensados para 30 s)."""
    ratio = seconds / base.clip_duration
    return replace(base, clip_duration=seconds,
                   action_max_dead=max(0, round(base.action_max_dead * ratio)),
                   action_max_cuts=max(1, round(base.action_max_cuts * ratio)))


def _with_deaths(pieces: List[MontagePiece], deaths: List[MontagePiece]) -> List[MontagePiece]:
    """Cada muerte o fallo en su sitio, dentro de su acto (Rezi, 19 dic: «cinemática, intento,
    fallo, intento, fallo…»). Un momento de relleno que la pisa se cambia por ella; si ya sale
    en un Short o en una escena, no se repite."""
    kept_kinds = ("cine", "dialogo", "intro", "short")
    shown = [(p.start, p.end) for p in pieces if p.kind in kept_kinds]
    setbacks = [d for d in deaths if not any(d.start < b and a < d.end for a, b in shown)]
    taken = [(d.start, d.end) for d in setbacks]
    kept = [p for p in pieces if p.kind in kept_kinds or not any(p.start < b and a < p.end for a, b in taken)]
    return sorted(kept + setbacks, key=lambda p: p.start)
