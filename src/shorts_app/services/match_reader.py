"""Las partidas de un vídeo (modo, mapa y resultado) con lo que ya se buscó para los fails.

`DeathReader` guarda los carteles grandes y los menús de todo el vídeo: de ahí sale dónde empieza
cada partida (`domain.matches`); aquí solo se leen los dos o tres fotogramas de cada cartel de inicio
para sacar el mapa, que va en letra pequeña debajo. Se guarda por vídeo.
"""
from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

from shorts.analysis import VideoSignals
from shorts.config import DetectionSettings

from ..domain.boss_names import TextLine
from ..domain.matches import Match, find_matches, label_below, real_menus, same_spelling, tidy, word_spans
from .contracts import DeathReader, MatchReader, TextRecognizer
from .frame_grabber import FrameGrabber, Shot
from .json_cache import JsonCache, file_identity
from .signals_lookup import find_signals

BANNER_WIDTH = 2560              # grande: el mapa mide un 1,7 % del alto
BANNER_SECONDS = (0.5, 1.5)      # del cartel, por si uno sale a medio aparecer

SignalsFinder = Callable[[Path, Optional[Path]], Optional[Tuple[VideoSignals, Path]]]


class OcrMatchReader(MatchReader):
    def __init__(self, recognizer: Optional[TextRecognizer], signs: DeathReader, file: Path,
                 grabber: Optional[FrameGrabber] = None, finder: SignalsFinder = find_signals) -> None:
        self._recognizer = recognizer
        self._signs = signs
        self._store = JsonCache(file)
        self._grabber = grabber or FrameGrabber()
        self._find = finder

    def read(self, video: Path, output_dir: Optional[Path]) -> List[Match]:
        if self._signs.known(video) is None:       # aún no se han buscado los carteles
            return []
        found = self._find(video, output_dir)
        hud = found[0].hud if found else ()
        matches = find_matches(real_menus(self._signs.menus(video), hud, DetectionSettings().fight_hud),
                               self._signs.signs(video), hud)
        if not matches or self._recognizer is None:
            return matches
        key = f"{file_identity(video)}|{','.join(str(m.start) for m in matches)}"
        if not self._store.has(key):
            self._store.put(key, self._names(video, matches))
            self._store.save()
        names = self._store.get(key)
        places = same_spelling([place for _, place in names])
        return [replace(m, mode=mode or m.mode.title(), place=place)
                for m, (mode, _), place in zip(matches, names, places)]

    def _names(self, video: Path, matches: Sequence[Match]) -> List[Tuple[str, str]]:
        shots = [Shot(m.start + s, f"scale={BANNER_WIDTH}:-2") for m in matches for s in BANNER_SECONDS]
        names: List[Tuple[str, str]] = []
        with tempfile.TemporaryDirectory(prefix="shorts_app_partidas_") as tmp:
            images = self._grabber.grab(video, shots, Path(tmp))
            for index, match in enumerate(matches):
                best = ("", "")
                for image in images[index * len(BANNER_SECONDS):(index + 1) * len(BANNER_SECONDS)]:
                    if image is None or best[1]:
                        continue
                    boxes = self._recognizer.read(image)
                    found = label_below([(b.text, b.left, b.top, b.right, b.bottom) for b in boxes], match.mode)
                    read = [tidy(self._spaced(image, boxes[i])) for i in found]
                    best = (read[0], read[1] if len(read) > 1 else "") if read else best
                names.append(best)
        return names

    def _spaced(self, image: Path, line: TextLine) -> str:
        """El texto de la línea palabra a palabra: entero, el lector junta «STORMPOINT»."""
        ink, height = ink_columns(image, line)
        spans = word_spans(ink, height)
        if len(spans) < 2:
            return line.text
        words = self._recognizer.read_boxes(image, [replace(line, left=line.left + a, right=line.left + b)
                                                    for a, b in spans])
        joined = " ".join(w.strip() for w in words)
        same = joined.replace(" ", "").lower() == line.text.replace(" ", "").lower()
        return joined if same else line.text      # si al partir se lee otra cosa, lo de la línea entera


def ink_columns(image: Path, line: TextLine) -> Tuple[List[bool], int]:
    """Qué columnas de la línea tienen letra y el alto de las letras ([], 0 si no se puede mirar)."""
    try:
        import cv2
    except ImportError:
        return [], 0
    picture = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    crop = None if picture is None else picture[max(0, int(line.top)):int(line.bottom),
                                                max(0, int(line.left)):int(line.right)]
    if crop is None or crop.size == 0:
        return [], 0
    _, letters = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    rows = (letters > 0).any(axis=1).nonzero()[0]
    height = int(rows[-1] - rows[0] + 1) if len(rows) else 0
    return [bool(v) for v in (letters > 0).any(axis=0)], height
