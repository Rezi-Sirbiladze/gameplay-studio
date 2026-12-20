"""`BossNameReader` con el análisis guardado del motor, ffmpeg y un lector de texto.

Por cada combate que aún se llama «Jefe N» (una sola llamada a ffmpeg por combate, ver
`frame_grabber`): elige unos fotogramas en los que se ve la barra
(`domain.boss_names.fight_samples`), recorta con ffmpeg la franja de alrededor de la barra,
la lee con el `TextRecognizer` y se queda con el nombre que más se repite. Solo lee el vídeo:
los recortes van a una carpeta temporal que se borra al terminar.
"""
from __future__ import annotations

import struct
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from shorts.analysis.frame_analyzers import BOSS_ROW_BUCKETS

from ..domain.boss_names import FightSample, fight_samples, fight_seconds, pick_line, unnamed_fights, vote
from ..domain.chapters import VideoChapters
from .contracts import BossNameReader, TextRecognizer
from .frame_grabber import FrameGrabber, Shot, pad_filter
from .json_cache import JsonCache, file_identity
from .signals_lookup import find_signals

# Se lee a anchos fijos (mismo tamaño de letra sea cual sea el vídeo), alternando entre dos:
# el lector a veces pega palabras a un tamaño y no al otro, y la votación se queda con la
# versión con espacios.
READ_WIDTHS = (1280, 1600)
PADDING = 24             # px de margen negro: el lector no ve el texto pegado al borde


class OcrBossNameReader(BossNameReader):
    def __init__(self, recognizer: Optional[TextRecognizer], grabber: Optional[FrameGrabber] = None) -> None:
        self._recognizer = recognizer
        self._grabber = grabber or FrameGrabber()

    @property
    def available(self) -> bool:
        return self._recognizer is not None

    def read(self, video: Path, output_dir: Optional[Path], chapters: VideoChapters,
             force: bool = False) -> Dict[int, str]:
        found = find_signals(video, output_dir)
        if self._recognizer is None or found is None:
            return {}
        rows = found[0].boss_row
        seconds = fight_seconds(chapters.chapters, chapters.duration)
        names: Dict[int, str] = {}
        with tempfile.TemporaryDirectory(prefix="shorts_app_ocr_") as tmp:
            for group in unnamed_fights(chapters.chapters):
                samples = fight_samples(seconds.get(group, []), rows, BOSS_ROW_BUCKETS)
                images = self._grab_all(video, samples, Path(tmp) / str(group))
                name = vote(self._read(image, sample) for image, sample in zip(images, samples))
                if name:
                    names[group] = name
        return names

    def _grab_all(self, video: Path, samples: List[FightSample], directory: Path) -> List[Optional[Path]]:
        """Todos los recortes de un combate con una sola llamada a ffmpeg."""
        shots = []
        for i, sample in enumerate(samples):
            b = sample.band
            shots.append(Shot(sample.second,
                              f"scale={READ_WIDTHS[i % len(READ_WIDTHS)]}:-2,"
                              f"crop=iw*{b.right - b.left:.4f}:ih*{b.bottom - b.top:.4f}"
                              f":iw*{b.left:.4f}:ih*{b.top:.4f},{pad_filter(PADDING)}"))
        return self._grabber.grab(video, shots, directory)

    def _read(self, image: Optional[Path], sample: FightSample) -> Optional[str]:
        if image is None:
            return None
        lines = self._recognizer.read(image)
        band_height = png_height(image) - 2 * PADDING
        return pick_line(lines, PADDING + sample.band.bar * band_height)


def png_height(image: Path) -> int:
    """Alto de un PNG leyendo su cabecera (IHDR), sin cargar la imagen."""
    with image.open("rb") as f:
        header = f.read(24)
    return struct.unpack(">I", header[20:24])[0]


class CachedBossNameReader(BossNameReader):
    """Decorador: guarda en un JSON lo leído por combate (vídeo + tamaño + inicio del combate).

    Así, si un jefe no se pudo leer, no se vuelve a pasar el OCR (≈ 1 min) cada vez que se abre
    la app: solo al pulsar el botón (`force`) o si cambian los capítulos de ese combate."""

    VERSION = 1     # súbelo si cambia cómo se leen los nombres: lo guardado antes se ignora

    def __init__(self, inner: BossNameReader, file: Path) -> None:
        self._inner = inner
        self._store = JsonCache(file)

    @property
    def available(self) -> bool:
        return self._inner.available

    def read(self, video: Path, output_dir: Optional[Path], chapters: VideoChapters,
             force: bool = False) -> Dict[int, str]:
        keys = {group: self._key(video, chapters, group) for group in unnamed_fights(chapters.chapters)}
        known = {} if force else {g: self._store.get(k) for g, k in keys.items() if self._store.has(k)}
        if len(known) < len(keys):
            found = self._inner.read(video, output_dir, chapters)
            for group, key in keys.items():
                if group not in known:
                    known[group] = found.get(group, "")
                    self._store.put(key, known[group])
            self._store.save()
        return {group: name for group, name in known.items() if name}

    def _key(self, video: Path, chapters: VideoChapters, group: int) -> str:
        start = min((c.start for c in chapters.chapters if c.group == group and c.kind.value == "jefe"), default=-1)
        return f"v{self.VERSION}|{file_identity(video)}|{group}|{start}"
