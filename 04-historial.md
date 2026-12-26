# 4. Historial: cómo se llegó hasta aquí

Todas las pruebas se hicieron con `nte 1.mkv` (2 h 26 min, 1440p60, 65 GB, 3 pistas de audio:
mezcla, juego y una muda) en el PC de Rezi (Windows, Python 3.12, ffmpeg de winget).

## v1 — Script base (9 dic, mañana)

- **Qué hacía:** volumen por segundo + cambios de escena con el filtro `scene` de ffmpeg.
  Puntuaba ventanas de 50 s (volumen 45 %, acción sostenida 35 %, escenas 20 %) y sacaba
  las 5 mejores sin solaparse. Salida 9:16 con fondo desenfocado. Solo librería estándar.
- **Arreglos sobre la marcha:**
  - El vídeo tenía 3 pistas de audio y se metían las 3 en cada Short → ahora se usa solo la 1.ª.
  - Se analizaba dos veces (al usar `--solo-analizar` y al generar) → **caché del análisis**.
  - Opción `--zoom` para el modo blur.
- **Resultado:** 31 min en total. De los 5 clips, uno era perfecto (jefe, terminaba en la
  muerte), uno era un jefe genérico, dos eran cinemáticas (que a Rezi le gustan) y uno, una
  pelea normal.
- **Lo que pidió Rezi:** todas las cinemáticas, todos los jefes, 30 s, sin zoom, nada
  específico de un juego, y optimizar.

## v2 — Jefes, cinemáticas y una sola lectura (9 dic, tarde)

- **Una sola lectura:** un proceso de ffmpeg saca a la vez el audio a un temporal y los
  fotogramas grises por un pipe a varios analizadores (patrón Observer). Se añadió numpy.
- **Detectores nuevos:** bandas negras (cinemáticas) y barra de jefe (borde horizontal
  largo y centrado arriba o abajo; se descarta como HUD lo que está en más del 45 % del vídeo).
- **Calibración:** con fotogramas reales se vio que en este juego la barra de jefe está
  **arriba**, y que la barra del jugador (abajo, centrada) también disparaba → filtro de HUD.
- **Planificador:** jefes (últimos 30 s del combate + remate) → cinemáticas enteras (máx.
  60 s) → 3 de acción. Prefijo por defecto `SHORT`.
- **Primer análisis:** 51 "jefes", porque los subtítulos blancos parecían barras →
  se añadió `min_fill` (el borde tiene que ser casi continuo).
- **Resultado:** 25 min de análisis + 14 min de render, 31 Shorts: 21 jefes, 7 cine, 3 acción.
- **Revisión clip a clip** (hojas de contacto, 1 fotograma cada 3 s):
  - Jefes: **solo 7 de 21 eran reales**, y solo 3 terminaban en el remate. El resto eran
    pantallas de carga, la cajita del tutorial, menús (Ajustes, Logros, Mensajes), el modo
    foto, conducción y diálogos. El combate del Jinete (28 min) salió 3 veces.
  - Cinemáticas: 5 de 7 buenas; las otras 2 eran el fondo oscurecido de menús.
  - Acción: `accion03` repetía un jefe.

## v3 → v6 — Tres iteraciones de generar → revisar → mejorar (9 dic, noche)

### Iteración 1 (v3): limpiar falsos positivos
- Barra **fina** (borde contrario a 2-8 px), `max_width` 0,65, franjas 0-13 % y 80-97 %.
- **Persistencia:** la misma fila en ≥ 50-60 % de una ventana de 10 s.
- **HUD por bloques:** solo es HUD lo que está en > 80 % de los bloques de 10 min.
- **Un clip por combate.**
- Cinemáticas: negro puro y borde nítido (los modales dejan de contar).
- **Resultado:** falsos positivos de jefe de 14 a 0.

### Iteración 2 (v4): mejores remates y combates completos
- El remate se alarga hasta 8 s, pero para en pantallas estáticas o cinemáticas.
- Unión de tramos de un mismo combate con huecos de hasta 90 s (muertes, cargas).
- La acción evita combates de jefe completos (no solo sus clips).
- Barra más robusta con fondos cargados.

### Iteración 3 (v5-v6): el final de verdad
- El clip de jefe es el **último tramo con la barra realmente visible** (≥ 60 %), no un menú de pausa.
- No se añade un "remate" si el combate sigue después.
- Cinemáticas largas partidas en trozos cortados en cambios de plano.
- **Resultado final (`shorts_salida_v6`):** 15 Shorts.
  - **Jefes:** 4, los 4 reales y uno por combate. 3 terminan en el remate (Taygedo,
    MANISHFilm, Jinete sin Cabeza). El de "Marco de cuadro" no, porque su muerte es una
    cinemática (sale como `cine07`).
  - **Cinemáticas:** 8, todas buenas. La larga de 0:12:28-0:15:03 sale entera en 3 trozos.
  - **Acción:** 3, sin repetir jefes.
  - **Tests:** 34 (24 nuevos con fotogramas sintéticos).
  - **Tiempo:** ~30 min el vídeo completo; ~7 min reutilizando el análisis.

## v7 — Iteración 4: menús de pausa en mitad del combate (9 dic, noche)

- **Problema en v6:** el clip de "Marco de cuadro" terminaba en menús, porque Rezi abría
  Ajustes en mitad del combate; la barra se dejaba de ver como persistente.
- **Cambios:** clips de jefe con **varios tramos** unidos con `concat` (saltan los menús);
  señales `boss_seen_row` (barra vista de pasada) y `brightness`; el combate se alarga
  mientras la barra se siga viendo; remate de hasta 12 s; cinemáticas de menos de 15 s fuera.
- **Revisión de Rezi:** jefe02 (Taygedo) y jefe04 (Jinete sin Cabeza) **perfectos**;
  jefe01 se corta al abrir un menú; jefe03 se corta antes del golpe de gracia.

## v8, v9 y v10 — Iteración 5: el golpe de gracia (9 dic, noche)

Solo cambia la decisión de clips, así que se afinó **con las señales reales de la caché
de v7** (sin volver a analizar) contra los finales vistos en los fotogramas:

| Jefe | Final real (fotogramas) | v7 | v8 |
|---|---|---|---|
| jefe01 Marco de cuadro | últimos golpes 0:43:25-32, muerte 0:43:33-36, fogonazo 0:43:37 | 0:42:38 (entra en un menú) | **0:43:37** |
| jefe02 Taygedo | golpe de gracia 1:00:08-16, tras 1 s negro en 1:00:07 | 1:00:07 (el negro lo cortaba) | **1:00:17** |
| jefe03 MANISHFilm | barra hasta 1:38:09, muerte 1:38:10-15, oscuro 1:38:16 | 1:38:22 y saltaba 1:38:04-07 | **1:38:17**, seguido |
| jefe04 Jinete sin Cabeza | 2:12:01-2:12:31 | perfecto | igual |

- **Por qué fallaba:**
  - jefe01: los últimos avistamientos (2 s + hueco de 3 s + 2 s) se descartaban por cortos,
    así que el clip acababa en el trozo anterior, justo antes de un menú.
  - jefe02: un solo segundo negro (corte de cámara) se tomaba por fundido a negro.
  - jefe03: el ataque especial final (1:38:04-07) no muestra la barra, y el oscurecimiento
    de la muerte (brillo 0,13) no llegaba al umbral de negro (0,06).
- **Reglas nuevas (genéricas):** huecos de hasta 4 s sin barra pero con movimiento son
  combate; un negro solo corta si dura ≥ 2 s; un oscurecimiento (< 0,15) a partir de 4 s
  tras la barra marca el final de la animación de muerte y entra en el clip.
- **Revisión interna de v8** (últimos 12 s de cada jefe a 1 fps + hojas de contacto): los
  4 jefes terminan en el golpe de gracia. Pero jefe01 tenía 4 tramos, y uno de 4 s era el
  menú del móvil abriéndose (la barra seguía visible detrás y la imagen se movía, así que
  no contaba como pantalla quieta). → Para rellenar hacia atrás solo se usan trozos de
  ≥ 5 s (`boss_fill_min_part`). jefe01 queda en 2 tramos: 0:41:03-0:41:20 + 0:43:24-0:43:37.
  Se regenera como `shorts_salida_v9`.
- **Revisión interna de v9:** jefe01 seguía mostrando el móvil al final del primer tramo
  (0:41:18,5). Mirando el vídeo original a 2 fps: el menú del móvil entra deslizándose con la
  barra aún visible y la imagen moviéndose, y ~1,5 s después aparece Ajustes (que tampoco es
  imagen quieta: al pasar páginas el cambio de imagen va de 0,06 a 0,36). → A los trozos de
  relleno se les quitan sus últimos 3 s (`boss_fill_trim`), y si lo que falta para 30 s es
  menos de 5 s no se mete un fragmento suelto. jefe01: 0:41:02-0:41:17 + 0:43:24-0:43:37
  (28 s). Se regenera como `shorts_salida_v10`: ya sin menús, termina en la explosión del núcleo.
- **Detalle visto y no cambiado:** jefe04 (que Rezi dio por perfecto) muestra en su último
  segundo la entrada del aviso de tutorial que aparece tras el combate.
- **Cuidado comprobado:** en jefe04 hay avistamientos sueltos de 2 s un minuto después del
  combate; siguen descartados (mínimo de 3 s por trozo), así que no se cuelan.
- **Refactor:** la lógica del clip de jefe pasa a `planning/boss.py` (`BossClipBuilder`).
- Cinemáticas y acción, sin cambios respecto a v7. 50 tests.

## v11 — Iteración 6: fuera menús, avisos y fundidos (10 dic)

- **Petición de Rezi:** quitar menús y "cosas" de todos los Shorts (cinemáticas, jefes, acción).
- **Revisión a 1 fps de los 13 clips de v10:** ningún menú en mitad de cinemáticas ni acción.
  Lo que sobraba estaba en los **bordes**:
  - jefe04: el último segundo es el aviso de tutorial entrando;
  - cine05: termina con 4 s de fundido a blanco quieto;
  - accion01: termina en un fundido a negro.
- **Regla nueva (genérica):** segundos muertos = imagen quieta o negro puro. Fuera de los
  bordes de cada clip, con 1 s de margen de transición; el remate de jefe también quita el
  segundo en que entra el aviso; la acción descarta tramos con más de 2 s muertos.
- **Plan resultante:** jefe04 2:12:00-2:12:30, cine05 0:45:11-0:45:28 (17 s), accion01
  0:03:36-0:04:03 (27 s). El resto, igual. 56 tests.
- **Revisión interna de v11** (últimos 6 s a 2 fps): jefe04 acaba en el último tajo, cine05
  justo cuando empieza el blanco (medio segundo) y accion01 en la ciudad, sin negro.

## v12 — Iteración 7: cinemáticas sin bandas negras (10 dic)

- **Rezi pidió 2 iteraciones más de mejora.** Buscando qué se perdía: la cinemática de la
  muerte de "Marco de cuadro" (0:43:36-0:45:00, ~1 min 25 s) y la presentación de MANISHFilm
  (1:31:40-1:32:08) casi no tienen bandas negras, así que no salían.
- **Medición** con fotogramas reales (en el equipo de Rezi, por tramos): la proporción de
  bordes que no se mueven en 2 s separa juego (HUD fijo), menús (todo fijo) y cinemáticas
  (nada fijo). Ver `03-algoritmos.md`.
- **Cambios:** `FixedEdgesAnalyzer` (señal nueva `fixed_edges`, `SIGNALS_VERSION` 7: hay que
  volver a analizar) y cinemáticas = bandas **o** sin bordes fijos con imagen en movimiento.
  65 tests.

- **Resultado v12** (52 min, análisis completo): 58 Shorts, 51 de ellos cinemáticas. Las
  cinemáticas sin bandas reales salen bien (muerte de Marco, MANISHFilm, varias de la intro
  y de diálogo), pero ~25 eran juego: este juego esconde el HUD al explorar, conducir y en
  la zona del sueño (1:20-1:31). `fixed_edges` dentro de esos tramos (0,14-0,22) es igual
  que en las cinemáticas.

## v13 — Iteración 8: cortes de plano (10-11 dic, noche)

- **Qué se probó y no sirvió** (sobre 50 tramos de v12, etiquetados a ojo): cortes a 2 fps
  (la cámara del juego gira y parece un corte), "el centro se mueve menos que los bordes"
  (personaje en el centro) y el contexto de `fixed_edges` antes y después.
- **Qué sí:** contar cortes de plano a 30 fps (`scdet` de ffmpeg). Separación limpia:
  cinemáticas ≥ 5,8 cortes/30 s, juego sin HUD ≤ 4,4. Simulado sobre la caché de v12 con
  los cortes medidos: se van todos los falsos medidos y se quedan todas las reales.
- **Cambios:** `analysis/shot_cuts.py`, señal `cuts` (`SIGNALS_VERSION` 8), rama `scdet` en
  el mismo ffmpeg (sin segunda lectura), regla de trozos montados en
  `EventDetector.cinematic_seconds`. 71 tests.

- **Resultado v13** (39:01, análisis completo): 34 Shorts (27 cine). Fuera toda la
  exploración y conducción sin HUD. Quedaban segundos de juego al principio o al final de
  algunas cinemáticas, 2:21:42 (3 cortes seguidos y luego conducir) y se perdía
  0:43:37-0:44:03 de la muerte de Marco (solapaba con el clip del jefe).

## v14 — Iteración 9: bordes de las cinemáticas (11 dic, noche)

- Inicio en el borde del tramo sin HUD solo si hubo transición (corte o negro); si no, 2 s
  antes del primer corte. Final en el último corte. Mínimo 5 cortes por trozo. La parte de
  una cinemática que no está en el clip del jefe sale aparte (`free_parts`).
- **Resultado** (12:41 con caché): 30 Shorts, revisados: cinemáticas limpias; la muerte de
  Marco sale entera (0:43:37-0:44:37). Pero "accion01" (0:04:25) era una cinemática lenta
  con subtítulos, y faltaban escenas de diálogo: tienen algo fijo (subtítulos, botones) y
  `fixed_edges` ~0,3-0,5, como jugando.

## v15 — Iteración 10: cinemáticas lentas y diálogos (11 dic, noche)

- Probado y descartado: bordes fijos a 10 s en vez de 2 s (cinemática lenta 0,20 vs juego
  0,31: poco margen y otra lectura completa).
- Segundo nivel: `fixed_edges` < 0,5 + ≥ 8 cortes/30 s. Revisados a ojo los 15 tramos nuevos
  que añade: todos cinemáticas o escenas de diálogo. Acción con ≤ 4 cortes/30 s.
- **Resultado** (23:04 con caché): 45 Shorts (4 jefe, 38 cine, 3 acción). Revisados: las 38
  cinemáticas son cinemáticas o diálogos (en 3 quedan unos segundos de pasillo al final) y
  las 3 de acción son combate de verdad. Pendiente de que Rezi diga si quiere los diálogos
  (si no, v14 o subir `cinematic_ui_min_cuts`).

## v16 — Revisión de Rezi de v15 (11 dic, tarde)

- Rezi revisó los 45: jefes, cinemáticas y accion01/03 bien. Las escenas de hablar con NPC
  "quedan bien" aunque no sean cinemáticas: se quedan. Única pega: accion02 (0:08:14) tiene
  un rato largo en el que el personaje no hace nada (0:08:23-0:08:29).
- Cambio: la acción descarta tramos con más de 2 s seguidos casi quietos. Se medía en
  `scene`: el tramo malo tenía 4 s < 0,2; las acciones buenas, 0-1. 80 tests.
- Resultado: 45 shorts (4 jefe, 38 cine, 3 accion); la nueva accion03 (1:22:21) es combate.

## v17 — Diálogos in-engine como tipo aparte (11 dic, tarde)

- Rezi quiere distinguir las cinemáticas de las conversaciones con NPC dentro del juego, y
  marcó en v16 cuáles eran cuáles (12 conversaciones, 3 mitad y mitad).
- Ni el volumen, ni los cortes, ni `fixed_edges`, ni las bandas las separaban. Mirando
  fotogramas a resolución completa: las conversaciones tienen 4-5 botones fijos arriba a la
  derecha (auto, reproducir, registro, saltar); las cinemáticas, nada o un icono.
- Cambio: señal `corner_ui` (esquina con más bordes fijos), tipo `dialogo`, escenas partidas
  en tramos de diálogo/cinemática. `SIGNALS_VERSION` 9: análisis completo, 48:05. 91 tests.
- Resultado: 48 shorts (4 jefe, 26 cine, 15 dialogo, 3 accion). Las 11 conversaciones con
  botones salen como diálogo; cine19 (mitad) se parte bien. Pero 4 trozos de cinemática
  también salían como diálogo (0:03:14, 0:04:05, 0:46:38, 0:56:18): el icono de saltar de las
  cinemáticas más paisaje quieto en una esquina (edificios, cables en un plano lento).
  Rezi avisa de que en otros juegos (Elden Ring, LOTF) no hay botones: entonces todo sale
  como `cine`; se calibrará con esos juegos cuando toque.

## v18 — Umbral del diálogo (11 dic, noche)

- Con la caché de v17, mediana de `corner_ui` por clip de v16: conversaciones 0,116-0,166,
  cinemáticas 0,053-0,108. `dialogue_ui_min` 0,085 → 0,11. Quedan bien 0:03:14, 0:04:05 y
  0:56:18; 0:46:38 (17 s de planos fijos de la ciudad) sigue saliendo como diálogo.
- Render desde la caché de v17. 46 shorts (4 jefe, 27 cine, 12 dialogo, 3 accion), 23:18.

## v19 y v20 — Más rápido (11-12 dic, noche)

- Rezi pidió que tarde menos. Medido en su PC (RTX 3080, 16 hilos, ffmpeg 8.1) con un
  clip de 20 s: 35,1 s el render de entonces; el desenfoque a tamaño completo era más de la
  mitad. La decodificación con `-hwaccel auto` era más lenta en el análisis (9,6 s frente a
  6,6 s por minuto) pero más rápida al recortar.
- v19: NVENC + decodificación GPU + fondo pequeño + 3 a la vez: 5:41 en vez de 23:18, pero el
  fondo salía verde y con colores falsos (fotogramas NV12 en `boxblur`) y los archivos
  pesaban 2,7 veces más (NVENC `cq` 21 = 20 Mb/s).
- v20: `format=yuv420p` antes del desenfoque y NVENC `cq` 26 con perfil High: fondo bien
  (revisado en jefe01, cine01 y dialogo01), 13 Mb/s, 6:28 para los 46 clips.

## 3.11.0 — Solo los mejores (12 dic)

- Rezi: «subir 42 shorts al día es excesivo … jefes seguro, momentos divertidos con el pin
  seguro, pero aparte de eso todo es relleno». Nuevo `--mejores N` (la app propone 10):
  jefes siempre, las 2 cinemáticas y 3 diálogos que mejor se entienden sin contexto
  (escena entera > primer trozo > trozo de en medio; luego volumen, movimiento y duración)
  y la acción solo para rellenar. Los pines van aparte y salen siempre.
- Probado con la caché de v20 (sin generar vídeos aún): 4 jefes + cine 3:14 y 11:04 +
  diálogos 34:00, 45:35 y 1:19:04 + acción 10:24. Pendiente: que Rezi diga si son los que
  subiría.

## v21 y v22 — Revisión de «solo los mejores» (12 dic)

- v21 (`--mejores 10`, motor 3.11.0, caché de v20): 10 Shorts en 1:10, 202 tests OK en el PC.
  Hojas: cine01 (3:14, aviso de lluvia y explosión) y cine02 (11:04, aparición de un
  personaje) se entienden solas; dialogo03 (1:19:04) gracioso; acción buena. Fallos:
  dialogo02 (45:35) empieza a mitad de frase y lleva 1 s en negro; dialogo01 (34:00) acaba
  con ~8 s de juego con HUD (diálogo que se alarga al juego, fallo ya conocido).
- 3.11.1: contexto contra la escena entera → v22 cambia 45:35 y 1:19:04 por 1:13:22
  (reunión en la tienda) y 1:18:43 (principio de la escena de Taygedo), revisados con hojas
  sacadas del original (`pruebas\v21_revision`).
- Rezi revisó v22 (12 dic, tarde): «creo que bastante bien». Sin más ajustes de momento.

## 3.19.0 — Rendimiento (16 dic)
- Rezi: «quiero que todo vaya más rápido». Cinco rondas midiendo en su PC con `nte 1`.
- Análisis 20,3 → 10,9 min: trozos de 5 min repartidos entre CPU y GPU (`h264_cuvid` a 720p)
  + `-skip_loop_filter all`. Comprobado: los 10 Shorts elegidos son los mismos (un jefe empieza
  2 s antes).
- Resumen 234 → 191 s: trozos leídos del original, negros buscados a 320x180 en la GPU, máscara
  fija para las esquinas oscuras. Fotogramas comparados: iguales a simple vista.
- Bench: `medir_analisis.py`, `medir_shorts.py`, `medir_resumen.py` (scripts de prueba sueltos, ya borrados).

## 3.20.0 — Rendimiento, segunda tanda (16 dic)
- Rezi: «otras 5 tandas, quiero más de todo… sin perder calidad». Perfil en su PC
  (`pruebas\perfil_r6.py`): el análisis está al límite (CPU decodificando 11,3 s de 12,4 por
  cada 2 min; la tarjeta, 16,4 de 16,6). Lo que sobraba estaba en el resumen.
- Resumen 195 → 132 s: negros del análisis (71/71 iguales), 2 de 3 trozos en la tarjeta,
  transiciones agrupadas y en segundo plano. Vídeo idéntico fotograma a fotograma entre rondas.
- Ojo: con CPU y GPU repartiéndose los trozos, el análisis varía un poco según quién coge cada
  trozo: los 10 mejores Shorts salen iguales; con «Todos» (46) cambian 4-6 escenas unos segundos.

## 3.21.0 / app 0.46.0 — Primera grabación de GTA 3 (18 dic)
- `gta3 9` (1 h 33 min, comentado). Primera pasada: 0 cinemáticas (sin bandas negras; escenas
  oscuras y quietas, cortes por debajo del umbral) y los Shorts se llamaban «SHORT_3».
- Señal `hud` + regla «el HUD desaparece» → 5 cinemáticas de misión; modo foto y menú de
  opciones descartados mirando fotogramas. NTE re-analizado: igual.
- Shorts (10 pedidos): 2 cinemáticas (Plaster Blaster, Grand Theft Aero) + 3 de acción. No hay
  jefes ni diálogos con nombre. Otros candidatos de acción mirados a mano: flojos, no se rellena.
- Capítulos: Explorando + 4 misiones con su nombre. El OCR de zonas tarda ~45 min en GTA (427
  carteles); los barrios se ignoran (cambian demasiado).
- Resumen 7:36, 100 trozos, casi todo conducción y tiroteos. Se cuela ~3 s del mapa de pausa.
- Pendiente (Rezi, más adelante): el comentario de voz. La pista mezclada (la que se mide) lleva
  su voz, así que el volumen de los momentos «buenos» incluye cuando habla.

## 3.22.0 / app 0.47.0 — Vídeos comentados (18 dic)
- `gta3 9` trae 3 pistas: mezcla, juego y micro. La voz inflaba el volumen: los momentos se
  medían también cuando Rezi hablaba alto.
- Transcripción con Whisper large-v3-turbo en la RTX 3080: buena en español (jerga incluida),
  1 min 40 s para 1 h 33 min.
- Probado a mano antes de programarlo: la voz alta sola elige ratos de charla (todo el
  principio); la subida sobre su propio tono (±60 s) + acción del juego elige reacciones de
  verdad («madre de dios lo que se está liando», el helicóptero…).
- Resultado: 2 cine + 3 acción con subtítulos; resumen de 7:46 con 103 trozos, sin el mapa de pausa.

## 3.23.0 / app 0.48.0 — Exclamaciones (18 dic)
- Palabra clave en cualquier sitio: el backflip subía del puesto ~1500 al ~20 (casi todos los
  buenos ratos ya tienen algún «ostras»). Solo exclamaciones sueltas (frase ≤ 3 palabras), peso
  0,6: puesto 4. Con 3 Shorts extra de exclamación sale solo (26:37).

## 3.23.1–3.23.2 / app 0.48.1–0.48.2 — Pruebas con GTA 3 y tus palabras (19 dic)
- Análisis del comentario entero (659 frases): el 55 % de lo que dice Rezi cae cerca de algo
  (ruido del juego o voz que sube). Se quedan como exclamaciones las de ≥ 67 % («ostras» 88 %,
  «vaya» 73 %…); «perfecto» (53 %) es muletilla. 10 Shorts en `salida_v7`.
- Fallos que salieron probando: el título «Grand Theft Aero» se leía en un solo fotograma (se
  mira cada 0,25 s y se vota palabra a palabra); el editor y los pines perdían los subtítulos;
  la historia fuera de los Shorts era de 11 s (mínimo 30 s).

## 3.25.0 / app 0.67.0 — Primera grabación de The Witcher 1 (20 dic)
- `witcher1 11` (1 h 04 min, comentado, sin cinemáticas ni jefes). Hojas cada 30 s: ~30 % son
  menús (diario, inventario, mapa, talentos); el OCR de menús encuentra 37 tramos, 19 min.
- Fallos de la primera pasada: 2 «jefes» de 4 s (borde del mapa, lista de partidas) y las peleas
  nocturnas fuera (brillo 0,05 → contaban como negro y como «parado»). Arreglado con el cambio
  de imagen relativo al brillo y la regla de la pantalla quieta.
- Shorts v3 (`Shorts\witcher1_11\salida_v3`): buenos la emboscada (36:37 + 37:14) y dos
  conversaciones (32:55, 1:00:35); flojos 4-5 de pasear por la ciudad (12:38, 35:25, 43:09,
  58:14; 21:01 corta justo antes del «ostras»).
- Capítulos: los carteles de zona de Witcher («Temple Quarter») son pequeños y no se leen; en
  cambio se cuelan nombres de enemigos y objetos («Thug», «Parcel Trunk»). Resumen 5:39 sin menús,
  pero sin actos que signifiquen algo. Pendiente: cómo delimitar misiones (avisos de misión
  del juego o lo que dice Rezi).

## app 0.68.0 — Ventana pequeña, icono, .exe y arranque (20 dic)
- Rezi: no podía hacer la ventana más pequeña, quería un icono, no depender del .bat y que
  abriera más rápido. Medido: 2,5 s hasta la ventana, de ellos 1 s en importar las librerías de
  Google (solo para saber si el canal está conectado, que es mirar dos archivos) y 0,4 s en
  importar el OCR (solo para saber si está instalado). Ahora se cargan al primer uso: ~1,4 s.
  Lo que queda: Python + Qt (~0,2 s), numpy y el motor (~0,5 s), crear la ventana (~0,3 s).
- El mínimo de la ventana lo ponía Configuración (columna izquierda + Pines + Capítulos).
  Cada pantalla va dentro de un scroll; mínimo 460 × 380.
- Acceso directo con icono a `pythonw -m shorts_app` (siempre al día) y .exe con icono.

## App 0.70.0 — Witcher 1 por misiones (20 dic)
- Rezi: los avisos «Quest Updated/New Quest» marcan los momentos importantes; el nombre de zona
  sale en la pantalla de carga, abajo a la izquierda. Capturas suyas en el proyecto.
- OCR a 960 px lee bien los avisos (a 640 no). Leyendo las cajas pequeñas nuevas mientras se
  buscan los carteles de zona: 6 avisos de misión (A Mysterious Tower, Wanted, The Crown Witness
  ×2, Suspect: Ramsmeat, Vizima Confidential) → 5 capítulos. La lectura de zonas tardó 33 min
  en 1 h de vídeo (se guarda en caché).
- Problemas vistos y resueltos: erratas («Udated», «Winess») → se juntan por parecido; el diario
  («New entry in Journal: Characters - Thaler») también repite nombres → regla del catálogo;
  menús de pausa en pantalla quieta → como mucho 2 textos en ese segundo.

## Motor 3.26.0 / App 0.71.0 — Todas las peleas y avisos de Witcher 1 en el resumen (20 dic)
- Rezi: «¿están todas las peleas en el resumen y todos los momentos de adquirir/actualizar/
  terminar las misiones?». No: 4 peleas de verdad (21:27, 26:40-29:56, 36:35, 52:40) y salían
  a trozos de 5 s o nada; 9 avisos de verdad (lectura de control de la franja de abajo cada
  segundo) y se leían 6.
- Peleas: con volumen y cambio de imagen, andar por la ciudad puntuaba más que pelear (la
  pelea de la calle era la 136.ª de 1275 ventanas). Lo que las separa es lo **agudo** del
  audio del juego (parte de la energía por encima de 2,5 kHz): peleas 3-5 × la mediana del
  vídeo, andar 1-2 ×. Con la regla (media de 9 s jugando > 3 ×, unidas a < 30 s, ≥ 15 s
  agudos): las 4 peleas y ninguna falsa (andar por la ciudad daba rachas de 6-7 s).
- El hospital (brillo 0,05) contaba como negro y el Short de la emboscada se quedaba en 5 s:
  negro = oscuro y quieto.
- Avisos que faltaban: dos seguidos en el mismo sitio (parecía HUD fijo), uno en una
  conversación (no se buscaba ahí) y lecturas malas en plena pelea. Un parpadeo negro de 0,4 s
  partía un trozo y se perdía su aviso.
- Revisado con hojas de contacto del resumen: los 9 avisos se leen en pantalla y las 4 peleas
  salen. Salida `witcher1 11 v2` (lectura de avisos y zonas: 27 min).
- GTA 3 (`gta3 9 v2`, misma regla): 7 tramos «agudos» (9 min de 93): tiroteo, persecuciones con
  derrapes y la misión del avión bajo la lluvia. La lluvia fuerte también suena aguda: en GTA
  añade alguna jugada de conducción al resumen (no es un fallo grave; vigilar).

## Motor 3.27.0 / App 0.72.0 — Apex Legends, un juego por partidas (21 dic)
- `apex 75` (93 min): la primera pasada daba 9 jefes y 1 acción, y los 10 eran malos: menús,
  tablas, ver jugar a un compañero. El volumen no dice si has hecho algo en un juego de disparos.
- Bajas: el juego las escribe bajo la mira («KNOCKED DOWN Fulano +150»). Lectura de control de
  todo el vídeo: 15 tuyas y 2 ajenas (la repetición de cómo caes, mirar a otro). El lector del
  motor encuentra las 15 y ninguna ajena, en 13 min (una vez por vídeo).
- Lo ajeno se separa por el HUD (media de ±4 s): 0,24 y 0,43 frente a 0,51 o más en las tuyas.
- Jefes: 8 falsos fuera por no verse el HUD; el último era la brújula, que parecía una barra a ratos
  de 12 s: ahora hace falta un rato seguido de 15 s (`boss_min_run`).
- Partidas: 8 de 8 (modo, mapa) y 6 de 6 resultados; las otras dos se dejaron a medias.
- La pista del micro tenía dos vídeos de YouTube en inglés (20:59-23:52 y 26:19-29:34): se
  transcribía como tu voz. Tu voz suena a lo largo del vídeo, no en dos ratos.
- Resumen: el relleno (correr, elegir personaje) sobraba; con bajas hay menos (1 cada 3 min) y no
  sale nada sin tu HUD. De 9:59 a 6:57.
- NTE (`nte 1`, vuelto a analizar): los mismos 4 jefes con y sin las reglas nuevas (el HUD se ve en el
  97-99 % de los segundos con barra; en Apex, 34 % como mucho). Sin avisos de bajas: 1:33 y no sigue.

## Motor 3.28.0 / App 0.73.0 — Apex: disparar, caer y el void (22 dic)
- Rezi vio el resultado de 3.27: el void cuenta como acción, los fails enseñan el puesto y no
  cuándo te tumban, y el resumen debe ser cuando disparas.
- Disparos por el sonido: golpes secos por segundo en la pista del juego. Antes de las bajas,
  segundos con 5-13; andando, 0-1. 38 tiroteos en `apex 75` (7,5 min); revisados 24 a ojo: casi
  todos con mira, «Enemy shield broken» o te disparan; alguno es solo ruido de pelea cercana.
- Shorts: el del void (43:29) se cambia por 53:18 (pelea con baja). Resumen solo con tiroteos.
- Fails: se va tu HUD 1-3 s antes del cartel; cada fail acaba ahí.
- La pista del juego de la caché se completó con la señal nueva (lo mismo que haría el motor).

## Motor 3.29.0 — Apex sin Shorts sueltos (22 dic)
- Rezi: el resumen de 3.28 «mucho mejor»; los Shorts de Apex no los subiría salvo algo flipante;
  el de fails sí. Ahora un Short de acción en un juego con bajas pide 3 tuyas (una racha). En
  `apex 75` no hay ninguna: 0 Shorts. Los demás juegos no anuncian bajas: no cambian.

## App 0.74.0 — Short de bajas (22 dic)
- Sin Shorts de acción en Apex (bajas sueltas), Rezi pidió uno con todas las bajas juntas.
  `apex 75`: 15 bajas × 6 s = 1:30 (YouTube acepta Shorts verticales de hasta 3 min).

## Motor 3.30.0 — Shorts de acción de Witcher 1 solo con peleas (22 dic)
- Rezi rechazó 5 de 7 Shorts de acción («no hay acción»). Medido: solapaban 0 s con las
  peleas por el sonido; los 2 buenos, 29 y 23 s. Regla: con peleas en el vídeo, un Short de
  acción necesita 10 s agudos de pelea (o 3 exclamaciones), uno por pelea. Las exclamaciones
  no bastaban para separar: los rechazados tenían 1 cada uno.
- Primer intento con la pelea entera (unida por pausas de 30 s): salía un Short de andar y
  saquear tras la pelea del caballero (13 s «de pelea», 9 agudos de verdad). Se cuentan solo
  los segundos que suenan a pelea. Revisado con hojas de contacto.

## App 0.75.0 — «Crear todo» con 0 Shorts (22 dic)
- Rezi pulsó «Crear todo» con la copia sin micro de `apex 75`: 0 Shorts (bajas sueltas) y la app
  no lanzó los montajes (solo los lanzaba si había Shorts) pero dijo «Hecho». Ahora se crean
  siempre y el aviso dice lo que hay. Resumen 7:46 con las bajas a 21 s cada una.

## Métricas por versión

| Versión | Jefes (reales/total) | Con remate | Cine (buenas/total) | Acción | Tests | Tiempo total |
|---|---|---|---|---|---|---|
| v1 | — (5 clips sin tipo) | 1 | — | 5 | 5 | 31 min |
| v2 | 7/21 | 3 | 5/7 | 3 | 10 | 39 min |
| v6 | 4/4 (1 por combate) | 3 | 8/8 | 3 | 34 | ~30 min |
| v7 | 4/4 | 2 | 6/6 (≥ 15 s) | 3 | 44 | ~30 min |
| v8 | 4/4 | 4 (jefe01 con un trozo de menú) | 6/6 | 3 | 48 | 6:37 (caché) |
| v9 | 4/4 | 4 (jefe01 aún con 1 s del móvil) | 6/6 | 3 | 49 | 6:31 (caché) |
| v10 | 4/4 | 4 | 6/6 | 3 | 50 | 6:24 (caché) |
| v11 | 4/4 | 4 (sin avisos ni fundidos en los bordes) | 6/6 | 3 | 56 | 6:15 (caché) |
| v12 | 4/4 | 4 | ~25/51 (juego sin HUD colado) | 3 | 65 | 52:32 |
| v13 | 4/4 | 4 | 27 (bordes con algo de juego en ~5) | 3 | 71 | 39:01 |
| v14 | 4/4 | 4 | 23/23 | 3 (1 era cinemática) | 76 | 12:41 (caché) |
| v15 | 4/4 | 4 | 38/38 (15 son diálogos) | 3/3 | 78 | 23:04 (caché) |
| v16 | 4/4 | 4 | 38/38 | 3/3 | 80 | 23:17 (caché) |
| v17 | 4/4 | 4 | 26 cine + 15 diálogo (4 diálogos eran cinemática) | 3/3 | 91 | 48:05 |
| v18 | 4/4 | 4 | 27 cine + 12 diálogo (1 diálogo es cinemática) | 3/3 | 91 | 23:18 (caché) |
| v20 | igual que v18 | | | | 98 (+ app) | **6:28** (caché, NVENC) |
| v22 | 4/4 (`--mejores 10`) | 4 | 2 cine + 3 diálogo elegidos de 39 | 1 | 203 | **1:05** (caché, NVENC) |

## Lecciones

- **Revisar los clips de verdad** (hojas de contacto) es lo que destapa los fallos; las
  métricas internas no bastan.
- Casi todos los falsos positivos se resolvieron con **reglas geométricas y temporales
  genéricas** (fino, continuo, centrado, persistente, no permanente), no con reglas del juego.
- Separar **análisis (lento, cacheado)** de **decisión (rápida, pura)** permite iterar las
  reglas de selección en minutos.
- Una señal que parece separar en 5 tramos de prueba puede fallar en el vídeo entero
  (`fixed_edges` en v12): **medir sobre todos los candidatos y etiquetarlos** antes de fiarse.
- Afinar la decisión **directamente sobre la caché real** (un script que imprime las señales
  segundo a segundo alrededor de cada final) es mucho más rápido que regenerar vídeos.
- Resumen con guion (app 0.51-0.52, 19 dic): los capítulos son actos; dentro, la escena de
  apertura, los Shorts y los mejores momentos, todo en orden y en cortes de 5-7 s. En GTA 3
  morir **no** pone la pantalla en negro (ni baja el color): las muertes solo se encuentran
  leyendo el cartel («Wasted»). Leer cada fotograma es lo caro: solo se lee cuando aparece una
  caja de texto **grande** nueva (el reloj del HUD cambia de ancho y parecía nuevo siempre).
- NTE 1 (19 dic) destapó un fallo de solo registro que tiraba 17 min de análisis (`None + 1`
  en la línea «Audio»): **probar con otro juego tras cada ronda** encuentra lo que GTA no.
  El mismo vídeo dio «voz» en un análisis y «juego» en otro: pistas que faltan en un trozo
  ahora se rellenan con silencio (`merge_tracks`). Si vuelve a pasar, mirar el aviso del registro.
- Motor 3.30.2 (22 dic): una regla probada en un solo juego (Witcher: acción solo en peleas por lo
  agudo) cambió los 7 Shorts de acción de GTA 3 a peor (motor de avioneta, lluvia). Se arregla con
  otra señal que ya existía (golpes secos). Lección: **comparar con y sin la regla sobre las cachés
  de varios juegos** (`tools/comparar_juegos.py`, con `--sin-peleas` para apagar la regla) antes de darla por buena.
- Motor 3.31 (22 dic): leer bajas con la GPU (`h264_cuvid`) es PEOR que con la CPU: 5 trozos de
  60 s a la vez, 54 s frente a 22 s (Apex 75) y 45 s frente a 16 s (NTE 1); `-resize` no cambia
  nada. Lo caro de buscar bajas es el OCR (unas 240 imágenes en la prueba), no decodificar.
- Motor 3.34 (23 dic, Apex 76): el nivel fijo de HUD no separa jugar de mirar a otro (0,49-0,55
  mirando; 0,51 en bajas propias de Apex 75). Sí lo hace **barra fija seguida + HUD por debajo del
  80 % del habitual de ese vídeo**, contando desde que el HUD desaparece: si se alarga más atrás se
  come la última baja propia (Apex 75, 15:14). Medido en Apex 75 y 76; GTA 3, NTE y Witcher, igual.
- Una regla que retoca el color se prueba en un escenario **claro**: «intenso» llevaba 10 días y solo
  se vio mal al salir un mapa blanco (E-District).
- Motor 3.35 (23 dic, Apex 76): los bordes de un trozo salen de los **disparos** (`shots`), no de
  segundos fijos; lo que manda como momento es lo que **anuncia el juego**. Leídos los 54 minutos: 7
  bajas, 11 ayudas y 3 caídas, y ninguna baliza, puerta o motor pasa por pelea.
- App 0.83 (23 dic, Apex 77): un vídeo de 2 h con 27 bajas rompió reglas que con 7 iban bien (acortar los
  trozos hasta que quepan todos). **Probar cada regla con un vídeo corto y otro largo.**
- Motor 3.36 (24 dic, Apex 77): antes de mejorar un detector, **contar qué se detecta y qué se enseña**. «Faltan
  bajas» era casi todo selección (27 encontradas, 12 en el Short). El registro de bajas añade 1 baja y 1 caída;
  el cargador bajó 43 veces y en 12 no se oyó ninguna ráfaga. El lector no ve cargadores de una cifra (escopetas).
- Motor 3.36.1 (24 dic, Apex 77): «sobran los últimos 40 s» eran disparos **de otros**: el audio no dice quién dispara,
  el cargador sí (quieto = no eres tú). Al acortar finales, mirar los fotogramas de **cada** pieza que cambia: en
  dos de ellas era una pausa y la pelea seguía (2:10:31, 1:51:59); de ahí `RESUME`.
- Motor 3.37 (24 dic, Apex 77, un fotograma cada 4 s): el marcador de **daño** se lee muy bien (785 lecturas, 13 vueltas a
  empezar, casi una por partida); el de **bajas** no: va entre dibujos y sale «3384» por «3 / 8 / 4». De 340 s con daño,
  en 30 no se oía ningún disparo ni bajaba el cargador. Cambian 5 de 21 trozos de bajas, 20 s más en total. El daño de
  la pelea **anterior** retrasaba el principio de la siguiente (12:21 → 12:34): por eso solo puede adelantarlo.
- Otros proyectos mirados (solo la idea): Auto Gaming Montage Maker busca la imagen del cartel «ELIMINATED» en todo
  el fotograma y corta 3 s fijos; leer el texto y los disparos, como aquí, ya da más.
- Motor 3.38 (25 dic, GTA 3 #10): lo que otro paso ya ha leído vale más que una lectura nueva: los títulos de misión llevaban
  versiones guardados en los carteles de los fails mientras el capítulo esperaba a una lectura de una hora. **Las comillas a los
  dos lados** no dan ni un falso en Apex 75, 76 y 77 (1.782 carteles); con una sola, tres. El buscador rápido (640 px) no ve
  «Mission passed» y ni a 960 px sale en todos los fotogramas: cada 0,5 s y aceptando la palabra suelta, 3 de 3.
  La pausa está a -90 dB y las cinemáticas entre -29 y -47. NTE 1 y Witcher, iguales; GTA 3 #9 pierde un Short (52:15).
- Motor 3.39 (25 dic, Apex 78, 2 h 57 min): las bajas se leen a unos 4 trozos de un minuto por minuto (146 trozos); el motor lo
  decía cada 10 y la app no lo recogía. **Lo que tarda minutos necesita su línea en `progress_parser` y guardarse según sale.**
- Motor 3.40 (26 dic, Apex 78): dos bajas mal leídas porque su aviso se veía menos de 2 s (35:29 no salía; 1:51:23 se apuntaba
  9 s tarde, y el trozo empezaba después). **Un aviso corto se escapa entre dos lecturas: tras los disparos, mirar cada segundo.**
- App 0.89 (26 dic): la API de YouTube da un borrador de Studio como privado sin `publishAt`, igual que uno guardado como «Privado»,
  y `videos.update` lo completa y lo programa (probado con un Short real). `fileDetails` trae el nombre y los bytes del
  archivo si se subió a mano; en lo subido por la API el nombre no viene. **`videos.update` borra lo que no se le manda:** se lee
  el vídeo justo antes y se conservan idioma, licencia e incrustación.
