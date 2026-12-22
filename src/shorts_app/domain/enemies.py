"""El nombre del enemigo de un Short de acción (OCR). Lógica pura, sin Qt ni OCR.

Muchos juegos escriben el nombre del enemigo flotando sobre él («Fleder», «Ghoul»). Cada uno
usa su letra, su color y su sitio, así que no se mira nada de eso, solo cómo se comporta:

- es corto (1-3 palabras) y tiene pinta de nombre (no de apodo de otro jugador);
- se MUEVE por la pantalla, porque sigue al enemigo: el HUD, los menús y los avisos de misión
  salen siempre en el mismo sitio;
- se repite en varios fotogramas del Short;
- no está además fijo en el HUD: eso es un compañero de equipo (lista del escuadrón);
- no se mueve a la vez que otros textos: eso es un cartel del escenario (NTE: «DANCE ON / THE
  FLOOR / SING / LOUD» en una azotea), que se desplaza entero al girar la cámara.

También flotan los avisos de combate («PARRY», «Crítico»): son vocabulario común a muchos
juegos y se descartan por su texto. Si queda más de un nombre, gana el que más se ve. Si no
queda ninguno, el Short se titula como siempre: mejor sin nombre que con uno equivocado.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Sequence, Tuple

from .boss_names import MIN_CONFIDENCE, TextLine, clean_name, looks_like_name, name_key
from .speakers import speaker_pairs

ENEMY_KINDS = ("accion",)    # tipos de Short en los que se busca el enemigo
SAMPLES_PER_SHORT = 14       # uno cada 2 s: el nombre se tapa a ratos con golpes y números
MIN_FRAMES = 4               # fotogramas en los que tiene que leerse
MIN_TRAVEL = 0.05            # cuánto se mueve (fracción del ancho de la imagen)
MAX_NAME_WORDS = 3
MAX_NAME_LENGTH = 24
HUD_FRAMES = 3               # leído en el mismo punto exacto en estos fotogramas = está en el HUD…
HUD_SPOT = 0.0015            # …con este margen (3 px de 1920): nada que siga a un enemigo es tan exacto
SIGN_FRAMES = 3              # dos textos juntos en estos fotogramas…
SIGN_DRIFT = 0.25            # …que se separan menos que esta parte de lo que se mueven = un cartel
SAME_NAME = 0.8              # parecido para juntar lecturas del mismo nombre («7Fleder»)

_EDGE_NOISE = re.compile(r"^[\d\s.,:;!*|+-]+|[\d\s.,:;!*|+-]+$")   # números de daño pegados al nombre
_NOT_A_NAME = re.compile(r"[^A-Za-zÀ-ÿ '’.\-]|[a-zà-ÿ][A-Z]")    # apodo de otro jugador: «[CLAN] Pepe_99», «SkyLark»
_COMBAT_WORDS = frozenset((
    # inglés
    "parry", "parried", "dodge", "dodged", "block", "blocked", "miss", "missed", "critical", "crit",
    "bleeding", "stunned", "knockdown", "poisoned", "burning", "immune", "resisted", "accuracy",
    "combo", "finisher", "perfect", "headshot", "backstab", "counter", "level up", "game paused",
    # español
    "parada", "esquiva", "esquivado", "bloqueo", "bloqueado", "fallo", "critico", "crítico",
    "sangrado", "aturdido", "derribado", "envenenado", "quemado", "inmune", "precision", "precisión",
    "remate", "perfecto", "contraataque", "pausa",
))


@dataclass(frozen=True)
class Floating:
    """Un posible nombre en un fotograma, con el centro en fracciones de la imagen (0-1)."""

    name: str
    x: float
    y: float


@dataclass
class _Group:
    """Las lecturas del mismo nombre a lo largo del Short."""

    sightings: List[Floating] = field(default_factory=list)
    frames: Dict[int, Floating] = field(default_factory=dict)     # fotograma → dónde se leyó

    def matches(self, name: str) -> bool:
        return SequenceMatcher(None, name_key(self.sightings[0].name), name_key(name)).ratio() >= SAME_NAME

    def add(self, frame: int, floating: Floating) -> None:
        self.sightings.append(floating)
        self.frames.setdefault(frame, floating)

    @property
    def travel(self) -> float:
        return _spread([(s.x, s.y) for s in self.sightings])

    def moves_with(self, other: "_Group") -> bool:
        """¿Van siempre a la misma distancia, aunque los dos se muevan? Son del mismo cartel."""
        both = self.frames.keys() & other.frames.keys()
        if len(both) < SIGN_FRAMES:
            return False
        mine, theirs = [self.frames[i] for i in both], [other.frames[i] for i in both]
        drift = _spread([(a.x - b.x, a.y - b.y) for a, b in zip(mine, theirs)])
        travel = min(_spread([(s.x, s.y) for s in group]) for group in (mine, theirs))
        return drift <= SIGN_DRIFT * travel

    @property
    def in_hud(self) -> bool:
        return any(sum(abs(a.x - b.x) <= HUD_SPOT and abs(a.y - b.y) <= HUD_SPOT for b in self.sightings)
                   >= HUD_FRAMES for a in self.sightings)

    @property
    def spelling(self) -> str:
        """La forma con más espacios (el lector los pega: «Ramsmeat'sbandit») y, luego, la más leída."""
        spelled = Counter(s.name for s in self.sightings)
        return max(spelled, key=lambda name: (spelled[name] >= 2, name.count(" "), spelled[name]))


def floating_names(lines: Iterable[TextLine], width: float, height: float) -> List[Floating]:
    """Los textos de un fotograma que podrían ser el nombre de un enemigo."""
    lines = [line for line in lines if line.confidence >= MIN_CONFIDENCE]
    if width <= 0 or height <= 0:
        return []
    dialogue = {name_key(name) for name, _ in speaker_pairs(lines)}
    found = []
    for line in lines:
        name = clean_enemy(line.text)
        if _is_enemy_name(name) and name_key(name) not in dialogue:
            found.append(Floating(name, (line.left + line.right) / 2 / width, line.middle / height))
    return found


def clean_enemy(text: str) -> str:
    """Sin el nivel ni los números de daño que el lector pega: «7Fleder» → «Fleder»."""
    return _EDGE_NOISE.sub("", clean_name(text))


def rank_enemies(frames: Sequence[Sequence[Floating]]) -> List[str]:
    """Los enemigos del Short, del que más se ve al que menos (la regla, en el docstring)."""
    groups: List[_Group] = []
    for index, names in enumerate(frames):
        for floating in names:
            group = next((g for g in groups if g.matches(floating.name)), None)
            if group is None:
                group = _Group()
                groups.append(group)
            group.add(index, floating)
    moving = [g for g in groups if g.travel >= MIN_TRAVEL and not g.in_hud]
    keep = [g for g in moving if len(g.frames) >= MIN_FRAMES
            and not any(g.moves_with(other) for other in moving if other is not g)]
    keep.sort(key=lambda g: (-len(g.frames), min(g.frames)))
    return [g.spelling for g in keep]


def _spread(points: Sequence[Tuple[float, float]]) -> float:
    """Diagonal del rectángulo que ocupan los puntos."""
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys))


def _is_enemy_name(name: str) -> bool:
    return (name[:1].isupper() and len(name.split()) <= MAX_NAME_WORDS and len(name) <= MAX_NAME_LENGTH
            and looks_like_name(name) and not _NOT_A_NAME.search(name) and not _is_combat_notice(name))


def _is_combat_notice(name: str) -> bool:
    text = name.casefold()
    words = {text, text.replace(" ", ""), *text.replace("!", "").split()}
    return not words.isdisjoint(_COMBAT_WORDS)
