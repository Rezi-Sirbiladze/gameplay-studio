"""Qué trozos lleva cada montaje: jugadas cortas, no peleas enteras ni golpes sueltos.

Historia de Rezi (13 dic): los trozos de 12 s pegados eran aburridos; los golpes sueltos de 2-3 s
tampoco. Su ejemplo de montaje («TIMELESS - Call of Duty Montage»): cada clip es **una jugada
entera** (una racha de golpes seguidos, 3-6 s), se salta de jugada en jugada y empieza con
**planos de cine**. Sin música (lo eligió él): manda el sonido del juego.

Los momentos se buscan con los **picos** (segundos que suenan mucho más que lo de alrededor y
donde la imagen cambia, como las sugerencias de pines: `suggestions.moment_scores`):

- **Peleas:** unos planos de cinemática para abrir y, después, la mejor jugada de cada una de
  las mejores zonas de pelea (fuera de jefes, escenas, menús y Shorts).
- **Historia:** uno o dos momentos (los más intensos) de cada cinemática o conversación.
- **Resumen** (Rezi, 13 dic: «juntar todo… un resumen del vídeo entero», «lo que dure»):
  todo el vídeo en orden (peleas, escenas y jefes, también lo que ya está en Shorts). Dura lo
  que salga: una jugada por pelea (más si la pelea es larga), cada jefe con su mejor jugada y
  el golpe de gracia, y de cada escena su momento. Jugadas de 3-5 s (hasta el remate y salto),
  cinemáticas algo más largas (3-4 s) y conversaciones, lo aburrido, 2 s.

Lógica pura: las puntuaciones por segundo las pone `services/montage_source.py`.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, replace
from typing import List, Optional, Sequence, Tuple

from .montage import MontagePiece, Range, subtract

CUT_BEFORE = 1                   # s antes del golpe: lo justo para ver de dónde viene
LONG_CUT, SHORT_CUT = 3, 2       # cortes de la historia
LONG_SHARE = 0.4                 # los mejores (este tanto) van con el corte largo
FIGHT_GAP = 8                    # s entre dos jugadas elegidas: momentos distintos
PLAY_MIN, PLAY_MAX = 3, 6        # una jugada: de su primer golpe al último (como en el ejemplo de Rezi)
PLAY_REACH = 4                   # s alrededor del mejor golpe donde se buscan los de la misma racha
PLAY_SHARE = 0.4                 # un golpe es de la racha si llega a este tanto del mejor
PLAY_AFTER = 1                   # s tras el último golpe (ver caer al enemigo)
INTRO_SHOTS = 3                  # planos de cinemática al principio de las peleas
INTRO_SHOT = 2                   # s de cada plano
STORY_HITS = 2                   # momentos de cada escena
STORY_GAP = 5
STORY_MIN_SCENE = 6              # s: escenas más cortas no aportan nada
STORY_LONG_SCENE = 40            # s: solo las escenas largas dan para dos momentos
FINISH_EXTRA = 2                 # s más que una jugada normal: el golpe de gracia y la muerte del jefe
FINISH_BEFORE_BAR_END = 2        # s antes de que se vaya la barra donde puede caer el golpe
SUMMARY_PLAY_MAX = 5             # resumen: jugadas de 3 a 5 s
FIGHT_ZONE_SHARE = 0.5           # resumen: es pelea la zona que puntúa como la mitad mejor de todas
ENCOUNTER_JOIN = 10              # s: zonas de pelea más cerca que esto son la misma pelea
ENCOUNTER_EXTRA = 45             # s: una jugada más por cada tanto de pelea seguida
SUMMARY_CINE_CUTS = (4, 3)       # s del mejor momento de una cinemática y del segundo
SUMMARY_TALK_CUT = 3             # s de una conversación (lo más aburrido: lo más corto)…
SCENE_CUT_MAX = 6                # …pero se alarga hasta que acaba la frase, como mucho esto
QUIET_DB = 4                     # un segundo es pausa si suena esto menos que lo normal de la escena
DARK_LEVEL = 0.08                # brillo por debajo: pantalla (casi) negra, un fundido; no se usa
QUIET_LOOK_BACK = 2              # s hacia atrás para empezar en una pausa (no a mitad de frase)
EDGE = 20                        # s del principio y del final del vídeo (título, menú) que no se usan
MIN_SCORE = 0.5                  # «pico»: al menos esto por encima de lo normal


def hit_seconds(scores: Sequence[float], allowed: Sequence[Range], count: int, gap: int,
                cut: int = LONG_CUT) -> List[int]:
    """Los `count` mejores picos dentro de `allowed` (con sitio para su corte entero), separados
    `gap` s como poco. Pico = el segundo más alto de su entorno (±1 s). En orden de vídeo."""
    n = len(scores)
    candidates = []
    for start, end in allowed:
        for t in range(max(start + CUT_BEFORE, 1), min(end - (cut - CUT_BEFORE), n - 1) + 1):
            if t >= n:
                break
            value = scores[t]
            if value >= MIN_SCORE and value >= scores[t - 1] and (t + 1 >= n or value >= scores[t + 1]):
                candidates.append(t)
    chosen: List[int] = []
    for t in sorted(candidates, key=lambda s: (-scores[s], s)):
        if len(chosen) >= count:
            break
        if all(abs(t - c) >= gap for c in chosen):
            chosen.append(t)
    return sorted(chosen)


def cuts_around(seconds: Sequence[int], scores: Sequence[float], kind: str, max_cut: int = LONG_CUT,
                title: str = "") -> List[MontagePiece]:
    """Un corte por golpe: los mejores largos y el resto cortos (cambia el ritmo)."""
    if not seconds:
        return []
    ranked = sorted(seconds, key=lambda t: -scores[t])
    long_ones = set(ranked[:max(1, round(len(ranked) * LONG_SHARE))])
    pieces = []
    for t in seconds:
        length = min(max_cut, LONG_CUT if t in long_ones else SHORT_CUT)
        start = t - CUT_BEFORE
        pieces.append(MontagePiece(start, start + length, kind, round(scores[t], 1), title=title, peak=t))
    return pieces


def play_around(scores: Sequence[float], hit: int, limit: Range, longest: int = PLAY_MAX) -> Range:
    """La jugada del golpe `hit`: desde 1 s antes del primer golpe de su racha hasta 1 s después
    del último (golpes a ≤ `PLAY_REACH` s con al menos `PLAY_SHARE` de su fuerza), entre
    `PLAY_MIN` y `longest` s y dentro de `limit`."""
    low, high = limit
    strong = max(MIN_SCORE, scores[hit] * PLAY_SHARE)
    racha = [t for t in range(max(low, hit - PLAY_REACH), min(high, hit + PLAY_REACH + 1))
             if t < len(scores) and scores[t] >= strong]
    start, end = min(racha) - CUT_BEFORE, max(racha) + 1 + PLAY_AFTER
    if end - start > longest:                      # demasiado larga: la parte del mejor golpe
        start = max(start, min(hit - CUT_BEFORE, end - longest))
        end = start + longest
    missing = PLAY_MIN - (end - start)
    if missing > 0:                                # muy corta: un poco más por los dos lados
        start, end = start - missing // 2, end + missing - missing // 2
    shift = max(0, low - start) - max(0, end - high)
    start, end = start + shift, end + shift
    return max(low, start), min(high, end)


def fight_cuts(scores: Sequence[float], zones: Sequence[Tuple[int, int, float]], blocked: Sequence[Range],
               target_seconds: int, longest: int = PLAY_MAX) -> List[MontagePiece]:
    """Peleas: la mejor jugada de cada una de las mejores **zonas de pelea** (`zones`: tramos
    (inicio, fin, puntuación) que la puntuación de acción de los Shorts da por pelea: suena
    fuerte, la imagen se mueve sin parar, sin menús ni cortes de cine). Buscar picos por todo
    el vídeo no vale: un menú con sonidos o una escena también tienen picos.
    Nunca toca `blocked` (jefes, escenas, Shorts hechos, menús). En orden de vídeo."""
    plays: List[MontagePiece] = []
    total = 0
    for start, end, _score in sorted(zones, key=lambda z: (-z[2], z[0])):
        if total >= target_seconds:
            break
        if start < EDGE or end > len(scores) - EDGE or _touches((start, end), blocked):
            continue
        best = hit_seconds(scores, [(start, end)], 1, 1)
        if not best:
            continue
        play = play_around(scores, best[0], (start, end), longest)
        if any(play[0] < p.end + FIGHT_GAP and p.start < play[1] + FIGHT_GAP for p in plays):
            continue
        plays.append(MontagePiece(play[0], play[1], "accion", round(scores[best[0]], 1), peak=best[0]))
        total += play[1] - play[0]
    return sorted(plays, key=lambda p: p.start)


def intro_shots(scores: Sequence[float], scenes: Sequence[Tuple[int, int, str]],
                count: int = INTRO_SHOTS) -> List[MontagePiece]:
    """Planos de cine para abrir el montaje de peleas: el momento más intenso de las `count`
    cinemáticas más intensas (no conversaciones), en orden de vídeo, `INTRO_SHOT` s cada uno."""
    shots = []
    for start, end, kind in scenes:
        if kind != "cine":
            continue
        best = hit_seconds(scores, [(start, end)], 1, 1, cut=INTRO_SHOT)
        if best:
            shots.append(best[0])
    shots = sorted(sorted(shots, key=lambda t: -scores[t])[:count])
    return [MontagePiece(t - CUT_BEFORE, t - CUT_BEFORE + INTRO_SHOT, "cine", round(scores[t], 1), peak=t)
            for t in shots]


def _touches(span: Range, ranges: Sequence[Range]) -> bool:
    return any(span[0] < end and start < span[1] for start, end in ranges)


def story_cuts(scores: Sequence[float], scenes: Sequence[Tuple[int, int, str]],
               max_cut: int = LONG_CUT) -> List[MontagePiece]:
    """Historia: los momentos más intensos de cada escena (al menos uno por escena)."""
    pieces: List[MontagePiece] = []
    for start, end, kind in sorted(scenes):
        if end - start < STORY_MIN_SCENE:
            continue
        wanted = STORY_HITS if end - start >= STORY_LONG_SCENE else 1
        hits = hit_seconds(scores, [(start, end)], wanted, STORY_GAP)
        if not hits:                       # escena sin picos: su mitad, que algo se verá
            hits = [min(end - LONG_CUT + CUT_BEFORE, (start + end) // 2)]
        pieces.extend(cuts_around(hits, scores, kind, max_cut))
    return pieces


@dataclass(frozen=True)
class BossFight:
    """Un combate contra un jefe como lo ven los Shorts de jefe (`shorts.planning.boss`): sus
    trozos de pelea de verdad (barra a la vista y la imagen moviéndose: sin menús ni
    conversaciones) y dónde acaba el golpe de gracia."""
    runs: Tuple[Range, ...]
    finish_end: int

    @property
    def span(self) -> Range:
        return (self.runs[0][0] if self.runs else self.finish_end, self.finish_end)


def boss_plays(scores: Sequence[float], loudness: Sequence[float], fight: BossFight,
               longest: int = PLAY_MAX, dark: Sequence[bool] = ()) -> List[MontagePiece]:
    """Un jefe en dos jugadas: la mejor de sus trozos de pelea y el golpe de gracia, que acaba
    donde acaba el del Short de ese jefe (siempre la última). Una sola si no cabe la otra."""
    if not fight.runs:
        return []
    last_start, bar_end = fight.runs[-1]
    end = fight.finish_end
    while end > bar_end and _is(dark, end - 1):    # el Short acaba tras oscurecerse: aquí, sin el negro
        end -= 1
    start = max(last_start, end - (longest + FINISH_EXTRA))
    if end - start < PLAY_MIN:
        start = max(0, end - PLAY_MIN)
    blow = loudest(loudness, max(start, bar_end - FINISH_BEFORE_BAR_END), end)
    pieces = [MontagePiece(start, end, "jefe", round(scores[blow], 1) if 0 <= blow < len(scores) else 0.0,
                           peak=blow)]
    room = [(a, min(b, start - FIGHT_GAP)) for a, b in fight.runs if min(b, start - FIGHT_GAP) > a]
    best = hit_seconds(scores, room, 1, 1)
    if best:
        run = next(r for r in room if r[0] <= best[0] < r[1])
        play = play_around(scores, best[0], run, longest)
        pieces.insert(0, MontagePiece(play[0], play[1], "jefe", round(scores[best[0]], 1), peak=best[0]))
    return pieces


def _is(flags: Sequence[bool], second: int) -> bool:
    return 0 <= second < len(flags) and bool(flags[second])


def loudest(loudness: Sequence[float], start: int, end: int) -> int:
    """El segundo más fuerte del tramo (-1 si no hay datos)."""
    window = range(max(0, start), min(end, len(loudness)))
    return max(window, key=lambda t: loudness[t]) if window else -1


def fight_encounters(zones: Sequence[Tuple[int, int, float]], blocked: Sequence[Range]) -> List[Range]:
    """Las peleas del vídeo: las zonas de pelea de la mitad mejor (por puntuación), fuera de
    `blocked`, unidas cuando están a menos de `ENCOUNTER_JOIN` s. En orden de vídeo."""
    if not zones:
        return []
    ranked = sorted(z[2] for z in zones)
    threshold = ranked[min(len(ranked) - 1, int(len(ranked) * FIGHT_ZONE_SHARE))]
    encounters: List[List[int]] = []
    for start, end in sorted((s, e) for s, e, v in zones if v >= threshold and not _touches((s, e), blocked)):
        if encounters and start <= encounters[-1][1] + ENCOUNTER_JOIN:
            encounters[-1][1] = max(encounters[-1][1], end)
        else:
            encounters.append([start, end])
    return [(s, e) for s, e in encounters]


def encounter_plays(scores: Sequence[float], encounters: Sequence[Range],
                    longest: int = SUMMARY_PLAY_MAX) -> List[MontagePiece]:
    """Las mejores jugadas de cada pelea: una, y otra por cada `ENCOUNTER_EXTRA` s que dure."""
    plays: List[MontagePiece] = []
    for start, end in encounters:
        if start < EDGE or end > len(scores) - EDGE:
            continue
        count = 1 + (end - start) // ENCOUNTER_EXTRA
        for hit in hit_seconds(scores, [(start, end)], count, FIGHT_GAP + longest):
            play = play_around(scores, hit, (start, end), longest)
            plays.append(MontagePiece(play[0], play[1], "accion", round(scores[hit], 1), peak=hit))
    return plays


def summary_story(scores: Sequence[float], loudness: Sequence[float],
                  scenes: Sequence[Tuple[int, int, str]], dark: Sequence[bool] = ()) -> List[MontagePiece]:
    """Las escenas en el resumen: de una cinemática, su mejor momento (4 s) y, si es larga, otro
    (3 s); de una conversación, un momento (3 s). Cada corte empieza y acaba en una pausa de
    la voz (Rezi: «el clip se corta mientras están terminando la frase»), hasta 6 s."""
    pieces: List[MontagePiece] = []
    for start, end, kind in sorted(scenes):
        if end - start < STORY_MIN_SCENE:
            continue
        lengths = (SUMMARY_TALK_CUT,) if kind == "dialogo" else \
            SUMMARY_CINE_CUTS[:STORY_HITS if end - start >= STORY_LONG_SCENE else 1]
        hits = hit_seconds(scores, [(start, end)], len(lengths), STORY_GAP, cut=max(lengths))
        if not hits:                               # escena sin picos: su mitad
            hits = [max(start + CUT_BEFORE, min(end - max(lengths) + CUT_BEFORE, (start + end) // 2))]
        for t, length in zip(sorted(hits, key=lambda s: -scores[s]), lengths):
            a, b = speech_cut(loudness, (start, end), t - CUT_BEFORE, t - CUT_BEFORE + length, dark=dark)
            pieces.append(MontagePiece(a, b, kind, round(scores[t], 1), peak=t))
    pieces.sort(key=lambda p: p.start)
    return [p for k, p in enumerate(pieces) if not any(_touches((p.start, p.end), [(q.start, q.end)])
                                                       for q in pieces[:k])]


def speech_cut(loudness: Sequence[float], scene: Range, start: int, end: int,
               longest: int = SCENE_CUT_MAX, dark: Sequence[bool] = ()) -> Range:
    """El corte [start, end) movido para no partir una frase: empieza en la pausa anterior
    (hasta `QUIET_LOOK_BACK` s antes) y acaba tras la siguiente pausa (sin pasar de `longest`
    s ni salirse de la escena). Pausa = un segundo `QUIET_DB` dB por debajo de lo normal de
    la escena. Sin pausas cerca, se queda como estaba. Nunca se alarga hacia segundos negros
    (`dark`): en las escenas, las pausas suelen ser fundidos a negro."""
    low, high = scene
    values = sorted(loudness[max(0, low):min(high, len(loudness))])
    if not values:
        return start, end
    quiet = values[len(values) // 2] - QUIET_DB
    is_quiet = lambda s: 0 <= s < len(loudness) and loudness[s] <= quiet and not _is(dark, s)
    new_start = next((s for s in range(start, max(low, start - QUIET_LOOK_BACK) - 1, -1) if is_quiet(s)), start)
    new_start = max(low, new_start)
    limit = min(high, new_start + longest)
    new_end = next((s + 1 for s in range(max(end - 1, new_start + 1), limit) if is_quiet(s)), None)
    if new_end is None:
        new_end = min(limit, max(end, new_start + (end - start)))
    for s in range(max(end, new_start + 1), new_end):  # lo añadido, solo hasta el primer negro
        if _is(dark, s):
            new_end = s
            break
    return new_start, new_end


def summary_cuts(scores: Sequence[float], loudness: Sequence[float], zones: Sequence[Tuple[int, int, float]],
                 bosses: Sequence[BossFight], boss_spans: Sequence[Range], scenes: Sequence[Tuple[int, int, str]],
                 blocked: Sequence[Range], longest: int = SUMMARY_PLAY_MAX,
                 dark: Sequence[bool] = ()) -> List[MontagePiece]:
    """El vídeo entero a cortes, en orden: escenas, jefes y peleas. Dura lo que salga.
    `bosses`: los combates de jefe como los ven sus Shorts; `boss_spans`: los combates enteros
    (con sus menús e intentos), que no cuentan como peleas normales. `blocked`: menús y cargas."""
    longest = min(longest, SUMMARY_PLAY_MAX)
    not_fights = [*boss_spans, *((s[0], s[1]) for s in scenes), *blocked]
    chosen: List[MontagePiece] = []
    # Por importancia: un jefe manda sobre una escena que cae dentro de su combate (nada se repite).
    for piece in (*[p for fight in bosses for p in boss_plays(scores, loudness, fight, longest, dark)],
                  *summary_story(scores, loudness, scenes, dark),
                  *encounter_plays(scores, fight_encounters(zones, not_fights), longest)):
        if not _touches((piece.start, piece.end), [(p.start, p.end) for p in chosen]):
            chosen.append(piece)
    return sorted((trim_dark(p, dark) for p in chosen), key=lambda p: p.start)


def trim_dark(piece: MontagePiece, dark: Sequence[bool], shortest: int = 2) -> MontagePiece:
    """Sin segundos negros al principio ni al final (fundidos, cargas): en un montaje a cortes
    un negro parece un fallo. Nunca lo deja en menos de `shortest` s."""
    start, end = piece.start, piece.end
    while end - start > shortest and _is(dark, end - 1):
        end -= 1
    while end - start > shortest and _is(dark, start):
        start += 1
    return replace(piece, start=start, end=end) if (start, end) != (piece.start, piece.end) else piece


# --- Resumen con guion (Rezi, 19 dic) ------------------------------------------------------
# «Que las misiones delimiten los actos»: los capítulos (misión, zona o jefe) parten el vídeo
# en actos y cada acto se cuenta entero antes de pasar al siguiente, siempre en orden:
# su cinemática (unos 7 s, sin partir frases), después sus mejores momentos y, si hay jefe,
# el combate. Sin cortes de 2 s «que no se entiende nada»: de 5 a 7 s.
INTRO_SEARCH = EDGE * 3        # s del principio donde buscar la presentación
INTRO_CUT = 8                  # s de la presentación (el principio del vídeo)
ACT_SCENE_CUT = 7              # s de la cinemática que abre un acto
ACT_SCENE_MAX = 9              # …hasta acabar la frase
SCRIPT_PLAY_MIN, SCRIPT_PLAY_MAX = 5, 7
ACT_SECONDS_PER_PLAY = 75      # un momento por cada tanto de acto…
KILLS_SECONDS_PER_PLAY = 180   # …o por este si el juego anuncia tus bajas: esas ya son lo bueno
ACT_MAX_PLAYS = 10             # …y como mucho estos
SCRIPT_GAP = 15                # s entre dos momentos del mismo acto


def scripted_summary(scores: Sequence[float], loudness: Sequence[float], zones: Sequence[Tuple[int, int, float]],
                     bosses: Sequence[BossFight], boss_spans: Sequence[Range], scenes: Sequence[Tuple[int, int, str]],
                     blocked: Sequence[Range], chapters: Sequence[int], dark: Sequence[bool] = (),
                     featured: Sequence[Range] = (), fights: Sequence[Range] = (),
                     notices: Sequence[int] = (), kills: Sequence[int] = ()) -> List[MontagePiece]:
    """El resumen por actos. `chapters`: dónde empieza cada capítulo (segundos). Todo en orden
    de vídeo; cada acto: su escena de apertura, sus mejores momentos y sus jefes.
    `featured`: los Shorts de acción (y pines) del vídeo: entran enteros, siempre, en
    su minuto (Rezi, 19 dic: «te has dejado los mejores momentos que están en Shorts»).
    `fights`: las peleas (por el sonido): todas salen, con una jugada o más si son largas.
    `notices`: avisos de misión (aceptada, actualizada, terminada): todos salen unos segundos;
    el que abre un capítulo abre su acto (Rezi, 20 dic: «¿están todas las peleas y todos los
    momentos de adquirir/actualizar/terminar las misiones?»).
    `kills`: tus bajas (si el juego las anuncia): todas salen, desde unos segundos antes."""
    total = len(scores)
    # Cada cinemática abre un acto aunque su capítulo no se haya separado (una misión sin título
    # leído, gta3 9 a 1:25:03); las conversaciones no.
    openings = [s[0] for s in scenes if s[2] != "dialogo" and s[1] - s[0] >= STORY_MIN_SCENE]
    marks = sorted(c for c in chapters if 0 < c < total)
    marks += [o for o in openings if all(abs(o - m) > ENCOUNTER_JOIN for m in marks)]
    starts = sorted({0, *marks})
    acts = list(zip(starts, starts[1:] + [total]))
    not_plays = [*boss_spans, *((s[0], s[1]) for s in scenes), *blocked]
    pieces: List[MontagePiece] = list(_intro(loudness, scenes, blocked, dark, total))
    for low, high in acts:
        act: List[MontagePiece] = []
        opening = next((s for s in sorted(scenes) if low - ENCOUNTER_JOIN <= s[0] < high and s[1] - s[0] >= STORY_MIN_SCENE), None)
        if opening is not None:
            act.append(_scene_cut(scores, loudness, opening, dark))
        shorts = [_short_moment(scores, span) for span in featured if low <= span[0] < high]
        shorts = [p for p in shorts if p is not None and not _touches((p.start, p.end), [(q.start, q.end) for q in act])]
        act.extend(shorts)
        for fight in bosses:          # el combate, con lo que no esté ya en su Short
            if low <= fight.span[0] < high:
                act.extend(p for p in boss_plays(scores, loudness, fight, SCRIPT_PLAY_MAX, dark)
                           if not _touches((p.start, p.end), [(q.start, q.end) for q in shorts]))
        brawls = _kill_plays(scores, [k for k in kills if low <= k < high], [(q.start, q.end) for q in act], blocked,
                             fights)
        act.extend(brawls)
        brawls += _fight_plays(scores, [f for f in fights if low <= f[0] < high],
                              [(q.start, q.end) for q in act if q.kind != "cine"], not_plays)
        act.extend(p for p in brawls if p not in act)
        taken = [*not_plays, *((p.start - SCRIPT_GAP, p.end + SCRIPT_GAP) for p in (*shorts, *brawls))]
        room = [part for a, b, _ in zones if low <= a and b <= high
                for part in subtract([(a, b)], taken) if part[1] - part[0] >= SCRIPT_PLAY_MIN]
        count = max(0, min(ACT_MAX_PLAYS, max(1, (high - low) // (KILLS_SECONDS_PER_PLAY if kills else ACT_SECONDS_PER_PLAY))) - len(shorts) - len(brawls))
        for hit in hit_seconds(scores, room, count, SCRIPT_GAP, cut=SCRIPT_PLAY_MIN):
            run = next(r for r in room if r[0] <= hit < r[1])
            a, b = play_around(scores, hit, run, SCRIPT_PLAY_MAX)
            if b - a < SCRIPT_PLAY_MIN:
                a, b = max(low, hit - CUT_BEFORE), min(high, hit - CUT_BEFORE + SCRIPT_PLAY_MIN)
            act.append(MontagePiece(a, b, "accion", round(scores[hit], 1), peak=hit))
        kept: List[MontagePiece] = []
        for piece in sorted(act, key=lambda p: p.start):
            piece = trim_dark(piece, dark, SCRIPT_PLAY_MIN)
            if piece.end - piece.start >= SCRIPT_PLAY_MIN - 1 and \
                    not _touches((piece.start, piece.end), [(p.start, p.end) for p in (*pieces, *kept)]):
                kept.append(piece)
        pieces.extend(_with_notices(kept, [n for n in notices if low <= n < high], pieces, scores, total))
    return sorted(pieces, key=lambda p: p.start)


NOTICE_BEFORE = 1             # s antes del aviso (que se vea aparecer)
NOTICE_SECONDS = 5            # s del aviso en pantalla en el resumen (se lee el nombre de la misión)
FIGHT_PLAY_EVERY = 60         # s de pelea por jugada: una pelea larga sale con varias
FIGHT_MAX_PLAYS = 4


KILL_BEFORE, KILL_AFTER = 5, 2   # s de cada baja en el resumen
KILL_JOIN = 8                    # s: bajas más cerca que esto van en el mismo trozo
KILL_PIECE_MAX = 20
KILL_FIGHT_BEFORE = 18           # s antes de la baja en un juego de tiroteos: lo que se ve en un Short


def _kill_plays(scores: Sequence[float], kills: Sequence[int], shown: Sequence[Range],
                blocked: Sequence[Range], fights: Sequence[Range] = ()) -> List[MontagePiece]:
    """Un trozo por baja que no sale ya; las seguidas, juntas. En un juego de tiroteos (`fights`)
    con lo de antes como en un Short (`KILL_FIGHT_BEFORE` s, sin lo que esté en `blocked`): en
    Apex ya no hay un Short por baja que lo enseñe (Rezi, 22 dic: el resumen con los Shorts dentro
    le gustó)."""
    groups: List[List[int]] = []
    for kill in sorted(k for k in kills if not _touches((k, k + 1), [*shown, *blocked])):
        if groups and kill - groups[-1][-1] <= KILL_JOIN and kill - groups[-1][0] <= KILL_PIECE_MAX - KILL_BEFORE:
            groups[-1].append(kill)
        else:
            groups.append([kill])
    plays = []
    for group in groups:
        start, end = max(0, group[0] - KILL_BEFORE), min(len(scores), group[-1] + 1 + KILL_AFTER)
        if fights:
            start = max(0, group[0] - KILL_FIGHT_BEFORE)
            for a, b in blocked:                # sin el inventario, el mapa o un menú de antes
                if a < group[0] and b > start:
                    start = max(start, min(b, group[0] - KILL_BEFORE))
        for a, b in shown:                     # sin repetir lo que ya sale en un Short
            if a < end and start < b:
                start, end = (b, end) if b <= group[0] else (start, a)
        if end - start >= SCRIPT_PLAY_MIN:
            plays.append(MontagePiece(start, end, "accion", round(max(0.0, scores[group[-1]]), 1), peak=group[-1]))
    return plays


def _fight_plays(scores: Sequence[float], fights: Sequence[Range], shown: Sequence[Range],
                 blocked: Sequence[Range]) -> List[MontagePiece]:
    """Las jugadas de cada pelea que no sale ya (en un Short o en un combate de jefe): la mejor,
    y una más por cada `FIGHT_PLAY_EVERY` s de pelea."""
    plays: List[MontagePiece] = []
    for start, end in fights:
        seen = sum(min(b, end) - max(a, start) for a, b in shown if a < end and start < b)
        wanted = min(FIGHT_MAX_PLAYS, 1 + (end - start) // FIGHT_PLAY_EVERY) - seen // SCRIPT_PLAY_MAX
        room = [part for part in subtract([(start, end)], [*shown, *blocked]) if part[1] - part[0] >= SCRIPT_PLAY_MIN]
        if wanted <= 0 or not room:
            continue
        hits = hit_seconds(scores, room, wanted, SCRIPT_GAP, cut=SCRIPT_PLAY_MIN)
        if not hits:                    # sin picos (pelea bajita): su segundo más fuerte
            widest = max(room, key=lambda r: r[1] - r[0])
            hits = [max(range(*widest), key=lambda s: scores[s] if s < len(scores) else 0.0)]
        for hit in hits:
            run = next(r for r in room if r[0] <= hit < r[1])
            a, b = play_around(scores, hit, run, SCRIPT_PLAY_MAX) if hit < len(scores) and scores[hit] >= MIN_SCORE \
                else (hit, hit)
            if b - a < SCRIPT_PLAY_MIN:
                a = max(run[0], min(hit - CUT_BEFORE, run[1] - SCRIPT_PLAY_MIN))
                b = min(run[1], a + SCRIPT_PLAY_MIN)
            plays.append(MontagePiece(a, b, "accion", round(max(0.0, scores[hit]) if hit < len(scores) else 0.0, 1),
                                      peak=hit))
    return plays


def _with_notices(act: List[MontagePiece], notices: Sequence[int], before: Sequence[MontagePiece],
                  scores: Sequence[float], total: int) -> List[MontagePiece]:
    """Cada aviso de misión, unos segundos en pantalla. Si cae dentro o al lado de un trozo del
    acto, ese trozo se alarga para que se vea entero; si no, va como trozo propio."""
    result = list(act)
    for notice in sorted(notices):
        a, b = max(0, notice - NOTICE_BEFORE), min(total, notice + NOTICE_SECONDS)
        if b <= a or any(p.start <= a and b <= p.end for p in (*result, *before)):
            continue
        a = max([a, *(p.end for p in before if p.start <= notice)])   # sin pisar el acto de antes
        near = [i for i, p in enumerate(result) if p.start <= b and a <= p.end]
        if near:
            i = near[0]
            p = result[i]
            # el aviso es lo que no se puede perder del trozo (al quitar negros al montar)
            result[i] = replace(p, start=min(p.start, a), end=max(p.end, b), peak=notice)
            continue
        if b - a >= 2:
            peak = notice if notice < len(scores) else a
            result.append(MontagePiece(a, b, "aviso", round(max(0.0, scores[peak]), 1) if peak < len(scores) else 0.0,
                                       peak=peak))
    result.sort(key=lambda p: p.start)
    merged: List[MontagePiece] = []
    for p in result:                      # al alargar, dos trozos pueden tocarse: uno solo
        if merged and p.start <= merged[-1].end:
            merged[-1] = replace(merged[-1], end=max(merged[-1].end, p.end))
        else:
            merged.append(p)
    return merged


SUMMARY_SHORT_MAX = 30        # s de cada Short en el resumen (casi siempre, el Short entero)


def _short_moment(scores: Sequence[float], span: Range) -> Optional[MontagePiece]:
    """Un Short en el resumen. Rezi (19 dic): «el resumen es un conjunto de mejores momentos (los
    Shorts realmente) ordenados cronológicamente, rellenados con más momentos»: entra entero
    (hasta `SUMMARY_SHORT_MAX` s, centrado en su jugada más fuerte)."""
    start, end = span
    if end - start >= SCRIPT_PLAY_MIN:
        hits = hit_seconds(scores, [span], 1, 1, cut=SCRIPT_PLAY_MIN)
        peak = hits[0] if hits else (start + end) // 2
        a = max(start, min(peak - SUMMARY_SHORT_MAX // 2, end - SUMMARY_SHORT_MAX))
        b = min(end, a + SUMMARY_SHORT_MAX)
        return MontagePiece(a, b, "short", round(max(0.0, scores[peak]), 1) if peak < len(scores) else 0.0, peak=peak)
    return _best_play(scores, span)


def _best_play(scores: Sequence[float], span: Range) -> Optional[MontagePiece]:
    """La jugada más fuerte de un tramo (5-7 s)."""
    start, end = span
    hits = hit_seconds(scores, [span], 1, 1, cut=SCRIPT_PLAY_MIN)
    if not hits:
        return None if end - start < SCRIPT_PLAY_MIN else \
            MontagePiece((start + end) // 2 - 3, (start + end) // 2 + 3, "accion", 0.0)
    a, b = play_around(scores, hits[0], span, SCRIPT_PLAY_MAX)
    if b - a < SCRIPT_PLAY_MIN:
        a, b = max(start, hits[0] - 2), min(end, hits[0] - 2 + SCRIPT_PLAY_MIN + 1)
    return MontagePiece(a, b, "accion", round(max(0.0, scores[hits[0]]), 1), peak=hits[0])


def _intro(loudness: Sequence[float], scenes: Sequence[Tuple[int, int, str]], blocked: Sequence[Range],
           dark: Sequence[bool], total: int) -> List[MontagePiece]:
    """La presentación: los primeros segundos con imagen (sin negro ni menús), acabando en una
    pausa de la voz. Nada si el vídeo empieza con una cinemática (ya abre el primer acto)."""
    first = next((s for s in range(min(total, INTRO_SEARCH)) if not _is(dark, s)
                  and not _touches((s, s + 1), blocked)), None)
    if first is None or any(a <= first + INTRO_CUT and first < b for a, b, _ in scenes):
        return []
    a, b = speech_cut(loudness, (first, min(total, first + 30)), first, first + INTRO_CUT, INTRO_CUT + 3, dark)
    return [MontagePiece(max(first, a), b, "intro", 0.0)] if b - a >= SCRIPT_PLAY_MIN else []


def _scene_cut(scores: Sequence[float], loudness: Sequence[float], scene: Tuple[int, int, str],
               dark: Sequence[bool]) -> MontagePiece:
    """El arranque de la escena que abre un acto (ahí suele estar el título de la misión), unos
    7 s acabando en una pausa: se entiende de qué va lo que viene."""
    start, end, kind = scene
    first = next((s for s in range(start, end) if not _is(dark, s)), start)
    a, b = speech_cut(loudness, (start, end), first, min(end, first + ACT_SCENE_CUT), ACT_SCENE_MAX, dark)
    peak = max(range(a, b), key=lambda s: scores[s] if s < len(scores) else 0.0) if b > a else a
    value = scores[peak] if peak < len(scores) else 0.0
    return MontagePiece(a, b, kind, round(max(0.0, value), 1), peak=peak)   # el CLI no admite negativos


REACTION_BONUS = 6.0           # dB que suma una exclamación tuya a los segundos de antes
REACTION_BEFORE = 3            # s antes de la exclamación (primero pasa, luego lo celebras)


def with_reactions(scores: Sequence[float], exclaimed: Sequence[bool]) -> List[float]:
    """Las puntuaciones con tus exclamaciones sumadas. Rezi (19 dic): el relleno del resumen
    eran tramos de ir conduciendo; lo que comentas («ostras», «backflip») es lo que destaca."""
    result = list(scores)
    for t, said in enumerate(exclaimed):
        if said:
            for s in range(max(0, t - REACTION_BEFORE), min(len(result), t + 1)):
                result[s] += REACTION_BONUS
    return result


OUTRO_DEFAULT = 10           # s de despedida si no se sabe dónde empieza (Rezi, 20 dic: «¿los últimos 10 s?»)
OUTRO_MIN, OUTRO_MAX = 8, 30
OUTRO_SEARCH = 90            # s del final donde buscar la despedida
OUTRO_PAUSE = 1.0            # s sin hablar antes de la frase de despedida
FAREWELL_WORDS = ("nos vemos", "hasta la proxima", "hasta luego", "hasta otra", "dejar aqui", "lo dejamos",
                  "siguiente episodio", "proximo episodio", "el siguiente", "adios", "chao", "un saludo",
                  "see you", "bye")


def outro_piece(words: Sequence[Tuple[float, str]], total: int, blocked: Sequence[Range] = (),
                dark: Sequence[bool] = (), by_matches: bool = False) -> List[MontagePiece]:
    """La despedida: desde el principio de la frase en la que te despides («pues gente, vamos a
    dejar aquí el episodio y nos vemos en el siguiente») hasta el final del vídeo (sin el negro
    del final). Sin transcripción o sin despedida reconocible, los últimos 10 s. En un juego por
    partidas (`by_matches`), sin transcripción y acabando sin jugar (`blocked`: Apex 75, la tabla
    del puesto y mirar a otro), ninguna: no hay de qué despedirse y la última partida ya sale."""
    end = total
    while end > 0 and (_is(dark, end - 1) or _touches((end - 1, end), blocked)):
        end -= 1
    if by_matches and not words and any(_touches((t, t + 1), blocked) for t in range(end, total)):
        return []
    if end < OUTRO_MIN:
        return []
    tail = [(t, _plain(text)) for t, text in words if t >= end - OUTRO_SEARCH and t < end]
    start = end - OUTRO_DEFAULT
    for k in range(len(tail)):
        phrase = " ".join(text for _, text in tail[k:k + 4])
        if any(phrase.startswith(w) for w in FAREWELL_WORDS):
            begin = k              # atrás hasta la pausa de antes: el principio de la frase
            while begin > 0 and tail[begin][0] - tail[begin - 1][0] < OUTRO_PAUSE:
                begin -= 1
            start = int(tail[begin][0])
            break
    start = max(end - OUTRO_MAX, min(start, end - OUTRO_MIN))
    return [MontagePiece(start, end, "outro", 0.0)]


def with_outro(pieces: List[MontagePiece], outro: List[MontagePiece]) -> List[MontagePiece]:
    """El resumen acaba con la despedida: lo que la pise se queda fuera (o se recorta)."""
    if not outro:
        return pieces
    cut = outro[0].start
    kept = [p if p.end <= cut else replace(p, end=cut) for p in pieces if p.start < cut - SCRIPT_PLAY_MIN + 1]
    return [p for p in kept if p.end - p.start >= 3] + outro


WORD_REACH = 2          # s que se puede mover un borde para no partir una palabra
WORD_PIECE_MIN = 2      # un trozo no se queda más corto que esto al moverlo


def snap_to_words(pieces: Sequence[MontagePiece], words: Sequence[Tuple[float, float]], total: int,
                  blocked: Sequence[Range] = ()) -> List[MontagePiece]:
    """Bordes del resumen fuera de las palabras que dices (vídeo comentado): un trozo no empieza
    ni acaba a media palabra. Cada borde que cae dentro de una se mueve al hueco entre palabras
    más cercano, hasta `WORD_REACH` s, antes hacia fuera (no se pierde nada del trozo); nunca
    encima de otro trozo, de un menú o pantalla muerta (`blocked`) ni fuera del vídeo. Si no hay
    hueco tan cerca, se queda. (gta3 9, 22 dic: 27 de 96 bordes partían una palabra.)"""
    if not words:
        return list(pieces)
    result = list(pieces)
    for i, piece in enumerate(result):
        near = [(a, b) for a, b in words if b > piece.start - WORD_REACH and a < piece.end + WORD_REACH]
        inside = lambda t: any(a < t < b for a, b in near)
        others = [(p.start, p.end) for j, p in enumerate(result) if j != i]

        def allowed(start: int, end: int) -> bool:
            span = (start, end)
            return (0 <= start and end <= total and end - start >= WORD_PIECE_MIN
                    and not any(_overlap(span, other) for other in others)
                    and not any(_overlap(span, b) and not _overlap((piece.start, piece.end), b) for b in blocked))

        start, end = piece.start, piece.end
        if inside(start):
            start = next((t for t in _nearest(start, -1) if not inside(t) and allowed(t, end)), start)
        if inside(end):
            end = next((t for t in _nearest(end, +1) if not inside(t) and allowed(start, t)), end)
        if (start, end) != (piece.start, piece.end):
            result[i] = replace(piece, start=start, end=end)
    return result


def _nearest(edge: int, outward: int) -> List[int]:
    """Segundos a probar para mover un borde: de más cerca a más lejos, primero hacia fuera."""
    return [edge + sign * step for step in range(1, WORD_REACH + 1) for sign in (outward, -outward)]


def _overlap(a: Range, b: Range) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if c.isalnum() or c == " ").strip()

