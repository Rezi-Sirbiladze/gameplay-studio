# 7. App de escritorio

Ventana para usar el generador sin terminal, con dos pestañas:

- **⚙ Automático:** elegir el vídeo (o arrastrarlo), la carpeta de salida y las opciones,
  generar con barra de progreso y ver la lista de Shorts.
- **📍 Pines:** ver el vídeo, marcar a mano los momentos buenos (graciosos, épicos…) que el
  motor no sabe encontrar, y recortar un Short alrededor de cada pin.
- **Montajes:** un vídeo horizontal con lo que no va en ningún Short (peleas o historia).
- **Publicar:** subir a YouTube el vídeo completo y sus Shorts y dejarlos programados
  (ver [08-publicar-en-youtube.md](08-publicar-en-youtube.md)).
Es **una capa aparte** (`src/shorts_app/`): no toca la detección, lanza el motor (`shorts`)
en otro proceso y lee su informe CSV.

## Usarla

Una vez: `py -m pip install -r src\requirements-app.txt` (instala PySide6, QtMultimedia, las librerías de YouTube y el OCR).

- **Acceso directo «Gameplay Studio»** (escritorio y menú Inicio, con el icono de la app):
  se crea con `py tools/acceso_directo.py` (desde `src/`). Abre el código de esta carpeta con
  `pythonw`, sin consola: siempre la versión al día, sin recompilar nada. También vale
  `abrir_app.bat` o, desde `src/`, `py -m shorts_app`.
- **`.exe`:** doble clic en `construir_app.bat` → `dist\GameplayStudio\GameplayStudio.exe`
  (ffmpeg sigue haciendo falta en el PATH). Es una foto del código del momento: tras cada
  cambio hay que volver a construirlo. `py tools/acceso_directo.py --exe` apunta el acceso
  directo al .exe.
- **Icono** («del horizontal al vertical», elegido por Rezi): `src/shorts_app/ui/resources/app/icono.png`; él y el `.ico` (ventana, barra de tareas y
  .exe) se dibujan con `py tools/icono_app.py`.
- **Ventana:** se puede hacer pequeña (mínimo 460 × 380); lo que no cabe hace scroll.
- **Arranque (~1,4 s hasta ver la ventana, antes ~2,5 s):** las librerías de Google (~1 s) y el
  OCR (~0,4 s) no se importan al abrir, sino la primera vez que se usan (siempre en segundo
  plano). Si se añade algo pesado, que siga esa regla (`tests/test_app_startup.py`).

**Más rápido:** si el vídeo ya se analizó en otra salida junto a él (p. ej. `shorts_salida_v18`),
al generar en una carpeta nueva la app copia ese análisis a `<salida>/.cache` antes de lanzar el
motor, que se salta la lectura del vídeo (~30 min menos con uno de 2 h). Solo lee las otras
salidas. Los clips (del motor y de los pines) se codifican varios a la vez y, con el
codificador «Automático», por GPU si la hay (NVENC en una RTX); se puede forzar en «Codificador».

Las opciones y la última carpeta se recuerdan en `%APPDATA%\ShortsGenerator\preferencias.json`
(una sección por pestaña: `general` y `pines`).

## Pines

1. Elige un vídeo (no una carpeta) a la izquierda y abre la pestaña **📍 Pines**.
2. Reproduce y pulsa **P** (o "📍 Pin aquí") en cada momento bueno. Atajos con el reproductor
   enfocado: Espacio = reproducir/pausa, ←/→ = 5 s, Mayús+←/→ = 1 s, `,`/`.` = un fotograma.
   **Sugerencias:** si el vídeo ya se analizó (pestaña Automático, basta con «Solo analizar»),
   la línea de tiempo marca con puntos azules los momentos candidatos: picos de volumen
   respecto a lo que suena alrededor, mejor si la imagen cambia mucho a la vez (golpes,
   explosiones, gritos, música que entra). **N / B** saltan al siguiente / anterior, 5 s antes
   para verlo venir. Es solo una ayuda: el pin lo pones tú (`domain/suggestions.py`).
3. En la línea de tiempo se ve en amarillo el tramo que entrará en cada clip:
   **segundos antes** del pin (el contexto) y **después** (la reacción); 20 y 10 por defecto.
   Pines cuyos tramos se solapan salen en un solo clip.
4. **Recortar N pines** → `PREFIJO_<capítulo>_pinNN_<hora>.mp4` en la carpeta de salida, con el
   formato, zoom y prefijo del formulario de la izquierda, e informe `informe_pines.csv`.

- **Buscar el momento** (si el vídeo ya se analizó: en la salida elegida o en cualquier
  `*/.cache` junto al vídeo, p. ej. `shorts_salida_v18`): no hace falta clavar el segundo.
  El clip se mueve al pico más fuerte a ±15 s del pin (volumen por encima de lo normal en su
  entorno + cambio de imagen); si no hay pico claro, manda el pin. El final se alarga hasta
  8 s si la acción sigue sonando, nunca pasa de 60 s y no empieza ni acaba en un menú o en
  negro (`DeadTime` del motor). El registro explica qué hizo con cada pin, p. ej.
  `Pin 0:43:20 -> momento fuerte en 0:43:27: 0:43:00-0:43:38`.
- **Ajustar a cortes de plano:** inicio y fin al corte de plano más cercano (±3 s), sin dejar
  nunca fuera el pin ni el momento.
- Ambas cosas se pueden apagar en la pestaña (ventana fija). La franja amarilla de la línea
  de tiempo es la ventana fija: una vista previa aproximada.
- Los pines se guardan por vídeo en `%APPDATA%\ShortsGenerator\pines\`: puedes cerrar la app
  y seguir otro día.
- El recorte lo hace `shorts_app/pin_cutter.py` en otro proceso (`py -m shorts_app.pin_cutter
  vídeo -o salida --pin 754.5 --pin 1200 --antes 20 --despues 10`), con el `ClipRenderer` del
  motor. La detección automática no cambia.
- **Recortar otra vez es rápido:** solo se codifican los pines nuevos o cambiados. Los clips
  ya hechos (mismo vídeo, tramo, modo y zoom) se apuntan en `.registro_pines.json` dentro de la
  salida; si un pin nuevo queda en medio y los demás cambian de número, solo se renombran.
  `--rehacer` recorta todo de nuevo.

## Montajes (pestaña Montajes)

Un vídeo HORIZONTAL con lo que NO va en ningún Short (nunca repite lo de un Short). Necesita el
análisis (como Pines). Solo peleas e historia: desde 0.27.0 no hay montaje de jefes (Rezi: los jefes
ya van enteros en sus Shorts).

**Cortes de 2-3 s en los golpes (0.26.0, Rezi: «los clips no deberían ser más de 3 s»):**
peleas = el mejor golpe de cada zona de pelea, cortes secos, zoom/destello/cámara lenta solo en los
mejores;
historia = un momento de cada escena con fundidos rápidos (`domain/highlights.py`,
`domain/montage_style.py`). Se monta por partes (un ffmpeg por corte, 3 a la vez, con progreso).

**Lo principal es automático (0.21.0):** al terminar de generar los Shorts de un vídeo, la app crea
solo el resumen con los trozos que propone. Se quita con la casilla
«Crearlos solos al generar los Shorts». Nunca sustituye uno que ya exista. «Crear los tres» los lanza
a mano; «Crear el montaje» hace solo el tipo elegido con los trozos que dejes marcados.

**Nombres y capítulos (0.22.0):** los trozos de jefe y de escena llevan el nombre de su capítulo
(pestaña «Pines y capítulos»). El `.txt` del montaje empieza con los capítulos para pegar en la
descripción de YouTube.

- **Peleas:** los mejores trozos de pelea contra enemigos normales, con la misma puntuación que la
  acción de los Shorts (volumen, intensidad sostenida, cambio de imagen; sin menús ni planos
  montados ni el personaje quieto). Se cogen de la más intensa a la menos hasta llenar la
  «Duración» (1-30 min), con trozos de «Cada trozo» s (6-30) separados al menos 20 s entre sí, y
  salen en el orden del vídeo. Nunca un combate de jefe ni una escena.
- **Historia:** todas las cinemáticas en orden (y las conversaciones si se marca). Dos escenas
  casi seguidas van juntas; los restos de menos de 8 s se quitan.
- **Jefes:** cada combate entero desde su último intento (el que lo vence, como el [❌] de
  Capítulos) y sin los menús de pausa (3 s o más de pantalla quieta o negra).
- «Sin lo que ya está en un Short» (peleas e historia): quita lo que sale en los Shorts de la
  salida elegida (automáticos y de pines).
- La lista se puede desmarcar trozo a trozo; doble clic lo enseña en el reproductor.
- **Crear el montaje** → `<PREFIJO>_<capítulo>_montaje_<tipo>.mp4` en la salida y un `.txt`
  con dónde va cada trozo y de qué minuto del original sale. Si ya existe, pregunta.
- Cómo se hace (`shorts_app/montage_maker.py`, otro proceso; `.exe --montaje`): cada trozo se
  codifica en horizontal con un fundido a negro de 0,4 s (varios a la vez, GPU si la hay) en
  `<salida>/.montaje_<nombre>/`, y después se pegan sin recodificar (`ClipJoiner` del motor; si
  no casan, recodifica). La carpeta temporal se borra al terminar (y las de montajes cancelados,
  al empezar el siguiente).

## Editar un Short

Clic derecho en un Short de cualquier lista (Shorts automáticos, clips de pines o Publicar) →
**Editar inicio y fin…**, o el botón «Editar inicio y fin» encima de la lista de Shorts.

- Se abre el vídeo ORIGINAL alrededor del Short (30 s antes y después) con su tramo en magenta.
  «Inicio aquí» (I) / «Fin aquí» (O) usan el momento del reproductor; también se escriben los
  tiempos (h:mm:ss) o se mueven con las flechas. «Desde el inicio» y «El final» reproducen y se
  paran solos al acabar el Short.
- **Guardar y volver a cortar** (`shorts_app/short_editor.py`, otro proceso; `.exe --editar`):
  mismo archivo, mismo formato y zoom que el formulario, y su fila del informe cambia (inicio,
  fin, duración, tramos): la lista, Publicar (miniatura, quién habla) y el montaje lo ven solos.
- Un Short de jefe hecho de varios tramos (sin los menús de pausa) conserva sus saltos de dentro:
  solo cambian el principio del primero y el final del último (`domain/short_edit.retime`).
- La primera edición guarda el Short del programa en `<salida>/.ediciones/` (con sus tramos);
  **Volver al original** lo deja como estaba. Nunca se borra nada.
- De 3 s a 3 min (YouTube acepta Shorts de hasta 3 min; más de 1 min se avisa). Un Short ya
  subido a YouTube no se edita desde Publicar (no cambiaría el de YouTube).

## Miniatura del vídeo completo (pestaña Publicar)

La app la hace sola: fotograma del último jefe poco antes del golpe de gracia y su nombre en grande
(si ya lo tiene). Queda en la salida como `miniatura_<vídeo>.jpg` para subirla a mano; si la app sube
el vídeo completo, la pone ella (solo en canales verificados con el teléfono; si no, avisa y sigue).
El título del vídeo nuevo se propone a partir del último usado («NTE #1» → «NTE #2»).

Los montajes hechos (pestaña Montajes) salen al final de la lista de Publicar y se programan
repartidos entre los días de los Shorts, con sus capítulos y el enlace al vídeo completo (0.24.0).

## Capítulos de YouTube (pestaña 🕒 Capítulos)

- Al elegir un vídeo ya analizado, propone los capítulos con la misma detección que los Shorts:
  combates de jefe (barra de vida) como «Jefe 1, Jefe 2…», cinemáticas `[🎬]`, conversaciones
  `[💬]` y el resto `[🗺️] Explorando`. Los tramos de menos de 30 s se unen al vecino; una
  cinemática a mitad de combate lo parte y el jefe sigue después con el mismo número.
- **Nombres de jefe leídos de la pantalla** (0.18.0): la primera vez que se abre un vídeo, la
  app lee en segundo plano el texto que hay junto a la barra de vida de cada jefe (OCR local,
  RapidOCR, sin conexión) y cambia «Jefe N» por su nombre («Nv.22 Jinete sin Cabeza» → «Jinete
  sin Cabeza»: el nivel se quita). Solo toca los que aún se llaman «Jefe N»; lo que no lee se
  queda así y se avisa. El botón del escáner lo vuelve a intentar. Tarda unos 15 s con 4 jefes.
  Genérico: la franja que lee sale de la fila de la barra que detectó el análisis (arriba o
  abajo de la pantalla), no de nada propio de un juego. nte 1: Marco de cuadro, Taygedo,
  MANISHFilm, Jinete sin Cabeza.
- **Nombres de zona** (0.43.0): después de los jefes, la app busca en los tramos de explorar
  los carteles que salen al entrar en una zona nueva (texto grande y corto que aparece unos
  segundos, esté donde esté) y cambia «Explorando» por ese nombre. Si el cartel sale a mitad
  del capítulo, lo parte; los capítulos de explorar sin cartel siguen en la última zona vista.
  Se descartan el HUD fijo, los menús, los subtítulos y los «Has muerto». Desde 0.45.0, un
  cartel al empezar una cinemática es el **título de la misión**: esa cinemática se llama así y
  se queda con los capítulos que vienen detrás hasta el siguiente título o jefe; y si los
  carteles de zona cambian demasiado (más de 12 por hora) se ignoran. Tarda unos minutos
  en un vídeo de 1 h (solo mira fotogramas clave). Qué revisar en cada juego:
  [09-calibrar-por-juego.md](09-calibrar-por-juego.md).
- Doble clic para cambiar el tiempo o el título; el icono, con el desplegable (🗺️ 🎬 🎭 💬 ❌ ❗ 🎇 ⚔️ 🏆
  o ninguno). Al renombrar un jefe, se renombran también los demás trozos de ese combate.
- «Añadir en el momento del vídeo» usa la posición del reproductor de la pestaña Pines; «Ver
  en el vídeo» lleva el reproductor a ese capítulo.
- Lo editado se guarda solo, por vídeo, en `%APPDATA%\ShortsGenerator\capitulos\`.
- «Copiar» deja el texto en el portapapeles (`00:00 [🗺️] Explorando`, y a partir de
  la primera hora `01:05:58 …`) y avisa si incumple las reglas de YouTube: el primero en 00:00,
  al menos 3, cada uno de 10 s o más.
- No sabe los nombres (jefes, zonas) ni los créditos: eso se escribe a mano.

## Arquitectura (MVP)

```
shorts_app/
├── __main__.py        entrada; `--motor` / `--pines <args>` ejecutan el motor / el recortador (.exe)
├── main.py            raíz de composición (`build_app`): crea servicios, vistas y presenters
├── pin_cutter.py      recortador de pines (proceso aparte, mismo formato de progreso que el motor)
├── montage_maker.py   montador de vídeos horizontales (proceso aparte; `--montaje` en el .exe)
├── short_editor.py    vuelve a cortar un Short con otro inicio/fin (proceso aparte; `--editar`)
├── cli_types.py       tipo de argumento «inicio-fin[:tipo]» que comparten esos dos
├── domain/
│   ├── models.py        GenerationRequest, PinRequest, PinOptions, EngineJob, Progress… (sin Qt)
│   ├── formatting.py    format_hms / format_size (los usan la UI y el recortador)
│   ├── chapters.py      capítulos de YouTube: etiquetas por segundo → capítulos, texto y reglas
│   ├── boss_names.py    nombres de jefe por OCR: qué fotogramas y franja leer, limpiar, votar, aplicar
│   ├── zone_names.py    nombres de zona por OCR: qué es un cartel, HUD fijo (BoxMemory), juntar, poner en capítulos
│   ├── speakers.py      quién habla: patrón nombre + frase en cualquier sitio, votación, título/descripción
│   ├── enemies.py       enemigo de un Short de acción: texto corto que se mueve con él, sin HUD ni carteles
│   ├── montage.py       montajes: opciones, trozo, índice, capítulos, nombre del archivo
│   ├── short_edit.py    editar un Short: tramos nuevos (conserva los saltos), límites, avisos
│   ├── pin_planning.py  pines → tramos (buscar el momento, reacción, cortes, unir). Lógica pura
│   └── suggestions.py   momentos candidatos desde las señales del análisis. Lógica pura
├── services/
│   ├── contracts.py       interfaces: ShortsRunner, VideoInspector, PreferencesStore, PinStore, SystemShell
│   ├── engine_command.py  peticiones → EngineJob (motor o pines); valida con el propio `shorts.cli`
│   ├── progress_parser.py líneas del motor → etapa y %
│   ├── report_reader.py   lee `informe_shorts.csv` / `informe_pines.csv`
│   ├── chapter_detector.py etiquetas por segundo con la detección del motor (jefe, cine, diálogo)
│   ├── montage_source.py  trozos de un montaje con el análisis guardado (MontageSource)
│   ├── report_writer.py   cambia la fila de un Short editado en los informes CSV
│   ├── short_backups.py   copia del Short antes de editarlo y «volver al original» (ShortOriginals)
│   ├── cut_registry.py    pines ya recortados en una salida (para no codificarlos otra vez)
│   ├── preferences.py     JSON de preferencias y de pines por vídeo
│   ├── signals_lookup.py  busca el análisis guardado del motor para un vídeo (y lo reutiliza)
│   ├── suggestion_provider.py  sugerencias a partir de ese análisis
│   ├── analysis_reuse.py  reutiliza un análisis de otra salida (y dice si el vídeo está analizado)
│   ├── engine_process.py  (Qt) QProcess: lanza y cancela el motor (mata también sus ffmpeg)
│   ├── video_inspector.py (Qt) duración + miniatura en un hilo, con la capa ffmpeg del motor
│   ├── text_reader.py     TextRecognizer con RapidOCR (se importa al usarlo; sin él, no hay lectura)
│   ├── boss_name_reader.py BossNameReader: análisis guardado + recortes con ffmpeg + OCR + votación
│   ├── speaker_reader.py  SpeakerReader con OCR + CachedSpeakerReader (decorador, JSON en disco)
│   ├── match_reader.py     MatchReader: partidas (modo, mapa, resultado) de los carteles ya leídos
│   ├── zone_name_reader.py ZoneNameReader: fotogramas clave + detector rápido + OCR + caché
│   ├── frame_grabber.py   varios fotogramas en UNA llamada a ffmpeg (lo usan los dos lectores)
│   ├── json_cache.py      caché JSON pequeña (lo leído por OCR no se repite al reabrir)
│   └── system_shell.py    (Qt) abrir archivos/carpetas
├── presenters/
│   ├── views.py           contratos MainView y PinsView (Protocol) + FormValues
│   ├── job_monitor.py     ciclo común de un trabajo en segundo plano: log, etapa, barra, fin
│   ├── close_guard.py     al cerrar: pregunta UNA vez, cancela lo que corre y guarda preferencias
│   ├── main_presenter.py  lógica de la pestaña automática (y avisa del vídeo/salida elegidos)
│   ├── pins_presenter.py  lógica de la pestaña de pines
│   ├── chapters_presenter.py lógica de la pestaña de capítulos
│   ├── montage_presenter.py  lógica de la pestaña Montajes
│   └── short_editor_presenter.py lógica de la ventana del editor de Shorts
└── ui/
    ├── main_window.py     cumple MainView: solo pinta y emite señales
    ├── widgets/           VideoPanel, OptionsForm, ProgressPanel, ResultsTable,
    │                      PinsPage, VideoPlayer, PinTimeline (línea de tiempo dibujada a mano),
    │                      common (títulos, pasos, botones con icono, línea de estado)
    │                      HomePage (inicio) con DropZone (hueco del vídeo) y StepStrip (pasos que
    │                      se rellenan), PillButton (botón principal)
    ├── home_look.py       titular y color de inicio según lo que está pasando (sin Qt)
    ├── theme.py           identidad visual: modo claro/oscuro, fuentes e iconos SVG
    ├── palette.py         los colores (tonos) en claro y en oscuro (sin Qt)
    ├── tinted.py          iconos y celdas que cambian de color con el modo
    └── resources/         style.qss (estilos, colores como @NOMBRE@), fonts/ (Archivo, OFL; Barlow
                           Condensed para los vídeos) e icons/ (Lucide, ISC)
```

Reglas:

- **La vista no decide nada** y **el presenter no importa Qt**: se testea con vistas y
  servicios falsos (`tests/test_app.py`, sin PySide6).
- El presenter depende de los **contratos**; solo `main.py` conoce las implementaciones.
- **Contrato con el motor:** sus argumentos de línea de comandos, sus mensajes de progreso
  (`[1/2] vídeo`, `NN %`, `Clips: …`, `h:mm:ss (N s) -> archivo`) y el CSV. Si el motor cambia
  esos textos, la barra pasa a indeterminada pero todo sigue funcionando; actualiza
  `progress_parser.py` y su test.
- Los valores por defecto del formulario salen de `shorts.config` (no se duplican).

## Ideas siguientes

- Calibrar las sugerencias con lo que Rezi marque de verdad (qué pines coinciden con picos).
- ~~Ajustar a mano el inicio y el fin de cada clip~~ (0.20.0: editor de Shorts).
- Montajes: música de fondo propia, o rótulos con el nombre del jefe entre trozos.
- Notas por pin (para el título del Short).

## Versiones de la app

Hasta la 0.66 (20 dic 2026). Lo de después (Witcher, Apex, bajas, enemigo en el título, repasos), en
[CHANGELOG.md](CHANGELOG.md), que es la lista completa y al día.

| Versión | Cambios |
|---|---|
| 0.1.0 | Ventana: elegir vídeo/carpeta, opciones, generar con progreso, cancelar, lista de Shorts |
| 0.2.0 | Pestaña de pines: reproductor, línea de tiempo, recorte en cada pin |
| 0.3.0 | Sugerencias de momentos (picos de volumen/imagen) con N / B |
| 0.4.0 | El pin busca el momento fuerte a ±15 s, alarga la reacción, quita bordes muertos |
| 0.5.0 | Repaso: ciclo de trabajo común (`JobMonitor`), cierre con una sola pregunta (`CloseGuard`), preferencias por secciones, P/N/B en toda la pestaña, pausa al cambiar de pestaña, tabla ordenada por número, un cambio de vídeo durante un recorte espera a que acabe, formatos y etiquetas sin duplicar |
| 0.6.0 | Velocidad: reutiliza el análisis de otras salidas al generar en una carpeta nueva; recortes de pines en paralelo (3 a la vez) |
| 0.7.0 | Adaptada al motor 3.10: elegir codificador (GPU/CPU), progreso con clips en paralelo (cada línea = clip terminado), errores por clip sin parar el resto; pines con el mismo codificador |
| 0.8.0 | Revisión: recortar otra vez solo hace los pines nuevos o cambiados (registro `.registro_pines.json`; si un pin nuevo queda en medio, los demás solo se renombran; `--rehacer` fuerza todo); cada clip se escribe a `.parcial.mp4` y se renombra al terminar (cancelar no deja archivos a medias); informes CSV rotos o abiertos no tumban la app; al cambiar solo la carpeta de salida, la pestaña de pines enseña los clips de esa carpeta; vídeo movido o borrado con la app abierta no la rompe; ajustar a cortes ya no puede pasar de 60 s; pines después del final se avisan; el registro dice cuándo quita menú/negro de los bordes; un clip fallido no deja temporales |
| 0.9.0 | Pestaña 🕒 Capítulos: capítulos de YouTube propuestos con el análisis (jefes, cinemáticas, conversaciones, explorar), editables (tiempo, icono, título), guardados por vídeo y listos para copiar, con las reglas de YouTube comprobadas |
| 0.9.1 | Busca el análisis guardado también un nivel más abajo junto al vídeo (`Videos/Shorts/shorts_salida_v20` con el vídeo en `Videos/`) y junto a la salida elegida; propone la salida nueva donde guardaste la última |
| 0.10.0 | Diseño más claro: a la izquierda solo lo común (vídeo, dónde se guarda y tarjeta «Análisis» con «Analizar el vídeo» si falta); las opciones pasan a la pestaña de Shorts automáticos con ayuda en palabras normales y lo técnico plegado en «Avanzado»; cada pestaña explica arriba qué hace |
| 0.10.1 | Revisión de diseño (design-critique/ux-copy): botón principal desactivado en gris (no parece un error), ayuda en la lista de pines vacía, textos sin jerga («Afinar: buscar lo más intenso cerca del pin», «Empezar y acabar en un cambio de plano», «↺ Empezar de cero») |
| 0.11.0 | Rediseño visual «sala de montaje»: grafito azulado, ámbar para lo que pulsas y marcas (botón principal, pines, cabezal), verde agua para lo que propone el programa, coral para avisos; tipografía Barlow; iconos SVG Lucide en vez de emojis (regla de Rezi: nada de emojis como iconos); pestañas con subrayado ámbar; pasos 1-2-3 numerados; colores en un solo sitio (`ui/theme.py`) |
| 0.12.0 | Pines (pedido por Rezi): encima de la barra, volumen (gris) y picos (verde agua: suena más que lo de alrededor) del análisis, una columna por píxel con el máximo de su tramo (`domain/intensity.py`); botones y teclas `,` `.` de 1 fotograma (usa los fps reales del vídeo y pausa antes) y velocidad 0,25×–2× (`[` `]`); atajos en un tooltip «Atajos de teclado» |
| 0.12.1 | Leyenda de la gráfica de Pines en frases (Rezi no la entendía); golpe de sonido en blanco (antes mismo color que las sugerencias); solo cuenta como golpe desde 4 dB sobre lo de alrededor; tooltip con el momento y qué se oye |
| 0.13.0 | Pedido por Rezi: todas las explicaciones pasan a un icono «?» (circle-help) con tooltip (`help_icon`, `SectionHeader`, `label_with_help`); qué hace cada pestaña, en el tooltip de la pestaña. Sugerencias de Pines de un color por tipo de momento (jefe rojo, cinemática violeta, conversación azul, explorando verde agua) usando `chapter_labels` del análisis (`Suggestion.kind`, `with_kinds`) |
| 0.13.1 | Capítulos: [❌] = último intento contra el jefe (Rezi). `final_attempts` estima dónde empieza (hueco sin barra ≥ 5 s con pantalla negra o fija = reintento); sale como capítulo aparte «[❌] Jefe N», o en el mismo capítulo si fue el único intento. Renombrar el jefe renombra también su [❌]. nte 1: Jefe 1 a 40:47, Jefe 4 a 2:05:49 |
| 0.13.2 | Pines: pantalla completa (botón, F o doble clic; Esc/F/doble clic para salir). Saca el reproductor entero (vídeo, barra, botones) a una ventana negra y lo devuelve a su sitio; P, N y B también funcionan ahí; Alt+F4 no lo cierra, lo devuelve |
| 0.14.0 | Intentos contra jefes (`boss_attempts`): muerte = barra fuera ≥5 s con ≥2 s de pantalla en negro; el menú de pausa (sin negro) ya no cuenta (fallaba el Jefe 1 de nte 1). Las muertes salen como cruces coral bajo la barra de Pines. Muertes fuera de jefes: no se detectan (los fundidos a negro de carga/transición son iguales con estas señales) |
| 0.14.1 | «Un vídeo…» / «Varios vídeos…» (antes «Elegir carpeta», que confundía) con ayuda |
| 0.15.0 | Pedido por Rezi: Pines y Capítulos en la misma pestaña («Pines y capítulos»): reproductor y pines a la izquierda, capítulos (tabla arriba, texto abajo) a la derecha; botones de capítulos con solo icono; la ventana abre maximizada |
| 0.15.1 | Pines: franja de color bajo la barra con TODOS los tramos (jefe, cinemática, conversación; `kind_segments`) — los puntos solo son golpes de sonido; botón y tecla C para copiar el momento en formato de capítulo |
| 0.15.2 | Rezi: fuera los puntos; franja entera en color (explorar en verde agua); N / B siguen saltando a los golpes de sonido fuertes; cruces de muertes se quedan |
| 0.15.3 | Muertes: calavera SVG (Lucide skull) bajo la franja en vez de cruces |
| 0.16.0 | «Cuántos (los mejores)»: la app pide al motor solo los 10 mejores por vídeo (`--mejores`, 0 = «Todos»): jefes siempre, las cinemáticas y conversaciones que mejor se entienden solas (topes en «Avanzado») y acción si queda hueco |
| 0.17.0 | Pestaña «Publicar» (pedido por Rezi): sube a YouTube el vídeo completo (capítulos en la descripción) y sus Shorts y los programa, un Short al día a las 20:00 desde el primer día libre del canal; títulos propuestos («LOTF #13-1», nombre del jefe), orden y selección editables; nunca sube dos veces lo mismo. Ver [08-publicar-en-youtube.md](08-publicar-en-youtube.md) |
| 0.17.1 | Publicar: el vídeo completo puede estar ya subido a mano («Ya está en YouTube»: se pega el enlace; los Shorts llevan ese enlace y empiezan cuando se publica) |
| 0.17.2 | Publicar: el calendario ve también los Shorts programados (privados con fecha) |
| 0.34.0 | Pantalla de inicio súper limpia: vídeo, enlace si ya está subido y un botón «Crear y subir todo»; lo demás en Configuración |
| 0.34.1 | El resumen automático rehace uno más viejo que los Shorts |
| 0.35.0 | Dos botones en inicio: «Crear todo» (Shorts + Resumen) y «Subir todo» |
| 0.36.0 | Al subir: fecha de estreno, miniaturas de Shorts y montajes, lista de reproducción, etiquetas, sin IA ni promoción de pago |
| 0.37.0 | Lista y etiquetas de cada serie sacadas del capítulo anterior del canal |
| 0.37.1 | Shorts numerados con espacio («NTE #1 2»), sin guion |
| 0.38.0 | Miniatura del resumen: la de la serie con «RESUMEN #N»; capítulo anterior con títulos «Episodio · Juego #N» |
| 0.39.0 | Inicio enseña lo que hará «Subir todo» |
| 0.39.1 | Repaso: inicio prepara nombres y miniaturas sin abrir Publicar; «Subir todo» espera a que esté listo |
| 0.43.0 | Capítulos: los «Explorando» toman el nombre de la zona del cartel que sale al entrar en un sitio nuevo (OCR local, en cualquier parte de la pantalla; HUD fijo, menús, subtítulos y «Has muerto» fuera); un cartel a mitad parte el capítulo |
| 0.48.0 | **Tus exclamaciones** (lista editable): un momento en que dices «¡ostras!», «backflip»… suelto puntúa más y en un vídeo comentado se llena el máximo de Shorts con acción |
| 0.48.1 | «Tus exclamaciones» por defecto sacadas de tu comentario de GTA 3 (20 palabras); títulos animados mirados cada 0,25 s |
| 0.66.0 | Títulos de Shorts sin textos sueltos como «Grandiosa» o «TAYGEDO» |
| 0.65.0 | «Resumen \| Serie #1» cuando el capítulo no lleva número |
| 0.64.0 | El resumen nunca sale el mismo día que el capítulo |
| 0.63.0 | Lo borrado en YouTube Studio se vuelve a subir (el registro ya no lo da por subido) |
| 0.62.0 | El resumen acaba con tu despedida |
| 0.61.0 | Carteles y menús se buscan mientras se hacen los Shorts (el resumen sale antes) |
| 0.60.0 | Un fallo no es capítulo propio de YouTube en el resumen sin actos |
| 0.59.0 | El resumen se salta los menús (muchas cajas de texto en pantalla) |
| 0.58.0 | Short vertical automático «Todos mis fails» con tus muertes y fallos (sin la palabra «muerte» en YouTube) |
| 0.57.0 | Pines: la línea de tiempo marca las muertes y fallos de los carteles |
| 0.56.0 | Muertes y fallos («Mission failed») dentro de su acto, en orden |
| 0.55.0 | Resumen: Shorts de jefe enteros y muertes contra jefes (NTE) |
| 0.54.0 | Muertes: 9 min y 13 encontradas en gta3 9; el relleno prefiere tus exclamaciones |
| 0.53.0 | Resumen = los Shorts enteros en orden + relleno por actos; capítulos de YouTube por acto arreglados |
| 0.52.0 | Resumen: lo mejor de cada Short en su sitio y, al final, todas las muertes (cartel «Wasted», «You died»…) |
| 0.51.0 | Resumen con guion: por actos (misión, zona o jefe), en orden, con cortes de 5-7 s |
| 0.50.0 | Cada vídeo en su carpeta dentro de la salida elegida (`shorts_salida/gta3 9`) |
| 0.49.1 | Publicar avisa si dos Shorts enseñan el mismo momento (un pin sobre un Short ya hecho) |
| 0.49.0 | Sin jefes: miniatura con el mejor Short de acción (fotograma nítido) y títulos de Short con el nombre de la misión |
| 0.48.2 | Editor y Pines con subtítulos; montajes de menos de 30 s avisados (y saltados en «Crear los tres»); títulos de misión votados palabra a palabra |
| 0.47.0 | Opción **Tu voz** (activada): subtítulos con lo que dices si el micro va en una pista aparte (Whisper en el PC). Motor 3.22.0: momentos medidos sin tu voz, tus reacciones suman, sin cortar frases |
| 0.46.0 | Opción **Escenas** (fondo desenfocado por defecto): cinemáticas y diálogos con la imagen entera aunque la acción vaya recortada. Títulos de misión entre comillas y en cinemáticas cortas (GTA 3). Motor 3.21.0: cinemáticas cuando desaparece el HUD |
| 0.45.0 | Capítulos: un cartel al empezar una cinemática es el título de la misión (un capítulo por misión); los carteles de zona que cambian demasiado (conducir por una ciudad) se ignoran |
| 0.44.0 | Publicar: «Shorts al día» (1-6, 3 por defecto, se recuerda): el último a las 20:00 y los demás cada 3 h antes; lo que sobra se reparte (10 a 3 = 4 + 3 + 3); el vídeo completo sale con el primer Short |
| 0.42.0 | Más rápido sin perder calidad (motor 3.20.0): resumen 195 → 132 s, Shorts 62 → 59,5 s |
| 0.41.0 | Más rápido (motor 3.19.0): análisis 20 → 11 min con CPU y GPU a la vez; resumen 234 → 191 s recortando directamente del vídeo |
| 0.40.0 | Repaso: menos cuota (vídeos del canal leídos una vez, procesado en una consulta); montajes viejos no se suben; inicio avisa si hay algo en marcha |
| 0.33.0 | Montajes sin cámara lenta (Rezi: «no funciona») |
| 0.32.0 | Montajes sin pantallazos negros: se miran al fotograma en cada trozo (motor 3.18.0) |
| 0.31.0 | Resumen sin pantallazos negros (fundidos fuera de los cortes); probado entero en el PC: 3 min 53 s |
| 0.30.0 | Efectos del montaje ~5 veces más rápidos (motor 3.17.0); Resumen: jefes acaban en su golpe de gracia (como sus Shorts) y las conversaciones no cortan frases |
| 0.29.0 | Montaje «Resumen»: el vídeo entero a cortes y en orden (peleas, escenas y jefes), creado solo y programado como los demás |
| 0.28.0 | Peleas como un montaje de verdad: jugadas enteras de 3-6 s, intro de planos de cine, color frío con brillo, transiciones de zoom/desenfoque/barrido (motor 3.16.0) |
| 0.27.0 | Sin montaje de jefes (solo peleas e historia, siempre fuera de los Shorts) |
| 0.26.0 | Montajes de cortes de 2-3 s centrados en golpes; efectos solo en los mejores (motor 3.15.0) |
| 0.25.1 | Montaje por partes (no se congela con 25 trozos a 1440p) y progreso visible (motor 3.14.1) |
| 0.25.0 | Montajes de verdad: transiciones variadas, cámara lenta en el golpe, zoom de impacto, destellos, rótulos con el nombre del jefe, título y color (motor 3.14.0) |
| 0.24.1 | Repaso: miniatura solo al abrir Publicar, no editar Shorts ya subidos desde ninguna lista, cabecera con montajes |
| 0.24.0 | Los montajes se programan con los Shorts (repartidos entre sus días, con capítulos y enlace al vídeo completo) |
| 0.23.0 | Miniatura automática del vídeo largo (último jefe + su nombre; se pone al subir si YouTube deja) y título propuesto a partir del último |
| 0.22.0 | Montajes con los nombres de los capítulos (jefes, escenas) y capítulos para YouTube en su .txt |
| 0.21.0 | Montajes automáticos al terminar los Shorts (los tres, sin sustituir nada) y botón «Crear los tres» |
| 0.20.0 | Pestaña Montajes (peleas, historia, jefes; vídeo horizontal con fundidos y su índice .txt) y editor de Shorts (inicio y fin viendo el original, mismo archivo, informe actualizado, copia y «volver al original»; desde Automático, Pines y Publicar). Arreglo: la lista de Shorts sale al abrir la app |
| 0.19.2 | Subida más robusta (cortes de red de DNS y del permiso se reintentan; 429/límite pasajero espera; permiso retirado para con mensaje), renombrado de pines sin `.mover` huérfanos, informe de pines bloqueado con mensaje claro |
| 0.19.1 | Repaso: personajes por ruta (no heredar de otra salida), respuesta vieja de «ya en YouTube» descartada, OCR de personajes solo con la pestaña abierta, nombres de jefe no leídos no se repiten al abrir (caché), plan una vez por repintado |
| 0.19.0 | Publicar: quién habla en los Shorts de conversación/cinemática (OCR del fotograma entero, patrón nombre + frase, sin zona fija) en título y descripción; cacheado en disco |
| 0.18.2 | Nombres de jefe: una llamada a ffmpeg por combate (nte 1: 4 en vez de 32) |
| 0.18.1 | Arreglo: ya no se abren ventanas negras de ffmpeg.exe (todas las llamadas con `CREATE_NO_WINDOW`) |
| 0.18.0 | Pedido por Rezi («¿no hay nada que lea texto?»): los capítulos de jefe toman solos el nombre que se lee junto a la barra de vida (OCR local); con ellos, los títulos de los Shorts de jefe en Publicar. Botón para volver a leer. Requiere `rapidocr_onnxruntime` |
| 0.17.3 | Publicar: miniatura y momento de cada Short (doble clic = verlo), Shorts de jefe titulados con su capítulo («Jefe 2 | …») y aviso de los que faltan por nombrar |
