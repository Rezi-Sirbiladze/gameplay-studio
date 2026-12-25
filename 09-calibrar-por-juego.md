# 9. Qué calibrar en cada juego nuevo

Todo el generador es **genérico** (ver [CLAUDE.md](CLAUDE.md)): nada de colores, textos ni
posiciones de un juego concreto. Aun así, cada juego dibuja su pantalla a su manera, y con la
primera grabación de un juego nuevo hay que revisar que cada detector acierta. Si algo falla,
se corrige con una regla general (geometría, persistencia, contraste, audio) que siga valiendo
para los juegos ya probados. No se añade nunca un caso especial para un juego.

## Cómo se revisa un juego nuevo

1. Graba un capítulo normal (~1 h) y pásalo por la app con **Crear todo**.
2. Revisa en este orden: capítulos (pestaña «Pines y capítulos»), Shorts, resumen y lo que
   propone Publicar (títulos y descripciones).
3. Apunta en la tabla del final qué acierta y qué no, con el **minuto** de cada fallo. Con el
   minuto, Claude puede sacar ese fotograma del vídeo y medir qué se confundió.
4. Los arreglos van en una versión nueva y se comprueba que el resto de juegos sigue igual
   (tests en verde + `nte 1`).

## Lo que hay que revisar

| # | Qué | Cómo se detecta (resumen) | Qué puede fallar en un juego nuevo | Dónde se ajusta |
|---|---|---|---|---|
| 1 | **Combates contra jefes** | Barra de vida horizontal, ancha y centrada, que aparece y baja | Barra en un lateral, en vertical, muy fina o sin borde; HUD del jugador confundido con barra | `shorts/analysis/frame_analyzers.py` (`BossBarAnalyzer`), `config.py` |
| 2 | **Golpe de gracia y último intento** | Fin del combate = la barra se va; muerte = barra fuera ≥ 5 s + ≥ 2 s de negro | Juegos sin pantalla negra al morir; menú de pausa con fundido a negro | `services/chapter_detector.py` (`RETRY_*`) |
| 3 | **Nombre del jefe** | OCR de una franja alrededor de la barra; quita «Nv.N» y vota entre 8 fotogramas | Nombre lejos de la barra, prefijos de nivel raros, letra muy decorada | `domain/boss_names.py` (`BAND_*`, `_LEVEL_PREFIX`) |
| 4 | **Cinemáticas** | Bandas negras, o sin HUD + muchos cortes de plano | Cinemáticas de planos largos, juegos sin HUD (todo parece cinemática) | `shorts/detection.py`, `config.py` |
| 5 | **Conversaciones con NPC** | Botones fijos en una esquina mientras se habla (tipo `dialogo`) | Juegos sin botones en pantalla (Elden Ring, LOTF): salen como `cine` o no salen | `frame_analyzers.py` (`corner_ui`), `dialogue_ui_min` |
| 6 | **Quién habla** (nombre del NPC en los subtítulos) | OCR de la imagen entera; patrón «Nombre» encima de una frase o «Nombre: frase» | Subtítulos sin nombre (GTA 3), nombre en un cuadro aparte o en otro color | `domain/speakers.py` |
| 6b | **Enemigo** de los Shorts de acción | OCR de la imagen entera, 14 fotogramas; texto corto que se mueve y se repite (≥ 4), que no esté en el HUD ni se mueva junto a otros textos | Un cartel suelto del escenario, nombres en letra muy pequeña, avisos de combate con palabras nuevas; un aliado que se vea más que el enemigo | `domain/enemies.py` (`MIN_FRAMES`, `MIN_TRAVEL`, `_COMBAT_WORDS`) |
| 7 | **NPC sin nombre en pantalla** | *(aparcado, 17 dic)* idea: captura del personaje → galería local de los ya conocidos → si es nuevo, Google Cloud Vision. Hay `src/tools/probar_vision.py` para probarlo. Rezi lo deja para más adelante: Google pide un prepago de 30 € para activar la facturación | Personajes poco conocidos que Google no reconoce | pendiente |
| 8 | **Nombre de la zona** (capítulos «Explorando») | Texto grande y corto que aparece unos segundos en un tramo de explorar, esté donde esté; el HUD fijo, los menús, los subtítulos y los «Has muerto» se descartan. Si salen más de 12 por hora, se ignoran | Juegos sin carteles (NTE); nombres de vehículo en el mismo sitio (GTA) | `domain/zone_names.py` (`MIN_HEIGHT`, `MAX_WORDS`, `NOISY_ZONES_PER_HOUR`…) |
| 8b | **Título de misión** | Cartel en los primeros 20 s de una cinemática: la cinemática toma ese nombre y se junta con lo que sigue hasta el siguiente título o jefe | Juegos que ponen el título lejos de la cinemática, o rótulos de lugar/fecha al empezar escenas | `domain/zone_names.py` (`OPENING_*`) |
| 8c | **Misiones** | Cartel grande con el título entre comillas (de los que se leen para los fails); el mismo otra vez es un reintento; «Misión superada» al final de cada una | Juegos que ponen el título sin comillas (vale 8b) o anuncian el final con otras palabras | `domain/missions.py` (`PASS_TEXTS`, `ABANDONED`) |
| 9 | **Menús, cargas y pantallas en negro** | Negro = brillo bajo; menú = mucho borde fijo | Pantallas de carga con imagen (no negras), menús transparentes | `analysis/black_frames.py`, `detection.py` |
| 10 | **Muertes fuera de jefes** | No se detectan (los negros de carga son iguales) | — | Idea: marcarlas a mano |
| 11 | **Acción y peleas** (Shorts de acción, montaje de peleas) | Picos de volumen + cambio de imagen | Juegos con música alta siempre (todo parece acción) o sin sonido de golpes | `planning/action.py`, `domain/highlights.py` |
| 11b | **Tus bajas** (juegos de disparos) | OCR de la franja central baja cada 2 s: verbo de baja + nombre del rival, con tu HUD a la vista | Avisos en otro sitio o con otro verbo; juegos que no las anuncian (los Shorts salen como siempre) | `planning/kills.py` (`KILL_VERBS`), `config.py` (`KillSettings`) |
| 11c | **Partidas** (juegos en línea) | Cartel grande al salir de la sala (modo y, debajo, mapa) y cartel de resultado | Resultados con otras palabras, partidas sin sala entre medias | `domain/matches.py` (`_PLACE`, `LOST`, `WON`, `LOBBY_*`) |
| 12 | **Resumen** | Mejores trozos de cada tipo, sin negros ni menús | Hereda los fallos de 1-11 | `domain/montage.py`, `montage_style.py` |
| 13 | **Miniatura del vídeo** | Último jefe, 3 s antes de vencerlo, con su nombre | Juegos sin jefes: no hay miniatura automática | `domain/long_thumbnail.py` |

## Estado por juego

| Juego | 1 Jefes | 3 Nombre jefe | 4 Cine | 5 Diálogo | 6 Quién habla | 7 NPC | 8 Zona | Notas |
|---|---|---|---|---|---|---|---|---|
| Neverness To Everness (NTE) | ✔ | ✔ | ✔ | ✔ | ✔ (a veces) | — | no tiene carteles | Juego de referencia (`nte 1`) |
| Lords of the Fallen (LOTF) | ? | ? | ? | sin botones | ? | ? | debería tener | Sin grabación nueva para probar |
| GTA 3 | sin jefes | — | ✔ (el HUD desaparece) | — | subtítulos sin nombre | ? | ✔ título de misión (4/4); barrios ignorados | Probado con `gta3 9` (18 dic); 22 dic: sin peleas por el sonido (motor y lluvia agudos pero sin golpes) ni disparos: no se buscan bajas (motor 3.31) |
| The Witcher 1 | sin jefes (2 falsos quitados) | — | conversaciones sin HUD ✔ | — | ? | ? | ✔ pantallas de carga; ✔ avisos de misión → capítulos (9/9) | `witcher1 11 v2` (20 dic): ~30 % menús; peleas solo por el sonido agudo (4/4) |
| Apex Legends | sin jefes (9 falsos quitados) | — | no tiene | — | — | — | ✔ 8 partidas con modo, mapa y puesto (las zonas son ruido) | `apex 75` (21 dic): bajas por OCR; 6 resultados → fails; una pista con audio ajeno; 22 dic: disparos por sonido (resumen y Shorts), fails cuando caes |

✔ = probado y bien · ? = por probar · — = no aplica

## GTA 3: lo visto con `gta3 9` (18 dic)

- Cinemáticas: sin bandas negras; las encuentra «el HUD desaparece ≥ 15 s» (5/5). Modo foto y
  menús descartados. Se muestran con fondo desenfocado (opción «Escenas»).
- Misiones: título entre comillas y animado (1-2 s legible); 4/4 con su nombre.
- Shorts: pocos (2 cine + 3 acción). Falta saber qué Shorts quiere Rezi en un GTA.
- Resumen: puede colar unos segundos del mapa de pausa.
- OCR de zonas lento (~45 min la primera vez; luego caché).

## GTA 3: qué mirar en la primera grabación (plan inicial)

- **Misiones:** el nombre de la misión sale al empezar su cinemática. Cada misión debería salir
  como un capítulo con su nombre (cinemática + lo que se juega después). Comprobar que no se
  cuelan otros rótulos al empezar una cinemática.
- **Zonas:** el nombre del barrio sale abajo a la derecha al entrar, y conduciendo cambia todo
  el rato. Por eso, si salen más de 12 por hora, se ignoran. Comprobar que con GTA 3 se
  ignoran y que en un souls (pocos carteles) no.
- **Coches:** su nombre sale en la misma esquina al subirte. Si las zonas se ignoran, da igual.
  Si no, se pueden colar como capítulo (plan: comprobar el nombre en la wiki del juego).
- **Jefes:** casi no hay barras de vida de jefe, así que habrá pocos Shorts de jefe y no habrá
  miniatura automática. Habrá que pensar qué Shorts interesan en un GTA (persecuciones,
  tiroteos…).
