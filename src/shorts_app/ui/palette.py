"""Los colores de la app, en claro y en oscuro. Sin Qt.

Es el único sitio con códigos de color: el resto pide un `Tone` («tinta», «aviso»…) y
`theme.color()` da el que toca según el modo. `resources/style.qss` los nombra como `@NOMBRE@`.
El oscuro no es el claro invertido: mismos papeles, con los colores vivos más luminosos para que
se lean, y los fondos de inicio en su versión profunda para que la letra clara siga encima.
"""
from __future__ import annotations

from enum import Enum
from typing import Dict


class Tone(str, Enum):
    BASE = "BASE"                        # fondo de la ventana
    PANEL = "PANEL"                      # zonas de trabajo
    RAISED = "RAISED"                    # carriles de las barras, fondo al pasar el ratón
    LINE = "LINE"
    STRIPE = "STRIPE"                    # filas alternas de las tablas
    SCROLL = "SCROLL"                    # tirador de las barras de scroll
    TEXT = "TEXT"                        # tinta: texto y botones principales
    MUTED = "MUTED"
    DISABLED = "DISABLED"
    ON_INK = "ON_INK"                    # texto e iconos sobre tinta
    ACCENT = "ACCENT"                    # lo que marca el usuario (pines, cabezal, tramo del Short)
    SELECTION = "SELECTION"              # fila o texto elegidos (con letra TEXT encima)
    HIGHLIGHT = "HIGHLIGHT"              # rosa: el círculo de soltar el vídeo
    ON_HIGHLIGHT = "ON_HIGHLIGHT"
    BUTTON_HOVER = "BUTTON_HOVER"        # botón principal con el ratón encima
    ON_BUTTON_HOVER = "ON_BUTTON_HOVER"
    BUTTON_DOWN = "BUTTON_DOWN"          # y pulsado
    PROPOSAL = "PROPOSAL"                # lo que propone el programa y «listo»
    WARNING = "WARNING"
    BLOCK = "BLOCK"                      # hueco del vídeo: oscuro en los dos modos, como una pantalla
    ON_BLOCK = "ON_BLOCK"
    GLASS = "GLASS"                      # translúcidos sobre el color de inicio, para que los tiña
    GLASS_HOVER = "GLASS_HOVER"
    GLASS_LINE = "GLASS_LINE"
    VOLUME = "VOLUME"                    # barras de volumen de la línea de tiempo
    # Tipo de momento (tramos de la línea de tiempo y columna «Tipo» de las listas).
    KIND_BOSS = "KIND_BOSS"
    KIND_CINEMATIC = "KIND_CINEMATIC"
    KIND_DIALOGUE = "KIND_DIALOGUE"
    KIND_EXPLORE = "KIND_EXPLORE"
    # Fondo de la pantalla de inicio según lo que está pasando (ver `home_look.py`).
    STAGE_IDLE = "STAGE_IDLE"
    STAGE_CREATING = "STAGE_CREATING"
    STAGE_UPLOADING = "STAGE_UPLOADING"
    STAGE_DONE = "STAGE_DONE"
    STAGE_STOPPED = "STAGE_STOPPED"


LIGHT: Dict[Tone, str] = {
    Tone.BASE: "#e6e5e1", Tone.PANEL: "#f6f5f2", Tone.RAISED: "#dcdad5", Tone.LINE: "#c9c7c0",
    Tone.STRIPE: "#efeeea", Tone.SCROLL: "#b3b0a8",
    Tone.TEXT: "#262625", Tone.MUTED: "#5f5d58", Tone.DISABLED: "#98958d", Tone.ON_INK: "#f6f5f2",
    Tone.ACCENT: "#c4168a", Tone.SELECTION: "#ffb3e6", Tone.HIGHLIGHT: "#ffb3e6", Tone.ON_HIGHLIGHT: "#262625",
    Tone.BUTTON_HOVER: "#262625", Tone.ON_BUTTON_HOVER: "#ffb3e6", Tone.BUTTON_DOWN: "#000000",
    Tone.PROPOSAL: "#12724f", Tone.WARNING: "#b3341c",
    Tone.BLOCK: "#262625", Tone.ON_BLOCK: "#f6f5f2",
    Tone.GLASS: "#96ffffff", Tone.GLASS_HOVER: "#6effffff", Tone.GLASS_LINE: "#38262625",          # #AARRGGBB
    Tone.VOLUME: "#b9b6ae",
    Tone.KIND_BOSS: "#c8283c", Tone.KIND_CINEMATIC: "#7440cf", Tone.KIND_DIALOGUE: "#1f63c7",
    Tone.KIND_EXPLORE: "#12724f",
    Tone.STAGE_IDLE: "#e6e5e1", Tone.STAGE_CREATING: "#ffb3e6", Tone.STAGE_UPLOADING: "#a9ccff",
    Tone.STAGE_DONE: "#93e3c2", Tone.STAGE_STOPPED: "#ff8672",
}

DARK: Dict[Tone, str] = {
    Tone.BASE: "#1c1b1a", Tone.PANEL: "#272624", Tone.RAISED: "#393734", Tone.LINE: "#4b4944",
    Tone.STRIPE: "#2d2c29", Tone.SCROLL: "#5d5a54",
    Tone.TEXT: "#edeae3", Tone.MUTED: "#aeaaa1", Tone.DISABLED: "#7b7770", Tone.ON_INK: "#1c1b1a",
    Tone.ACCENT: "#ff70cb", Tone.SELECTION: "#642a53", Tone.HIGHLIGHT: "#ffb3e6", Tone.ON_HIGHLIGHT: "#262625",
    Tone.BUTTON_HOVER: "#ffb3e6", Tone.ON_BUTTON_HOVER: "#1c1b1a", Tone.BUTTON_DOWN: "#ff8fd9",
    Tone.PROPOSAL: "#5bd3a4", Tone.WARNING: "#ff8d76",
    Tone.BLOCK: "#2b2a28", Tone.ON_BLOCK: "#edeae3",
    Tone.GLASS: "#24ffffff", Tone.GLASS_HOVER: "#24ffffff", Tone.GLASS_LINE: "#38edeae3",
    Tone.VOLUME: "#6d6a63",
    Tone.KIND_BOSS: "#ff6b7d", Tone.KIND_CINEMATIC: "#b693ff", Tone.KIND_DIALOGUE: "#74abff",
    Tone.KIND_EXPLORE: "#5bd3a4",
    Tone.STAGE_IDLE: "#1c1b1a", Tone.STAGE_CREATING: "#74165a", Tone.STAGE_UPLOADING: "#134488",
    Tone.STAGE_DONE: "#0e523b", Tone.STAGE_STOPPED: "#85261a",
}
