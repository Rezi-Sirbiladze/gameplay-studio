"""Montajes: vídeos HORIZONTALES hechos a cortes.

Rezi (13 dic): peleas e historia aprovechan lo que NO va en ningún Short (los jefes ya van
enteros en sus Shorts). El **resumen** junta todo el vídeo (peleas, escenas y jefes, también lo
de los Shorts) en unos minutos.

Aquí está lo común: opciones, el trozo (`MontagePiece`), los nombres, el índice .txt y los
capítulos para YouTube. Qué cortes lleva cada
montaje (cortes cortos centrados en los golpes) está en `highlights.py`; sus efectos, en
`montage_style.py`. Lógica pura: las señales y los Shorts hechos los pone
`services/montage_source.py`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import Enum
from typing import List, Optional, Sequence, Tuple

from .formatting import format_hms

Range = Tuple[int, int]          # (inicio, fin exclusivo) en segundos del vídeo original

DEAD_RUN = 3                     # s de pantalla muerta seguida (menú, carga) que se quitan
MIN_TARGET_MINUTES, MAX_TARGET_MINUTES = 1, 10
MIN_PIECE_SECONDS, MAX_PIECE_SECONDS = 3, 6     # jugadas de 3-6 s (el ejemplo de montaje de Rezi)
ORIGINAL_HEIGHT = 0             # el alto del vídeo original: sin bajar la calidad (Rezi, 23 dic)
HEIGHTS = (ORIGINAL_HEIGHT, 720, 1080, 1440)
DEFAULT_HEIGHT = ORIGINAL_HEIGHT
# Menos que esto no es un vídeo: en GTA 3 (gta3 9, 19 dic) la historia fuera de los Shorts eran
# 5 trozos de 11 s. «Crear los tres» se lo salta; a mano se avisa y se puede crear igualmente.
MIN_MONTAGE_SECONDS = 30
SHORT_LIMIT = 170               # s de un Short de bajas o de fails (YouTube admite hasta 180)
MIN_DEATHS_SHORT = 5            # muertes o fallos para su Short: con 3 salía uno de 15 s (NTE), muy flojo
MIN_LOST_MATCHES_SHORT = 3      # partidas perdidas: cada una lleva lo de antes de caer (3 = 24 s)

CHAPTERS_HEADER = "Capítulos (para la descripción de YouTube):"
INDEX_HEADER = "De dónde sale cada trozo:"
YOUTUBE_MIN_CHAPTER = 10         # s: YouTube no acepta capítulos más cortos
YOUTUBE_MIN_CHAPTERS = 3         # y necesita al menos 3 para enseñarlos

KIND_LABELS = {"intro": "Presentación", "outro": "Despedida", "fallo": "Intento fallido", "short": "Short", "accion": "Pelea", "cine": "Cinemática", "dialogo": "Conversación", "jefe": "Jefe", "aviso": "Aviso de misión", "victoria": "Victoria", "superada": "Misión superada"}


# Icono fijo en los capítulos del montaje para lo que no es de un capítulo del vídeo (Rezi, 20 dic:
# «los resúmenes no llevan emojis»; el resto lleva el del capítulo del vídeo, como en la pestaña).
_FIXED_ICONS = {"intro": "🎮", "outro": "👋", "fallo": "❌", "superada": "🏆"}

# Tipo de trozo → tipo de capítulo cuyo nombre lleva (valores de domain.chapters.ChapterKind).
_NAMED_KINDS = {"jefe": "jefe", "cine": "cine", "dialogo": "dialogo"}


class MontageKind(str, Enum):
    FIGHTS = "peleas"
    STORY = "historia"
    SUMMARY = "resumen"          # todo el vídeo en pocos minutos (también lo que está en Shorts)
    DEATHS = "fails"           # un Short VERTICAL con todas tus muertes y fallos seguidos
    KILLS = "bajas"            # un Short VERTICAL con todas tus bajas seguidas (juegos que las anuncian)


# Todos, para «Crear los tres», en este orden: lo más corto de hacer primero.
ALL_KINDS = (MontageKind.FIGHTS, MontageKind.STORY, MontageKind.SUMMARY, MontageKind.DEATHS, MontageKind.KILLS)
SHORT_KINDS = (MontageKind.DEATHS, MontageKind.KILLS)     # montajes que son un Short vertical
# El que se crea solo al terminar los Shorts (Rezi, 13 dic: un botón que «genera resumen y
# shorts» y lo sube todo). Peleas e historia se siguen pudiendo crear en Configuración.
AUTO_KINDS = (MontageKind.SUMMARY, MontageKind.DEATHS, MontageKind.KILLS)   # Rezi (19 dic): sí al Short de
# muertes; (22 dic, Apex): «otro short podría hacer todas las bajas juntas»


@dataclass(frozen=True)
class MontageOptions:
    kind: MontageKind = MontageKind.FIGHTS
    reel_minutes: int = 2            # peleas: duración aproximada del montaje
    max_cut: int = 6                 # peleas: lo más largo que dura una jugada
    include_dialogue: bool = True    # historia: también las conversaciones
    output_height: int = DEFAULT_HEIGHT   # alto del vídeo (16:9). Antes se guardaba como `height`, siempre con
                                     # 1080 aunque nadie lo eligiera: ese valor ya no se lee
    auto_after_shorts: bool = True   # al terminar de generar Shorts, crear los montajes solos

    def normalized(self) -> "MontageOptions":
        """Dentro de los límites (las preferencias guardadas pueden traer cualquier cosa)."""
        return replace(self,
                       reel_minutes=_clamp(self.reel_minutes, MIN_TARGET_MINUTES, MAX_TARGET_MINUTES),
                       max_cut=_clamp(self.max_cut, MIN_PIECE_SECONDS, MAX_PIECE_SECONDS),
                       output_height=self.output_height if self.output_height in HEIGHTS else DEFAULT_HEIGHT)


@dataclass(frozen=True)
class MontagePiece:
    start: int
    end: int
    kind: str                        # accion | cine | dialogo (como los Shorts)
    score: float = 0.0
    include: bool = True             # el usuario puede quitar trozos de la lista
    title: str = ""                  # nombre del capítulo (p. ej. el del jefe), si se sabe
    peak: int = -1                   # segundo del golpe (pico de volumen, golpe de gracia); -1 = no se sabe
    icon: str = ""                   # emoji de su capítulo en la descripción de YouTube ("" = ninguno)

    @property
    def duration(self) -> int:
        return self.end - self.start

    @property
    def label(self) -> str:
        return self.title or KIND_LABELS.get(self.kind) or self.kind or "Trozo"


# --- elegir los trozos ------------------------------------------------------------------------
def dead_ranges(dead: Sequence[bool], min_run: int = DEAD_RUN) -> List[Range]:
    """Los tramos de `min_run` s o más de pantalla muerta seguida (menú, carga, negro)."""
    runs, run_start = [], None
    for t in range(len(dead) + 1):
        is_dead = t < len(dead) and dead[t]
        if is_dead and run_start is None:
            run_start = t
        elif not is_dead and run_start is not None:
            if t - run_start >= min_run:
                runs.append((run_start, t))
            run_start = None
    return runs


def subtract(ranges: Sequence[Range], used: Sequence[Range]) -> List[Range]:
    """Lo que queda de `ranges` quitando los tramos de `used`."""
    parts = [r for r in ranges if r[1] > r[0]]
    for used_start, used_end in used:
        parts = [piece for start, end in parts
                 for piece in ((start, min(end, used_start)), (max(start, used_end), end))
                 if piece[1] > piece[0]]
    return parts


def trim_away(pieces: Sequence[MontagePiece], away: Sequence[Range]) -> List[MontagePiece]:
    """Los trozos sin el menú, el mapa o la carga con que empiezan o acaban (`away`). El segundo del
    golpe o del cartel (`peak`) siempre se queda; un trozo que está entero ahí, fuera."""
    result = []
    for p in pieces:
        start, end = p.start, p.end
        for a, b in sorted(away):
            if a <= start < b and not start <= p.peak < b:
                start = b
        for a, b in sorted(away, reverse=True):
            if a < end <= b:
                end = max(a, p.peak + 1) if start <= p.peak < end else a
        if end > start:
            result.append(replace(p, start=start, end=end))
    return result


# --- lo que se enseña ------------------------------------------------------------------------
def included(pieces: Sequence[MontagePiece]) -> List[MontagePiece]:
    return [p for p in pieces if p.include]


def total_seconds(pieces: Sequence[MontagePiece]) -> int:
    return sum(p.duration for p in included(pieces))


def toggled(pieces: Sequence[MontagePiece], index: int, include: bool) -> List[MontagePiece]:
    return [replace(p, include=include) if i == index else p for i, p in enumerate(pieces)]


def montage_index(pieces: Sequence[MontagePiece], starts: Optional[Sequence[float]] = None) -> List[str]:
    """Dónde está cada trozo en el montaje y de dónde sale («00:00  Pelea · 0:12:30»).
    Va en un .txt junto al montaje (sirve para la descripción o para encontrar el original).
    `starts`: dónde empieza de verdad cada trozo (con transiciones y sin negros); sin
    ellos, uno detrás de otro."""
    return [f"{_mmss(int(start))}  {piece.label} · {format_hms(piece.start)} del vídeo original"
            for piece, start in zip(included(pieces), _starts(pieces, starts))]


def _starts(pieces: Sequence[MontagePiece], starts: Optional[Sequence[float]]) -> List[float]:
    chosen = included(pieces)
    if starts is not None and len(starts) == len(chosen):
        return list(starts)
    result, offset = [], 0.0
    for piece in chosen:
        result.append(offset)
        offset += piece.duration
    return result


def named_pieces(pieces: Sequence[MontagePiece], chapters: Sequence[Tuple],
                 by_act: bool = False) -> List[MontagePiece]:
    """Pone a cada trozo de jefe o escena el nombre del capítulo en el que cae (por su mitad:
    los capítulos van redondeados y pueden empezar unos segundos después que el trozo).

    `chapters`: (inicio, tipo, título[, icono]) de los capítulos del vídeo (los de la pestaña,
    con los nombres de jefe leídos o escritos a mano). Las peleas no llevan nombre: son «Pelea».
    Cada trozo lleva también el icono de ese capítulo (o uno fijo: presentación, despedida, fallo).
    """
    ordered = sorted((tuple(c) + ("",))[:4] for c in chapters)
    named = []
    for piece in pieces:
        title, icon = "", ""
        if by_act and piece.kind not in ("intro", "outro"):      # resumen por actos: todo lleva el de su acto
            current = [c for c in ordered if c[0] <= piece.start + 1]
            title, icon = (current[-1][2].strip(), current[-1][3]) if current else ("", "")
        elif piece.kind in _NAMED_KINDS:
            middle = (piece.start + piece.end) // 2
            current = [c for c in ordered if c[0] <= middle]
            if current and current[-1][1] == _NAMED_KINDS[piece.kind]:
                title, icon = current[-1][2].strip(), current[-1][3]
        icon = _FIXED_ICONS.get(piece.kind, icon) if not (piece.kind in ("fallo", "superada") and title) else icon
        named.append(replace(piece, title=title, icon=icon))
    return named


def youtube_chapters(pieces: Sequence[MontagePiece], starts: Optional[Sequence[float]] = None) -> List[str]:
    """Capítulos para la descripción del montaje en YouTube: los trozos seguidos con el mismo
    nombre van juntos; uno de menos de 10 s se une al anterior. Vacío si salen menos de 3
    (YouTube no los enseña)."""
    runs: List[List] = []                       # [inicio en el montaje, nombre, duración, icono]
    chosen = included(pieces)
    begins = _starts(pieces, starts)
    for k, piece in enumerate(chosen):
        offset = int(begins[k])
        length = (int(begins[k + 1]) if k + 1 < len(chosen) else offset + piece.duration) - offset
        joins = runs and (runs[-1][1] == piece.label     # los trozos seguidos del mismo nombre, y un
                          or (piece.kind == "fallo" and not piece.title))   # fallo sin acto: del anterior
        if joins:
            runs[-1][2] += length
        else:
            runs.append([offset, piece.label, length, piece.icon])
    merged: List[List] = []
    for run in runs:                            # tras unir, un tramo corto también se une al anterior
        if merged and (run[2] < YOUTUBE_MIN_CHAPTER or merged[-1][1] == run[1]):
            merged[-1][2] += run[2]
        else:
            merged.append(run)
    if len(merged) < YOUTUBE_MIN_CHAPTERS:
        return []
    return [f"{_mmss(start)} " + (f"[{icon}] " if icon else "") + name for start, name, _, icon in merged]


def montage_description(pieces: Sequence[MontagePiece], starts: Optional[Sequence[float]] = None) -> str:
    """El .txt que acompaña al montaje: capítulos para YouTube y de dónde sale cada trozo."""
    chapters = youtube_chapters(pieces, starts)
    blocks = []
    if chapters:
        blocks.append(CHAPTERS_HEADER + "\n" + "\n".join(chapters))
    blocks.append(INDEX_HEADER + "\n" + "\n".join(montage_index(pieces, starts)))
    return "\n\n".join(blocks) + "\n"


def chapters_from_description(text: str) -> str:
    """Los capítulos para YouTube que `montage_description` puso en el .txt ("" si no hay)."""
    lines = text.splitlines()
    if CHAPTERS_HEADER not in lines:
        return ""
    chapters = []
    for line in lines[lines.index(CHAPTERS_HEADER) + 1:]:
        if not line.strip():
            break
        chapters.append(line.strip())
    return "\n".join(chapters)


def split_shorts(pieces: Sequence[MontagePiece], limit: int = SHORT_LIMIT) -> List[List[MontagePiece]]:
    """Los trozos repartidos, en orden, en los Shorts que hagan falta: los menos posibles y de duración
    parecida. Un trozo solo se parte si no cabe en ninguno: en tramos seguidos, sin perder ni un
    segundo de la pelea (YouTube no trata como Short un vídeo de más de 3 min)."""
    chosen = [part for piece in included(pieces) for part in _cut_to_fit(piece, limit)]
    if not chosen:
        return []
    low = max(p.duration for p in chosen)
    fewest = len(_filled(chosen, max(low, limit)))
    high = max(low, limit)
    while low < high:                  # el tope más bajo con el que salen los mismos Shorts
        middle = (low + high) // 2
        if len(_filled(chosen, middle)) <= fewest:
            high = middle
        else:
            low = middle + 1
    return _filled(chosen, low)


def _cut_to_fit(piece: MontagePiece, limit: int) -> List[MontagePiece]:
    """El trozo tal cual si cabe; si no, en tramos seguidos de como mucho `limit` s, lo más
    parecidos posible (200 s con 170 → 100 + 100, no 170 + 30)."""
    if piece.duration <= limit or limit <= 0:
        return [piece]
    count = -(-piece.duration // limit)
    edges = [piece.start + piece.duration * k // count for k in range(count + 1)]
    return [replace(piece, start=a, end=b, peak=piece.peak if a <= piece.peak < b else -1)
            for a, b in zip(edges, edges[1:])]


def _filled(pieces: Sequence[MontagePiece], room: int) -> List[List[MontagePiece]]:
    parts: List[List[MontagePiece]] = [[]]
    for piece in pieces:
        if parts[-1] and total_seconds(parts[-1]) + piece.duration > room:
            parts.append([])
        parts[-1].append(piece)
    return parts


def montage_kind_of(file_name: str) -> str:
    """«SHORT_1_montaje_jefes.mp4» → «jefes»; «…_bajas_2.mp4» → «bajas» ("" si no es un montaje de la app)."""
    stem = file_name.rsplit(".", 1)[0]
    marker = "_montaje_"
    if marker not in stem or stem.endswith(".parcial"):
        return ""
    kind = re.sub(r"_\d+$", "", stem.rsplit(marker, 1)[1])
    return kind if kind in {k.value for k in MontageKind} else ""


def montage_file_name(prefix: str, chapter: str, kind: MontageKind, part: int = 1) -> str:
    """SHORT_1_montaje_peleas.mp4: mismo prefijo y capítulo que los Shorts de ese vídeo. `part`: si
    son varios Shorts, el segundo es …_bajas_2.mp4."""
    return f"{prefix}_{chapter}_montaje_{kind.value}{f'_{part}' if part > 1 else ''}.mp4"


def _mmss(seconds: int) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _overlaps(a: Range, b: Range, gap: int = 0) -> bool:
    return not (a[1] + gap <= b[0] or b[1] + gap <= a[0])


def _clamp(value: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return low
