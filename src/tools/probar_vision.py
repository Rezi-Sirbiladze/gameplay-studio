"""Prueba de Google Cloud Vision (Web Detection) con capturas de personajes, ANTES de meterlo en la app.

Uso (desde `src/`):
    py tools\\probar_vision.py captura1.png [captura2.jpg …]
    py tools\\probar_vision.py "C:\\…\\nte 1.mkv" --en 34:10 1:13:30 [--recorte 0.6]

La clave se lee de `%APPDATA%\\ShortsGenerator\\google\\vision_key.txt` (una línea). No se
escribe en ningún otro sitio ni se imprime. Cada imagen gasta 1 unidad (1000 gratis al mes).
Imprime lo que Google cree que es: «mejor suposición», entidades y títulos de páginas con la
misma imagen (ahí suele estar el nombre: «Mint | Neverness to Everness Wiki»).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import List

ENDPOINT = "https://vision.googleapis.com/v1/images:annotate"
KEY_FILE = Path(os.environ.get("APPDATA", Path.home())) / "ShortsGenerator" / "google" / "vision_key.txt"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("entradas", nargs="+", help="imágenes, o un vídeo con --en")
    parser.add_argument("--en", nargs="*", default=[], help="momentos del vídeo (mm:ss o h:mm:ss)")
    parser.add_argument("--recorte", type=float, default=1.0,
                        help="quedarse con el centro de la imagen (0.6 = el 60 %% central)")
    args = parser.parse_args()
    if not KEY_FILE.is_file():
        print(f"Falta la clave: guárdala en {KEY_FILE}")
        return 1
    key = KEY_FILE.read_text(encoding="utf-8").strip()
    with tempfile.TemporaryDirectory(prefix="probar_vision_") as tmp:
        images = _images(args, Path(tmp))
        for image in images:
            print(f"\n=== {image.name} ===")
            try:
                _show(_ask(key, image.read_bytes()))
            except urllib.error.HTTPError as error:
                print(f"Error {error.code}: {error.read().decode('utf-8', 'replace')[:400]}")
    return 0


def _images(args, tmp: Path) -> List[Path]:
    crop = (f",crop=iw*{args.recorte:.3f}:ih*{args.recorte:.3f}" if args.recorte < 1 else "")
    if not args.en:
        if not crop:
            return [Path(p) for p in args.entradas]
        return [_ffmpeg_frame(Path(p), None, tmp / f"{i}.jpg", crop) for i, p in enumerate(args.entradas)]
    video = Path(args.entradas[0])
    return [_ffmpeg_frame(video, moment, tmp / f"{moment.replace(':', '_')}.jpg", crop) for moment in args.en]


def _ffmpeg_frame(source: Path, moment, out: Path, crop: str) -> Path:
    seek = ["-ss", moment] if moment else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", *seek, "-i", str(source), "-frames:v", "1",
                    "-vf", f"scale=1280:-2{crop}", "-q:v", "3", str(out)], check=True)
    return out


def _ask(key: str, image: bytes) -> dict:
    body = {"requests": [{"image": {"content": base64.b64encode(image).decode("ascii")},
                          "features": [{"type": "WEB_DETECTION", "maxResults": 10}]}]}
    request = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "X-Goog-Api-Key": key})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))["responses"][0]


def _show(result: dict) -> None:
    web = result.get("webDetection", {})
    if "error" in result:
        print("Error:", result["error"].get("message"))
    print("Mejor suposición:", ", ".join(l.get("label", "") for l in web.get("bestGuessLabels", [])) or "-")
    for entity in web.get("webEntities", [])[:8]:
        print(f"  entidad {entity.get('score', 0):5.2f}  {entity.get('description', '')}")
    for page in web.get("pagesWithMatchingImages", [])[:6]:
        print("  página:", page.get("pageTitle", "").replace("<b>", "").replace("</b>", "")[:100])


if __name__ == "__main__":
    sys.exit(main())
