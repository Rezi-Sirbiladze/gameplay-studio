"""`TextRecognizer` con RapidOCR: OCR que funciona sin conexión y sin instalar nada aparte
de `pip install rapidocr_onnxruntime` (trae sus modelos dentro del paquete).

Se importa al primer uso: si la librería no está, la app sigue funcionando y solo se pierde
la lectura de nombres (`available` = False).
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import List, Optional, Sequence

from ..domain.boss_names import TextLine
from .contracts import TextRecognizer

BOX_MARGIN = 4         # px alrededor de una caja al recortarla para leerla
LOCATE_SIDE = 640      # px del lado mayor al solo buscar dónde hay texto (carteles grandes)
INSTALL_HINT = "Para leer los nombres de los jefes falta instalar: py -m pip install rapidocr_onnxruntime"


class RapidOcrRecognizer(TextRecognizer):
    def __init__(self) -> None:
        self._engine = None
        self._locator = None
        self._lock = threading.RLock()    # el modelo se crea una vez y se usa de uno en uno

    @staticmethod
    def installed() -> bool:
        """Solo mira si está el paquete, sin importarlo (~0,4 s): se carga al primer uso."""
        import importlib.util
        try:
            return importlib.util.find_spec("rapidocr_onnxruntime") is not None
        except (ImportError, ValueError):
            return False

    def read(self, image: Path) -> List[TextLine]:
        engine = self._get_engine()
        with self._lock:     # de uno en uno: lo usan a la vez los capítulos y Publicar
            try:             # sin el que endereza texto boca abajo: le daba la vuelta a letras de adorno
                result, _ = engine(str(image), use_det=True, use_cls=False, use_rec=True)
            except TypeError:            # versión sin esas opciones
                result, _ = engine(str(image))
        lines = []
        for box, text, confidence in result or []:
            xs, ys = [point[0] for point in box], [point[1] for point in box]
            lines.append(TextLine(str(text), float(confidence), float(min(ys)), float(max(ys)),
                                  float(min(xs)), float(max(xs))))
        return lines

    def locate(self, image: Path) -> List[TextLine]:
        """Solo el detector de texto (sin leer), con la imagen como mucho a `LOCATE_SIDE` px:
        el doble de rápido que el detector de `read` (que la AGRANDA a 736 px de alto)."""
        engine = self._get_locator()
        with self._lock:
            try:
                result, _ = engine(str(image), use_det=True, use_cls=False, use_rec=False)
            except TypeError:        # versiones antiguas sin esas opciones: se lee entero
                return super().locate(image)
        lines = []
        for box in result or []:
            xs, ys = [point[0] for point in box], [point[1] for point in box]
            lines.append(TextLine("", 1.0, float(min(ys)), float(max(ys)), float(min(xs)), float(max(xs))))
        return lines

    def read_boxes(self, image: Path, boxes: Sequence[TextLine]) -> List[str]:
        """Solo el reconocedor, sobre el recorte de cada caja (unos 10 ms cada una)."""
        try:
            import cv2
        except ImportError:
            return super().read_boxes(image, boxes)
        picture = cv2.imread(str(image))
        if picture is None:
            return []
        engine = self._get_engine()
        texts = []
        for box in boxes:
            crop = picture[max(0, int(box.top) - BOX_MARGIN):int(box.bottom) + BOX_MARGIN,
                           max(0, int(box.left) - BOX_MARGIN):int(box.right) + BOX_MARGIN]
            if crop.size == 0:
                texts.append("")
                continue
            with self._lock:
                try:
                    result, _ = engine(crop, use_det=False, use_cls=False, use_rec=True)
                except TypeError:            # versión sin esas opciones
                    return super().read_boxes(image, boxes)
            texts.append(" ".join(str(item[0]) for item in result or []))
        return texts

    def _get_locator(self):
        with self._lock:
            if self._locator is None:
                from rapidocr_onnxruntime import RapidOCR
                try:
                    self._locator = RapidOCR(det_limit_side_len=LOCATE_SIDE, det_limit_type="max")
                except TypeError:          # versión sin esas opciones: el lector normal
                    self._locator = self._get_engine()
            return self._locator

    def _get_engine(self):
        with self._lock:
            if self._engine is None:
                from rapidocr_onnxruntime import RapidOCR
                self._engine = RapidOCR()
            return self._engine


def default_recognizer() -> Optional[TextRecognizer]:
    return RapidOcrRecognizer() if RapidOcrRecognizer.installed() else None
