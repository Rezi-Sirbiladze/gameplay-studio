"""Tipos de argumento que comparten los programas de línea de comandos de la app."""
from __future__ import annotations

import argparse
import re

from .domain.montage import MontagePiece

_RANGE = re.compile(r"^(\d+)-(\d+)(?:@(\d+))?(?:~(\d+(?:\.\d+)?))?(?::(\w*)(?:\[([^\]]*)\])?(?::(.+))?)?$")


def piece_range(text: str) -> MontagePiece:
    """«462-474», «462-474@470~8.5:accion» o «462-474:jefe[⚔️]:Marco de cuadro» (segundos; el golpe
    tras «@», su puntuación tras «~» (decide qué cortes llevan efectos), el tipo, el icono de
    su capítulo entre corchetes y el nombre son opcionales) → un tramo."""
    match = _RANGE.match(text.strip())
    if not match or int(match.group(2)) <= int(match.group(1)):
        raise argparse.ArgumentTypeError(f"Tramo no válido: {text} (usa inicio-fin, p. ej. 462-474)")
    return MontagePiece(int(match.group(1)), int(match.group(2)), match.group(5) or "",
                        float(match.group(4)) if match.group(4) else 0.0,
                        title=(match.group(7) or "").strip(), icon=match.group(6) or "",
                        peak=int(match.group(3)) if match.group(3) else -1)
