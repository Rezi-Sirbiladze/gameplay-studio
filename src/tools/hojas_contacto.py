"""Hojas de contacto para revisar los Shorts generados.

Uso (desde src/):
    py tools/hojas_contacto.py <carpeta_de_salida> [--cada 3] [--modo blur|crop]

Crea <carpeta>/_revision/<clip>.jpg con un mosaico 2x5 de fotogramas (uno cada N s).
En modo blur recorta la franja central donde está el vídeo horizontal (16:9).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shorts.ffmpeg import FFmpeg, FFmpegError  # noqa: E402

# Franja 16:9 dentro de un vertical 1080x1920 con layout blur y zoom 1.0.
_BLUR_CENTER = "crop=1080:608:0:656,"


def contact_sheet(ffmpeg: FFmpeg, clip: Path, out: Path, every: int, mode: str) -> None:
    crop = _BLUR_CENTER if mode == "blur" else ""
    width = 540 if mode == "blur" else 216
    ffmpeg.run(["-i", str(clip), "-vf", f"{crop}fps=1/{every},scale={width}:-2,tile=2x5",
                "-frames:v", "1", "-q:v", "3", str(out)])


def main() -> int:
    parser = argparse.ArgumentParser(description="Hojas de contacto de los Shorts de una carpeta.")
    parser.add_argument("carpeta", type=Path)
    parser.add_argument("--cada", type=int, default=3, help="Segundos entre fotogramas (por defecto 3)")
    parser.add_argument("--modo", choices=["blur", "crop"], default="blur")
    args = parser.parse_args()

    clips = sorted(args.carpeta.glob("*.mp4"))
    if not clips:
        print("No hay .mp4 en la carpeta.", file=sys.stderr)
        return 1
    out_dir = args.carpeta / "_revision"
    out_dir.mkdir(exist_ok=True)
    ffmpeg = FFmpeg()
    for clip in clips:
        try:
            contact_sheet(ffmpeg, clip, out_dir / f"{clip.stem}.jpg", args.cada, args.modo)
            print(f"OK  {clip.name}")
        except FFmpegError as exc:
            print(f"ERR {clip.name}: {exc}", file=sys.stderr)
    print(f"Hojas en: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
