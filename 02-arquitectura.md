# 2. Arquitectura

Todas las rutas de este documento son relativas a `src/shorts/`.

## Flujo

```
cli.py ──► Settings (config.py)
              │
              ▼
pipeline.py  ShortsPipeline, para cada vídeo:
   1. cache.py           ¿hay análisis guardado y válido? → VideoSignals
   2. analysis/          si no: VideoAnalyzer lee el vídeo UNA vez → VideoSignals
   3. planning/          ClipPlanner decide los clips (jefe → cine → acción)
   4. rendering/         ClipRenderer corta y convierte cada clip a 9:16
   5. report.py          informe_shorts.csv
```

## Capas y responsabilidades

| Módulo | Responsabilidad | Depende de |
|---|---|---|
| `cli.py` | Traducir argumentos a `Settings` y validar | config, pipeline |
| `config.py` | Toda la configuración, en dataclasses inmutables (sin valores mágicos en el resto) | — |
| `pipeline.py` | Orquestar; capturar errores por vídeo para no parar una carpeta entera | todo lo demás |
| `ffmpeg.py` | **Única** capa que lanza procesos externos (ffmpeg/ffprobe) | — |
| `analysis/black_frames.py` | Pantallas negras de todo el vídeo, apuntadas de paso en el análisis | — |
| `rendering/pair_scheduler.py` | Lanza cada transición del montaje en cuanto están sus dos trozos | — |
| `rendering/color_luts.py` | Tablas de color iguales a `eq`/`blend` | — |
| `gpu_decode.py` | Elige el decodificador de GPU (`*_cuvid`) del códec y comprueba una vez si funciona | ffmpeg |
| `cache.py` | Guardar/cargar `VideoSignals` en `.cache/` (huella: ruta, tamaño, fecha y ajustes de análisis) | analysis |
| `analysis/video_analyzer.py` | Un solo proceso de ffmpeg: audio PCM a un temporal + fotogramas grises 640x360 a 2 fps por un pipe + rama de cortes de plano (`scdet`) a un archivo | ffmpeg, frame_analyzers, shot_cuts |
| `analysis/shot_cuts.py` | `ShotCutSignal`: arma la rama `scdet` de ffmpeg y convierte su salida en cortes de plano por segundo | — |
| `analysis/frame_analyzers.py` | Analizadores de fotogramas (cambio de imagen, brillo, bandas de cine, barra de jefe, bordes fijos/HUD y botones en una esquina) | numpy |
| `analysis/audio.py` | Volumen RMS (dBFS) por segundo | numpy |
| `analysis/signals.py` | `VideoSignals`: el resultado del análisis (señales por segundo) + versión | — |
| `detection.py` | Señales por segundo → intervalos (combates, cinemáticas, diálogos; `split_by_flag`). Lógica pura | analysis |
| `planning/planner.py` | Qué clips sacar y con qué límites (jefes → cine/diálogo → acción; una cinemática no repite lo que ya está en un clip de jefe, `free_parts`). Lógica pura | detection, action, boss |
| `planning/dead_time.py` | `DeadTime`: segundos muertos (menús, avisos, negro) y recorte de los bordes de un clip. Lógica pura | — |
| `planning/boss.py` | `BossClipBuilder`: trozos de combate sin menús + golpe de gracia. Lógica pura | detection |
| `planning/action.py` | Puntuación de tramos de acción. Lógica pura | — |
| `planning/models.py` | `Clip` (uno o varios tramos), `ClipKind` | — |
| `rendering/layouts.py` | Filtros 9:16 (blur con zoom, crop) y 16:9 (`horizontal`, para los montajes de la app) | config |
| `rendering/encoders.py` | Codificadores (Strategy): libx264, NVENC, Quick Sync, AMF; `choose_encoder` prueba la GPU | config |
| `rendering/renderer.py` | Cortar y codificar un clip; si tiene varios tramos los une con `concat`; si la GPU falla, repite con la CPU. Fundido a negro opcional (`video_fade`, solo montajes). Seguro entre hilos | ffmpeg, layouts, encoders |
| `rendering/joiner.py` | `ClipJoiner`: pega clips ya codificados (concat sin recodificar; si no casan, recodifica). Lo usan los montajes de la app | ffmpeg, encoders |
| `sources.py` / `report.py` | Encontrar vídeos, nombrar clips, escribir el CSV | — |

## Patrones usados

- **Observer** (`FrameAnalyzer`): el decodificador reparte cada fotograma a todos los
  analizadores registrados. El vídeo se lee una sola vez, y añadir un detector no toca
  el decodificador.
- **Strategy** (`VerticalLayout`): cada estilo vertical es una clase; `layout_for()` elige.
- **Pipeline/orquestador** (`ShortsPipeline`) con dependencias inyectadas (`FFmpeg`, logger).
- **Value objects inmutables**: `Settings`, `VideoSignals`, `Clip`, `Interval`.
- **Separación análisis/decisión**: el análisis (lento) produce señales que se cachean; la
  decisión (rápida, pura y testeable) se puede cambiar y repetir sin volver a leer el vídeo.

## Puntos de extensión

- **Señal que necesita más fps que 2** (como los cortes de plano) → rama aparte del mismo
  `-filter_complex` que escriba a un archivo en la carpeta temporal (ver `shot_cuts.py`).
- **Nueva señal visual** → clase en `frame_analyzers.py` que herede de `FrameAnalyzer`,
  registrarla en `VideoAnalyzer._build_frame_analyzers`, añadir el campo a `VideoSignals`
  y **subir `SIGNALS_VERSION`**.
- **Nuevo tipo de clip** → valor en `ClipKind`, regla en `ClipPlanner.plan`, nombre en `CLIP_KINDS`.
- **Nuevo estilo vertical** → clase en `layouts.py` registrada en `_LAYOUTS`.
- **Nuevo parámetro** → siempre en `config.py` (y en `cli.py` si debe poder cambiarse desde terminal).

## Datos que se guardan

`shorts_salida/.cache/<video>.<hash>.json` con `VideoSignals.to_dict()`:
`duration`, `loudness_db`, `scene`, `letterbox`, `boss_bar`, `boss_row` (todas por segundo)
y `version`. Si la versión no coincide, se recalcula.
