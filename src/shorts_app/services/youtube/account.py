"""`YouTubeAccount` con las librerías de Google: lo que usa la ventana.

Las librerías de Google (~1 s de importar) se cargan al primer uso de verdad, que siempre es
en una tarea de fondo: así la ventana abre sin esperarlas. Saber si hay cliente o permiso
solo mira archivos (`files.py`)."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Callable, List, Optional, Sequence, Tuple

from ...domain.publishing import ChannelDraft, ExistingVideo, ScheduledVideo
from ..contracts import PublishError, YouTubeAccount
from .files import OAuthFiles

if TYPE_CHECKING:
    from .api import YouTubeApi

RECENT_TTL_S = 120      # los vídeos recientes del canal valen 2 min: buscar el capítulo anterior
                        # justo después de leer el calendario no gasta otras ~110 unidades


class GoogleYouTubeAccount(YouTubeAccount):
    def __init__(self, directory: Path, clock: Callable[[], float] = time.monotonic) -> None:
        self._files = OAuthFiles(directory)
        self._clock = clock
        self._recent: Optional[Tuple[float, List[dict]]] = None
        self._lock = threading.Lock()          # se llama desde tareas de fondo

    def has_client_secret(self) -> bool:
        return self._files.client_secret.is_file()

    def install_client_secret(self, source: Path) -> None:
        from . import auth
        auth.install_client_secret(self._files, source)

    def is_authorized(self) -> bool:
        return self._files.token.is_file()

    def connect(self) -> str:
        from . import auth
        from .api import YouTubeApi
        return YouTubeApi(auth.authorize(self._files)).channel_name()

    def channel_name(self) -> str:
        return self._api().channel_name()

    def disconnect(self) -> None:
        self._recent = None
        from . import auth
        auth.forget(self._files)

    def scheduled_videos(self) -> List[ScheduledVideo]:
        """Siempre del canal (el calendario tiene que estar al día); guarda lo leído un rato."""
        from .api import scheduled_from
        return scheduled_from(self._recent_videos(fresh=True))

    def channel_drafts(self) -> List[ChannelDraft]:
        """Justo después de `scheduled_videos` reutiliza lo leído (no gasta otras ~110 unidades)."""
        return self._api().drafts_among(self._recent_videos(fresh=False))

    def existing_video(self, video_id: str) -> ExistingVideo:
        return self._api().existing_video(video_id)

    def missing_videos(self, video_ids: Sequence[str]) -> List[str]:
        return self._api().missing_videos(video_ids) if video_ids else []

    def video_thumbnail(self, video_id: str, destination: Path) -> Path:
        return self._api().video_thumbnail(video_id, destination)

    def previous_chapter(self, title: str) -> Optional[ExistingVideo]:
        from .api import previous_from
        return previous_from(title, self._recent_videos(fresh=False))

    def _recent_videos(self, fresh: bool) -> List[dict]:
        # Todo bajo el candado: al conectar se piden a la vez el calendario y el capítulo
        # anterior, y el segundo espera al primero y reutiliza lo leído en vez de repetirlo.
        with self._lock:
            if not fresh and self._recent and self._clock() - self._recent[0] < RECENT_TTL_S:
                return self._recent[1]
            items = self._api().recent_videos()
            self._recent = (self._clock(), items)
            return items

    def _api(self) -> YouTubeApi:
        from . import auth
        from .api import YouTubeApi
        credentials = auth.load_credentials(self._files)
        if credentials is None:
            raise PublishError(_reconnect_reason(self._files))
        return YouTubeApi(credentials)


def uploader_for(directory: Path) -> YouTubeApi:
    """Para el proceso de subida: el permiso guardado, sin abrir nunca el navegador."""
    from . import auth
    from .api import YouTubeApi
    files = OAuthFiles(directory)
    credentials = auth.load_credentials(files)
    if credentials is None:
        raise PublishError(_reconnect_reason(files) if files.token.is_file()
                           else "No hay permiso de YouTube: conecta el canal en Configuración › Publicar.")
    return YouTubeApi(credentials)


def _reconnect_reason(files: OAuthFiles) -> str:
    from . import auth
    if files.token.is_file() and not auth.has_all_scopes(files.token):
        return ("La app necesita un permiso nuevo (meter los vídeos en listas de reproducción): "
                "pulsa «Desconectar» y luego «Conectar con YouTube» en Configuración › Publicar.")
    return "El permiso de YouTube caducó o se retiró: pulsa «Conectar» otra vez."
