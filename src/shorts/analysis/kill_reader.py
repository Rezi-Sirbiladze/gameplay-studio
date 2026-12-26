"""Lee en pantalla los avisos de tus bajas («KNOCKED DOWN Fulano»…), tus ayudas, cuándo te tumban y
cuándo disparas.

Los avisos salen en la mitad central, bajo la mira, 3-4 s: basta un fotograma cada 2 s de esa
franja. Tras los disparos se mira también el segundo de en medio, por si el aviso se tapa antes (Apex 78:
2 bajas perdidas o apuntadas 9 s tarde). En la misma imagen van pegadas dos esquinas: el registro de bajas (tu nombre a un lado o
al otro: `planning.kill_feed`) y el contador de balas (`planning.ammo`).
Sobre el registro suele ir el daño que llevas hecho (`planning.damage`). Leer es lento (unos 10 min por hora y media de vídeo), así que primero se miran los
minutos con más disparos: si ahí no hay ni una baja, el juego no las anuncia y no se sigue. Solo
en vídeos con HUD (un juego de disparos lo tiene) y una vez por vídeo: se guarda junto a la
caché del análisis. Sin `rapidocr_onnxruntime`, los Shorts salen como siempre.
"""
from __future__ import annotations

import json
import os
import struct
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ..config import KillSettings
from ..ffmpeg import FFmpeg, FFmpegError
from ..planning.ammo import firing_seconds, still_seconds
from ..planning.damage import hit_seconds
from ..planning.kill_feed import (FeedLine, TextBox, feed_falls, feed_kills, feed_lines, player_name, with_feed_falls,
                                  with_feed_kills)
from ..planning.kills import Kill, Notices, assist_rival, downs, kill_rival, kills, own_kills, says_down

SKIP_FRAMES = ("-skip_frame", "noref", "-skip_loop_filter", "all")
PARTIAL_VERSION = 2        # subir si cambia lo que se guarda de cada trozo o cómo se lee


@dataclass(frozen=True)
class Reading:
    """Lo leído en un fotograma, cada cosa de su zona."""
    second: float
    notices: List[str] = field(default_factory=list)
    feed: List[FeedLine] = field(default_factory=list)
    ammo: List[TextBox] = field(default_factory=list)
    corner: List[TextBox] = field(default_factory=list)      # todo lo de la zona del registro (el daño va ahí)
    closer: bool = False     # de los de en medio (`closer_seconds`)


def available() -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec("rapidocr_onnxruntime") is not None
    except (ImportError, ValueError):
        return False


def blocks_to_read(playing: Sequence[bool], loudness: Sequence[float], settings: KillSettings,
                   shots: Sequence[int] = ()) -> List[int]:
    """Los trozos con juego (segundo en que empieza cada uno): primero los de más golpes secos
    (disparos) y, a igualdad, los más ruidosos. Apex 75: de sus 15 bajas, 4 caen en los 8 trozos
    con más disparos y solo 1 en los 8 más ruidosos. Cachés sin golpes: solo el ruido."""
    size, total = settings.block, len(playing)
    found = []
    for start in range(0, total, size):
        seconds = [t for t in range(start, min(start + size, total)) if playing[t]]
        if len(seconds) >= settings.block_min_playing * size:
            level = [loudness[t] for t in seconds if t < len(loudness)]
            hits = sum(shots[start:start + size])
            found.append((-hits, -(sum(level) / len(level)) if level else 0.0, start))
    return [start for _, _, start in sorted(found)]


def closer_seconds(readings: Sequence[Reading], shots: Sequence[int], settings: KillSettings) -> List[float]:
    """Los segundos de en medio de dos lecturas que hay que mirar: justo tras disparar, si la lectura
    siguiente no enseña ya un aviso de baja (dura varios segundos: el de en medio sería el mismo)."""
    firing = set(firing_seconds([(r.second, r.ammo) for r in readings]))
    found = []
    for before, after in zip(readings, readings[1:]):
        middle = (before.second + after.second) / 2
        near = range(int(before.second) - 1, int(middle) + 1)
        fought = any(t in firing or (0 <= t < len(shots) and shots[t] >= settings.closer_shots) for t in near)
        if fought and not any(map(kill_rival, after.notices)):
            found.append(middle)
    return found


def has_gunfire(shots: Sequence[int], settings: KillSettings) -> bool:
    """Si en el vídeo suenan ráfagas de disparos: sin ellas no hay bajas que buscar y se ahorra la
    lectura (unos 50 s en GTA 3 9). Cachés sin la señal: se busca, como antes."""
    if not shots:
        return True
    return sum(1 for v in shots if v >= settings.burst_shots) >= settings.min_bursts


class KillReader:
    def __init__(self, ffmpeg: FFmpeg, settings: Optional[KillSettings] = None,
                 read_boxes: Optional[Callable[[Path], List[TextBox]]] = None,
                 log: Callable[[str], None] = print) -> None:
        self._ffmpeg = ffmpeg
        self._s = settings or KillSettings()
        self._read_boxes = read_boxes or _RapidOcrBoxes()
        self._log = log

    def read(self, video: Path, playing: Sequence[bool], loudness: Sequence[float],
             hud: Sequence[float], shots: Sequence[int] = (), partial: Optional["PartialReadings"] = None) -> Notices:
        """`partial`: lo que se leyó la otra vez si se paró a medias; esos trozos no se repiten."""
        blocks = blocks_to_read(playing, loudness, self._s, shots)
        first, rest = blocks[:self._s.probe_blocks], blocks[self._s.probe_blocks:]
        with tempfile.TemporaryDirectory(prefix="shorts_bajas_") as tmp, \
                ThreadPoolExecutor(max_workers=self._s.workers) as pool:
            known = partial.load() if partial else {}
            lock, done = threading.Lock(), sum(1 for start in blocks if start in known)
            self._say_progress(done, len(blocks))

            def block(start: int) -> List[Reading]:
                nonlocal done
                if start in known:
                    return known[start]
                found = self._block(video, Path(tmp) / str(start), start, len(playing), shots)
                with lock:
                    if found is not None and partial:
                        partial.add(start, found)
                    done += 1
                    self._say_progress(done, len(blocks))
                return found or []
            readings = [r for part in pool.map(block, first) for r in part]
            if any(kill_rival(line) for reading in readings for line in reading.notices):
                for part in pool.map(block, rest):
                    readings += part
        return self._notices(sorted(readings, key=lambda r: r.second), hud)

    def _say_progress(self, done: int, total: int) -> None:
        # Formato fijo: la app enseña con estas líneas por dónde va.
        self._log(f"  Tus bajas: {done}/{total} trozos leídos.")

    def _notices(self, readings: Sequence[Reading], hud: Sequence[float]) -> Notices:
        """Une lo del centro de la pantalla con lo del registro de bajas."""
        own = lambda found: own_kills(found, hud, self._s.min_hud, self._s.hud_around)
        center = [(r.second, r.notices) for r in readings]
        feed = [(r.second, r.feed) for r in readings]
        spaced = [r for r in readings if not r.closer]      # las caídas cuentan lecturas seguidas (`STANDING`)
        mine, falls = own(kills(center)), downs(center)
        name = player_name(feed, mine)
        if name:
            mine = with_feed_kills(mine, own(feed_kills(feed, name)))
            falls = with_feed_falls(falls, feed_falls(feed, name),
                                    {r.second: any(map(says_down, r.notices)) for r in spaced})
        ammo = [(r.second, r.ammo) for r in readings]
        return Notices(tuple(mine), tuple(own(kills(center, assist_rival))), tuple(falls),
                       tuple(firing_seconds(ammo)), tuple(still_seconds(ammo)),
                       tuple(hit_seconds([(r.second, r.corner) for r in readings])))

    def _block(self, video: Path, folder: Path, start: int, total: int,
               shots: Sequence[int] = ()) -> Optional[List[Reading]]:
        """Lo leído en un trozo; None si ffmpeg no pudo con él (la próxima vez se vuelve a probar)."""
        s = self._s
        try:
            # Los de en medio salen de la misma pasada: lo lento es leerlos, y solo se leen algunos.
            images = self._ffmpeg.sample_frames(video, folder, start, min(s.block, total - start), s.width, False,
                                                s.every / 2, SKIP_FRAMES, s.center.crop,
                                                (s.feed.crop, s.ammo.crop))
        except (FFmpegError, OSError):
            return None
        readings = [self._sorted_by_zone(second, image) for second, image in images[::2]]
        wanted = closer_seconds(readings, shots, s)
        for second, image in images[1::2]:
            if any(abs(second - middle) < s.every / 4 for middle in wanted):
                readings.append(replace(self._sorted_by_zone(second, image), closer=True))
        for _, image in images:
            image.unlink(missing_ok=True)
        return sorted(readings, key=lambda r: r.second)

    def _sorted_by_zone(self, second: float, image: Path) -> Reading:
        """La franja va arriba; debajo, el registro a la izquierda y las balas a la derecha."""
        s = self._s
        width, height = image_size(image)
        below = height * s.center.height / (s.center.height + s.feed.height)
        beside = width * s.feed.width / (s.feed.width + s.ammo.width)
        notices, feed, ammo = [], [], []
        for box in self._read_boxes(image):
            if (box.top + box.bottom) / 2 < below:
                notices.append(box.text)
            else:
                (feed if (box.left + box.right) / 2 < beside else ammo).append(box)
        return Reading(second, notices, feed_lines(feed), ammo, feed)


def image_size(image: Path) -> Tuple[int, int]:
    """Ancho y alto de un PNG (van en su cabecera)."""
    with image.open("rb") as fh:
        return struct.unpack(">II", fh.read(24)[16:24])


class _RapidOcrBoxes:
    """Los textos de una imagen y dónde está cada uno. Un lector por hilo, sin agrandar la imagen (la
    opción normal la agranda y tarda cuatro veces más)."""

    def __init__(self) -> None:
        self._local = threading.local()

    def __call__(self, image: Path) -> List[TextBox]:
        engine = getattr(self._local, "engine", None)
        if engine is None:
            from rapidocr_onnxruntime import RapidOCR
            engine = self._local.engine = RapidOCR(det_limit_side_len=640, det_limit_type="max",
                                                   intra_op_num_threads=2, inter_op_num_threads=1)
        result, _ = engine(str(image), use_cls=False)
        return [TextBox(str(text), min(p[0] for p in box), min(p[1] for p in box),
                        max(p[0] for p in box), max(p[1] for p in box)) for box, text, _confidence in result or []]


# --- lo leído, junto a la caché del análisis ------------------------------------------------------
def kills_path(output_dir: Path, video: Path) -> Path:
    return output_dir / ".cache" / f"{video.stem}.bajas.json"


def save_notices(output_dir: Path, video: Path, found: Notices) -> None:
    path = kills_path(output_dir, video)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"video": video.name, "size": video.stat().st_size,
                                     "bajas": [[k.second, k.rival] for k in found.kills],
                                     "ayudas": [[k.second, k.rival] for k in found.assists or ()],
                                     "caidas": list(found.downs or ()),
                                     "disparos": list(found.firing or ()),
                                     "sin_disparar": list(found.still),
                                     "golpes": list(found.hits)}, ensure_ascii=False),
                         encoding="utf-8")
    os.replace(temporary, path)     # nunca a medio escribir


class PartialReadings:
    """Los trozos ya leídos, uno por línea y según salen: si se para a medias, la próxima vez se
    sigue por donde iba (Apex 78, 25 dic: parar tiraba media hora de lectura). La primera línea dice
    de qué vídeo y con qué ajustes se leyó; si no coincide, se empieza de cero."""

    def __init__(self, output_dir: Path, video: Path, settings: KillSettings) -> None:
        self._path = output_dir / ".cache" / f"{video.stem}.bajas_a_medias.jsonl"
        reading = {name: value for name, value in asdict(settings).items()
                   if name in ("block", "every", "closer_shots", "width", "center", "feed", "ammo")}
        self._header = json.loads(json.dumps({"version": PARTIAL_VERSION, "video": video.name,
                                              "size": video.stat().st_size, "ajustes": reading}))

    def load(self) -> Dict[int, List[Reading]]:
        try:
            header, *lines = self._path.read_text(encoding="utf-8").splitlines()
            if json.loads(header) != self._header:
                return {}
        except (OSError, ValueError):
            return {}
        found = {}
        for line in lines:
            try:
                start, rows = json.loads(line)
                found[int(start)] = [_reading(row) for row in rows]
            except (ValueError, TypeError, KeyError, IndexError):
                continue            # la línea que se estaba escribiendo al parar
        return found

    def add(self, start: int, readings: Sequence[Reading]) -> None:
        try:
            if not self._same_video():
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._path.write_text(json.dumps(self._header, ensure_ascii=False), encoding="utf-8")
            with self._path.open("a", encoding="utf-8") as fh:   # el salto, delante: si la última quedó cortada
                fh.write("\n" + json.dumps([start, [_row(r) for r in readings]], ensure_ascii=False))
        except OSError:
            pass                    # disco lleno…: se sigue leyendo, solo que sin guardar

    def discard(self) -> None:
        try:
            self._path.unlink(missing_ok=True)
        except OSError:
            pass

    def _same_video(self) -> bool:
        try:
            with self._path.open(encoding="utf-8") as fh:
                return json.loads(fh.readline()) == self._header
        except (OSError, ValueError):
            return False


def _row(reading: Reading) -> list:
    boxes = lambda found: [[b.text, *(float(v) for v in (b.left, b.top, b.right, b.bottom))] for b in found]
    return [float(reading.second), reading.notices, [[f.left, f.right] for f in reading.feed],
            boxes(reading.ammo), boxes(reading.corner), reading.closer]


def _reading(row: list) -> Reading:
    second, notices, feed, ammo, corner, closer = row
    return Reading(second, notices, [FeedLine(*names) for names in feed], [TextBox(*b) for b in ammo],
                   [TextBox(*b) for b in corner], closer)


def saved_notices(output_dir: Path, video: Path) -> Optional[Notices]:
    """Los avisos ya leídos de `video` en esa salida; None si no se han buscado."""
    try:
        data = json.loads(kills_path(output_dir, video).read_text(encoding="utf-8"))
        if data["size"] != video.stat().st_size:
            return None
        named = lambda rows: tuple(Kill(int(s), str(r)) for s, r in rows)
        seconds = lambda key: tuple(int(s) for s in data[key]) if key in data else None
        return Notices(named(data["bajas"]), named(data["ayudas"]) if "ayudas" in data else None,
                       seconds("caidas"), seconds("disparos"), seconds("sin_disparar") or (),
                       seconds("golpes") or ())
    except (OSError, ValueError, KeyError, TypeError):
        return None
