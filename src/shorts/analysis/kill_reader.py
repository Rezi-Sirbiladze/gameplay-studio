"""Lee en pantalla los avisos de tus bajas («KNOCKED DOWN Fulano»…) con RapidOCR.

Los avisos salen en la mitad central, bajo la mira, 3-4 s: basta un fotograma cada 2 s de esa
franja. Leer es lento (unos 10 min por hora y media de vídeo), así que primero se miran los
minutos con más disparos: si ahí no hay ni una baja, el juego no las anuncia y no se sigue. Solo
en vídeos con HUD (un juego de disparos lo tiene) y una vez por vídeo: se guarda junto a la
caché del análisis. Sin `rapidocr_onnxruntime`, los Shorts salen como siempre.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

from ..config import KillSettings
from ..ffmpeg import FFmpeg, FFmpegError
from ..planning.kills import Kill, kill_rival, kills, own_kills

SKIP_FRAMES = ("-skip_frame", "noref", "-skip_loop_filter", "all")
Reading = Tuple[float, List[str]]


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
                 read_lines: Optional[Callable[[Path], List[str]]] = None,
                 log: Callable[[str], None] = print) -> None:
        self._ffmpeg = ffmpeg
        self._s = settings or KillSettings()
        self._read_lines = read_lines or _RapidOcrLines()
        self._log = log

    def read(self, video: Path, playing: Sequence[bool], loudness: Sequence[float],
             hud: Sequence[float], shots: Sequence[int] = ()) -> List[Kill]:
        blocks = blocks_to_read(playing, loudness, self._s, shots)
        first, rest = blocks[:self._s.probe_blocks], blocks[self._s.probe_blocks:]
        with tempfile.TemporaryDirectory(prefix="shorts_bajas_") as tmp, \
                ThreadPoolExecutor(max_workers=self._s.workers) as pool:
            def block(start: int) -> List[Reading]:
                return self._block(video, Path(tmp) / str(start), start, len(playing))
            readings = [r for part in pool.map(block, first) for r in part]
            if any(kill_rival(line) for _, lines in readings for line in lines):
                for done, part in enumerate(pool.map(block, rest), start=len(first) + 1):
                    readings += part
                    if done % 10 == 0:
                        self._log(f"  Tus bajas: {done}/{len(blocks)} trozos leídos.")
        return own_kills(kills(readings), hud, self._s.min_hud, self._s.hud_around)

    def _block(self, video: Path, folder: Path, start: int, total: int) -> List[Reading]:
        s = self._s
        try:
            shots = self._ffmpeg.sample_frames(video, folder, start, min(s.block, total - start), s.width, False,
                                               s.every, SKIP_FRAMES, s.crop)
        except (FFmpegError, OSError):
            return []
        readings = []
        for second, image in shots:
            readings.append((second, self._read_lines(image)))
            image.unlink(missing_ok=True)
        return readings


class _RapidOcrLines:
    """Las líneas de texto de una imagen. Un lector por hilo, sin agrandar la imagen (la opción
    normal la agranda y tarda cuatro veces más)."""

    def __init__(self) -> None:
        self._local = threading.local()

    def __call__(self, image: Path) -> List[str]:
        engine = getattr(self._local, "engine", None)
        if engine is None:
            from rapidocr_onnxruntime import RapidOCR
            engine = self._local.engine = RapidOCR(det_limit_side_len=640, det_limit_type="max",
                                                   intra_op_num_threads=2, inter_op_num_threads=1)
        result, _ = engine(str(image), use_cls=False)
        return [str(text) for _box, text, _confidence in result or []]


# --- lo leído, junto a la caché del análisis ------------------------------------------------------
def kills_path(output_dir: Path, video: Path) -> Path:
    return output_dir / ".cache" / f"{video.stem}.bajas.json"


def save_kills(output_dir: Path, video: Path, found: Sequence[Kill]) -> None:
    path = kills_path(output_dir, video)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"video": video.name, "size": video.stat().st_size,
                                     "bajas": [[k.second, k.rival] for k in found]}, ensure_ascii=False),
                         encoding="utf-8")
    os.replace(temporary, path)     # nunca a medio escribir


def saved_kills(output_dir: Path, video: Path) -> Optional[List[Kill]]:
    """Las bajas ya leídas de `video` en esa salida; None si no se han buscado."""
    try:
        data = json.loads(kills_path(output_dir, video).read_text(encoding="utf-8"))
        if data["size"] != video.stat().st_size:
            return None
        return [Kill(int(s), str(r)) for s, r in data["bajas"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None
