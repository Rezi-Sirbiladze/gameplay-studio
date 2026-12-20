"""Permiso OAuth para el canal del usuario (aplicación de escritorio de Google Cloud).

Archivos, en `<carpeta de datos>/youtube/`:
    cliente_oauth.json   las credenciales que el usuario descarga de Google Cloud (una vez)
    permiso.json         el permiso que da al conectar (se renueva solo; borrarlo = desconectar)
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from google.auth.exceptions import RefreshError, TransportError
import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from ..contracts import PublishError

# Subir vídeos, leer el canal (qué hay programado) y meter lo subido en listas de reproducción.
# Las listas (`playlistItems.insert`) solo admiten `youtube.force-ssl` o `youtube`: es un permiso
# amplio, pero la app solo sube, lee, pone miniaturas y añade a listas; nunca borra ni edita.
SCOPES = ("https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/youtube.force-ssl")
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SUCCESS_PAGE = "Listo: ya puedes cerrar esta pestaña y volver a la app de Shorts."


@dataclass(frozen=True)
class OAuthFiles:
    directory: Path

    @property
    def client_secret(self) -> Path:
        return self.directory / "cliente_oauth.json"

    @property
    def token(self) -> Path:
        return self.directory / "permiso.json"


def install_client_secret(files: OAuthFiles, source: Path) -> None:
    """Comprueba que es un cliente OAuth «de escritorio» y lo copia a la carpeta de la app."""
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PublishError(f"No se pudo leer {source.name}: no es el archivo JSON de Google Cloud.") from exc
    if not isinstance(data, dict) or "installed" not in data:
        kind = next(iter(data), "?") if isinstance(data, dict) else "?"
        raise PublishError("Ese archivo no es de una «App de escritorio» "
                           f"(es de tipo «{kind}»). Crea el cliente OAuth con el tipo «App de escritorio».")
    files.directory.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, files.client_secret)
    _owner_only(files.client_secret)


def load_credentials(files: OAuthFiles) -> Optional[Credentials]:
    """El permiso guardado, renovado si caducó. None = hay que conectar otra vez."""
    if not files.token.is_file():
        return None
    if not has_all_scopes(files.token):
        return None   # permiso de una versión anterior (sin listas): hay que conectar otra vez
    try:
        credentials = Credentials.from_authorized_user_file(str(files.token), SCOPES)
    except (OSError, ValueError):
        return None
    if credentials.valid:
        return credentials
    if not credentials.refresh_token:
        return None
    try:
        credentials.refresh(Request())
    except RefreshError:
        return None   # permiso retirado o caducado (proyecto en modo «Prueba»: 7 días)
    except TransportError as exc:
        raise PublishError("No hay conexión con Google. Revisa internet y vuelve a probar.") from exc
    _save(files, credentials)
    return credentials


def has_all_scopes(token: Path) -> bool:
    """El permiso guardado cubre todo lo que pide esta versión."""
    try:
        granted = json.loads(token.read_text(encoding="utf-8")).get("scopes") or []
    except (OSError, ValueError, AttributeError):
        return False
    return set(SCOPES) <= set(granted)


def authorize(files: OAuthFiles) -> Credentials:
    """Abre el navegador para que el usuario dé permiso y lo guarda."""
    if not files.client_secret.is_file():
        raise PublishError("Falta el archivo de credenciales de Google Cloud (paso 1 de la guía).")
    flow = InstalledAppFlow.from_client_secrets_file(str(files.client_secret), SCOPES)
    try:
        credentials = flow.run_local_server(port=0, open_browser=True, success_message=SUCCESS_PAGE,
                                            authorization_prompt_message="", timeout_seconds=300)
    except Exception as exc:   # cerrar el navegador, denegar el permiso, tiempo agotado…
        raise PublishError(f"No se completó el permiso en el navegador ({exc}).") from exc
    _save(files, credentials)
    return credentials


def forget(files: OAuthFiles) -> None:
    """Retira el permiso en Google (no solo en este PC) y borra el guardado.
    Si no hay internet, se borra igual: el permiso se puede quitar luego en
    https://myaccount.google.com/permissions."""
    try:
        token = json.loads(files.token.read_text(encoding="utf-8")).get("refresh_token")
    except (OSError, ValueError, AttributeError):
        token = None
    if token:
        try:
            requests.post(REVOKE_URL, data={"token": token}, timeout=10,
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
        except requests.RequestException:
            pass
    files.token.unlink(missing_ok=True)


def _save(files: OAuthFiles, credentials: Credentials) -> None:
    """En Windows, %APPDATA% ya es solo de tu usuario; en Linux/macOS se deja solo para el dueño."""
    files.directory.mkdir(parents=True, exist_ok=True)
    files.token.write_text(credentials.to_json(), encoding="utf-8")
    _owner_only(files.token)


def _owner_only(path: Path) -> None:
    if sys.platform != "win32":
        os.chmod(path, 0o600)
