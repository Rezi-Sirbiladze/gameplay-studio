"""La miniatura del resumen (Rezi, 16 dic): la imagen de la serie con «RESUMEN #N».

La imagen de la serie es la miniatura que Rezi pone a mano a sus capítulos: la del vídeo
completo si ya está en YouTube y, si no, la del capítulo anterior. Se descarga, se le pone el
rótulo y queda en la carpeta de salida (`miniatura_resumen_<vídeo>.jpg`), lista para subirla
con el resumen. Sin Qt: el trabajo lento va por `BackgroundTasks`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, Tuple

from ..services.contracts import BackgroundTasks, SummaryThumbnailMaker, YouTubeAccount

SERIES_DIR = ".miniaturas"          # dentro de la salida: la imagen de la serie descargada


def summary_file_name(video_stem: str) -> str:
    return f"miniatura_resumen_{video_stem}.jpg"


class SummaryCover:
    def __init__(self, tasks: BackgroundTasks, account: YouTubeAccount, maker: SummaryThumbnailMaker,
                 on_change: Callable[[], None]) -> None:
        self._tasks = tasks
        self._account = account
        self._maker = maker
        self._on_change = on_change
        self._key: Optional[Tuple] = None
        self.busy = False
        self.image: Optional[Path] = None
        self.note = ""

    def update(self, source_id: str, source_title: str, caption: str,
               output: Optional[Path], video: Optional[Path]) -> None:
        """La pide para (vídeo de la serie, rótulo, salida); no repite si nada cambió."""
        key = (source_id, caption, output, video)
        if key == self._key or self.busy:
            return
        self._key = key
        if not source_id or output is None or video is None:
            self.image, self.note = None, ""
            return
        self.busy = True
        self.note = "Haciendo la miniatura del resumen…"
        account, maker = self._account, self._maker
        base = output / SERIES_DIR / f"serie_{source_id}.jpg"
        destination = output / summary_file_name(video.stem)

        def work() -> Path:
            return maker.make(account.video_thumbnail(source_id, base), caption, destination)

        self._tasks.run(work, lambda image, error: self._done(key, source_title, caption, image, error))

    def _done(self, key: Tuple, source_title: str, caption: str, image: Optional[Path], error: str) -> None:
        self.busy = False
        if key != self._key:
            return
        self.image = image
        self.note = (f"Miniatura del resumen: la de «{source_title}» con «{caption}»." if image
                     else f"Sin miniatura del resumen: {error}")
        self._on_change()
