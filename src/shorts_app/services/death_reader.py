"""`DeathReader` con ffmpeg y el lector de texto: busca en todo el vídeo los carteles de
muerte («Wasted», «You died»…).

Un fotograma por segundo (los carteles se ven 2-4 s), pequeño y sin decodificar los
fotogramas que no hacen falta (`-skip_frame noref`); en cada uno solo se BUSCAN cajas de texto
(rápido) y se LEE el fotograma cuando aparece una caja grande nueva (`BoxMemory`: el HUD
fijo no cuenta). Lento (unos 10 min por hora y media de vídeo): se guarda por vídeo.
"""
from __future__ import annotations

import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional, Tuple

from shorts.ffmpeg import FFmpeg, FFmpegError

from ..domain.deaths import MENU_BOXES, SignMemory, all_deaths, death_seconds, menu_ranges
from ..domain.matches import lost_seconds, match_results, won_seconds
from .contracts import DeathReader, TextRecognizer
from .json_cache import JsonCache, file_identity
from .zone_name_reader import png_size

DEATH_WIDTH = 640
DEATH_EVERY = 1.0
CHUNK = 300
SKIP_FRAMES = ("-skip_frame", "noref", "-skip_loop_filter", "all")   # 1440p: 37 s → 24 s cada 5 min
TEXT_KEEP = MENU_BOXES // 2     # se guardan los segundos con al menos esta cantidad de texto
DECODERS = 2               # ffmpeg sacando fotogramas a la vez (el lector va detrás)


class OcrDeathReader(DeathReader):
    def __init__(self, recognizer: Optional[TextRecognizer], ffmpeg: Optional[FFmpeg] = None) -> None:
        self._recognizer = recognizer
        self._ffmpeg = ffmpeg or FFmpeg()

    @property
    def available(self) -> bool:
        return self._recognizer is not None

    def known(self, video: Path) -> Optional[List[int]]:
        return None

    def read(self, video: Path) -> List[int]:
        return self.scan(video)[0]

    def scan(self, video: Path) -> Tuple[List[int], List[Tuple[int, int]], List[Tuple[float, str]]]:
        """Las muertes y fallos, los segundos con bastante texto (`(segundo, cajas)`, de paso: ya
        se buscan las cajas; de ellos salen los menús, `menu_ranges`) y los carteles grandes
        leídos (de ellos, los resultados de las partidas), sin volver a buscar."""
        if self._recognizer is None:
            return [], [], []
        counts: List[Tuple[int, int]] = []     # (segundo, cajas de texto): para los menús
        duration = int(self._ffmpeg.probe_duration(video))
        readings: List[Tuple[float, str]] = []
        memory = SignMemory()
        starts = list(range(0, duration, CHUNK))
        with tempfile.TemporaryDirectory(prefix="shorts_app_muertes_") as tmp, \
                ThreadPoolExecutor(max_workers=DECODERS) as decoder:
            sample = lambda index: self._sample(video, Path(tmp) / str(index), starts[index], duration)
            pending = [decoder.submit(sample, i) for i in range(min(DECODERS, len(starts)))]
            for index in range(len(starts)):     # mientras se leen unos, ffmpeg saca los siguientes
                shots = pending.pop(0).result()
                if index + DECODERS < len(starts):
                    pending.append(decoder.submit(sample, index + DECODERS))
                for second, image in shots:
                    width, height = png_size(image)
                    found = self._recognizer.locate(image)
                    counts.append((int(second), len(found)))
                    fresh = memory.fresh([(b.left / width, b.top / height, b.right / width, b.bottom / height)
                                          for b in found])
                    if fresh:      # solo esas cajas, en orden de lectura: «You» «died» → «You died»
                        boxes = sorted((found[k] for k in fresh), key=lambda b: (round(b.top / height, 1), b.left))
                        readings.append((second, " ".join(self._recognizer.read_boxes(image, boxes))))
                    image.unlink(missing_ok=True)
        return death_seconds(readings), [(s, n) for s, n in counts if n >= TEXT_KEEP], readings

    def _sample(self, video: Path, directory: Path, start: int, duration: int) -> List[Tuple[float, Path]]:
        try:
            return self._ffmpeg.sample_frames(video, directory, start, min(CHUNK, duration - start),
                                              DEATH_WIDTH, False, DEATH_EVERY, SKIP_FRAMES)
        except (FFmpegError, OSError):
            return []


class CachedDeathReader(DeathReader):
    """Decorador: lo encontrado se guarda en un JSON (vídeo + tamaño); no se repite."""

    VERSION = 5     # 2: se leen solo los recortes (encuentra más: gta3 9 a 13:45); 3: y los fallos;
                    # 4: y los menús; 5: el texto de cada segundo ({"muertes": […], "texto": [[s, cajas]…]};
                    # y, desde la 0.72, "carteles": [[s, texto]…]; sin ellos vale igual)

    def __init__(self, inner: DeathReader, file: Path) -> None:
        self._inner = inner
        self._store = JsonCache(file)

    @property
    def available(self) -> bool:
        return self._inner.available

    def known(self, video: Path) -> Optional[List[int]]:
        key = self._key(video)
        if not self._store.has(key):
            return None
        return all_deaths([int(s) for s in self._store.get(key)["muertes"]], self.results(video))

    def signs(self, video: Path) -> List[Tuple[float, str]]:
        entry = self._store.get(self._key(video)) or {}
        return [(float(s), str(text)) for s, text in entry.get("carteles", [])]

    def results(self, video: Path) -> List[int]:
        return lost_seconds(match_results(self.signs(video)))

    def wins(self, video: Path) -> List[int]:
        return won_seconds(match_results(self.signs(video)))

    def menus(self, video: Path) -> List[Tuple[int, int]]:
        key = self._key(video)
        if not self._store.has(key):
            return []
        return menu_ranges([(int(s), int(n)) for s, n in self._store.get(key)["texto"]], 10 ** 9)

    def read(self, video: Path) -> List[int]:
        found = self.known(video)
        if found is None:
            scan = getattr(self._inner, "scan", None)
            deaths, text, signs = scan(video) if scan else (self._inner.read(video), [], [])
            self._store.put(self._key(video), {"muertes": deaths, "texto": [list(t) for t in text],
                                               "carteles": [[s, line] for s, line in signs if line.strip()]})
            self._store.save()
            found = self.known(video) or []
        return found

    def _key(self, video: Path) -> str:
        return f"v{self.VERSION}|{file_identity(video)}"
