# Gameplay Studio

App de escritorio (Windows) que convierte una grabación larga de gameplay en contenido para YouTube,
gratis y todo en local:

- **Shorts verticales** (1080x1920) de los mejores momentos: jefes, cinemáticas, diálogos y acción.
- **Resumen** del capítulo montado por actos (misiones, zonas, jefes), con tus intentos fallidos en su sitio.
- **Montajes** horizontales (peleas, historia, todos los fails) y un editor para ajustar cada Short.
- **Publicación en YouTube**: sube y programa el vídeo, el resumen y los Shorts con títulos,
  capítulos, miniaturas, listas y etiquetas.
- **Vídeos comentados**: si grabas tu voz en otra pista (p. ej. OBS con varias pistas), detecta tus
  reacciones, las sube de volumen y pone subtítulos (Whisper, sin conexión).

No depende de ningún juego concreto: solo usa rasgos comunes (barras de vida, bandas de cine,
volumen, cambios de imagen, textos en pantalla). Toda la interfaz y la documentación están en español.

> Antes se llamaba «shorts-generator». Los paquetes de Python siguen siendo `shorts` (motor) y
> `shorts_app` (app), y los datos de la app se guardan en `%APPDATA%\ShortsGenerator\`.

## Requisitos

- Windows 10/11 x64 (es donde se usa y se prueba; el motor también debería ir en Linux/macOS).
- Python 3.10-3.12 y ffmpeg en el `PATH`.
- Opcional, pero recomendada: tarjeta gráfica NVIDIA, Intel o AMD para codificar más rápido.
  Los subtítulos de la voz van mucho mejor con una NVIDIA (CUDA).
- Para publicar: un proyecto propio de Google Cloud con la API de YouTube Data v3 y tu propio
  cliente OAuth. Los pasos están en [`08-publicar-en-youtube.md`](08-publicar-en-youtube.md).
  El repositorio **no** trae credenciales: cada uno usa las suyas, que se guardan fuera de esta carpeta.

## 1. Instalación en Windows (una sola vez)

En **PowerShell**:

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id Gyan.FFmpeg
winget install -e --id Git.Git
```

Cierra y abre PowerShell, descarga el proyecto e instala las dependencias:

```powershell
git clone https://github.com/<usuario>/gameplay-studio.git
cd gameplay-studio\src
py -m pip install -r requirements-app.txt
```

`requirements.txt` basta para el motor por terminal (solo numpy); `requirements-app.txt` añade la
app (PySide6), la publicación en YouTube, el OCR y Whisper. La primera vez que pongas subtítulos
se descarga el modelo de Whisper (~1,6 GB).

> En Windows Python se lanza con `py`. Si en tu equipo funciona `python`, también vale:
> el `.bat` usa `py` si existe y, si no, `python`.

Para la app, crea su acceso directo (escritorio y menú Inicio, con icono) con
`py tools/acceso_directo.py` desde `src/`, o abre `abrir_app.bat`. Para tener un `.exe`, usa
`construir_app.bat` (queda en `dist\GameplayStudio\`).

> **Documentación completa** (contexto, decisiones, algoritmos, historial de iteraciones y cómo
> seguir iterando): [`00-indice.md`](00-indice.md).

## El motor de Shorts

Saca Shorts verticales de gameplays largos **sin necesidad de voz ni transcripción**.
Busca cuatro tipos de momentos:

| Tipo | Cómo lo detecta | Qué clip saca |
|---|---|---|
| **jefe** | Una barra de vida fina, larga y centrada (arriba o abajo) que persiste unos segundos y no está en todo el vídeo | Un clip por combate: los últimos 30 s con la barra visible + el remate |
| **cine** | Bandas negras puras arriba y abajo, con borde nítido (no el fondo oscurecido de un menú) | La cinemática entera; si pasa de 60 s, en trozos cortados en cambios de plano |
| **dialogo** | Una escena montada como las cinemáticas, pero con los botones del diálogo (auto, saltar…) fijos en una esquina: conversación dentro del juego | Igual que las cinemáticas |
| **accion** | Volumen alto sostenido + mucho cambio de imagen | Los 3 mejores tramos de 30 s fuera de combates de jefe y cinemáticas |

---

## 2. Uso rápido (arrastrar y soltar)

Arrastra **un vídeo o una carpeta entera** encima de `generar_shorts.bat`.
Los Shorts aparecen en `shorts_salida`, junto a tus vídeos.

### App de escritorio

Si prefieres una ventana: instala una vez `py -m pip install -r src\requirements-app.txt` y
abre `abrir_app.bat`. Eliges el vídeo (o lo arrastras), las opciones y pulsas **Generar Shorts**.
Detalles y cómo crear un `.exe`: [`07-app-escritorio.md`](07-app-escritorio.md).
La pestaña **Montajes** junta en un vídeo horizontal lo que no va en Shorts (las mejores peleas,
la historia o todos los jefes), y cualquier Short se puede **editar** (mover su inicio y su fin)
con clic derecho en la lista.
La pestaña **Publicar** sube el vídeo y sus Shorts a YouTube y los programa:
[`08-publicar-en-youtube.md`](08-publicar-en-youtube.md) (preparación de Google Cloud, una vez).

## 3. Uso desde la terminal

Desde la carpeta `src` del proyecto:

```powershell
# Un vídeo, todo por defecto (jefes + cinemáticas + 3 de acción, 30 s, fondo desenfocado)
py -m shorts "D:\Grabaciones\LOTF 13-2.mp4"

# Una carpeta entera
py -m shorts "D:\Grabaciones\LOTF" -o "D:\Shorts"

# Solo jefes y cinemáticas
py -m shorts "D:\Grabaciones\LOTF" -t jefe,cine

# Ver qué sacaría sin generar vídeos (y dejar el análisis guardado)
py -m shorts "D:\Grabaciones\LOTF" --solo-analizar
```

| Opción | Qué hace | Por defecto |
|---|---|---|
| `-o`, `--salida` | Carpeta de salida | `shorts_salida` |
| `-t`, `--tipos` | Qué sacar: `jefe,cine,dialogo,accion` | todos |
| `-d`, `--duracion` | Segundos de los Shorts de jefe y acción | 30 |
| `-n`, `--acciones` | Shorts de acción extra por vídeo (0 = ninguno) | 3 |
| `--mejores` | Máximo de Shorts por vídeo, solo los mejores: jefes siempre, luego las mejores cinemáticas y diálogos y, si queda hueco, acción (0 = todos) | 0 |
| `--max-cinematicas` / `--max-dialogos` | Con `--mejores`: tope de cinemáticas / diálogos | 2 / 3 |
| `--max-cine` | Duración máxima de una cinemática | 60 |
| `-m`, `--modo` | `blur` (vídeo entero + fondo desenfocado) o `crop` (recorte central) | `blur` |
| `-z`, `--zoom` | Solo `blur`: 1.0 = vídeo entero; 1.3-1.6 = acción más grande | 1.0 |
| `--prefijo` | Prefijo del nombre (pon el del juego, p. ej. `NTE`) | `SHORT` |
| `--solo-audio` | No mira la imagen: muy rápido, pero solo saca clips de acción | no |
| `--codificador` | `auto` (tarjeta gráfica si la hay: NVIDIA, Intel o AMD; si no, CPU), `libx264`, `h264_nvenc`, `h264_qsv`, `h264_amf` | auto |
| `--hilos` | Clips que se codifican a la vez | 3 |
| `--sin-gpu` | No usar la tarjeta gráfica ni para decodificar ni para codificar | no |
| `--saltar-inicio` / `--saltar-final` | Segundos a ignorar en los de acción | 30 / 30 |
| `--solo-analizar` | Solo genera el informe, sin vídeos | no |

## 4. Qué obtienes

```
shorts_salida/
├── LOTF_13-2_jefe01_01h37m54s.mp4     ← combate de jefe (termina en el remate)
├── LOTF_13-2_cine01_00h13m47s.mp4     ← cinemática completa
├── LOTF_13-2_accion01_00h10m26s.mp4   ← momento de acción
├── informe_shorts.csv                 ← ábrelo en Excel: tipo, tiempos y puntuación
└── .cache/                            ← análisis guardado (no lo borres si vas a repetir)
```

El número que sigue al prefijo sale del nombre del archivo (`LOTF 13-2.mp4` → `13-2`),
y el tiempo final indica dónde está el clip en el vídeo original.

## 5. Velocidad

- El vídeo se lee **una sola vez** para todo (audio + imagen).
- Los clips se codifican con la **tarjeta gráfica** si la hay (NVENC, Quick Sync o AMF) y de 3 en 3.
  En una RTX 3080, 46 Shorts de un vídeo de 2,5 h salen en ~6,5 min (con libx264, ~23 min).
- El análisis se guarda en `.cache`: repetir el mismo vídeo con otras opciones (`-d`, `-t`, `-m`, `-z`…)
  se salta la parte lenta y solo corta los clips.
- Con `--solo-audio` tarda muy poco, pero no detecta jefes ni cinemáticas.

## 6. Ajustar la detección

Todo está en `src/shorts/config.py` y en los constructores de `src/shorts/analysis/frame_analyzers.py`
(explicación detallada en [03-algoritmos.md](03-algoritmos.md)):

- **Jefes** (`BossBarAnalyzer`): `min_width` / `max_width` (ancho de la barra, 22-65 % de la pantalla),
  `bands` (franjas donde se busca: arriba 0-13 % y abajo 80-97 %),
  `min_thickness` / `max_thickness` (la barra debe ser fina: 2-8 px a 360p, con borde superior e inferior),
  `persist_window` / `persist_ratio` (la misma fila en ≥ 50 % de una ventana de 10 s),
  `hud_block` / `hud_block_ratio` (una barra presente en > 80 % de los bloques de 10 min del vídeo
  es la del jugador y se ignora).
- **Combates** (`DetectionSettings`): `boss_min_duration`, `boss_max_gap`, `boss_tail`,
  `boss_merge_gap` (une tramos con la barra en la misma fila separados hasta 90 s: un solo clip por combate),
  `boss_static_scene` (el remate se alarga hasta `boss_tail` s, pero para si la imagen se queda quieta).
- **Cinemáticas** (`LetterboxAnalyzer`): `band` (alto de las bandas negras), `dark_ratio`,
  `pure_ratio` (bandas de negro puro) y `min_sharpness` (borde nítido banda/imagen): así el
  fondo oscurecido de un menú no cuenta como cinemática.
- **Acción** (`ScoringSettings`): pesos de volumen, acción sostenida y cambio de imagen.

## 7. Arquitectura

```
shorts/
├── cli.py                   Argumentos → Settings
├── config.py                Configuración inmutable (dataclasses)
├── pipeline.py              Orquestador: caché/análisis → plan → render → informe
├── ffmpeg.py                Única capa que ejecuta ffmpeg/ffprobe
├── cache.py                 Guarda/recupera las señales de cada vídeo
├── detection.py             Señales por segundo → intervalos (jefes, cinemáticas)
├── sources.py / report.py   Entrada de vídeos, nombres y CSV
├── analysis/
│   ├── video_analyzer.py    Una lectura de ffmpeg → audio + fotogramas a los analizadores
│   ├── frame_analyzers.py   Observers: cambio de imagen, bandas de cine, barra de jefe
│   ├── audio.py             Volumen RMS por segundo
│   └── signals.py           VideoSignals (resultado del análisis)
├── planning/
│   ├── planner.py           Decide los clips: jefes → cinemáticas → acción
│   ├── action.py            Puntuación de tramos de acción
│   └── models.py            Clip y ClipKind
└── rendering/
    ├── layouts.py           Estrategias 9:16 (Strategy): blur (con zoom), crop
    ├── encoders.py          Codificadores (Strategy): libx264, NVENC, Quick Sync, AMF
    └── renderer.py          Corta y codifica el clip
```

- **Nueva señal visual** (p. ej. texto de "VICTORIA"): una clase en `frame_analyzers.py` que herede
  de `FrameAnalyzer`, añadirla en `VideoAnalyzer._build_frame_analyzers` y en `VideoSignals`.
- **Nuevo tipo de clip**: un valor en `ClipKind` y su regla en `ClipPlanner`.
- **Nuevo estilo vertical**: una clase en `layouts.py` registrada en `_LAYOUTS`.

Tests (desde `src`): `py -m unittest discover -s tests -t .`

## Licencia

[MIT](LICENSE). Las fuentes Archivo y Barlow van con su licencia OFL y los iconos de Lucide con la suya
(junto a cada carpeta de recursos).
