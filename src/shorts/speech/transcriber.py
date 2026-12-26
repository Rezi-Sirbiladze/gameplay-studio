"""Pasar la voz a texto con Whisper (faster-whisper), en el propio PC y sin conexión.

Es opcional: sin `faster-whisper` instalado, `available()` es False y no hay subtítulos.
Con una tarjeta NVIDIA va en la GPU (gta3 9: 1 h 33 min en 1,5 min con una RTX 3080); si no,
en la CPU (mucho más lento). La primera vez descarga el modelo (~1,6 GB).
"""
from __future__ import annotations

import importlib.util
import os
import wave
from pathlib import Path
from typing import Callable, List

import numpy as np

from ..config import SpeechSettings
from .transcript import Word

Logger = Callable[[str], None]
SAMPLE_RATE = 16000        # Hz: el WAV que espera Whisper


def available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def _add_cuda_dlls() -> None:
    """En Windows las DLL de CUDA vienen en los paquetes `nvidia-*-cu12` de pip: se añaden a la
    ruta de búsqueda (faster-whisper no las encuentra solo)."""
    for name in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            module = __import__(name, fromlist=["__path__"])
        except ImportError:
            continue
        folder = os.path.join(list(module.__path__)[0], "bin")
        if os.path.isdir(folder):
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(folder)
            os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")


class WhisperTranscriber:
    def __init__(self, settings: SpeechSettings, log: Logger = print) -> None:
        self._s = settings
        self._log = log
        self._said = 0

    def _say_progress(self, share: float) -> None:
        """«  Tu voz: 40 %», cada 5 %. Formato fijo: la app lo enseña."""
        percent = min(100, int(share * 20) * 5)
        if percent > self._said:
            self._said = percent
            self._log(f"  Tu voz: {percent} %")

    def transcribe(self, wav: Path) -> List[Word]:
        """`wav`: PCM mono de 16 kHz (lo que espera Whisper)."""
        _add_cuda_dlls()
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        from faster_whisper import WhisperModel   # pesado: solo cuando se usa

        with wave.open(str(wav)) as fh:
            audio = np.frombuffer(fh.readframes(fh.getnframes()), np.int16).astype(np.float32) / 32768
        for device, compute in (("cuda", "float16"), ("cpu", "int8")):
            if self._s.device not in ("auto", device):
                continue
            self._said = 0
            try:
                model = WhisperModel(self._s.model, device=device, compute_type=compute)
                segments, _ = model.transcribe(audio, language=self._s.language or None,
                                               vad_filter=True, word_timestamps=True)
                words: List[Word] = []
                for segment in segments:       # Whisper va sacando las frases según las oye
                    words += [Word(round(w.start, 2), round(w.end, 2), w.word.strip())
                              for w in (segment.words or []) if w.word.strip()]
                    self._say_progress(segment.end * SAMPLE_RATE / max(1, len(audio)))
                return words
            except (RuntimeError, ValueError, OSError) as exc:
                if device == "cpu" or self._s.device == "cuda":
                    raise
                self._log(f"  Aviso: la voz no se pudo pasar a texto con la GPU ({str(exc)[:120]}); "
                          "se hace con la CPU (más lento).")
        return []
