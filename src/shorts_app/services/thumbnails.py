"""`ThumbnailProvider` con ffmpeg (capa del motor) en un hilo de fondo: un fotograma por Short."""
from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from shorts.ffmpeg import FFmpeg, FFmpegError

from .contracts import ThumbnailProvider

THUMBNAIL_HEIGHT = 160        # los Shorts son verticales: 90 × 160

Callback = Callable[[Path, Optional[Path]], None]


class _Bridge(QObject):
    """Devuelve el resultado al hilo de la UI."""

    done = Signal(object, object, object)


class _Task(QRunnable):
    def __init__(self, ffmpeg: FFmpeg, video: Path, second: float, directory: Path, bridge: _Bridge,
                 callback: Callback) -> None:
        super().__init__()
        self._ffmpeg, self._video, self._second, self._dir = ffmpeg, video, second, directory
        self._bridge, self._callback = bridge, callback

    def run(self) -> None:
        try:
            result: Optional[Path] = self._grab()
        except (FFmpegError, OSError):
            result = None
        try:
            self._bridge.done.emit(self._callback, self._video, result)
        except RuntimeError:
            pass   # la app se cerró mientras tanto

    def _grab(self) -> Path:
        stat = self._video.stat()
        key = f"{self._video.resolve()}|{stat.st_size}|{stat.st_mtime}|{self._second:.1f}"
        image = self._dir / f"{hashlib.sha1(key.encode()).hexdigest()[:16]}.jpg"
        if not image.exists():
            self._dir.mkdir(parents=True, exist_ok=True)
            self._ffmpeg.run(["-ss", f"{self._second:.1f}", "-i", str(self._video), "-frames:v", "1",
                              "-vf", f"scale=-2:{THUMBNAIL_HEIGHT}", str(image)])
        if not image.is_file():   # p. ej. el momento pedido cae después del final
            raise FileNotFoundError(image)
        return image


class FFmpegThumbnails(ThumbnailProvider):
    def __init__(self, ffmpeg: Optional[FFmpeg] = None, directory: Optional[Path] = None) -> None:
        self._ffmpeg = ffmpeg or FFmpeg()
        self._dir = directory or Path(tempfile.gettempdir()) / "shorts_app_miniaturas"
        self._pool = QThreadPool.globalInstance()
        self._bridge = _Bridge()
        self._bridge.done.connect(lambda callback, video, image: callback(video, image))

    def request(self, video: Path, second: float, on_done: Callback) -> None:
        self._pool.start(_Task(self._ffmpeg, video, second, self._dir, self._bridge, on_done))
