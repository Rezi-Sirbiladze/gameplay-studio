"""Punto de entrada: `py -m shorts_app` (desde `src/`).

`--motor <args>` ejecuta el motor de línea de comandos, `--pines <args>` el recortador de
pines, `--subir <args>` el subidor a YouTube, `--montaje <args>` el montador y `--editar <args>`
el editor de Shorts en este mismo proceso. Lo usa la app empaquetada (.exe), donde no hay un
`python -m ...` al que llamar.
"""
import importlib
import sys

from shorts_app.domain import Engine
from shorts_app.services.engine_command import ENGINE_FLAGS

# Módulo con la función `main(argv)` de cada programa (se importa solo el que se usa).
_ENTRY_POINTS = {
    Engine.AUTO: "shorts.cli",
    Engine.PINS: "shorts_app.pin_cutter",
    Engine.UPLOAD: "shorts_app.uploader",
    Engine.MONTAGE: "shorts_app.montage_maker",
    Engine.RECUT: "shorts_app.short_editor",
}


def _run() -> int:
    flag = sys.argv[1] if len(sys.argv) > 1 else ""
    for engine, module in _ENTRY_POINTS.items():
        if flag == ENGINE_FLAGS[engine]:
            _ensure_stdout()
            return importlib.import_module(module).main(sys.argv[2:])
    from shorts_app.main import main
    return main()


def _ensure_stdout() -> None:
    """En el .exe sin consola `sys.stdout` puede ser None aunque la app le haya dado un
    pipe: se reabre el descriptor 1 para que el motor pueda imprimir su progreso."""
    if sys.stdout is not None:
        return
    try:
        sys.stdout = sys.stderr = open(1, "w", encoding="utf-8", buffering=1, closefd=False)
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(_run())
