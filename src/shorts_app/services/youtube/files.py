"""Dónde guarda la app el cliente OAuth y el permiso de YouTube.

Sin librerías de Google: saber si el canal está conectado no debe costar importarlas."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class OAuthFiles:
    directory: Path

    @property
    def client_secret(self) -> Path:
        return self.directory / "cliente_oauth.json"

    @property
    def token(self) -> Path:
        return self.directory / "permiso.json"
