"""`YouTubeAccount` de repuesto cuando faltan las librerías de Google: la app abre igual y la
pestaña Publicar explica qué instalar, en vez de no arrancar."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from ..domain.publishing import ExistingVideo, ScheduledVideo
from .contracts import PublishError, YouTubeAccount

INSTALL_HINT = ("Faltan las librerías de YouTube. Cierra la app y ejecuta en la carpeta del programa: "
                "py -m pip install -r src\\requirements-app.txt")


class UnavailableYouTubeAccount(YouTubeAccount):
    def has_client_secret(self) -> bool:
        return False

    def install_client_secret(self, source: Path) -> None:
        raise PublishError(INSTALL_HINT)

    def is_authorized(self) -> bool:
        return False

    def connect(self) -> str:
        raise PublishError(INSTALL_HINT)

    def channel_name(self) -> str:
        raise PublishError(INSTALL_HINT)

    def disconnect(self) -> None:
        pass

    def scheduled_videos(self) -> List[ScheduledVideo]:
        raise PublishError(INSTALL_HINT)

    def existing_video(self, video_id: str) -> ExistingVideo:
        raise PublishError(INSTALL_HINT)

    def video_thumbnail(self, video_id: str, destination: Path) -> Path:
        raise PublishError(INSTALL_HINT)

    def previous_chapter(self, title: str) -> Optional[ExistingVideo]:
        raise PublishError(INSTALL_HINT)
