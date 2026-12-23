"""`VideoInspector` que usa la capa de ffmpeg del motor en un hilo de fondo."""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from shorts.ffmpeg import FFmpeg, FFmpegError

from ..domain import VideoInfo
from .contracts import VideoInspector

THUMBNAIL_WIDTH = 1280        # la portada de inicio la enseña en grande
THUMBNAIL_POSITION = 0.15   # fracción del vídeo: evita logos y pantallas negras del principio

Callback = Callable[[Optional[VideoInfo], str], None]


class _Bridge(QObject):
    """Devuelve el resultado al hilo de la UI (las señales de Qt cruzan hilos de forma segura)."""

    done = Signal(object, object, str)


class _InspectTask(QRunnable):
    def __init__(self, ffmpeg: FFmpeg, video: Path, thumbs_dir: Path, bridge: _Bridge,
                 callback: Callback) -> None:
        super().__init__()
        self._ffmpeg, self._video, self._thumbs_dir = ffmpeg, video, thumbs_dir
        self._bridge, self._callback = bridge, callback

    def run(self) -> None:
        try:
            result = (self._inspect(), "")
        except (FFmpegError, OSError) as exc:
            result = (None, str(exc))
        try:
            self._bridge.done.emit(self._callback, *result)
        except RuntimeError:
            pass   # la app se cerró mientras se leía el vídeo: ya no hay a quién avisar

    def _inspect(self) -> VideoInfo:
        duration = self._ffmpeg.probe_duration(self._video)
        stat = self._video.stat()
        key = hashlib.sha1(f"{self._video.resolve()}|{stat.st_size}|{stat.st_mtime}".encode()).hexdigest()
        thumb = self._thumbs_dir / f"{key[:16]}_{THUMBNAIL_WIDTH}.jpg"
        if not thumb.exists():
            try:
                self._thumbs_dir.mkdir(parents=True, exist_ok=True)
                self._ffmpeg.run(["-ss", f"{duration * THUMBNAIL_POSITION:.1f}", "-i", str(self._video),
                                  "-frames:v", "1", "-vf", f"scale={THUMBNAIL_WIDTH}:-2", str(thumb)])
            except FFmpegError:
                thumb = None  # sin miniatura, pero el vídeo vale
        return VideoInfo(self._video, int(duration), stat.st_size, thumb)


class FFmpegVideoInspector(VideoInspector):
    def __init__(self, ffmpeg: Optional[FFmpeg] = None, thumbs_dir: Optional[Path] = None) -> None:
        self._ffmpeg = ffmpeg or FFmpeg()
        self._thumbs_dir = thumbs_dir or Path(tempfile.gettempdir()) / "shorts_app_miniaturas"
        self._pool = QThreadPool.globalInstance()
        self._bridge = _Bridge()
        self._bridge.done.connect(lambda callback, info, error: callback(info, error))

    def inspect(self, video: Path, on_done: Callback) -> None:
        self._pool.start(_InspectTask(self._ffmpeg, video, self._thumbs_dir, self._bridge, on_done))
