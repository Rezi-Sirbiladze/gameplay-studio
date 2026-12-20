# Reglas para trabajar en este proyecto

Gameplay Studio (antes «shorts-generator»): de un gameplay largo saca Shorts verticales, resumen,
montajes y los publica en YouTube. Python 3.10+, ffmpeg, numpy, PySide6.
Lee primero [00-indice.md](00-indice.md); el historial está en [04-historial.md](04-historial.md)
y el ciclo de trabajo en [05-como-iterar.md](05-como-iterar.md).

## Estructura

- Documentación `.md` en la raíz; **código solo en `src/`** (`shorts/`, `tests/`, `tools/`).
- Los comandos (`py -m shorts`, tests) se lanzan desde `src/`.

## Reglas

1. **Genérico, nunca específico de un juego.** Nada de colores, textos, posiciones ni
   nombres de un juego concreto. Solo rasgos comunes (geometría, persistencia, contraste, audio).
2. **Separación de responsabilidades:** solo `ffmpeg.py` lanza procesos; `detection.py` y
   `planning/` son lógica pura; toda la configuración va en `config.py` (dataclasses inmutables).
3. **Detector nuevo** = clase `FrameAnalyzer` + campo en `VideoSignals` + subir `SIGNALS_VERSION`.
4. **Cada regla nueva lleva un test** con datos sintéticos que falle sin ella.
   Tests: `py -m unittest discover -s tests -t .` (desde `src/`), todos en verde.
5. **Revisar antes de dar algo por bueno:** hojas de contacto (`tools/hojas_contacto.py`) y
   clasificación clip a clip.
6. **No tocar** los vídeos originales ni las carpetas de salida anteriores; cada iteración va
   en una salida nueva (`shorts_salida_vN`).
7. Al cerrar una iteración: actualizar `04-historial.md`, `CHANGELOG.md` y `__version__`.
8. Idioma: español (código con comentarios y mensajes al usuario en español).
