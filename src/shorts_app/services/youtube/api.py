"""Llamadas a la YouTube Data API v3.

Cuota (dic. 2026): subir un vídeo gasta 1 de las 100 subidas diarias gratis (cubo propio de
`videos.insert`); leer el canal, unas pocas unidades de las 10 000 diarias. Se reinicia a
medianoche, hora del Pacífico (las 9:00 en Madrid). Leer el calendario: ~110 unidades.
"""
from __future__ import annotations

import random
import re
import os
import socket
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence

import httplib2
from google.auth.exceptions import RefreshError, TransportError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError, ResumableUploadError
from googleapiclient.http import MediaFileUpload

from ...domain.publishing import (SHORT_MAX_SECONDS, ChannelDraft, ExistingVideo, PlaylistTarget, ScheduledVideo, UploadItem,
                                  previous_chapter)
from ..contracts import PublishError, PublishStopped, VideoUploader

GAMING_CATEGORY = "20"
CHUNK_BYTES = 32 * 1024 * 1024        # trozos de 32 MB: si se corta, se repite solo el trozo
MAX_RETRIES = 8                       # por trozo, con espera creciente (1, 2, 4… hasta 60 s)
RECENT_UPLOADS = 100                  # cuántos vídeos recientes se miran para el calendario
DOWNLOAD_TIMEOUT_S = 30
_THUMBNAIL_SIZES = ("maxres", "standard", "high", "medium", "default")   # de mayor a menor
_RETRY_STATUS = {429, 500, 502, 503, 504}
_RETRY_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "backendError"}   # pasajeros: esperar y repetir
# Cortes de red: DNS o conexión caída (httplib2 no los da como OSError) o al renovar el permiso.
_NETWORK_ERRORS = (OSError, socket.timeout, ConnectionError, httplib2.HttpLib2Error, TransportError)
EXPIRED_PERMISSION = "El permiso de YouTube ya no vale. Desconecta y conecta otra vez el canal."
_STOP_REASONS = {   # errores que no se arreglan reintentando: se para todo y se explica
    "quotaExceeded": "Se acabó la cuota diaria de YouTube. Vuelve a probar mañana a partir de las 9:00.",
    "uploadLimitExceeded": "YouTube no deja subir más vídeos hoy a este canal. Prueba mañana.",
    "forbidden": "YouTube no deja subir con este permiso. Desconecta y conecta otra vez el canal.",
    "youtubeSignupRequired": "La cuenta de Google con la que diste permiso no tiene canal de YouTube.",
}
PLAYLIST_PERMISSION = ("El permiso del canal es de antes de las listas. Desconecta y conecta otra vez el canal "
                       "en Configuración › Publicar (una vez).")
THUMBNAIL_FORBIDDEN = ("YouTube no deja poner miniaturas propias en este canal (hay que verificarlo con el "
                       "teléfono en youtube.com/verify). Súbela a mano desde YouTube Studio.")
_DURATION = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


class YouTubeApi(VideoUploader):
    def __init__(self, credentials: Credentials, sleep: Callable[[float], None] = time.sleep) -> None:
        self._youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)
        self._sleep = sleep

    # --- canal -----------------------------------------------------------------------------
    def channel_name(self) -> str:
        items = self._call(self._youtube.channels().list(part="snippet", mine=True)).get("items", [])
        if not items:
            raise PublishError("La cuenta con la que diste permiso no tiene canal de YouTube.")
        return items[0]["snippet"]["title"]

    def recent_videos(self) -> List[dict]:
        """Los últimos vídeos del canal, con título, estado, duración y estreno (~110 unidades).

        La lista de subidas (`playlistItems`) NO trae los vídeos privados programados (comprobado
        en el canal de Rezi, 12 dic 2026: 0 de 9); `search.list` con `forMine` sí. Se juntan las
        dos: la búsqueda cuesta 100 unidades de las 10 000 diarias."""
        ids = list(dict.fromkeys(self._my_recent_ids() + self._uploads_playlist_ids()))
        items: List[dict] = []
        for batch in _batches(ids, 50):
            videos = self._call(self._youtube.videos().list(part="status,snippet,contentDetails,liveStreamingDetails",
                                                            id=",".join(batch)))
            items += videos.get("items", [])
        return items

    def scheduled_videos(self) -> List[ScheduledVideo]:
        """Fecha de publicación (programada o real) de los últimos vídeos del canal."""
        return scheduled_from(self.recent_videos())

    def existing_video(self, video_id: str) -> ExistingVideo:
        items = self._call(self._youtube.videos().list(part="snippet,status,liveStreamingDetails",
                                                       id=video_id)).get("items", [])
        if not items:
            raise PublishError("No encuentro ese vídeo. ¿Es de tu canal y el enlace está completo?")
        snippet = items[0]["snippet"]
        return ExistingVideo(video_id, snippet["title"], publish_moment(items[0]),
                             tuple(str(t) for t in snippet.get("tags", [])))

    def video_thumbnail(self, video_id: str, destination: Path) -> Path:
        """La miniatura más grande que tenga (la propia, si la puso Rezi; si no, la de YouTube)."""
        items = self._call(self._youtube.videos().list(part="snippet", id=video_id)).get("items", [])
        sizes = items[0].get("snippet", {}).get("thumbnails", {}) if items else {}
        url = next((sizes[k]["url"] for k in _THUMBNAIL_SIZES if sizes.get(k, {}).get("url")), "")
        if not url:
            raise PublishError("Ese vídeo no tiene miniatura (¿es de tu canal?).")
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_name(destination.stem + ".parcial" + destination.suffix)
        try:
            with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_S) as response:
                partial.write_bytes(response.read())
            os.replace(partial, destination)
        except OSError as exc:
            raise PublishError(f"No se pudo descargar la miniatura ({exc}).") from exc
        return destination

    def previous_chapter(self, title: str) -> Optional[ExistingVideo]:
        """El capítulo anterior de la serie entre los últimos vídeos del canal."""
        return previous_from(title, self.recent_videos())

    def _my_recent_ids(self) -> List[str]:
        page = self._call(self._youtube.search().list(part="id", forMine=True, type="video", order="date",
                                                      maxResults=50))
        return [item["id"]["videoId"] for item in page.get("items", []) if item.get("id", {}).get("videoId")]

    def _uploads_playlist_ids(self) -> List[str]:
        channels = self._call(self._youtube.channels().list(part="contentDetails", mine=True)).get("items", [])
        if not channels:
            return []
        playlist = channels[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids: List[str] = []
        token: Optional[str] = None
        while len(ids) < RECENT_UPLOADS:
            page = self._call(self._youtube.playlistItems().list(
                part="contentDetails", playlistId=playlist, maxResults=50, pageToken=token))
            ids += [item["contentDetails"]["videoId"] for item in page.get("items", [])]
            token = page.get("nextPageToken")
            if not token:
                break
        return ids

    # --- subida ----------------------------------------------------------------------------
    def upload(self, item: UploadItem, on_progress: Callable[[int, int], None]) -> str:
        media = MediaFileUpload(str(item.file), chunksize=CHUNK_BYTES, resumable=True,
                                mimetype="application/octet-stream")
        request = self._youtube.videos().insert(part="snippet,status,paidProductPlacementDetails",
                                                body=insert_body(item), media_body=media)
        total = media.size()
        response = None
        failures = 0
        while response is None:
            try:
                progress, response = request.next_chunk()
            except HttpError as exc:
                if not _is_transient(exc):
                    raise _explain(exc) from exc
                failures = self._wait(failures, exc)
                continue
            except RefreshError as exc:          # el permiso caducó o se retiró a mitad de subida
                raise PublishStopped(EXPIRED_PERMISSION) from exc
            except _NETWORK_ERRORS as exc:       # se cayó internet un momento
                failures = self._wait(failures, exc)
                continue
            failures = 0
            if progress:
                on_progress(progress.resumable_progress, total)
        on_progress(total, total)
        return response["id"]

    # --- borradores (subidos a mano) -----------------------------------------------------------
    def channel_drafts(self) -> List[ChannelDraft]:
        return self.drafts_among(self.recent_videos())

    def drafts_among(self, items: Iterable[dict]) -> List[ChannelDraft]:
        """El nombre y el peso del archivo solo los da `fileDetails`, y solo al dueño (1 unidad)."""
        ids = [item["id"] for item in items if is_draft(item)]
        found: List[dict] = []
        for batch in _batches(ids, 50):
            found += self._call(self._youtube.videos().list(part=_DRAFT_PARTS, id=",".join(batch))).get("items", [])
        return [_channel_draft(item) for item in found if is_draft(item)]

    def complete_draft(self, item: UploadItem) -> None:
        """Se vuelve a leer justo antes de escribir (50 unidades): `videos.update` borra lo que no
        se le manda, y mientras tanto pudo publicarse o cambiarse a mano en Studio."""
        found = self._call(self._youtube.videos().list(part=_DRAFT_PARTS, id=item.video_id)).get("items", [])
        if not found:
            raise PublishError("ese borrador ya no está en el canal.")
        draft = _channel_draft(found[0])
        if not is_draft(found[0]):
            raise PublishError("ya no es un borrador (tiene fecha o es público): no se toca.")
        if (draft.file_name.casefold(), draft.size) != (item.file.name.casefold(), item.file.stat().st_size):
            raise PublishError("el borrador no es de este archivo: no se toca.")
        body = update_body(item, found[0])
        answer = self._call(self._youtube.videos().update(part=",".join(k for k in body if k != "id"), body=body))
        when = answer.get("status", {}).get("publishAt")
        if item.publish_at and (not when or parse_api_time(when) != item.publish_at.replace(second=0, microsecond=0)):
            raise PublishError("YouTube guardó los textos pero no la fecha: prográmalo en YouTube Studio.")

    def set_thumbnail(self, video_id: str, image: Path) -> None:
        media = MediaFileUpload(str(image), mimetype="image/jpeg")
        try:
            self._call(self._youtube.thumbnails().set(videoId=video_id, media_body=media), raw_errors=True)
        except HttpError as exc:
            if exc.resp.status == 403:
                raise PublishError(THUMBNAIL_FORBIDDEN) from exc
            raise _explain(exc) from exc

    def missing_videos(self, video_ids: Sequence[str]) -> List[str]:
        found = set()
        for batch in _batches(list(video_ids), 50):
            page = self._call(self._youtube.videos().list(part="id", id=",".join(batch)))
            found.update(item["id"] for item in page.get("items", []))
        return [video_id for video_id in video_ids if video_id not in found]

    def processing_states(self, video_ids: Sequence[str]) -> Dict[str, Optional[bool]]:
        states: Dict[str, Optional[bool]] = {video_id: None for video_id in video_ids}   # no está = no se procesará
        for batch in _batches(list(video_ids), 50):
            found = self._call(self._youtube.videos().list(part="processingDetails", id=",".join(batch)))
            for item in found.get("items", []):
                status = item.get("processingDetails", {}).get("processingStatus", "")
                states[item["id"]] = True if status == "succeeded" else None if status in ("failed", "terminated") else False
        return states

    # --- listas de reproducción ---------------------------------------------------------------
    def find_playlists(self, target: PlaylistTarget) -> List[str]:
        """Por nombre (sin distinguir mayúsculas), o las que contienen el vídeo completo o, si
        no está en ninguna, el capítulo anterior: 1 unidad por lista del canal y vídeo."""
        playlists = self._my_playlists()
        if target.name:
            wanted = target.name.strip().casefold()
            found = [pid for pid, title in playlists if title.strip().casefold() == wanted]
            if not found:
                raise PublishError(f"No hay ninguna lista llamada «{target.name}» en el canal.")
            return found[:1]
        for video_id in (target.long_id, target.previous_id):   # el vídeo completo; si no, el capítulo anterior
            found = [pid for pid, _ in playlists if video_id and self._contains(pid, video_id)]
            if found:
                return found
        return []

    def _contains(self, playlist_id: str, video_id: str) -> bool:
        return bool(self._call(self._youtube.playlistItems().list(
            part="id", playlistId=playlist_id, videoId=video_id, maxResults=1)).get("items"))

    def add_to_playlist(self, playlist_id: str, video_id: str) -> None:
        body = {"snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}
        try:
            self._call(self._youtube.playlistItems().insert(part="snippet", body=body), raw_errors=True)
        except HttpError as exc:
            if exc.resp.status == 403:
                raise PublishError(PLAYLIST_PERMISSION) from exc
            raise _explain(exc) from exc

    def _my_playlists(self) -> List[tuple]:
        result: List[tuple] = []
        token: Optional[str] = None
        while True:
            page = self._call(self._youtube.playlists().list(part="snippet", mine=True, maxResults=50,
                                                             pageToken=token))
            result += [(p["id"], p.get("snippet", {}).get("title", "")) for p in page.get("items", [])]
            token = page.get("nextPageToken")
            if not token:
                return result

    # --- privados --------------------------------------------------------------------------
    def _call(self, request, raw_errors: bool = False):
        failures = 0
        while True:
            try:
                return request.execute()
            except HttpError as exc:
                if not _is_transient(exc):
                    if raw_errors:
                        raise
                    raise _explain(exc) from exc
                failures = self._wait(failures, exc)
            except RefreshError as exc:
                raise PublishStopped(EXPIRED_PERMISSION) from exc
            except _NETWORK_ERRORS as exc:
                failures = self._wait(failures, exc)

    def _wait(self, failures: int, exc: Exception) -> int:
        failures += 1
        if failures > MAX_RETRIES:
            # Minutos sin respuesta (red caída): los siguientes vídeos fallarían igual tras otros
            # tantos minutos cada uno. Se para; «Subir todo» sigue luego desde lo que falte.
            raise PublishStopped(f"YouTube no responde tras {MAX_RETRIES} intentos ({exc}). "
                                 "Mira la conexión a internet.") from exc
        self._sleep(min(60.0, 2 ** (failures - 1)) + random.random())
        return failures


def _is_transient(exc: HttpError) -> bool:
    """Fallos pasajeros de YouTube (servidor ocupado, demasiadas peticiones): se reintenta."""
    return exc.resp.status in _RETRY_STATUS or _reason(exc) in _RETRY_REASONS


def _explain(exc: HttpError) -> PublishError:
    reason = _reason(exc)
    if reason in _STOP_REASONS:
        return PublishStopped(_STOP_REASONS[reason])
    if exc.resp.status == 401:
        return PublishStopped(EXPIRED_PERMISSION)
    if reason == "invalidPublishAt":
        return PublishError("YouTube no acepta esa fecha de publicación (¿ya ha pasado?).")
    if isinstance(exc, ResumableUploadError) or reason:
        return PublishError(f"YouTube rechazó el vídeo: {reason or exc.resp.status} ({_message(exc)}).")
    return PublishError(f"Error de YouTube {exc.resp.status}: {_message(exc)}")


def _reason(exc: HttpError) -> str:
    try:
        details = exc.error_details
        if isinstance(details, list) and details:
            return str(details[0].get("reason", ""))
    except (AttributeError, TypeError):
        pass
    return ""


def _message(exc: HttpError) -> str:
    return getattr(exc, "reason", "") or str(exc)


def insert_body(item: UploadItem) -> dict:
    """Lo que se manda al subir. Siempre: no es para niños, sin contenido alterado o sintético
    (IA) y sin promoción de pago (Rezi, 16 dic: en Studio salían sin declarar)."""
    status = {"privacyStatus": "private" if item.publish_at else "public",
              "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False}
    if item.publish_at:
        status["publishAt"] = item.publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    snippet = {"title": item.title, "description": item.description, "categoryId": GAMING_CATEGORY}
    if item.tags:
        snippet["tags"] = list(item.tags)
    return {"snippet": snippet, "status": status,
            "paidProductPlacementDetails": {"hasPaidProductPlacement": False}}


_DRAFT_PARTS = "snippet,status,liveStreamingDetails,fileDetails"
# `videos.update` borra lo que no se le manda de cada parte: esto se deja como estaba en el borrador.
_KEPT_SNIPPET = ("defaultLanguage", "defaultAudioLanguage")
_KEPT_STATUS = ("license", "embeddable", "publicStatsViewable")


def update_body(item: UploadItem, current: dict) -> dict:
    """Lo mismo que al subirlo la app, conservando del borrador lo que la app no decide."""
    body = insert_body(item)
    for part, kept in (("snippet", _KEPT_SNIPPET), ("status", _KEPT_STATUS)):
        body[part].update({key: current[part][key] for key in kept if key in current.get(part, {})})
    return {"id": item.video_id, **body}


def is_draft(item: dict) -> bool:
    """Privado, sin fecha y sin estreno ni directo: YouTube no dice si es «Borrador» o «Privado»
    (comprobado en el canal de Rezi, 25 dic 2026)."""
    status = item.get("status", {})
    return (status.get("privacyStatus") == "private" and not status.get("publishAt")
            and not item.get("liveStreamingDetails"))


def _channel_draft(item: dict) -> ChannelDraft:
    details = item.get("fileDetails", {})
    return ChannelDraft(item["id"], item.get("snippet", {}).get("title", ""), str(details.get("fileName", "")),
                        int(details.get("fileSize", 0) or 0))


def publish_moment(item: dict) -> Optional[datetime]:
    """Cuándo sale (o salió) un vídeo para el público. Un ESTRENO aún por emitir sale en su
    `liveStreamingDetails.scheduledStartTime`: la API lo da como público con la fecha en que se
    subió (Rezi, 16 dic: estreno el 24 y la app puso Shorts el 22 y 23, antes que él)."""
    status, snippet = item.get("status", {}), item.get("snippet", {})
    live = item.get("liveStreamingDetails", {})
    if live.get("scheduledStartTime") and not live.get("actualStartTime"):
        when = live["scheduledStartTime"]
    elif status.get("privacyStatus") == "private":
        when = status.get("publishAt")
    else:
        when = snippet.get("publishedAt")
    return parse_api_time(when) if when else None   # privado sin programar: None


def scheduled_from(items: Iterable[dict]) -> List[ScheduledVideo]:
    return [v for v in (_scheduled(item) for item in items) if v]


def previous_from(title: str, items: Iterable[dict]) -> Optional[ExistingVideo]:
    """El capítulo anterior de `title` entre `items` (vídeos de la API), sin contar los Shorts."""
    found = {item["id"]: item for item in items if not _is_short(item)}
    best = previous_chapter(title, ((vid, item.get("snippet", {}).get("title", "")) for vid, item in found.items()))
    if not best:
        return None
    snippet = found[best].get("snippet", {})
    return ExistingVideo(best, snippet.get("title", ""), publish_moment(found[best]),
                         tuple(str(t) for t in snippet.get("tags", [])))


def _is_short(item: dict) -> bool:
    """Un Short titulado «NTE 2» (Rezi, 16 dic) no es el capítulo 2 de «NTE»: se miran solo los largos."""
    seconds = duration_seconds(item.get("contentDetails", {}).get("duration", ""))
    return 0 < seconds <= SHORT_MAX_SECONDS


def _scheduled(item: dict) -> Optional[ScheduledVideo]:
    when = publish_moment(item)
    if when is None:
        return None   # privado sin programar: no ocupa día
    return ScheduledVideo(when, _is_short(item))


def parse_api_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def duration_seconds(iso: str) -> int:
    """'PT1M5S' → 65 (formato ISO 8601 de la API). 0 si no se entiende."""
    match = _DURATION.match(iso or "")
    if not match:
        return 0
    days, hours, minutes, seconds = (int(g) if g else 0 for g in match.groups())
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


def _batches(values: List[str], size: int) -> Iterable[List[str]]:
    for i in range(0, len(values), size):
        yield values[i:i + size]
