# 3. Algoritmos y parámetros

Todo se calcula sobre **señales por segundo** que salen de una sola lectura del vídeo:
audio mono a 8 kHz y fotogramas en gris a **640x360, 2 fps**. Los píxeles de este documento
se refieren a esa resolución de análisis. Código en `src/shorts/`.

## Señales (`analysis/`)

| Señal | Qué mide | Cómo |
|---|---|---|
| `loudness_db` | Volumen | RMS en dBFS de cada segundo del audio (solo la 1.ª pista: la mezcla) |
| `scene` | Cambio de imagen (0-1) | Diferencia media de brillo con el fotograma anterior, ×4 y limitada a 1 |
| `letterbox` | Cinemática (0-1) | `LetterboxAnalyzer`, ver abajo |
| `boss_bar` | Barra de jefe visible (0-1) | `BossBarAnalyzer`, ver abajo |
| `boss_row` | En qué fila está la barra | La franja (de 30) más votada en ese segundo; -1 si no hay |
| `boss_seen_row` | Fila de la barra vista **aunque sea de pasada** (sin exigir persistencia) | `BossBarAnalyzer.seen_rows_per_second`, sin las filas de HUD |
| `fixed_edges` | Bordes que siguen en su sitio 2 s después (0-1): HUD o menú | `FixedEdgesAnalyzer`, ver «Cinemáticas sin bandas» |
| `cuts` | Cortes de plano que empiezan en cada segundo | `ShotCutSignal` (`scdet` a 30 fps), ver «Cinemáticas sin bandas» |
| `corner_ui` | Botones fijos en una esquina (0-1): conversación in-engine | `FixedEdgesAnalyzer`, ver «Conversaciones in-engine» |
| `brightness` | Brillo medio (0-1) | `BrightnessAnalyzer`: media del fotograma / 255 (fogonazos, fundidos, oscurecimientos) |

## Barra de jefe (`BossBarAnalyzer`)

**Idea:** casi todos los juegos muestran la vida del jefe como una barra **larga, fina,
horizontal y centrada**, arriba o abajo, que **solo aparece durante el combate**.
No se usan colores ni posiciones de un juego concreto.

Por fotograma (`_find_bars`):
1. Se buscan bordes horizontales: diferencia de brillo con la fila 2 px más arriba mayor
   que `edge_threshold` (22), en las franjas `bands` = arriba 0-13 % y abajo 80-97 %
   (el 3 % inferior se excluye porque ahí están las barras de carga).
2. En cada fila se toma el tramo continuo más largo (huecos de hasta `max_gap` = 1,5 %).
   Tiene que:
   - medir entre `min_width` (22 %) y `max_width` (65 %) del ancho: las filas de menú
     y los marcos medían 66-80 %;
   - estar relleno al menos un `min_fill` (85 %): los subtítulos dan bordes largos pero
     con huecos entre letras (0,4-0,8), las barras reales dan 0,88-1,0;
   - estar centrado (±`center_tolerance` = 12 %).
3. **Barra fina** (`_is_thin`): a `min_thickness`-`max_thickness` (2-8 px) tiene que haber
   el borde de polaridad contraria cubriendo al menos el `pair_coverage` (60 %) del tramo.
   Las cajas de tutorial (~20 px), los paneles y los bordes sueltos del escenario no lo cumplen.

Filtros temporales (al final del vídeo):
4. **Persistencia** (`_persistent`): la misma fila (±1) tiene que aparecer en al menos
   `persist_ratio` (50 %) de los fotogramas de una ventana de `persist_window` (10 s),
   mirando hacia atrás o hacia delante (así no se pierden el primer y el último segundo).
   Eliminó el "ruido disperso" de conducción, diálogos y exploración, que aparecía en una
   fila distinta en cada fotograma.
5. **HUD del jugador** (`_hud_rows`): se descarta una fila si está presente en más del
   `hud_block_ratio` (80 %) de los bloques de `hud_block` (10 min; más cortos en vídeos
   breves, mínimo `hud_min_blocks` = 10 bloques). La vida/estamina del jugador está en casi
   todo el vídeo; un jefe, aunque dure 28 min, no.
   *(La versión inicial usaba "más del 45 % de los fotogramas": demasiado cerca del 36 % que
   ocupaba la barra de jefe en el vídeo de prueba.)*

## Combates (`detection.py`)

- Un segundo es "de jefe" si `boss_bar ≥ 0,5` **y no** es cinemática (en las cinemáticas
  no hay HUD).
- Se agrupan en tramos uniendo huecos de hasta `boss_max_gap` (8 s).
- `merge_same_bar`: tramos con la barra en la **misma fila (±1)** separados por hasta
  `boss_merge_gap` (90 s) son **el mismo combate** (muertes, pantallas de carga, reintentos).
  Antes salían 3 clips del mismo jefe.
- Un combate necesita al menos `boss_min_duration` (20 s) **con barra** (sin contar huecos).

## Combate más allá de la barra persistente (`_extend_with_sightings`)

Tras un menú de pausa largo la barra reaparece unos segundos (a veces menos de lo que
exige la persistencia) y el jefe muere. El combate se alarga mientras la barra se siga
**viendo** en su fila (`boss_seen_row` ±1), hasta el siguiente combate, una cinemática o
`boss_seen_gap` (150 s) sin verla.

## Clip de jefe (`planning/boss.py`, `BossClipBuilder`)

El clip **termina en el golpe de gracia** y, hacia atrás, se rellena con los últimos trozos
de combate **saltando los menús** (un Short puede llevar varios tramos unidos con `concat`).

1. **Trozos de combate** (`fight_runs`): segundos con la barra a la vista (persistente o de
   pasada, en la fila del combate) y la imagen en movimiento.
   - Huecos de hasta `boss_part_gap` (4 s) **sin barra pero con movimiento** siguen siendo
     combate: ataques especiales o efectos que tapan la barra.
   - Una imagen quieta (`scene < boss_static_scene` = 0,06: menú de pausa) o una cinemática
     **parten** el trozo.
   - Se descartan los trozos de menos de `boss_min_part` (3 s): avistamientos sueltos falsos.
   - Para **rellenar hacia atrás** solo valen trozos de al menos `boss_fill_min_part` (5 s):
     los fragmentos de 3-4 s entre menús hacen el Short a saltos y suelen ser la animación
     de un menú que se abre (la barra sigue visible detrás y la imagen se mueve).
   - A esos trozos de relleno se les quitan los últimos `boss_fill_trim` (3 s): un trozo
     termina porque el combate se interrumpió, y la animación del menú que se abre (en
     `nte 1`, el móvil deslizándose ~1,5 s antes de Ajustes) todavía deja ver la barra.
2. **Golpe de gracia** (`finisher_end`), desde la última barra y como mucho `boss_tail` (12 s):
   - para **antes** de una imagen quieta (menú, aviso de recompensa), una cinemática o un
     fogonazo blanco (`brillo > boss_flash_bright` = 0,92);
   - para **antes** de un fundido a negro de al menos `boss_black_min` (2 s) con
     `brillo < boss_flash_dark` (0,06). **Un solo segundo negro no corta**: es un corte de
     cámara del propio remate;
   - si la escena **se oscurece** (`brillo < boss_dip_dark` = 0,15) a partir de
     `boss_finisher_min` (4 s) tras la barra, el clip termina **justo después** de ese
     oscurecimiento: la animación de muerte suele acabar así. Antes de 4 s se ignora
     (son fotogramas oscuros del propio combate).
3. Se rellenan hacia atrás los 30 s con los trozos de combate, del último al primero. Si lo
   que falta es menos que un trozo de relleno (5 s), el Short se queda algo más corto en vez
   de meter un fragmento de un par de segundos.

Calibrado con los 4 jefes de `nte 1` (ver `04-historial.md`, iteración 5): con barra en
pantalla el brillo medio va de 0,17 a 0,45; los oscurecimientos de muerte bajan a 0,09-0,13.

## Segundos muertos (`planning/dead_time.py`, `DeadTime`)

Un segundo está **muerto** si la imagen se queda quieta (`scene < dead_scene` = 0,06: menú,
aviso de tutorial o recompensa, pantalla de carga, fundido a blanco) o es negro puro
(`brillo < dead_black` = 0,06). Se usan en tres sitios:

- **Bordes de cinemáticas y acción:** si hay segundos muertos en los primeros o últimos
  `edge_window` (4 s), el clip se recorta hasta ellos y quita también `dead_lead` (1 s) de
  transición (la animación del menú o el fundido). Una cinemática que se queda por debajo de
  15 s se descarta. Los cortes a negro en mitad del clip no se tocan.
- **Acción:** no vale un tramo con más de `action_max_dead` (2) segundos muertos.
- **Remate del jefe:** si termina en un menú/aviso, se quita también `dead_lead` (el aviso
  entrando en pantalla).

## Cinemáticas (`LetterboxAnalyzer` + planner)

Por fotograma, es cinemática si:
1. Las bandas de arriba y abajo (6 % del alto) son oscuras (`< dark_level` = 24) en al
   menos el `dark_ratio` (97 %) de los píxeles. Se tolera el botón de saltar o una marca de agua.
2. El centro tiene contenido (media > 30): si no, es un fundido a negro.
3. Las bandas son **negro puro**: `≥ pure_ratio` (95 %) de píxeles `≤ pure_level` (6).
   El fondo oscurecido de un menú o ventana modal todavía deja ver la imagen de detrás.
4. Hay un **borde nítido** entre banda e imagen: salto de brillo > `edge_step` (8) en al
   menos el `min_sharpness` (50 %) del ancho. En las cinemáticas medía 99-100 %, y en los
   modales 0 %.

Agrupación: huecos de hasta `cinematic_max_gap` (3 s) y mínimo `cinematic_min_duration` (15 s:
menos no compensa como Short, decidido por Rezi).
Las de más de `cinematic_max_duration` (60 s) se parten en trozos iguales, y cada corte se
desplaza (±`cinematic_cut_search` = 8 s) al segundo con mayor cambio de imagen, es decir,
a un cambio de plano.

## Cinemáticas sin bandas (`FixedEdgesAnalyzer` + `EventDetector.cinematic_seconds`)

Muchas cinemáticas no llevan bandas negras, o solo en algunos planos (en `nte 1`, la muerte
de "Marco de cuadro", ~1 min 25 s, y la presentación de MANISHFilm).

- **Señal `fixed_edges`:** bordes de cada fotograma (salto de brillo > 40, en bloques de 4x4
  px) que siguen en el mismo sitio 2 s después, sobre el total de bordes. Se ignoran los
  bloques con borde en ≥ 97 % del vídeo (marca de agua, UID), porque también salen en las
  cinemáticas. Se calcula al final del análisis (se guardan los bordes comprimidos, ~30 MB).
- **Medido en `nte 1`** (mediana de 5 s): jugando 0,40-0,57 (el HUD no se mueve); menús
  0,6-0,97 (todo quieto); cinemáticas sin bandas 0,01-0,2; con bandas 0,16-0,37.
- **Tramos sin HUD:** `fixed_edges` < 0,25 y `scene` ≥ 0,1 (medianas de 5 s) y sin barra de
  jefe. Esto solo no basta (v12): el juego esconde el HUD al explorar, conducir o en zonas
  especiales, y salieron 51 "cinemáticas" de las que ~25 eran juego.
- **Cortes de plano (`analysis/shot_cuts.py`, señal `cuts`, v13):** rama aparte del mismo
  ffmpeg a 30 fps y 160x90 con el filtro `scdet` (umbral 10); detecciones a ≤ 1 s = un corte.
  A 2 fps un giro de cámara y un corte se confunden; a 30 fps no.
  Medido en `nte 1` sobre 28 tramos revisados a ojo: cinemáticas 5,8-20 cortes cada 30 s;
  juego sin HUD (explorar, conducir, combate en la zona sin HUD) 0-4,4.
- **Regla:** cada tramo sin HUD se parte donde pasan más de 16 s sin un corte (un plano
  continuo = juego); cada trozo va de 10 s antes del primer corte a 10 s después del último,
  y se queda si tiene ≥ 5 cortes cada 30 s (y nunca menos de 5 cortes).
- **Segundo nivel (v15):** hay cinemáticas con algo fijo en pantalla: subtítulos que duran,
  los botones de un diálogo (auto, saltar, registro) o planos lentos. Con `fixed_edges` < 0,5
  (jugando con HUD en `nte 1`: 0,3-0,45) valen si están muy montadas, ≥ 8 cortes cada 30 s:
  en 83 ventanas de 30 s de juego con HUD solo 1 llega a 8.
- **Bordes (v14):** empieza donde se fue el HUD si fue con una transición (corte o negro a
  ± 3 s); si no, el juego siguió un rato sin HUD y empieza 2 s antes del primer corte. Acaba
  en el último corte (suele ser la vuelta al juego; lo que sigue es juego mientras el HUD
  reaparece), salvo que el tramo sin HUD acabe a ≤ 3 s. Segundo de cinemática = bandas
  **o** trozo montado. Luego, igual que con bandas: huecos de 3 s, mínimo 15 s, trozos de 60 s y bordes
  sin segundos muertos. Sin señal de cortes (caché antigua o ffmpeg < 4.4 sin `scdet`), solo
  bandas.

## Conversaciones in-engine (`corner_ui` + `EventDetector.dialogue_seconds`)

Rezi quiere separar las cinemáticas de las conversaciones con NPC dentro del juego (tipo
`dialogo`). Volumen, cortes, `fixed_edges` o bandas no las separan; lo que sí: en una
conversación los botones del diálogo (auto, reproducir, registro, saltar) están quietos en
una esquina; en una cinemática no hay nada o un solo icono.

- **Señal:** para cada esquina (30 % del ancho x 12 % del alto, bloques de 4x4 px), qué
  parte de los bloques tiene un borde que sigue ahí 2 s después (sin los bloques fijos en
  todo el vídeo); `corner_ui` es la de la esquina con más. Es genérico: no importa en qué
  esquina pone cada juego sus botones.
- **Medido en `nte 1`** (las 38 cinemáticas de v16, etiquetadas por Rezi; mediana por clip):
  conversaciones 0,116-0,166 (una sin botones: 0,058); cinemáticas 0,053-0,108. El suelo
  de ~0,05 es el icono de saltar de las cinemáticas; lo que sube a algunas es paisaje quieto
  (edificios, cables) en una esquina durante un plano lento.
- **Regla:** mediana de 9 s de `corner_ui` ≥ `dialogue_ui_min` (0,11) y sin bandas negras.
  Con 0,085 (v17) salían como diálogo 4 trozos de cinemática (0:03:14, 0:04:05, 0:46:38,
  0:56:18); con 0,11 queda solo 0:46:38 (planos fijos de la ciudad).
  Cada escena (ya sin lo del jefe) se parte en tramos de diálogo y de cinemática con
  `split_by_flag`: un tramo de menos de 15 s se une a su vecino más largo. Una caché sin
  `corner_ui` deja todo como cinemática.
- **Idea pendiente:** comparar con 4-8 s de distancia (cruzando cortes de plano) para que
  el paisaje quieto no cuente; en una prueba sobre los clips de v16 mejoraba, pero no del
  todo, y necesita volver a analizar.

## Acción (`planning/action.py`)

- **Sin ratos parados (v16):** más de 2 s seguidos con `scene` < 0,2 = el personaje no hace
  nada (en v15 la accion02 tenía ~6 s así, con solo el fuego del fondo moviéndose).
- **Sin montaje (v15):** una ventana con más de `action_max_cuts` (4) cortes de plano en 30 s
  no es acción jugada sino una cinemática (en v13-v14, "accion01" era una cinemática lenta).


Para cada ventana de `clip_duration` (30 s):
- `loud`: percentil medio del volumen dentro del propio vídeo (no depende del volumen de grabación);
- `sustained`: fracción de segundos por encima del percentil 70 (acción sostenida);
- `scenes`: cambio de imagen acumulado, normalizado al máximo del vídeo.

`score = 0,45·loud + 0,35·sustained + 0,20·scenes`. Se toman los `action_clips` (3) mejores
sin solaparse (separación de `min_gap` = 10 s) con otros clips **ni con ningún combate de
jefe completo**, e ignorando los primeros y últimos 30 s.

## Velocidad del análisis (`analysis/video_analyzer.py`)

- Vídeos de 5 min o más con GPU NVIDIA: trozos de `chunk_seconds` (300) que se reparten
  entre dos ffmpeg, uno en la CPU y otro que decodifica en la GPU (`*_cuvid -resize 1280x720`,
  `gpu_decode.py`). Cada trozo da sus analizadores, su volumen y sus cortes; se juntan en orden
  (`absorb`, `shot_cuts.events` con desfase). Si la GPU falla, la CPU rehace el trozo.
- Siempre `-skip_loop_filter all` (`skip_deblock`): mismos cortes, 12 % menos de CPU.
- Ninguna de estas opciones entra en la huella de la caché.

## Renderizado (`rendering/`)

- `-ss` antes de `-i` (búsqueda rápida y exacta al recodificar), solo la 1.ª pista de audio.
- `blur` (por defecto): fondo = el mismo vídeo ampliado y desenfocado; delante, el vídeo
  a 1080 de ancho (`zoom` 1.0) o ampliado y recortado por los lados (`zoom` > 1).
- `crop`: recorte central a pantalla completa.
- `blur`: el fondo se recorta al centro 9:16, se reduce a 1/4 (270x480), se desenfoca
  (`boxblur` 25/4) y se amplía con `bilinear`:
  se ve igual y cuesta 2,5 veces menos. Antes, `format=yuv420p` (con la decodificación por
  GPU llegan fotogramas NV12 y `boxblur` los dejaba verdes).
- Codificador (`rendering/encoders.py`): `auto` = la primera GPU que funcione (NVENC →
  Quick Sync → AMF, probando a codificar un fotograma) o libx264 `veryfast` CRF 20. NVENC:
  `p4` (con 3 a la vez el chip NVENC es el límite; p5 tardaba un 18 % más con igual tamaño), perfil High, `cq` 26, AQ espacial. AAC 160k, fundido de audio, `+faststart`.
- Original decodificado con `-hwaccel auto` solo si se codifica con libx264 (libera CPU);
  con NVENC y 3 a la vez, decodificar en la GPU iba un 10 % más lento. Si el clip falla,
  se repite todo con la CPU.
- 3 clips a la vez (`workers`). Medido en el PC de Rezi (RTX 3080, 16 hilos), clip de 20 s
  de un 1440p60: actual 35,1 s → fondo pequeño 14,0 → + decodificación GPU 11,0 → NVENC 5,7.
