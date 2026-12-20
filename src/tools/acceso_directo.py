"""Crea el acceso directo «Gameplay Studio» (escritorio y menú Inicio) con el icono de la app.

Uso (desde src/):
    py tools/acceso_directo.py          abre el código de esta carpeta con pythonw (sin consola):
                                        siempre la versión al día, sin .bat ni recompilar
    py tools/acceso_directo.py --exe    apunta al .exe empaquetado (dist\\GameplayStudio\\)

Solo Windows. Volver a lanzarlo sobrescribe los accesos directos.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
ROOT = SRC.parent
ICON = SRC / "shorts_app" / "ui" / "resources" / "app" / "gameplay-studio.ico"
EXE = ROOT / "dist" / "GameplayStudio" / "GameplayStudio.exe"
NAME = "Gameplay Studio"


def destinations() -> list[Path]:
    desktop = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
    menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return [folder / f"{NAME}.lnk" for folder in (desktop, menu) if folder.is_dir()]


def make(link: Path, target: Path, arguments: str, workdir: Path) -> None:
    def quoted(value: object) -> str:
        return "'" + str(value).replace("'", "''") + "'"
    script = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({quoted(link)}); "
              f"$s.TargetPath = {quoted(target)}; $s.Arguments = {quoted(arguments)}; "
              f"$s.WorkingDirectory = {quoted(workdir)}; $s.IconLocation = {quoted(f'{ICON},0')}; "
              f"$s.Description = {quoted(NAME)}; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", action="store_true", help="apuntar al .exe empaquetado")
    args = parser.parse_args(argv)
    if args.exe:
        if not EXE.is_file():
            print(f"No está {EXE}: créalo antes con construir_app.bat")
            return 1
        target, arguments, workdir = EXE, "", EXE.parent
    else:
        target = Path(sys.executable).with_name("pythonw.exe")
        arguments, workdir = "-m shorts_app", SRC
    for link in destinations():
        make(link, target, arguments, workdir)
        print(f"Creado: {link}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
