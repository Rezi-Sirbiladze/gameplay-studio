"""Lee en pantalla los avisos de tus bajas («KNOCKED DOWN Fulano»…), tus ayudas, cuándo te tumban y
cuándo disparas.

Los avisos salen en la mitad central, bajo la mira, 3-4 s: basta un fotograma cada 2 s de esa
franja. En la misma imagen van pegadas dos esquinas: el registro de bajas (tu nombre a un lado o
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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

from ..config import KillSettings
from ..ffmpeg import FFmpeg, FFmpegError
from ..planning.ammo import firing_seconds, still_seconds
from ..planning.damage import hit_seconds
from ..planning.kill_feed import (FeedLine, TextBox, feed_falls, feed_kills, feed_lines, player_name, with_feed_falls,
                                  with_feed_kills)
from ..planning.kills import Kill, Notices, assist_rival, downs, kill_rival, kills, own_kills, says_down

SKIP_FRAMES = ("-skip_frame", "noref", "-skip_loop_filter", "all")


@dataclass(frozen=True)
class Reading:
    """Lo leído en un fotograma, cada cosa de su zona."""
    second: float
    notices: List[str] = field(default_factory=list)
    feed: List[FeedLine] = field(default_factory=list)
    ammo: List[TextBox] = field(default_factory=list)
    corner: List[TextBox] = field(default_factory=list)      # todo lo de la zona del registro (el daño va ahí)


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
             hud: Sequence[float], shots: Sequence[int] = ()) -> Notices:
        blocks = blocks_to_read(playing, loudness, self._s, shots)
        first, rest = blocks[:self._s.probe_blocks], blocks[self._s.probe_blocks:]
        with tempfile.TemporaryDirectory(prefix="shorts_bajas_") as tmp, \
                ThreadPoolExecutor(max_workers=self._s.workers) as pool:
            def block(start: int) -> List[Reading]:
                return self._block(video, Path(tmp) / str(start), start, len(playing))
            readings = [r for part in pool.map(block, first) for r in part]
            if any(kill_rival(line) for reading in readings for line in reading.notices):
                for done, part in enumerate(pool.map(block, rest), start=len(first) + 1):
                    readings += part
                    if done % 10 == 0:
                        self._log(f"  Tus bajas: {done}/{len(blocks)} trozos leídos.")
        return self._notices(sorted(readings, key=lambda r: r.second), hud)

    def _notices(self, readings: Sequence[Reading], hud: Sequence[float]) -> Notices:
        """Une lo del centro de la pantalla con lo del registro de bajas."""
        own = lambda found: own_kills(found, hud, self._s.min_hud, self._s.hud_around)
        center = [(r.second, r.notices) for r in readings]
        feed = [(r.second, r.feed) for r in readings]
        mine, falls = own(kills(center)), downs(center)
        name = player_name(feed, mine)
        if name:
            mine = with_feed_kills(mine, own(feed_kills(feed, name)))
            falls = with_feed_falls(falls, feed_falls(feed, name),
                                    {r.second: any(map(says_down, r.notices)) for r in readings})
        ammo = [(r.second, r.ammo) for r in readings]
        return Notices(tuple(mine), tuple(own(kills(center, assist_rival))), tuple(falls),
                       tuple(firing_seconds(ammo)), tuple(still_seconds(ammo)),
                       tuple(hit_seconds([(r.second, r.corner) for r in readings])))

    def _block(self, video: Path, folder: Path, start: int, total: int) -> List[Reading]:
        s = self._s
        try:
            shots = self._ffmpeg.sample_frames(video, folder, start, min(s.block, total - start), s.width, False,
                                               s.every, SKIP_FRAMES, s.center.crop,
                                               (s.feed.crop, s.ammo.crop))
        except (FFmpegError, OSError):
            return []
        readings = []
        for second, image in shots:
            readings.append(self._sorted_by_zone(second, image))
            image.unlink(missing_ok=True)
        return readings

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
