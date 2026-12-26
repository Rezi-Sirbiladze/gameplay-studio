"""Publicar en YouTube: qué se sube, con qué título y qué día. Lógica pura (sin red ni Qt).

Calendario de Rezi: varios Shorts al día (3 por defecto; Rezi, 17 dic: «uno al día son 40 días
para 4 capítulos»), el último a una hora fija (20:00, hora de Madrid) y los demás cada 3 h
antes, siguiendo desde el último día que ya tiene algo programado en el canal. Lo que no llena
un día se reparte: 10 Shorts a 3 al día = 4 + 3 + 3 (el día de más, al principio). El vídeo
largo sale con los capítulos en la descripción y se coloca según `LongTiming`.

Títulos propuestos (se pueden cambiar a mano):
    vídeo largo      «LOTF #13»                (lo escribe el usuario)
    Shorts           «LOTF #13 1», «LOTF #13 2»…   (espacio y número: Rezi, 16 dic)
    Short de jefe    «Congregador de Carroña | LOTF #13»   (si el capítulo del jefe tiene nombre)
    Short de acción  «Fleder | The Witcher #11»            (si el juego escribe el nombre del enemigo)
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, tzinfo
from enum import Enum
from pathlib import Path
from typing import Collection, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .chapters import DEFAULTS, Chapter, ChapterKind
from .speakers import description_line, title_names

DEFAULT_TIMEZONE = "Europe/Madrid"
DEFAULT_HOUR = time(20, 0)
DEFAULT_SHORTS_PER_DAY = 3
MAX_SHORTS_PER_DAY = 6
SLOT_GAP = timedelta(hours=3)      # entre dos Shorts del mismo día
SHORT_MAX_SECONDS = 180            # YouTube trata como Short un vídeo vertical de hasta 3 min
TITLE_MAX = 100                    # límites de YouTube
DESCRIPTION_MAX_BYTES = 5000
LONG_LINK_PLACEHOLDER = "{enlace_video_completo}"   # el subidor lo cambia por el enlace real
SHORT_LINK_LINE = f"Vídeo completo: {LONG_LINK_PLACEHOLDER}"
_DEFAULT_BOSS_TITLE = re.compile(r"^Jefe \d+$")
_FORBIDDEN = ("<", ">")            # YouTube rechaza títulos y descripciones con < o >
TAGS_MAX_CHARS = 500               # etiquetas: suma de todas (con separadores y comillas)
TAG_MAX_CHARS = 100                # una etiqueta más larga YouTube la tira sin avisar
MONTAGE_FRAME_SECOND = 20.0        # fotograma que representa un montaje (lista y miniatura)


class UploadKind(str, Enum):
    LONG = "largo"
    SHORT = "short"
    MONTAGE = "montaje"          # vídeo horizontal hecho con lo que no fue a Shorts (pestaña Montajes)


MONTAGE_TITLES = {"peleas": "Peleas", "historia": "La historia", "resumen": "Resumen"}


class LongSource(str, Enum):
    """De dónde sale el vídeo completo de los Shorts."""

    APP = "app"                    # lo sube la app (con los capítulos en la descripción)
    YOUTUBE = "youtube"            # ya está subido (a mano): se pega su enlace y no se sube
    NONE = "ninguno"               # solo Shorts, sin vídeo completo


class LongTiming(str, Enum):
    """Cuándo sale el vídeo largo respecto a sus Shorts."""

    SAME_DAY = "mismo_dia"         # el primer día libre, a la vez que su primer Short
    DAY_BEFORE = "dia_antes"       # el primer día libre; los Shorts empiezan al día siguiente
    IMMEDIATE = "ya"               # público en cuanto YouTube lo procese


@dataclass(frozen=True)
class Schedule:
    """`per_day` Shorts al día, el último a `hour` y los demás cada `gap` antes, en la zona
    horaria del canal. `hour` es también la hora del vídeo largo y de los montajes."""

    hour: time = DEFAULT_HOUR
    tz: Optional[tzinfo] = None    # None = la hora local del sistema (solo en tests)
    per_day: int = 1
    gap: timedelta = SLOT_GAP

    def at(self, day: date) -> datetime:
        return datetime.combine(day, self.hour, tzinfo=self.tz)

    def day_slots(self, day: date, count: int) -> List[datetime]:
        """Las horas de `count` Shorts en `day`: 3 → 14:00, 17:00 y 20:00."""
        last = self.at(day)
        return [last - self.gap * (count - 1 - i) for i in range(count)]

    def most_in_a_day(self) -> int:
        """Cuántos Shorts caben en un día sin que el primero caiga en el día anterior."""
        since_midnight = timedelta(hours=self.hour.hour, minutes=self.hour.minute)
        return max(1, since_midnight // self.gap + 1) if self.gap > timedelta(0) else MAX_SHORTS_PER_DAY

    def with_per_day(self, per_day: int) -> "Schedule":
        return replace(self, per_day=clamp_per_day(per_day))


def clamp_per_day(value: object) -> int:
    """Shorts al día entre 1 y `MAX_SHORTS_PER_DAY` (lo guardado puede venir de cualquier sitio)."""
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_SHORTS_PER_DAY
    return min(max(number, 1), MAX_SHORTS_PER_DAY)


@dataclass(frozen=True)
class ShortCandidate:
    """Un Short ya generado (fila de `informe_shorts.csv` o `informe_pines.csv`)."""

    file: Path
    kind: str                      # jefe, cine, dialogo, accion, pin
    start: int                     # segundo del vídeo largo donde empieza
    end: int
    score: float = 0.0             # cuánto destaca según el motor (0 si no se sabe)
    parts: Tuple[Tuple[int, int], ...] = ()   # tramos, si el Short junta varios (jefes)


@dataclass(frozen=True)
class MontageCandidate:
    """Un montaje ya hecho en la carpeta de salida (`SHORT_1_montaje_jefes.mp4`)."""

    file: Path
    kind: str                      # peleas | jefes | historia
    chapters: str = ""             # capítulos para YouTube (los del .txt del montaje)
    stale: bool = False            # más viejo que los Shorts de la salida: de otra generación, no se sube


@dataclass(frozen=True)
class UploadItem:
    file: Path
    kind: UploadKind
    title: str
    description: str = ""
    publish_at: Optional[datetime] = None   # None = público en cuanto se procese
    clip_kind: str = ""
    start: int = 0
    thumbnail: Optional[Path] = None         # vídeo largo: su miniatura (se pone tras subirlo)
    tags: Tuple[str, ...] = ()               # etiquetas de YouTube
    thumbnail_at: Optional[float] = None     # Shorts y montajes: segundo del propio vídeo para la miniatura
    video_id: str = ""                       # ya está en el canal, en borrador: se completa en vez de subirlo


@dataclass(frozen=True)
class PlaylistTarget:
    """A qué lista de reproducción van los vídeos subidos. Lo resuelve el subidor (necesita el
    canal): por nombre si se eligió uno; si no, las listas donde está el vídeo completo."""

    name: str = ""                           # título de una lista del canal
    long_id: str = ""                        # vídeo completo ya en YouTube (si lo hay)
    previous_id: str = ""                    # capítulo anterior de la serie («NTE #1» para «NTE #2»)


@dataclass(frozen=True)
class UploadRecord:
    """Un vídeo ya subido desde la app."""

    video_id: str
    title: str
    publish_at: Optional[datetime] = None

    @property
    def url(self) -> str:
        return youtube_url(self.video_id)


@dataclass(frozen=True)
class ExistingVideo:
    """Un vídeo que ya está en el canal (el vídeo completo subido a mano)."""

    video_id: str
    title: str
    publish_at: Optional[datetime] = None    # programado, estreno o publicado; None = privado sin fecha
    tags: Tuple[str, ...] = ()               # sus etiquetas: los Shorts las heredan

    @property
    def url(self) -> str:
        return youtube_url(self.video_id)


@dataclass(frozen=True)
class ScheduledVideo:
    """Un vídeo del canal que ya tiene fecha de publicación (programado o publicado)."""

    publish_at: datetime
    is_short: bool


@dataclass(frozen=True)
class ShortChoice:
    """Lo que el usuario cambió de un Short: título y si se sube (por nombre de archivo)."""

    title: str = ""                # "" = el propuesto
    include: bool = True


@dataclass(frozen=True)
class PublishDraft:
    """Lo que el usuario prepara para un vídeo; se guarda para seguir otro día."""

    long_title: str = ""                    # también la base de los títulos de los Shorts
    long_source: LongSource = LongSource.APP
    existing_long_id: str = ""              # con LongSource.YOUTUBE: id del vídeo ya subido
    intro: str = ""                         # texto encima de los capítulos
    link_in_shorts: bool = True             # «Vídeo completo: …» en la descripción de los Shorts
    first_day: Optional[date] = None        # None = el primer día libre del canal
    timing: LongTiming = LongTiming.SAME_DAY
    order: Tuple[str, ...] = ()             # nombres de archivo en el orden de publicación
    choices: Dict[str, ShortChoice] = field(default_factory=dict)
    set_thumbnail: bool = True              # poner la miniatura automática al subir el vídeo largo
    tags: str = ""                          # etiquetas para todo, separadas por comas
    playlist: str = ""                      # nombre de la lista; "" = la(s) del vídeo completo

    def choice(self, name: str) -> ShortChoice:
        return self.choices.get(name, ShortChoice())

    def with_choice(self, name: str, **changes) -> "PublishDraft":
        return replace(self, choices={**self.choices, name: replace(self.choice(name), **changes)})


# --- borradores del canal --------------------------------------------------------------------
@dataclass(frozen=True)
class ChannelDraft:
    """Un vídeo privado y sin fecha del canal: un borrador de YouTube Studio (la API no los
    distingue de uno guardado como «Privado»; Rezi, 25 dic: subirlos a mano va más rápido)."""

    video_id: str
    title: str
    file_name: str = ""            # nombre y bytes del archivo que se subió ("" = YouTube aún no lo dice)
    size: int = 0


@dataclass(frozen=True)
class DraftMatches:
    found: Dict[Path, ChannelDraft] = field(default_factory=dict)
    repeated: Tuple[Path, ...] = ()          # subidos a mano más de una vez: no se sabe cuál vale


def match_drafts(sizes: Mapping[Path, int], drafts: Iterable[ChannelDraft]) -> DraftMatches:
    """Qué borrador es cada archivo: mismo nombre y mismos bytes exactos. Lo que no coincide en
    las dos cosas no se toca (un Short rehecho se llama igual, pero pesa otra cosa)."""
    by_file: Dict[Tuple[str, int], List[ChannelDraft]] = {}
    for draft in drafts:
        if draft.file_name and draft.size > 0:
            by_file.setdefault((draft.file_name.casefold(), draft.size), []).append(draft)
    same = {file: by_file.get((file.name.casefold(), size), []) for file, size in sizes.items()}
    return DraftMatches({file: found[0] for file, found in same.items() if len(found) == 1},
                        tuple(file for file, found in same.items() if len(found) > 1))


# --- calendario ----------------------------------------------------------------------------
def first_free_day(scheduled: Iterable[ScheduledVideo], now: datetime, schedule: Schedule) -> date:
    """El día siguiente al último Short programado y, como pronto, mañana: subir un vídeo largo
    puede tardar horas y el hueco de hoy pasaría mientras se sube."""
    earliest = earliest_day(now, schedule)
    last = max((local_time(v.publish_at, schedule).date() for v in scheduled if v.is_short), default=None)
    return max(earliest, last + timedelta(1)) if last else earliest


def earliest_day(now: datetime, schedule: Schedule) -> date:
    """Mañana, en la hora del canal."""
    return local_time(now, schedule).date() + timedelta(1)


def day_loads(count: int, per_day: int, most: Optional[int] = None) -> List[int]:
    """Cuántos Shorts salen cada día: tantos días como `count / per_day` redondeado, y lo que
    sobra, uno más en los primeros días (10 a 3 → [4, 3, 3]; 11 a 3 → [3, 3, 3, 2]).
    `most`: los que caben en un día como mucho (con 6 al día, 8 Shorts eran [8]: el primero
    caía a las 23:00 del día anterior). Ningún día lleva más de uno de más: 7 a 5 eran [7], con
    Shorts a las 2:00 y a las 5:00; ahora [4, 3]."""
    if count <= 0:
        return []
    per_day = max(per_day, 1)
    days = max(1, (count + per_day // 2) // per_day, -(-count // (per_day + 1)))
    if most:
        days = max(days, -(-count // most))
    base, extra = divmod(count, days)
    return [base + (1 if i < extra else 0) for i in range(days)]


def short_slots(first_day: date, count: int, schedule: Schedule,
                not_before: Optional[datetime] = None) -> List[datetime]:
    """Fecha y hora de `count` Shorts seguidos desde `first_day`. Con `not_before` (el vídeo
    completo ya programado ese día), el primer día solo usa las horas que caen después de él."""
    slots: List[datetime] = []
    day = first_day
    most = schedule.most_in_a_day()
    if not_before is not None and count > 0:
        free = [s for s in schedule.day_slots(day, schedule.per_day) if s >= not_before]
        first_load = day_loads(count, schedule.per_day, most)[0]
        if len(free) < schedule.per_day or schedule.day_slots(day, first_load)[0] < not_before:
            # día a medias (o el Short de más caería antes del vídeo): lo que quepa, y se sigue mañana
            slots = free[len(free) - min(len(free), count):]
            day += timedelta(1)
    for load in day_loads(count - len(slots), schedule.per_day, most):
        slots += schedule.day_slots(day, load)
        day += timedelta(1)
    return slots


def ordered_shorts(shorts: Sequence[ShortCandidate], order: Sequence[str]) -> List[ShortCandidate]:
    """Primero en el orden que eligió el usuario; los nuevos, detrás y por orden del vídeo. El de
    fails (de todo el vídeo) va el último: es un extra; los primeros, los mejores momentos."""
    position = {name: i for i, name in enumerate(order)}
    return sorted(shorts, key=lambda s: (position.get(s.file.name, len(position)), s.kind == "fails",
                                         s.start, s.file.name))


def move(order: Sequence[str], name: str, offset: int) -> Tuple[str, ...]:
    """Sube (`offset` -1) o baja (+1) un Short en el orden de publicación."""
    names = list(order)
    if name not in names:
        return tuple(names)
    i = names.index(name)
    j = min(max(i + offset, 0), len(names) - 1)
    names[i], names[j] = names[j], names[i]
    return tuple(names)


# --- títulos y descripciones ---------------------------------------------------------------
def boss_title(chapters: Sequence[Chapter], second: int) -> str:
    """Título del capítulo de jefe que hay en `second` («Congregador de Carroña», o «Jefe 2» si
    aún no tiene nombre). "" si en ese momento no hay un combate."""
    current = None
    for chapter in sorted(chapters, key=lambda c: c.start):
        if chapter.start > second:
            break
        current = chapter
    if current is None or current.kind != ChapterKind.BOSS:
        return ""
    return current.title.strip()


def boss_name(chapters: Sequence[Chapter], second: int) -> str:
    """Nombre del jefe que se está combatiendo en `second`, si el usuario se lo puso."""
    title = boss_title(chapters, second)
    return "" if is_unnamed_boss(title) else title


def mission_name(chapters: Sequence[Chapter], second: int, missions: Collection[str] = ()) -> str:
    """El nombre de la misión en la que cae `second`: el título del capítulo de cinemática o
    conversación donde empieza («Plaster Blaster»), si ya no es el genérico. "" si no.
    `missions` son las que se leyeron en sus carteles: esas valen aunque sean una sola palabra
    («Decoy», GTA 3 #10)."""
    current = [c for c in chapters if c.start <= second]
    if not current:
        return ""
    chapter = current[-1]
    if chapter.kind not in (ChapterKind.CINEMATIC, ChapterKind.DIALOGUE):
        return ""
    title = chapter.title.strip()
    if title in missions:
        return title
    return "" if title == DEFAULTS[chapter.kind][1] or not _looks_like_mission(title) else title


def _looks_like_mission(title: str) -> bool:
    """Un título de misión («Plaster Blaster», «A Drop In The Ocean»), no un texto suelto leído al
    empezar la escena: en NTE (20 dic) salían Shorts «Grandiosa (1)», «UITOP», «TAYGEDO» (un
    nombre en mayúsculas). Dos palabras o más, no todo en mayúsculas y sin paréntesis."""
    words = [w for w in title.split() if any(c.isalpha() for c in w)]
    return len(words) >= 2 and title != title.upper() and not any(c in title for c in "()[]")


def is_unnamed_boss(title: str) -> bool:
    """«Jefe 3»: el nombre con el que nace un combate hasta que el usuario escribe el de verdad."""
    return bool(_DEFAULT_BOSS_TITLE.match(title.strip()))


def short_boss(chapters: Sequence[Chapter], short: ShortCandidate) -> str:
    """Título del jefe de un Short de jefe: el de su mitad o, si cae justo en un corte de
    capítulo (una cinemática a mitad de combate), el del final (el golpe de gracia) o el del inicio."""
    for second in (short_moment(short), max(short.end - 1, short.start), short.start):
        title = boss_title(chapters, second)
        if title:
            return title
    return ""


def short_moment(short: ShortCandidate) -> int:
    """El segundo que mejor representa al Short (su mitad): el del combate, la escena…"""
    return (short.start + short.end) // 2


DEATHS_TITLE = "Todos mis fails"     # Rezi (19 dic): nada de «muertes» en YouTube
KILLS_TITLE = "Todas mis bajas"


def propose_short_titles(series: str, shorts: Sequence[ShortCandidate], chapters: Sequence[Chapter],
                         speakers: Optional[Mapping[str, Sequence[str]]] = None,
                         enemies: Optional[Mapping[str, Sequence[str]]] = None,
                         missions: Collection[str] = ()) -> Dict[str, str]:
    """Título propuesto para cada Short (por nombre de archivo), numerados en el orden dado.
    Los de jefe llevan el título de su capítulo («Congregador de Carroña | LOTF #13», o
    «Jefe 2 | LOTF #13» hasta que se le pone nombre), para saber de un vistazo quién es.
    Los de conversación o cinemática, quién habla si se leyó («Mint | LOTF #13»). Los de acción,
    el enemigo que más se ve si se leyó («Fleder | The Witcher #11», Rezi 22 dic). Los demás,
    la misión en la que caen si su capítulo tiene nombre («Waka-gashira Wipeout! | GTA 3 #9»,
    Rezi 19 dic: mejor que «GTA 3 #9 4»)."""
    series = series.strip()
    speakers, enemies = speakers or {}, enemies or {}
    names = {s.file.name: _short_subject(s, chapters, speakers, enemies, missions) for s in shorts}
    # Lo que se repite entre Shorts (el mismo enemigo, misión, quien habla o jefe) se numera:
    # (1), (2)… para que no haya dos títulos iguales (Rezi 22 dic: «Fleder (1)», como las misiones).
    repeated = Counter(name for name in names.values() if name)
    seen: Counter = Counter()
    titles = {}
    for number, short in enumerate(shorts, start=1):
        who = names[short.file.name]
        if who and repeated[who] > 1:
            seen[who] += 1
            who = f"{who} ({seen[who]})"
        if who and series:
            titles[short.file.name] = fit_title(who, series)
        elif who:
            titles[short.file.name] = who[:TITLE_MAX]
        else:
            suffix = f" {number}"           # «NTE #1 3»: el número no se pierde al acortar
            titles[short.file.name] = (f"{series}{suffix}" if len(series) + len(suffix) <= TITLE_MAX
                                       else f"{series[:TITLE_MAX - len(suffix) - 1].rstrip()}…{suffix}")
    return titles


def _short_subject(short: ShortCandidate, chapters: Sequence[Chapter], speakers: Mapping[str, Sequence[str]],
                   enemies: Mapping[str, Sequence[str]], missions: Collection[str] = ()) -> str:
    """De qué va un Short, para su título ("" si no se sabe): el jefe, quién habla, el enemigo
    que más se ve o la misión en la que cae."""
    if short.kind == "jefe":
        return short_boss(chapters, short)
    if short.kind == "fails":
        return DEATHS_TITLE
    if short.kind == "bajas":
        return KILLS_TITLE
    return (title_names(speakers.get(short.file.name, ())) or next(iter(enemies.get(short.file.name, ())), "")
            or mission_name(chapters, short_moment(short), missions))


def fit_title(who: str, series: str) -> str:
    """«Quién · Serie» dentro de los 100 caracteres de YouTube: si no cabe, se acorta la serie
    (con «…»), que es lo que menos dice; un título más largo YouTube lo rechaza y no se subía nada."""
    title = f"{who}{TITLE_SEPARATOR}{series}"
    if len(title) <= TITLE_MAX:
        return title
    number = re.search(r"\s#\d+$", series)                 # el «#12» del final se queda
    tail = number.group(0) if number else ""
    room = TITLE_MAX - len(who) - len(TITLE_SEPARATOR) - len(tail) - 1
    head = series[:len(series) - len(tail)]
    return f"{who}{TITLE_SEPARATOR}{head[:room].rstrip()}…{tail}" if room >= 8 else who[:TITLE_MAX]


def long_description(intro: str, chapters_text: str) -> str:
    return "\n\n".join(part for part in (intro.strip(), chapters_text.strip()) if part)


def short_description(link_to_long: bool) -> str:
    return SHORT_LINK_LINE if link_to_long else ""


def with_speakers(description: str, names: Sequence[str]) -> str:
    """Añade «Personajes: Mint, Sakiri» (si se leyó quién habla) al final de la descripción."""
    return "\n".join(part for part in (description, description_line(names)) if part)


def fill_long_link(description: str, url: str) -> str:
    """El enlace al vídeo largo solo se sabe al subirlo: sin él, se quita la línea entera."""
    if url:
        return description.replace(LONG_LINK_PLACEHOLDER, url)
    lines = [line for line in description.splitlines() if LONG_LINK_PLACEHOLDER not in line]
    return "\n".join(lines).strip()


# --- la serie --------------------------------------------------------------------------------
# Títulos de Rezi (canal, 16 dic): «Saqueo entre las ruinas · ARC Raiders #2», «Primer vistazo a
# Hethereau · Neverness To Everness» (el 1, sin número). La serie es lo que va tras el último
# separador; el capítulo, el número del final (sin número = capítulo 1).
_SEPARATORS = re.compile(r"\s+[·|]\s+")
_LOOSE_SEPARATORS = re.compile(r"^[\s·|]+|[\s·|]+$")
_TRAILING_NUMBER = re.compile(r"^(.*?)\s*#?\s*(\d+)\s*$")


def chapter_number(title: str) -> Optional[Tuple[str, int]]:
    """«Saqueo entre las ruinas · ARC Raiders #2» → ('arc raiders', 2); «NTE #2» → ('nte', 2);
    «Primer vistazo · Neverness To Everness» → ('neverness to everness', 1). None si no hay
    serie («42») o es un montaje de la app («Resumen | NTE #1»)."""
    title = title.strip()
    if any(re.match(rf"{re.escape(label.casefold())}( #\d+)? [·|]", title.casefold()) for label in MONTAGE_TITLES.values()):
        return None
    tail = _SEPARATORS.split(title)[-1]
    match = _TRAILING_NUMBER.match(tail)
    series, number = (match.group(1), int(match.group(2))) if match else (tail, 1)
    series = " ".join(series.casefold().split())
    return (series, number) if series else None


def previous_chapter(title: str, videos: Iterable[Tuple[str, str]]) -> str:
    """Id del capítulo anterior más cercano de la misma serie entre `videos` (id, título): para
    «… · NTE #3», el #2 (o el #1 si el #2 no está). "" si no hay. Rezi (16 dic): el primer
    capítulo de cada juego lo sube él con su lista y etiquetas; los siguientes las heredan.
    Los Shorts los quita antes quien llama (por duración)."""
    current = chapter_number(title)
    if current is None:
        return ""
    best: Optional[Tuple[int, str]] = None
    for video_id, other in videos:
        found = chapter_number(other)
        if found and found[0] == current[0] and found[1] < current[1] and (best is None or found[1] > best[0]):
            best = (found[1], video_id)
    return best[1] if best else ""


def summary_caption(long_title: str) -> str:
    """Texto de la miniatura del resumen: «RESUMEN #2» (Rezi, 16 dic: la de la serie con esto)."""
    found = chapter_number(long_title)
    return f"RESUMEN #{found[1]}" if found else "RESUMEN"


# --- etiquetas -----------------------------------------------------------------------------
def parse_tags(text: str) -> Tuple[str, ...]:
    """«nte, Neverness to Everness , gameplay» → ('nte', 'Neverness to Everness', 'gameplay')."""
    return tuple(t.strip() for t in text.replace("\n", ",").split(",") if t.strip())


def video_tags(*groups: Iterable[str]) -> Tuple[str, ...]:
    """Junta etiquetas en orden de importancia, sin repetidas (sin distinguir mayúsculas) y
    dentro del límite de YouTube: 500 caracteres contando un separador entre etiquetas y las
    comillas de las que llevan espacios. Las de un carácter o de más de 100 YouTube las tira."""
    result: List[str] = []
    seen = set()
    used = 0
    for group in groups:
        for tag in group:
            tag = " ".join(tag.replace("<", "").replace(">", "").replace(",", " ").split())
            key = tag.casefold()
            if len(tag) < 2 or len(tag) > TAG_MAX_CHARS or key in seen:
                continue
            cost = len(tag) + (2 if " " in tag else 0) + (1 if result else 0)
            if used + cost > TAGS_MAX_CHARS:
                continue
            result.append(tag)
            seen.add(key)
            used += cost
    return tuple(result)


# --- el plan -------------------------------------------------------------------------------
def build_plan(draft: PublishDraft, long_video: Optional[Path], chapters_text: str,
               shorts: Sequence[ShortCandidate], chapters: Sequence[Chapter], first_day: date,
               schedule: Schedule, uploaded: Collection[Path] = (),
               existing_long: Optional[ExistingVideo] = None,
               speakers: Optional[Mapping[str, Sequence[str]]] = None,
               montages: Sequence[MontageCandidate] = (),
               previous: Optional[ExistingVideo] = None,
               enemies: Optional[Mapping[str, Sequence[str]]] = None,
               missions: Collection[str] = ()) -> List[UploadItem]:
    """Lo que falta por subir, en orden: el vídeo largo (si se sube) y luego los Shorts elegidos.

    Lo ya subido (`uploaded`) no entra ni ocupa día: si una subida se cortó, lo que falta sigue
    desde el primer día libre del canal, que ya cuenta lo que sí se subió.

    Con el vídeo completo ya en YouTube (`existing_long`), no se sube: los Shorts llevan su
    enlace y no empiezan antes de que se publique.

    Etiquetas de todo: las escritas, las del vídeo completo y las del capítulo anterior
    (`previous`), por ese orden."""
    ordered = ordered_shorts(shorts, draft.order)
    speakers, enemies = speakers or {}, enemies or {}
    base_tags = video_tags(parse_tags(draft.tags), existing_long.tags if existing_long else (),
                           previous.tags if previous else ())
    base = title_base(draft, existing_long)
    proposed = propose_short_titles(base, ordered, chapters, speakers, enemies, missions)
    to_upload = [s for s in ordered if draft.choice(s.file.name).include and s.file not in uploaded]
    items: List[UploadItem] = []
    shorts_day = first_day
    not_before: Optional[datetime] = None
    after = timedelta(1) if draft.timing == LongTiming.DAY_BEFORE else timedelta(0)
    description = ""
    long_item: Optional[UploadItem] = None
    if draft.long_source == LongSource.APP and long_video is not None:
        description = short_description(draft.link_in_shorts)
        if long_video not in uploaded:
            long_item = UploadItem(long_video, UploadKind.LONG, without_loose_separators(draft.long_title),
                                   long_description(draft.intro, chapters_text), None, tags=base_tags)
            shorts_day = first_day + after
    elif draft.long_source == LongSource.YOUTUBE and existing_long is not None:
        if draft.link_in_shorts:
            description = fill_long_link(SHORT_LINK_LINE, existing_long.url)
        if existing_long.publish_at is not None:
            shorts_day = max(first_day, local_time(existing_long.publish_at, schedule).date() + after)
            not_before = existing_long.publish_at
    slots = short_slots(shorts_day, len(to_upload), schedule, not_before)
    if long_item is not None:
        # Con sus Shorts: a la vez que el primero (mismo día) o a la hora fija del día antes.
        same_day = draft.timing == LongTiming.SAME_DAY and slots
        when = (None if draft.timing == LongTiming.IMMEDIATE
                else slots[0] if same_day else schedule.at(first_day))
        items.append(replace(long_item, publish_at=when))
    for short, when in zip(to_upload, slots):
        title = draft.choice(short.file.name).title.strip() or proposed[short.file.name]
        names = speakers.get(short.file.name, ())
        boss = boss_name(chapters, short_moment(short)) if short.kind == "jefe" else ""
        items.append(UploadItem(short.file, UploadKind.SHORT, title,
                                with_speakers(description, names), when,
                                short.kind, short.start, tags=video_tags([boss], names, enemies.get(short.file.name, ())[:1], base_tags),
                                thumbnail_at=thumbnail_second(short)))
    first_short_day = local_time(slots[0], schedule).date() if slots else shorts_day
    shorts_days = (local_time(slots[-1], schedule).date() - first_short_day).days + 1 if slots else 0
    pending = [m for m in montages
               if draft.choice(m.file.name).include and m.file not in uploaded and not m.stale]
    days = montage_days(first_short_day, shorts_days, len(pending))
    for montage, day in zip(pending, days):
        title = draft.choice(montage.file.name).title.strip() or montage_title(base, montage.kind)
        text = "\n\n".join(part for part in (montage.chapters.strip(), description) if part)
        items.append(UploadItem(montage.file, UploadKind.MONTAGE, title, text, schedule.at(day), montage.kind,
                                tags=base_tags, thumbnail_at=MONTAGE_FRAME_SECOND))
    return items


def short_parts(short: ShortCandidate) -> Tuple[Tuple[int, int], ...]:
    """Los tramos del vídeo original que enseña el Short (uno solo si no junta varios)."""
    return short.parts or ((short.start, short.end),)


def own_length(short: ShortCandidate) -> int:
    """Lo que dura el propio Short: la suma de sus tramos si junta varios (el de fails va de 3:01
    a 78:03 a trozos y dura 52 s; con fin − inicio la miniatura se pedía en el segundo 2252)."""
    return sum(max(b - a, 0) for a, b in short_parts(short))


FAILS_SIGN_END = 1.5   # s antes del final de un trozo entero del Short de fails: el cartel (se cortan 2 s
                       # después; los trozos van de 5 a 9 s, según cuántos fails haya)


def thumbnail_second(short: ShortCandidate) -> float:
    """Segundo del propio Short para su miniatura: la mitad; en el de fails, el cartel («Wasted»,
    «Mission failed») del fallo del medio, que a la mitad suele faltar aún."""
    parts = short_parts(short)
    if short.kind == "fails" and len(parts) > 1:
        middle = len(parts) // 2
        before = sum(b - a for a, b in parts[:middle])
        sign = max(b - a for a, b in parts) - FAILS_SIGN_END      # el trozo que acaba en negro es más corto
        return before + min(sign, max(parts[middle][1] - parts[middle][0] - 0.5, 0))
    return own_length(short) / 2


TITLE_SEPARATOR = " · "     # «Mint · GTA III #9», como los títulos de Rezi (20 dic: «quiero que use ·»)


def without_loose_separators(title: str) -> str:
    """El título sin separadores sueltos en las puntas: « · GTA III #10», con el nombre del episodio
    aún sin escribir, es «GTA III #10» (25 dic: se subió «Resumen · · GTA III #10»)."""
    return _LOOSE_SEPARATORS.sub("", title)


def title_base(draft: "PublishDraft", existing_long: Optional[ExistingVideo] = None) -> str:
    """De qué vídeo son los Shorts y el resumen: la serie y el número del vídeo completo.
    Con el vídeo ya en YouTube, de su título («Grand Theft Aero · GTA III #9» → «GTA III #9»);
    si no, del título escrito. GTA 3 (20 dic): el resumen salió «Resumen | gta3 9», el nombre
    del archivo, aunque el vídeo en YouTube se llamaba «… · GTA III #9»."""
    title = draft.long_title
    if draft.long_source == LongSource.YOUTUBE and existing_long is not None and existing_long.title.strip():
        title = existing_long.title
    return _SEPARATORS.split(without_loose_separators(title))[-1]


def montage_title(long_title: str, kind: str) -> str:
    """«Resumen | NTE #2» (como los Shorts de jefe: lo que es, y de qué vídeo). Si el título del
    capítulo no lleva número es el primero: «Resumen | Neverness To Everness #1», como lo puso
    Rezi a mano en YouTube (20 dic: «¿no le falta #1?»)."""
    label = MONTAGE_TITLES.get(kind, kind.capitalize() or "Montaje")
    long_title = long_title.strip()
    if not long_title:
        return label
    found = chapter_number(long_title)
    if found and not _TRAILING_NUMBER.match(_SEPARATORS.split(long_title)[-1]):
        long_title = f"{long_title} #{found[1]}"
    return fit_title(label, long_title)


def montage_days(first_day: date, shorts_days: int, count: int) -> List[date]:
    """Los montajes se reparten entre los días de los Shorts (a la misma hora), para que el
    canal tenga algo largo de vez en cuando: con 10 Shorts y 2 montajes, los días 4 y 7.
    Sin Shorts que programar, uno al día desde el día siguiente al primero. Nunca el primer día,
    que es cuando sale el capítulo (Rezi, 20 dic: el resumen de NTE salió a la vez que él; sin
    Shorts, como en Apex si no subes los de bajas y fails, también salía con él)."""
    if count <= 0:
        return []
    offsets: List[int] = []
    for k in range(count):          # nunca dos montajes el mismo día
        wanted = max(1, (k + 1) * shorts_days // (count + 1)) if shorts_days > 0 else k + 1
        offsets.append(max(wanted, offsets[-1] + 1) if offsets else wanted)
    return [first_day + timedelta(offset) for offset in offsets]


SAME_MOMENT = 0.5      # dos Shorts que comparten esto del más corto enseñan lo mismo


def repeated_moments(shorts: Sequence[ShortCandidate]) -> List[Tuple[str, str]]:
    """Pares de Shorts que enseñan lo mismo (un pin puesto donde ya había un Short: gta3 9,
    19 dic, el backflip). Se avisa en el resumen de lo que se sube; no bloquea."""
    pairs = []
    for i, a in enumerate(shorts):
        for b in shorts[i + 1:]:
            shared = sum(max(0, min(e, g) - max(s, f)) for s, e in short_parts(a) for f, g in short_parts(b))
            shortest = min(own_length(a), own_length(b))       # el de fails va de 3:01 a 78:03 a trozos
            if shortest > 0 and shared >= SAME_MOMENT * shortest:
                pairs.append((a.file.name, b.file.name))
    return pairs


def plan_problems(items: Sequence[UploadItem], now: datetime) -> List[str]:
    """Por qué YouTube rechazaría el plan (lista vacía = se puede subir)."""
    problems = []
    if not items:
        problems.append("No hay nada que subir.")
    for item in items:
        name = item.title or item.file.name
        if not item.title.strip():
            problems.append(f"{item.file.name}: falta el título.")
        elif len(item.title) > TITLE_MAX:
            problems.append(f"«{name}»: el título pasa de {TITLE_MAX} caracteres.")
        if any(ch in item.title + item.description for ch in _FORBIDDEN):
            problems.append(f"«{name}»: YouTube no admite los signos < ni >.")
        if len(item.description.encode("utf-8")) > DESCRIPTION_MAX_BYTES:
            problems.append(f"«{name}»: la descripción es demasiado larga para YouTube.")
        if sum(len(t) + (2 if " " in t else 0) + 1 for t in item.tags) - 1 > TAGS_MAX_CHARS:
            problems.append(f"«{name}»: demasiadas etiquetas.")
        if item.publish_at is not None and item.publish_at <= now:
            problems.append(f"«{name}»: la fecha ya ha pasado.")
    return problems


_DAYS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
_MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def format_day(moment: Optional[datetime], schedule: Schedule) -> str:
    """«mar 22 dic, 20:00» en la hora del canal; sin fecha: «Al subirlo»."""
    if moment is None:
        return "Al subirlo"
    local = local_time(moment, schedule)
    return f"{format_date(local.date())}, {local:%H:%M}"


def format_date(day: date, month: bool = True) -> str:
    """«mar 22 dic» (o «mar 22», si el mes ya se dice después)."""
    return f"{_DAYS[day.weekday()]} {day.day}" + (f" {_MONTHS[day.month - 1]}" if month else "")


def youtube_url(video_id: str) -> str:
    return f"https://youtu.be/{video_id}"


_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_VIDEO_LINK = re.compile(r"(?:youtu\.be/|[?&]v=|/(?:shorts|live|embed|video)/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])")


def parse_video_id(text: str) -> str:
    """Id de un vídeo de YouTube a partir de su enlace (youtu.be, watch?v=, Studio…) o del id
    suelto. "" si no se reconoce."""
    text = text.strip()
    if _VIDEO_ID.match(text):
        return text
    match = _VIDEO_LINK.search(text)
    return match.group(1) if match else ""


def local_time(moment: datetime, schedule: Schedule) -> datetime:
    return moment.astimezone(schedule.tz) if schedule.tz else moment


# --- título del vídeo largo -----------------------------------------------------------------
_LAST_NUMBER = re.compile(r"(\d+)(?!.*\d)")
_VIDEO_NUMBER = re.compile(r"(\d+)(?!.*\d)")


def game_of(name: str) -> str:
    """De qué juego es un archivo o un título, por lo que va delante de su número: «apex 75» y
    «Apex #75» → «apex». Sin número, el nombre entero."""
    match = _LAST_NUMBER.search(name)
    return re.sub(r"[^\w]+", " ", (name[:match.start()] if match else name).replace("_", " ")).strip().lower()


def borrowed_title(title: str, previous: str, video_stem: str) -> bool:
    """¿Es un título que se propuso con el nombre de otro juego? Hasta la 0.79 el último título
    usado servía para cualquier vídeo: «gta3 9» + «apex 75.mkv» → «gta3 75» (Rezi, 23 dic)."""
    return (title != previous and title == next_long_title(previous, video_stem)
            and title != video_stem and game_of(previous) != game_of(video_stem))


def next_long_title(previous: str, video_stem: str) -> str:
    """Propone el título del vídeo nuevo a partir del último que se usó: «LOTF #13» con
    «LOTF 14.mkv» → «LOTF #14» (el número del archivo); si el archivo no tiene número, el
    siguiente (#14). Sin título anterior con número: el nombre del archivo."""
    previous = previous.strip()
    match = _LAST_NUMBER.search(previous)
    if not match:
        return video_stem
    in_name = _VIDEO_NUMBER.search(video_stem)
    number = in_name.group(1).lstrip("0") or "0" if in_name else str(int(match.group(1)) + 1)
    return previous[:match.start()] + number + previous[match.end():]

