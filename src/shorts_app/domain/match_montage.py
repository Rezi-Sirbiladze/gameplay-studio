"""Los montajes de un juego por partidas: cada trozo es una pelea entera, no unos segundos fijos.

Lógica pura. Los momentos salen de lo que anuncia el propio juego (tus bajas, las ayudas, cuándo te
tumban y cómo acaba cada partida) y los bordes, de los disparos: se entra tras la pausa más larga
de antes y se sale cuando dejan de sonar. Rezi (23 dic, Apex 76), con 6 s antes y 1 después: «corta
una baja», «se corta el fight», «empieza en medio» y «corta cuando me matan».
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import List, Sequence, Tuple

from .montage import MontagePiece

Range = Tuple[int, int]
KILL_KIND, FIGHT_KIND, FALL_KIND, WIN_KIND = "baja", "accion", "fallo", "victoria"
_WEIGHT = {KILL_KIND: 0, FIGHT_KIND: 0, FALL_KIND: 1, WIN_KIND: 2}   # al unir dos trozos manda el mayor

FIRE = 2                 # golpes secos en un segundo para que suene a tiroteo (`DetectionSettings.shot_second`)
BEFORE, AFTER = 20, 14   # s que puede alargarse un trozo antes y después de su momento
MIN_BEFORE, MIN_AFTER = 4, 2
PLAIN_BEFORE = 6         # s antes si no hay ninguna pausa que diga dónde empieza
LOOSE = 2                # s: un golpe suelto tan seguido del último disparo es otro disparo (una escopeta no
                         # hace ráfagas; Apex 77, 3:39 del resumen). Más lejos puede ser un paso
PAUSE = 4                # s sin disparos: la pelea ha terminado
RESUME = 7               # s: y si en este rato vuelves a gastar balas, no había terminado
LEAD_IN = 2              # s de la pausa que se ven antes del primer disparo
TAIL = 2                 # s tras el último
JOIN = 4                 # s: dos trozos más cerca que esto son uno
BRIDGE = 16              # s: y hasta aquí, si entre los dos no dejas de disparar (Apex 77, 7:34 del resumen)
LONG_STOP = 3            # s: un menú más corto que esto (un vistazo al mapa) no parte la pelea
FALL_AFTER = 5           # s desde que te tumban: se ve qué ha pasado
SAME_RIVALS = 45         # s: una ayuda tuya hasta este rato antes de una baja es el principio de esa pelea
SAME_FIGHT = 10          # s: una baja y una caída más cerca que esto son la misma pelea
WIN_AFTER = 5            # s del cartel de campeón


@dataclass(frozen=True)
class Moment:
    second: int
    kind: str = FIGHT_KIND
    until: int = 0       # hasta dónde se tiene que ver (0 = hasta que acabe el tiroteo)


@dataclass(frozen=True)
class Magazine:
    """Lo que dicen tu cargador y tu marcador de daño, segundo a segundo (vacío si no se han leído)."""
    spent: Tuple[int, ...] = ()          # gastas balas
    still: Tuple[int, ...] = ()          # sigue igual: los disparos que suenan son de otros
    hits: Tuple[int, ...] = ()           # haces daño (también con una granada: el cargador ni se mueve)


def fall(second: int, sign: int = 0) -> Moment:
    """Cuando te tumban. `sign`: el cartel del puesto; si sale enseguida, se ve también."""
    near = second <= sign <= second + FALL_AFTER * 2
    return Moment(second, FALL_KIND, sign + 1 if near else second + FALL_AFTER)


def win(second: int) -> Moment:
    return Moment(second, WIN_KIND, second + WIN_AFTER)


def match_pieces(moments: Sequence[Moment], shots: Sequence[int], stops: Sequence[Range], total: int,
                 bridge: int = BRIDGE, magazine: Magazine = Magazine()) -> List[MontagePiece]:
    """Un trozo por momento, con su pelea entera; los que se tocan, juntos. `stops`: donde no
    estabas jugando (inventario, mirar a otro): un trozo no empieza antes ni acaba después. `magazine`:
    los disparos que suenan mientras no gastas balas son de otros y no alargan el final; hacer daño sí, y
    puede adelantar el principio, pero no retrasarlo (Apex 77, 12:21: el daño de la pelea de antes dejaba
    fuera los primeros disparos de esta)."""
    pieces: List[MontagePiece] = []
    fighting = with_firing(shots, magazine.hits)
    ending = with_firing(without_firing(shots, magazine.still), magazine.hits)
    spent = (*magazine.spent, *magazine.hits)
    for moment in sorted(moments, key=lambda m: m.second):
        start = min(_start(moment.second, heard, stops, BEFORE) for heard in (shots, fighting))
        end = min(total, moment.until or _end(moment.second, ending, stops, AFTER, spent))
        piece = MontagePiece(start, end, moment.kind, peak=moment.second)
        last = pieces[-1] if pieces else None
        if last is None or (start > last.end + JOIN and not _same_fight(last.end, start, fighting, stops, bridge)):
            pieces.append(piece)
            continue
        main = piece if _WEIGHT[piece.kind] > _WEIGHT[last.kind] else last
        pieces[-1] = replace(main, start=min(last.start, start), end=max(last.end, end))
    return pieces


def fights_with(moments: Sequence[Moment], shots: Sequence[int], stops: Sequence[Range],
                total: int, magazine: Magazine = Magazine()) -> List[MontagePiece]:
    """Los trozos de los Shorts de bajas y de fails: todas las peleas, y enteras. Si no caben en un Short
    van en varios (`split_shorts`). Rezi (24 dic, Apex 77): «en fails y kills faltan algunos»: con un
    solo Short solo se veían 12 de sus 27 bajas."""
    return match_pieces(moments, shots, stops, total, JOIN, magazine)


def with_firing(shots: Sequence[int], firing: Sequence[int]) -> List[int]:
    """Los disparos que se oyen, más los segundos en que gastas balas."""
    result = list(shots)
    for second in firing:
        if 0 <= second < len(result):
            result[second] = max(result[second], FIRE)
    return result


def without_firing(shots: Sequence[int], still: Sequence[int]) -> List[int]:
    """Los disparos sin los que suenan mientras tu cargador no se mueve. Apex 77, 43:52 (Rezi: «los
    últimos 40 s sobran»): dos bajas y luego curarse y registrar cajas, con tiros de otros de fondo."""
    quiet = set(still)
    return [0 if second in quiet else count for second, count in enumerate(shots)]


def to_the_fall(kills: Sequence[Moment], falls: Sequence[Moment]) -> List[Moment]:
    """Si te tumban en la misma pelea de una baja, se ve hasta ahí: antes el trozo acababa justo
    cuando seguías disparando a otro (Apex 76, 2:30 → 2:33)."""
    def until(kill: Moment) -> int:
        return max((f.until for f in falls if 0 <= f.second - kill.second <= SAME_FIGHT), default=kill.until)
    return [replace(kill, until=until(kill)) for kill in kills]


def with_assists_before(kills: Sequence[int], assists: Sequence[int]) -> List[int]:
    """Tus bajas y las ayudas con las que empezó su pelea. Rezi (Apex 78, montaje de bajas 6, 1:44): el trozo
    «empieza después de kills»: dos rivales a los que él dio y remató un compañero, y luego sus dos bajas."""
    return sorted({*kills, *(a for a in assists if any(0 <= k - a <= SAME_RIVALS for k in kills))})


def quiet_acts(chapters: Sequence[int], moments: Sequence[Moment], fights: Sequence[Range],
               shots: Sequence[int]) -> List[Moment]:
    """En una partida sin ningún aviso, sus tiroteos (en las demás son ruido: una baliza de Apex
    suena igual y salió como pelea)."""
    limits = [*sorted(chapters), 10 ** 9]
    empty = [(a, b) for a, b in zip(limits, limits[1:]) if not any(a <= m.second < b for m in moments)]
    return [Moment(max(range(a, b), key=lambda s: shots[s])) for a, b in fights
            if any(low <= a < high for low, high in empty)]


def _same_fight(end: int, start: int, shots: Sequence[int], stops: Sequence[Range], bridge: int) -> bool:
    """¿Sigues disparando entre un trozo y el siguiente, sin ninguna pausa ni menú?"""
    if start - end > bridge or any(a < start and b > end and b - a >= LONG_STOP for a, b in stops):
        return False
    quiet = 0
    for s in range(end, min(start, len(shots))):
        quiet = 0 if shots[s] >= FIRE else quiet + 1
        if quiet >= PAUSE:
            return False
    return True


def _start(second: int, shots: Sequence[int], stops: Sequence[Range], before: int) -> int:
    """Dos segundos antes del primer disparo tras la pausa más larga de los últimos `before` s."""
    ends = [b for a, b in stops if a < second and b - a >= LONG_STOP and b <= second]
    floor = max([0, second - before, *ends])
    latest = max(floor, second - MIN_BEFORE)
    best, first, run = 0, max(floor, second - PLAIN_BEFORE), 0
    for s in range(max(0, floor - PAUSE), min(latest, len(shots))):
        if shots[s] < FIRE:
            run += 1
            continue
        if run >= best and run and s >= floor:
            best, first = run, s - LEAD_IN
        run = 0
    if run > best:                 # callado hasta la baja: lo normal de antes
        first = second - PLAIN_BEFORE
    return min(latest, max(floor, first))


def _end(second: int, shots: Sequence[int], stops: Sequence[Range], after: int, spent: Sequence[int] = ()) -> int:
    """Cuando dejan de sonar disparos (o se abre un menú). Si vuelves a gastar balas (`spent`) enseguida,
    solo era una pausa (Apex 77, 2:10:31: rodea la caja y mata al último)."""
    last = second
    for s in range(second, min(len(shots), second + after)):
        if shots[s] >= FIRE or (shots[s] and s - last <= LOOSE):
            last = s
        elif s - last >= PAUSE and not any(s <= t <= last + RESUME for t in spent):
            break
    shortest = second + MIN_AFTER
    limits = [a for a, _ in stops if a >= shortest]
    return max(shortest, min([last + 1 + TAIL, *limits]))
