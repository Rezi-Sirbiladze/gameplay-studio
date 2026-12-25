"""`ZoneNameReader` con ffmpeg y un lector de texto: carteles de zona en los tramos de explorar
y títulos (misiones) al empezar cada cinemática.

Cómo, de más barato a más caro:
1. Por cada tramo de explorar (y los primeros segundos de cada cinemática), ffmpeg saca sus fotogramas clave (sin decodificar el resto: un
   vídeo de 1 h en pocos segundos). Si el vídeo tiene los fotogramas clave muy separados
   (un cartel dura ~4 s y se podría escapar), uno cada `SAMPLE_EVERY` s decodificando.
2. En cada fotograma solo se BUSCAN las cajas de texto (`locate`, rápido) y se descartan los
   que no tienen ninguna caja grande NUEVA (`domain.zone_names.BoxMemory`: el HUD fijo no cuenta).
3. Solo esos pocos se LEEN (`read`) y de ahí salen los avistamientos; `zone_events` los junta.
Solo lee el vídeo: los fotogramas van a una carpeta temporal que se borra al terminar.
"""
from __future__ import annotations

import struct
import tempfile
import threading
from pathlib import Path
from typing import List, Optional, Tuple

from shorts.ffmpeg import FFmpeg, FFmpegError

from ..domain.chapters import VideoChapters
from ..domain.notices import MissionEvent, loading_zones, mission_events, parse_notice, tidy_missions
from ..domain.zone_names import (LOADING, MAX_BOXES, MISSION, BoxMemory, Sighting, ZoneEvent, classify_events,
                                 has_title_box, opening_ranges, scan_ranges, title_lines, zone_events)
from .contracts import ReadingStopped, TextRecognizer, ZoneNameReader
from .json_cache import JsonCache, file_identity
from .chapter_detector import cinematic_openings
from .signals_lookup import find_signals

READ_WIDTH = 960           # para leer bien el cartel; el detector rápido lo reduce a 640
MAX_KEYFRAME_GAP = 2.5     # s: con fotogramas clave más separados se muestrea decodificando
CHUNK = 300               # s de vídeo por llamada a ffmpeg
SAMPLE_EVERY = 1.5         # s entre fotogramas cuando se decodifica
NOTICE_MIN_HEIGHT = 0.02    # avisos de misión y nombres de la pantalla de carga: letra de subtítulo
                            # (Witcher 1: 0,026-0,037 del alto), más pequeña que un cartel de zona
OPENING_SAMPLE_EVERY = 0.25  # s entre fotogramas al principio de una cinemática (títulos animados:
                            # GTA 3 «Grand Theft Aero» se lee bien en un solo fotograma a 0,5 s)


class OcrZoneNameReader(ZoneNameReader):
    def __init__(self, recognizer: Optional[TextRecognizer], ffmpeg: Optional[FFmpeg] = None) -> None:
        self._recognizer = recognizer
        self._ffmpeg = ffmpeg or FFmpeg()
        self._stopped = threading.Event()

    @property
    def available(self) -> bool:
        return self._recognizer is not None

    def stop(self) -> None:
        self._stopped.set()

    def read(self, video: Path, output_dir: Optional[Path], chapters: VideoChapters,
             force: bool = False) -> List[ZoneEvent]:
        if self._recognizer is None:
            return []
        self._stopped.clear()
        found = find_signals(video, output_dir)
        brightness = found[0].brightness if found else []
        openings = cinematic_openings(found[0]) if found else []
        gap = self._ffmpeg.keyframe_gap(video)
        keyframes_only = 0 < gap <= MAX_KEYFRAME_GAP
        sightings: List[Sighting] = []
        small: List[Tuple[float, str]] = []      # textos pequeños nuevos: avisos y pantallas de carga
        frames = 0
        with tempfile.TemporaryDirectory(prefix="shorts_app_zonas_") as tmp:
            for index, (start, end) in enumerate(_chunks(scan_ranges(chapters.chapters, chapters.duration, openings))):
                try:
                    shots = self._ffmpeg.sample_frames(video, Path(tmp) / str(index), start, end - start,
                                                       READ_WIDTH, keyframes_only, SAMPLE_EVERY)
                except (FFmpegError, OSError):
                    continue
                frames += len(shots)
                memory, notices = BoxMemory(), BoxMemory(NOTICE_MIN_HEIGHT)
                for second, image in shots:
                    sightings += self._sightings(second, image, memory, notices, small)
                    image.unlink(missing_ok=True)       # no acumular miles de PNG en disco
            # Los títulos de misión entran con una animación y se leen bien solo 1-2 s (GTA 3:
            # «'Grand Theft Aero'»): el principio de cada cinemática se mira más a menudo.
            for index, (start, end) in enumerate(opening_ranges(chapters.chapters, chapters.duration, openings)):
                try:
                    shots = self._ffmpeg.sample_frames(video, Path(tmp) / f"titulo{index}", start, end - start,
                                                       READ_WIDTH, False, OPENING_SAMPLE_EVERY)
                except (FFmpegError, OSError):
                    continue
                frames += len(shots)
                for second, image in shots:
                    sightings += self._sightings(second, image, None)   # sin HUD: todo cuenta
                    image.unlink(missing_ok=True)
            # Los avisos también salen en conversaciones y escenas («Quest Completed» al acabar de
            # hablar, Witcher 1 a 1:00:14): ahí solo se buscan las cajas pequeñas (rápido).
            scanned = scan_ranges(chapters.chapters, chapters.duration, openings)
            for index, (start, end) in enumerate(_chunks(_gaps(scanned, chapters.duration))):
                try:
                    shots = self._ffmpeg.sample_frames(video, Path(tmp) / f"resto{index}", start, end - start,
                                                       READ_WIDTH, keyframes_only, SAMPLE_EVERY)
                except (FFmpegError, OSError):
                    continue
                notices_memory = BoxMemory(NOTICE_MIN_HEIGHT)
                for second, image in shots:
                    self._small_texts(second, image, self._recognizer.locate(image), notices_memory, small)
                    image.unlink(missing_ok=True)
        events = classify_events(zone_events(sightings, frames, brightness), chapters.chapters, openings)
        notices = [n for n in (parse_notice(s, text) for s, text in small) if n is not None]
        events += [ZoneEvent(e.second, e.name, MISSION) for e in mission_events(notices)]
        if found:
            events += [ZoneEvent(e.second, e.name, LOADING) for e in loading_zones(small, found[0].scene, found[0].hud)]
        return sorted(events, key=lambda e: e.second)

    def _small_texts(self, second: float, image: Path, boxes, notices: BoxMemory,
                     small: List[Tuple[float, str]]) -> None:
        """Lee las cajas pequeñas (avisos, nombres de la pantalla de carga) y las apunta en `small`.
        Todas, no solo las nuevas: un aviso que sustituye a otro en el mismo sitio parece fijo.
        Leer solo el recorte cuesta ~10 ms por caja."""
        self._check_stopped()
        width, height = png_size(image)
        tall = notices.tall(boxes, width, height)
        if tall and len(boxes) <= MAX_BOXES:      # con muchas cajas es un menú
            small += [(second, text) for text in self._recognizer.read_boxes(image, tall) if text.strip()]

    def _sightings(self, second: float, image: Path, memory: Optional[BoxMemory],
                   notices: Optional[BoxMemory] = None,
                   small: Optional[List[Tuple[float, str]]] = None) -> List[Sighting]:
        """`memory` None: el principio de una cinemática, donde no hay HUD; un título que se
        queda quieto unos segundos no se toma por HUD fijo. `notices`: memoria de los textos
        pequeños; los nuevos se leen (solo su recorte, rápido) y se apuntan en `small`."""
        self._check_stopped()
        width, height = png_size(image)
        boxes = self._recognizer.locate(image)
        if notices is not None and small is not None:
            self._small_texts(second, image, boxes, notices, small)
        if not (has_title_box(boxes, width, height) if memory is None else memory.worth_reading(boxes, width, height)):
            return []
        return [Sighting(second, line.text, line.confidence)
                for line in title_lines(self._recognizer.read(image), width, height)]

    def _check_stopped(self) -> None:
        if self._stopped.is_set():
            raise ReadingStopped()


def _gaps(ranges: List[Tuple[int, int]], duration: int) -> List[Tuple[int, int]]:
    """Lo que queda del vídeo fuera de `ranges` (ordenados y sin solaparse)."""
    gaps, last = [], 0
    for start, end in ranges:
        if start > last:
            gaps.append((last, start))
        last = max(last, end)
    return gaps + ([(last, duration)] if duration > last else [])


def _chunks(ranges: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    """Tramos de como mucho `CHUNK` s: así nunca hay cientos de PNG a la vez en el disco."""
    return [(a, min(a + CHUNK, end)) for start, end in ranges for a in range(start, end, CHUNK)]


def png_size(image: Path) -> Tuple[int, int]:
    """Ancho y alto de un PNG leyendo su cabecera (IHDR), sin cargar la imagen."""
    with image.open("rb") as f:
        header = f.read(24)
    return struct.unpack(">II", header[16:24])


class CachedZoneNameReader(ZoneNameReader):
    """Decorador: guarda en un JSON lo leído (vídeo + tamaño + tramos de explorar).

    Leer las zonas cuesta minutos: no se repite al volver a abrir la app, solo al pulsar el
    botón (`force`) o si cambian los tramos de explorar."""

    VERSION = 6     # 6: avisos también en escenas y conversaciones; 5: avisos seguidos en el mismo sitio; 4: avisos de misión y nombres de pantalla de carga. Súbelo si cambia cómo se reconocen los carteles: lo guardado antes se ignora

    def __init__(self, inner: ZoneNameReader, file: Path) -> None:
        self._inner = inner
        self._store = JsonCache(file)

    @property
    def available(self) -> bool:
        return self._inner.available

    def stop(self) -> None:
        self._inner.stop()

    def read(self, video: Path, output_dir: Optional[Path], chapters: VideoChapters,
             force: bool = False) -> List[ZoneEvent]:
        found = find_signals(video, output_dir)
        ranges = scan_ranges(chapters.chapters, chapters.duration, cinematic_openings(found[0]) if found else [])
        key = f"v{self.VERSION}|{file_identity(video)}|" + ",".join(f"{a}-{b}" for a, b in ranges)
        if force or not self._store.has(key):
            events = self._inner.read(video, output_dir, chapters, force)
            self._store.put(key, [[e.second, e.name, e.kind, e.opening, e.seen] for e in events])
            self._store.put(self._latest(video), key)
            self._store.save()
        elif self._store.get(self._latest(video)) != key:
            self._store.put(self._latest(video), key)
            self._store.save()
        return [ZoneEvent(int(item[0]), str(item[1]), *[str(k) for k in item[2:3]], *[int(n) for n in item[3:5]])
                for item in self._store.get(key)]

    def notices(self, video: Path) -> List[int]:
        """Los avisos de misión de la última lectura de este vídeo (sin leer nada)."""
        key = self._store.get(self._latest(video))
        if key is None:      # leído antes de guardar cuál fue la última: cualquiera de este vídeo
            prefix = f"v{self.VERSION}|{file_identity(video)}|"
            key = next((k for k in reversed(self._store.keys()) if k.startswith(prefix)), None)
        if key is None or not self._store.has(key):
            return []
        missions = [MissionEvent(int(item[0]), str(item[1])) for item in self._store.get(key)
                    if len(item) > 2 and item[2] == MISSION]
        return [e.second for e in tidy_missions(missions)]

    def _latest(self, video: Path) -> str:
        return f"v{self.VERSION}|{file_identity(video)}|ultima"
