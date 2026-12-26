# Changelog

## App 0.89.0 — 26 dic 2026 (preparar borradores)
Rezi: de un vídeo de 3 h salen muchas cosas y subirlas desde la app tarda; prefiere subirlas a mano y que la app las complete.
- **Botón «Preparar borradores» en inicio:** busca en el canal los borradores de este vídeo, enseña cuáles son y qué día
  saldrían y, si dices que sí, les pone título, descripción, etiquetas, lista, miniatura y fecha. No sube nada.
- **Los reconoce por el nombre del archivo y su tamaño exacto** (`publishing.match_drafts`). Si no coinciden los dos, si está
  repetido o si ya tiene fecha o es público, no se toca; se vuelve a comprobar justo antes de escribir.
- **«Subir todo» ya no repite lo subido a mano:** si un vídeo ya está en borrador, lo completa en vez de subirlo otra vez.

## Motor 3.40.0 + app 0.88.0 — 26 dic 2026 (bajas que faltaban)
Rezi (Apex 78): «accion3 se corta, falta otro kill», y trozos de los Shorts de bajas que empiezan justo después de una.
- **Avisos de baja que duran poco:** se miraba la pantalla cada 2 s y alguno se tapa antes (el inventario, otro menú). Tras
  los disparos se mira también el segundo de en medio (`kill_reader.closer_seconds`). Leer las bajas tarda más.
- **Una baja justo antes de que se vaya el HUD** ya cuenta (`kills.own_kills`), y la de un compañero al que
  miras justo antes de reaparecer, no. Un mismo nombre leído de dos formas ya no son dos bajas (`kills.SAME_FALLEN`).
- **Los Shorts de jugadas llevan la racha entera:** otra baja a menos de 20 s los alarga, hasta 75 s (`action.whole_streak`).
- **Shorts de bajas:** si la pelea empezó con ayudas tuyas, también salen (`match_montage.with_assists_before`).
- Los vídeos ya leídos no cambian solos: hay que volver a leerlos (borrar su `.bajas.json`).

## Motor 3.39.0 + app 0.87.0 — 25 dic 2026 (se ve siempre qué está haciendo)
Rezi (Apex 78): media hora en «Analizando el vídeo… 100 %» parecía colgado; estaba leyendo sus bajas.
- **Cada paso dice lo que hace:** «Leyendo tus bajas: 50 de 146», «Pasando tu voz a texto… 40 %», «Eligiendo los mejores
  momentos…», «Uniendo los trozos…» y la espera del resumen o de YouTube. Un paso acabado ya no se queda en el 100 %.
- **Parar no tira la lectura de las bajas:** cada trozo leído se guarda al momento (`kill_reader.PartialReadings`) y la
  próxima vez se sigue por donde iba.

## App 0.86.2 — 25 dic 2026 (títulos de GTA 3 #10)
- Con el nombre del episodio sin escribir (« · GTA III #10») ya no queda un punto suelto en los títulos: salían
  «Resumen · · GTA III #10» y «· GTA III #10 9» (`publishing.without_loose_separators`).
- Una misión de una sola palabra («Decoy») da título a sus Shorts si se leyó en su cartel. Una palabra suelta que no
  sale de un cartel de misión sigue sin valer.

## Motor 3.38.1 + app 0.86.1 — 25 dic 2026 (menús en el resumen y los fails)
- El mapa, «¿reintentar?» y la carga tras un fallo ya no se cuelan en el resumen ni en los fails: un rato sin HUD en el que
  se corta el sonido es estar fuera del juego (`dead_time.away_ranges`). El cartel del fallo siempre se queda.

## Motor 3.38.0 + app 0.86.0 — 25 dic 2026 (misiones: GTA 3 #10)
Rezi: la descripción salía «Explorando / Cinemática / Explorando», y el resumen, los Shorts y los fails fallaban:
- **Los nombres de misión salen de los carteles que ya se leen para los fails** (`domain/missions.py`): un título
  entre comillas es una misión y el mismo título otra vez, un reintento. Antes dependían de la lectura de zonas,
  que en este vídeo tarda más de una hora; con misiones ya no hace falta y se para.
- **El resumen espera a las misiones** y enseña **cómo se supera cada una** (`services/mission_reader.py`: el cartel se
  busca solo al final de cada misión). Una misión que se deja enseguida (cargar otra partida por error) no sale.
- **Fails: salen todos.** Antes se quitaban los que no cabían en un minuto (11 de 17). Si el título de la misión vuelve a
  salir y no se leyó ningún fallo entre medias, ese fallo también cuenta.
- **Shorts:** el mapa de pausa (no suena nada) y un menú (imagen congelada) ya no pasan por cinemática. Sin peleas ni bajas
  que lo digan, como mucho dos Shorts de acción por cada 15 minutos: 6 de 7 eran la misma misión.
- El lector de texto ya no intenta enderezar textos: ponía boca abajo las letras de adorno.

## Motor 3.37.0 + app 0.85.0 — 24 dic 2026 (el daño que haces)
Rezi: mirar cómo detectan otros proyectos públicos y quedarse con la idea, sin copiar código. OverTrack lee
el marcador de la partida de Apex; aquí se usa el de daño, con código propio y sin nada de Apex:
- **Marcador de daño** (`planning/damage.py`): el número fijo de la esquina que solo sube. Si sube, le estás
  dando a alguien, aunque sea con una escopeta o una granada, que ni suenan a ráfaga ni mueven el cargador.
- Alarga una pelea mientras sigas haciendo daño y puede adelantar su principio, nunca retrasarlo.
- No se lee nada más: ya estaba en la zona del registro de bajas. Los vídeos ya leídos siguen valiendo; para
  que lo aprovechen hay que volver a leerlos (borrar su `.bajas.json`).

## Motor 3.36.1 + app 0.84.3 — 24 dic 2026 (lo que sobraba en los Shorts de bajas)
Rezi, del segundo Short de bajas de Apex 77: «los últimos 40 s creo que sobran». Eran curarse, registrar
cajas y rematar a uno que ya había tumbado:
- **Los tiros de otros no alargan una baja:** si tu cargador sigue igual, los disparos que suenan no son tuyos
  (`ammo.still_seconds`, `Magazine`). Si vuelves a gastar balas en unos segundos, era una pausa y se sigue.
  Solo en los Shorts de bajas; el resumen y los fails, igual.
- **Rematar a quien ya habías tumbado no es otra baja** aunque el centro leyera mal su nombre.
- Se reconoce «RE-KNOCKED» (volver a tumbar a quien habían levantado).
- Los vídeos ya leídos valen: para que aproveche el cargador hay que volver a leerlos (borrar su `.bajas.json`).

## App 0.84.2 — 24 dic 2026 (repaso)
- **Ningún Short de bajas o fails pasa de 3 min:** una pelea más larga que un Short iba sola y YouTube no lo
  habría tratado como Short. Ahora se parte en tramos seguidos y parecidos, sin perder ni un segundo (`split_shorts`).
- Test que comprueba que el registro de bajas y la munición encajan bajo la franja central (si no, ffmpeg falla).
- Dos tests creaban una app Qt sin widgets y, según el orden, tiraban Python en los tests de la vista.

## App 0.84.1 — 24 dic 2026 (repaso: calendario de subidas)
Probado con 4000 planes de subida al azar:
- **Ningún día con más de un Short de más:** 7 Shorts a 5 al día salían todos el mismo día (a las 2:00 y las
  5:00 también); ahora 4 y 3 (`day_loads`). Se mantiene «el día de más al principio» (10 a 3 = 4+3+3).
- **Nunca antes del vídeo completo ya programado:** el Short de más del primer día podía salir antes que él.
- Test de la animación del hueco del vídeo que fallaba a veces con toda la batería (contaba como salto el paso que se pasa de 1).

## Motor 3.36.0 + app 0.84.0 — 24 dic 2026 (todas las bajas y todos los fails)
Rezi, de Apex 77: «en fails y kills faltan algunos». La app encontraba casi todas, pero en el Short solo
cabían 12 de 27 bajas. Con los indicadores que propuso él:
- **Salen todas y enteras:** lo que no cabe en un Short va en otro (`…_bajas_2.mp4`, `…_fails_2.mp4`), los
  menos posibles y de duración parecida (`montage.split_shorts`). En Publicar se titulan «(1)», «(2)»…
- **Registro de bajas** (`planning/kill_feed.py`): tu nombre a la izquierda, baja tuya; a la derecha, te han
  tumbado. El nombre no se pide: se deduce de los avisos del centro. Encuentra a quien remataste tras
  tumbarlo un compañero, y que te vuelvan a tumbar nada más levantarte.
- **Munición** (`planning/ammo.py`): si baja el cargador, estás disparando. Se suma a los disparos que se
  oyen para saber dónde empieza y acaba una pelea.
- Se lee en los mismos fotogramas que antes (una sola imagen con la franja del centro y las dos esquinas).
  Los vídeos leídos con una versión anterior se vuelven a leer una vez.

## App 0.83.0 — 23 dic 2026 (Apex 77)
Revisado Apex 77 (2 h 11 min, 27 bajas), el primero largo tras los cambios de Apex 76:
- **Capítulos:** tres partidas se llamaban «Apex · Legends»: el logo que sale en cada carga pasaba por el
  modo. Un cartel que vuelve a salir al poco rato en casi todas las partidas es el logo. Si la espera a los
  demás jugadores parece un menú, el modo se busca más atrás. Y ya no se pierde la partida a la que se entra
  casi sin pasar por la sala (eran 10, no 9).
- **Short de bajas:** peleas enteras; si no caben todas van menos, con preferencia por las de varias bajas
  seguidas. Antes se acortaban todas (16 trozos de 8 s) y se quitaban algunas a voleo.
- **Fails:** manda cuándo te tumban, no el cartel del puesto (el primero empezaba contigo ya en el suelo).
- **Resumen:** dos momentos sin dejar de disparar entre ellos son la misma pelea, y un tiro suelto justo
  después del último también cuenta (las escopetas no hacen ráfagas).
- Apex 76: mismas partidas y mismos fails; algunas peleas duran unos segundos más.

## App 0.82.2 — 23 dic 2026 (qué se publica y cuándo)
Rezi, señalando el párrafo de inicio: «podrías mejorar el resumen? no se entiende nada».
- Donde estaba el párrafo hay una tabla: una fila por cosa (vídeo completo, Shorts, resumen…) con su
  fecha enfrente. Los avisos se siguen viendo; títulos, miniaturas, lista y etiquetas van en el «?».
- Las fechas de los Shorts se dicen una vez («mié 6 y jue 7 ene, 20:00»), con el ritmo si añade algo.
- El título vale también mientras sube, y la tabla se esconde mientras se crean los vídeos.
- `domain/plan_overview.py` devuelve un `PlanOverview` (filas, avisos y detalles) en vez de frases;
  lo pinta `ui/widgets/plan_list.py`. La pregunta de Publicar usa lo mismo (`as_lines`).

## Motor 3.35.1 — 23 dic 2026 (repaso)
- El aviso de poco espacio en el disco cuenta con el tamaño real de los vídeos de ahora (2 → 9 MB por
  segundo). Con lo de antes, el resumen podía llenar el disco a medias.
- Comprobado que GTA 3, NTE y Witcher eligen los mismos Shorts y los mismos trozos que antes.

## App 0.82.1 — 23 dic 2026 (la pelea de una baja acaba cuando acaba)
- Short de bajas: si te tumban en la misma pelea (≤ 10 s), el trozo llega hasta ahí en vez de cortar
  mientras sigues disparando (Apex 76, 2:33).
- Idea de Rezi, el **hitmarker**: mirado fotograma a fotograma en Apex 76, su grabación no lo pinta en
  la mira; al acertar salen la barra de vida del rival y el número del daño. Los bordes siguen saliendo
  de los disparos.

## Motor 3.35.0 + app 0.82.0 — 23 dic 2026 (peleas enteras y calidad)
Rezi, viendo Apex 76: «corta una baja», «se corta el fight», «empieza en medio», «en fails son muy pocos
y el primero corta cuando me matan», «la calidad es inferior».
- **Peleas enteras** (`domain/match_montage.py`): en juegos por partidas cada trozo empieza tras la
  pausa más larga de antes y acaba cuando dejan de sonar disparos, no con segundos fijos.
- **Más avisos del juego**: además de tus bajas se leen tus ayudas («ASSIST») y cuándo te tumban
  («Knockdown Shield»). Las ayudas entran en el resumen; las caídas, en los fails. Los avisos leídos
  con una versión anterior se leen otra vez (una vez por vídeo).
- El resumen ya no rellena con ruidos que parecen tiroteos si la partida tiene avisos (una baliza).
- **Calidad**: el resumen sale al alto del original (1440p) y todo se codifica con menos compresión
  (NVENC cq 26 → 19, x264 crf 20 → 17). Los archivos ocupan más.

## Motor 3.34.0 + app 0.81.0 — 23 dic 2026 (Apex 76)
Avisado por Rezi: «todo muy mal» y el resumen «tiene mucha luz, está distinto».
- **Color:** el resumen sale con el color del vídeo tal cual. El retoque «intenso» (contraste, brillo
  alrededor de lo claro, viñeta) quemaba los escenarios claros. El montaje de peleas lo conserva.
- **Mirar a un compañero no es jugar** (`planning/spectating.py`): la franja fija del modo espectador
  pasaba por barra de jefe (3 «jefes») y 3 bajas de otro contaban como tuyas.
- Un juego que anuncia tus bajas no tiene jefes ni escenas (el cuarto Short era el podio).
- **Victorias:** «Champion / Campeón» cuenta como ganar; el resumen enseña cómo acaba cada una.
- **Capítulos:** las partidas se leen lo primero y el resumen espera a saberlas (salía con «Jefe 1» y
  «Explorando»). Fuera los falsos comienzos de partida por letreros del mapa; el modo es el que
  comparten las partidas y cada mapa se escribe siempre igual.
- **Fails:** con 3 partidas perdidas ya hay Short (antes 5) y se ve cuándo caes, aunque el cartel
  salga minutos después.
- **Voz:** una pista igual que la mezcla ya no pasa por tu voz (Whisper se inventaba frases). Los
  análisis guardados se corrigen al leerlos, sin volver a analizar.

## App 0.80.2 — 23 dic 2026 (repaso)
- Pedido por Rezi: repaso de lo hecho hoy (0.78.0 a 0.80.1). Arreglado:
  - En ventanas bajas los botones grandes se aplastaban a la mitad; ahora la página hace scroll.
  - En ventanas bajas el texto de la zona de soltar se montaba sobre el círculo.
  - Un nombre de archivo largo se cortaba a media letra: ahora acaba en «…» y sale entero al pasar el ratón.
  - Calendario de «Primer día»: flechas y fines de semana no se leían en oscuro, y podía salir en inglés.
  - Las preguntas de la app decían «Yes / No»: ahora «Sí / No».

## App 0.80.1 — 23 dic 2026 (volver de Configuración)
- Avisado por Rezi: al volver de Configuración la ventana encogía, pero Inicio se quedaba con las dos
  columnas, cortado y con barra horizontal. La página pedía de ancho lo que ocupaban las dos columnas y
  por eso no llegaba a encoger. Test nuevo.

## App 0.80.0 — 23 dic 2026 (a lo estrecho)
- Pedido por Rezi: la app **se abre estrecha y el doble de alta que de ancha** (460 × 920), en el centro.
- **Vista estrecha rehecha**: todo en una columna en el orden en que se usa (titular, vídeo, enlace,
  botones a todo lo ancho, pasos uno debajo de otro, qué se va a subir), sin barra horizontal ni nada
  cortado. La imagen ocupa el alto que quede.
- Configuración son columnas de trabajo y no cabe a lo estrecho: al entrar la ventana se agranda, y al
  volver a Inicio recupera su tamaño.
- **Título de otro juego**: «apex 75.mkv» salía como «gta3 75», porque el último título usado servía para
  cualquier vídeo. Ahora cada juego sigue su propia serie, y los borradores ya mal puestos se corrigen.

## App 0.79.0 — 23 dic 2026 (modo oscuro y movimiento de verdad)
- Pedido por Rezi: **modo oscuro**. Botón de luna / sol arriba a la derecha, en Inicio y en
  Configuración; se recuerda al cerrar. El cambio crece desde el botón, como los colores de inicio,
  y los colores de inicio tienen su versión profunda. La barra de título de Windows va a juego.
- Pedido por Rezi: el círculo de soltar el vídeo saltaba entre dos tamaños al pasar el ratón («son
  dos frames»). Ahora crece y encoge con movimiento; también los botones principales al
  encenderse y la palabra del paso en marcha al avanzar. Sin animaciones en Windows, van de golpe.
- Por dentro: `ui/palette.py` (tonos en claro y en oscuro, sin Qt), `ui/tinted.py` (iconos y celdas
  que siguen al modo), `widgets/motion.py`, `widgets/theme_button.py`, `widgets/theme_reveal.py` y
  `ThemePresenter`. Los tests comprueban que cada letra tiene contraste suficiente en los dos modos.
- La leyenda de la línea de tiempo no enseñaba la marca de los golpes de sonido (negro sobre negro).

## App 0.78.1 — 23 dic 2026 (botones de una pieza)
- Pedido por Rezi: «Crear todo» y «Subir todo» parecían cuatro botones (píldora + círculo). Ahora cada
  uno es una sola píldora con el icono dentro; igual en los botones principales de Configuración.

## App 0.78.0 — 23 dic 2026 (aspecto nuevo: «cartel»)
- Pedido por Rezi («algo loco, limpio», con monks.com de referencia). Fondo piedra claro, tinta casi
  negra y letra ancha enorme (Archivo y Archivo Expanded, OFL; sustituyen a Barlow en la app. Las
  miniaturas y los subtítulos de los vídeos siguen con Barlow Condensed: no cambian).
- **Inicio**: la pantalla entera se inunda de un color según lo que pasa (creando = rosa, subiendo =
  azul, hecho = verde, parado = coral), creciendo desde los botones. El fotograma del vídeo, en
  grande. Los pasos van escritos en grande y **la palabra es la barra de progreso**: contorno =
  pendiente, se rellena según avanza, tachada = falló.
- Botón principal nuevo (`PillButton`): píldora de tinta. El resto, píldoras de contorno.
- Colores en un solo sitio (`theme.Palette`): `style.qss` los nombra como `@TEXT@`, `@BASE@`…
- La app se ve igual con Windows en modo oscuro (estilo Fusion con paleta propia).
- Configuración cabe a lo ancho en 1920 con Windows al 125 %. «Copiar para YouTube» se llama «Copiar».
- Miniatura del vídeo a 1280 px (antes 640) para verla en grande. 5 tests nuevos.

## App 0.77.1 — 22 dic 2026 (pines sin frases cortadas)
- Los Shorts de pines de un vídeo comentado tampoco empiezan ni acaban a media frase (igual que los
  del motor 3.33.0): si tu voz está pasada a texto, cada borde se mueve a la pausa más cercana,
  hasta 5 s, sin pisar el pin de al lado. El registro lo dice («Sin cortar frases: …»). Test nuevo.
- Revisado sin cambios: la hoja de contacto del resumen de GTA III con los cortes movidos (sin
  negros ni menús), y NTE (sin voz) sale igual. No queda en el PC ningún vídeo de un juego tipo
  Lords of the Fallen o Elden Ring para probar los jefes con barra abajo.

## App 0.77.0 — 22 dic 2026 (resumen comentado sin palabras partidas)
- **En el resumen de un vídeo comentado, muchos trozos empezaban o acababan a media palabra**:
  en GTA III 9, 27 de los 96 bordes. Ahora, si tu voz está pasada a texto, cada borde que parte una
  palabra se mueve al hueco entre palabras más cercano (hasta 2 s, antes hacia fuera para no perder
  nada), sin pisar otro trozo, un menú ni una pantalla muerta. GTA III 9: queda 1 de 96 (sin hueco
  cerca), el resumen dura 5 s más. Sin voz pasada a texto no cambia nada. Tests nuevos.

## Motor 3.33.0 — 22 dic 2026 (Shorts comentados sin frases cortadas)
- **En un vídeo comentado, un Short de acción podía empezar o acabar a mitad de frase.** Se miraba
  el volumen del micro segundo a segundo, que no ve una frase que empieza justo en el corte ni una
  dicha bajito. Ahora, si tu voz está pasada a texto, se usan las palabras de Whisper: un borde
  nunca cae dentro de una palabra, el Short no acaba justo cuando empiezas a hablar ni empieza nada
  más acabar de hablar (hace falta medio segundo de pausa). Se mueve hacia fuera, como mucho 5 s.
- GTA III 9: el de 4:02 ahora acaba con «aguanto un cohetazo» (antes se cortaba justo al empezar);
  el de 4:47, con «ahora sí, a 13 de vida, cuidado»; el de 1:13:44 empieza en «de momento no hemos
  visto ningún coche así que se diferencie» (antes, en «…se diferencie»). Los demás, igual.
  Tests nuevos con esos casos.

## App 0.76.11 — 22 dic 2026 (títulos de Shorts)
- **Dos Shorts con la misma persona hablando tenían el mismo título** («Mint · NTE #1» dos veces).
  Ahora se numeran como los enemigos y las misiones: «Mint (1)», «Mint (2)». Igual si dos Shorts
  son del mismo jefe.
- **Títulos de más de 100 caracteres** (un capítulo de nombre muy largo más el jefe o quien habla):
  YouTube los rechaza y «Subir todo» no subía nada. Ahora se acorta el nombre del capítulo con «…»
  y se deja su «#N» del final; el número de «NTE #1 3» tampoco se pierde. Lo mismo en el título del
  resumen y los montajes.
- Encontrado con 1.500 vídeos al azar (capítulos y Shorts de todo tipo). Tests nuevos.

## App 0.76.10 — 22 dic 2026 (6 Shorts al día)
- **Con 6 Shorts al día, 8 Shorts salían en un solo día** (el reparto redondea) y, a las 20:00 cada
  3 h, el primero caía a las 23:00 del día anterior: antes del primer día libre, y quizá antes
  que el vídeo completo. Ahora un día nunca lleva más de los que caben desde las 00:00 (7 con la
  hora de siempre): 8 Shorts = 4 + 4. Con 3 al día (lo normal) no cambia nada.
- Encontrado con una prueba de 3.000 planes al azar (fuente del vídeo completo, momento, Shorts al
  día, montajes): ningún otro problema. Lo único que coincide es un montaje a la misma hora que el
  último Short del día, que ya se decidió dejar así.
- El planificador del resumen, probado con 600 vídeos al azar (de 1 s a 1.000 s, sin capítulos,
  sin escenas…): ningún error y todos los trozos dentro del vídeo.

## App 0.76.9 — 22 dic 2026 (limpieza del subidor)
- `uploader.upload_all` partido en pasos (`_Run.upload`: subir, apuntar, miniatura, lista): era una
  función de 17 caminos. Sin cambios para ti; tests nuevos para los casos que no tenían (archivo
  que ya no existe, vídeo completo borrado antes de subir, subido pero sin poder apuntarlo).
- Revisado sin cambios: los capítulos escritos a mano se comprueban con las reglas de YouTube
  (00:00, al menos 3, ≥10 s, con título); arranque de la app ~0,8 s de importaciones.

## App 0.76.8 — 22 dic 2026 (subir sin internet)
- **Sin internet a mitad de «Subir todo»:** cada vídeo esperaba unos 3 minutos de reintentos antes de
  dar error y pasar al siguiente, que hacía lo mismo (media hora para 10 Shorts). Ahora, si YouTube
  no responde tras los reintentos, la subida se para con «Mira la conexión a internet»; al volver a
  pulsar «Subir todo» sigue desde lo que falte (lo subido está apuntado y no se repite).
- La miniatura de un Short no puede tumbar la subida: si no se puede crear su carpeta o el
  fotograma, se sube sin ella. Tests nuevos (fotograma vertical a 720×1280, red caída).

## App 0.76.7 — 22 dic 2026 (avisos en vez de trazas)
- Montajes y pines: si la carpeta de salida no se puede escribir (sin permiso, disco que se
  desconecta…), sale «ERROR: …» en una línea en vez de una traza de Python. Test nuevo.
- Revisado sin cambios: las cachés de nombres, muertes, partidas y zonas ya distinguen «leído y no
  había nada» de «sin leer»; un JSON roto se ignora y se vuelve a leer.

## Motor 3.32.2 — 22 dic 2026 (voz en silencio)
- **Una pista de voz en la que no dices nada se pasaba a texto cada vez.** Whisper devolvía 0
  palabras, se guardaba así, y al volver a leerlo «0 palabras» contaba como «no hecho»: cada «Crear
  todo» repetía minutos de Whisper. Ahora una transcripción vacía guardada vale (y un archivo roto o
  hecho con otro modelo se repite, como antes). Test nuevo.

## App 0.76.6 — 22 dic 2026 (pines)
- **Pines con el disco lleno:** antes de recortar se mira si caben, como los Shorts y los montajes,
  y sale un aviso claro en vez de un error de ffmpeg por clip.
- **Si no sale ningún pin, la app lo dice.** Antes terminaba «bien» con 0 Shorts aunque todos los
  clips hubieran fallado.
- El informe de pines se escribe de golpe (temporal + renombrar): la app nunca lee uno a medias.
- Tests nuevos con ffmpeg de verdad: recortar dos pines, informe, repetir sin volver a codificar,
  todos fallan y sin sitio en el disco.

## App 0.76.5 — 22 dic 2026 (guardar con el archivo abierto)
- **Guardar un archivo que otro proceso está leyendo en ese momento.** En Windows no se puede
  sustituir un archivo abierto: si la app leía el registro de subidas, los capítulos o el informe
  justo cuando el subidor o el editor de Shorts lo guardaban, fallaba con «acceso denegado» aunque un
  instante después funcionase. Ahora se reintenta durante medio segundo (registro, capítulos,
  borradores e informes de Shorts y de fails); si sigue ocupado, queda el archivo de antes entero.
- Tests nuevos: la miniatura del vídeo largo de verdad (ffmpeg + Qt, carpeta con acentos: 1280×720,
  menos de 2 MB, sin restos; un segundo fuera del vídeo da error sin dejar nada) y el reintento.

## Motor 3.32.1 + App 0.76.4 — 22 dic 2026 (montajes sin Shorts; errores de ffmpeg cortos)
- **Montajes el mismo día que el capítulo cuando no hay Shorts que subir** (p. ej. Apex, donde los
  Shorts normales no se suben): el primero salía a la vez que el vídeo completo. Ahora, igual que con
  Shorts, nunca el primer día: uno al día desde el siguiente.
- **Errores de ffmpeg legibles.** Un clip fallido escribía en el registro el comando entero y todo lo
  que decía ffmpeg (cientos de líneas); al abrir un vídeo roto, ese texto salía tal cual en la app.
  Ahora: «ffmpeg falló:» y sus últimas 8 líneas, que es donde está el porqué.
- Witcher 1 11 con el motor actual: los mismos 7 Shorts que con la 0.76.0 (5 peleas, 2 cinemáticas).

## Motor 3.32.0 + App 0.76.3 — 22 dic 2026 (miniatura de Apex; disco lleno)
- **Miniatura del vídeo largo de Apex 75 = el menú del lobby.** Sin Shorts normales (en Apex solo
  salen los de bajas y fails), se usaba la mitad del primero, que junta trozos de 0:20 a 1:33: caía
  entre partidas. Ahora un Short de trozos usa la mitad de su trozo del medio, y el de bajas va antes
  que el de fails y las escenas. Apex 75: 53:28, en pleno anillo con el arma en la mano.
- **Disco lleno.** Antes de hacer los Shorts (y cada montaje) se mira si caben: ~2 MB por segundo de
  vídeo + 1 GB. Si no, un aviso claro («quedan 0,8 GB y hacen falta unos 1,6 GB…») en vez de un
  error de ffmpeg por cada clip, y el motor acaba con error (la app lo dice: «No se terminaron los
  Shorts»). Si todos los vídeos fallan, el `informe_shorts.csv` de antes ya no se borra (la app
  perdía la lista de Shorts que sí estaban hechos).
- Resúmenes rehechos con el motor actual y vistos fotograma a fotograma: GTA 3 9 (7:50, 48 trozos,
  164 s de montaje) bien, persecuciones y misiones superadas/fallidas en orden; NTE 1 (10:28, 93
  trozos, 246 s) con ~20 s de menús de personaje hacia 1:06, que en la app quita la búsqueda de
  menús (en la prueba no se lanzó). Tiempos de «Crear todo» con el análisis hecho: Shorts ~60 s,
  resumen 2,5-4 min; el análisis de un vídeo nuevo (11-14 min) sigue siendo lo más lento y está al
  límite del PC (CPU y GPU al 100 %).
- Comprobado con la búsqueda de menús de la app (ya guardada): en el resumen de NTE 1 desaparecen
  los menús de personaje de 1:04-1:08 (la búsqueda marca 3858-4106 como menú). Tests nuevos: volver a
  lanzar «Crear todo» tras pararlo (y que el aviso tardío del proceso parado no cuente) y el editor
  de Shorts de verdad con ffmpeg (corta, guarda el original una sola vez, rechaza un tramo fuera del vídeo).
- Docs: `05-como-iterar.md` explica `tools/comparar_juegos.py`; `09-calibrar-por-juego.md`, lo visto en GTA 3.
- Probado también: vídeo de 8 y de 25 s, ruta con acentos y espacios («prueba ñá/vídeo corto.mkv»),
  vídeo con 1 y con 3 pistas de audio: terminan bien, sin Shorts y sin errores.

## App 0.76.2 — 22 dic 2026 (limpieza)
- La tabla editable de Capítulos y de Publicar se monta en un solo sitio (`widgets/common.editable_table`):
  era el mismo código copiado en las dos pantallas. Sin cambios para ti.
- Revisado fotograma a fotograma con el motor 3.31.1: los 10 Shorts de GTA 3 9 (persecuciones,
  choques, el tiroteo del muelle; ninguno empieza ni acaba en menú o negro) y los montajes de bajas y
  fails de Apex 75 (todo acción; los fails, con su pantalla de eliminado). Rehacer los 10 Shorts de un
  vídeo con el análisis guardado: unos 60 s.

## Motor 3.31.1 — 22 dic 2026 (un Short no empieza en negro)
- Revisando fotograma a fotograma: el diálogo de NTE 1 en 1:18:41 empezaba con 1,3 s de negro (el
  fundido de entrada). La media del segundo no llegaba a «negro» y no se recortaba. Ahora, para
  los bordes de los Shorts de cinemática, diálogo y acción, también cuenta un segundo con medio
  segundo o más de negro (`blacks`, medido fotograma a fotograma). La nota del Short no cambia por
  el recorte. En los cuatro juegos solo cambia ese Short (1:18:44, 16 s).
- Descartado: quitar del resumen de Witcher 1 los destellos del inventario (1-4 s). Ninguna señal
  los separa de las cinemáticas: «HUD lleno dentro de una cinemática» los encuentra en Witcher,
  pero en NTE 1 marca 17 s de cinemáticas de verdad (escenas con mucho detalle).

## Motor 3.31.0 — 22 dic 2026 (buscar bajas, más rápido)
- Sin ráfagas de disparos no se buscan bajas en pantalla (`has_gunfire`: al menos 10 segundos
  con 3 golpes secos o más). GTA 3 9 no tiene ninguna y se ahorra la lectura (47 s); Apex 75
  tiene 613, NTE 1 344 y Witcher 1 174, así que en esos se busca como antes.
- La prueba de si el juego anuncia bajas mira primero los minutos con más disparos (antes, los
  más ruidosos) y lee 8 en vez de 12. Medido en el PC: NTE 1, 69 s (antes 75 s); Apex 75
  encuentra 5 avisos ya en esos 8 trozos (sus 12 más ruidosos tenían 2 de sus bajas).

## Motor 3.30.2 — 22 dic 2026 (una pelea suena a golpes; GTA 3 recupera su acción)
- Probado lo de la 3.30 en otros juegos (Rezi: «prueba»). NTE 1: igual (no hay peleas por el
  sonido). GTA 3 9: cambiaban LOS 7 Shorts de acción, a peor: las «peleas» eran el motor de la
  avioneta (1:06-1:12), la lluvia y los neumáticos, que suenan agudos. Se perdían la persecución
  con la policía (4:02, 4:47) y el tiroteo con el FBI en el muelle (45:10).
- Regla genérica: una pelea por el sonido tiene que tener golpes secos (`shots`) en al menos el
  10 % de sus segundos (`fight_hit_share`). Witcher 1 y Apex: 18-60 %; GTA 3: 0 %. Con eso, GTA 3
  vuelve a sus 8 Shorts de acción de antes; Witcher 1 sigue con sus 5 peleas y Apex y NTE, igual.
  También vale para el resumen (sus «peleas»). Cachés sin la señal: como antes.
- Golpes secos: leyendo el audio a trozos de 5 min, el principio de cada trozo se comparaba con 0 y
  podía contar un golpe falso. Ahora sigue desde la última muestra del trozo anterior.

## App 0.76.1 — 22 dic 2026 (repaso de la semana antes de subir a GitHub; pedido por Rezi)
- **«Crear todo» ya no se queda en «Resumen…» para siempre.** Si mientras se buscaban los carteles
  del resumen se elegía otro vídeo, la tanda de montajes quedaba abierta y nunca acababa. Ahora se
  cierra. «Parar» también la cierra si aún estaba buscando (antes solo paraba un montaje en marcha).
- **Apex y otros juegos por partidas:** ya no se lee el enemigo de cada Short de acción (minutos
  de lectura que luego se tiraban, porque ahí nunca se usa) y «Subir todo» no espera por ello.
- Limpieza: un título fijo de montaje que ya no se usaba; un test que fallaba sin PySide6 se salta;
  un import sobrante.
- Comprobado: 738 tests en verde con PySide6 y las librerías de Google (los de ventana incluidos) y
  la app arranca y abre un vídeo sin errores (Linux, sin pantalla).

## App 0.76.0 — 22 dic 2026 (el enemigo en el título)
- Los Shorts de acción se titulan con el enemigo que más se ve, leído de la pantalla: «Ghoul ·
  The Witcher #11» en vez de «The Witcher #11 6». Si se repite entre Shorts, se numera como las
  misiones («Fleder (1)»). También va en las etiquetas. Sin nombre fiable, el título de siempre.
- Regla genérica (`domain/enemies.py`): texto corto que se mueve con el enemigo y se repite. Fuera:
  HUD, avisos de combate («PARRY»), carteles del escenario (NTE) y apodos de otros jugadores.
- En vídeos por partidas (Apex) no se usa nunca: serían nombres de otras personas.
- Probado con fotogramas reales: Witcher 1, 5 de 5; Apex, GTA 3 y NTE, ningún nombre equivocado.

## App 0.75.0 — 22 dic 2026 («Crear todo» sin Shorts)
- Con 0 Shorts de jugadas, los montajes (resumen, fails, bajas) ya no se saltaban en silencio:
  se crean igual. La app decía «Hecho» sin haber creado nada (Apex 75 con 3.29: 0 Shorts).
- «Crear todo» dice «Hecho, sin Shorts de jugadas…» si solo hay montajes, y «No se ha creado
  nada: …» (sin tic) si tampoco hay montajes.
- Resumen en juegos de tiroteos: cada baja sale con 18 s de antes, como en un Short (sin el
  inventario o un menú de antes): sin Shorts de acción el resumen se quedaba en 4:49.

## Motor 3.30.1 — 22 dic 2026 (la pelea con el caballero)
- Rezi la quería en Shorts. Un tramo con 10 s que suenan a pelea vale aunque tenga ratos
  parados (en una pelea se espera y se esquiva). Witcher 1: 5 Shorts de acción, todos peleas
  (21:48, 26:27, 29:12, 36:37, 52:42); los otros tres se movieron a un rato con más pelea.

## Motor 3.30.0 — 22 dic 2026 (Witcher 1: Shorts de acción solo con peleas)
- Rezi: de 7 Shorts de acción de Witcher 1, cinco «no tienen sentido, no hay acción» (andar,
  la taberna, saquear). Los cinco no pillaban ni un segundo de pelea; los dos buenos, sí.
- Si el vídeo tiene peleas por el sonido (y no bajas anunciadas), un Short de acción tiene que
  pillar 10 s que suenen a pelea (sin las pausas que unen una pelea), o llevar 3 exclamaciones
  tuyas. Una pelea, un Short; una pelea sin Short entra aunque puntúe bajo.
- Witcher 1 (`witcher1 11 v2`): 4 Shorts de acción, los 4 peleas (21:27, 26:47, 28:51, 36:37),
  más las 2 conversaciones. La pelea con el caballero (52:48) no sale: ninguna ventana de 27 s
  pasa la regla de «sin ratos parados».

## App 0.74.0 — 22 dic 2026 (Short de bajas)
- **Short de bajas** (`MontageKind.KILLS`, «bajas»): en un juego que anuncia tus bajas (3 o más),
  un Short vertical con todas seguidas, 3-6 s antes de cada una, hasta 1:30. Se crea solo con el
  resumen y el de fails, se apunta en `informe_fails.csv` (tipo «bajas») y su título propuesto es
  «Todas mis bajas · <serie>». Rezi (22 dic): «otro short podría hacer todas las bajas juntas».

## Motor 3.29.1 — 22 dic 2026
- La racha de un Short de acción baja a 2 bajas tuyas (Rezi: «2 kills seguidas o más mejor»).
  `apex 75` sigue con 0: las dos más juntas están a 32 s y no caben en un Short.

## Motor 3.29.0 — 22 dic 2026 (Shorts de acción solo con rachas)
- En un juego que anuncia tus bajas, un Short de acción necesita una racha: 3 bajas tuyas en el
  Short (`kills_short`, un equipo entero). Sin rachas no hay Shorts de acción; el resumen y el Short
  de fails siguen igual. Rezi (Apex 75): «si no es algo flipante no tiene sentido» y «los fails sí».
  `apex 75`: 0 Shorts (las bajas van sueltas, nunca 2 en el mismo Short).

## Motor 3.28.0 / App 0.73.0 — 22 dic 2026 (Apex: disparos, caídas y portales)
Rezi tras ver Apex 75: «confunde acción cuando entras en void», «salen los carteles de en qué
posición quedaste pero no cuando te noquearon», «quiero que el resumen sea cuando yo estoy disparando».
- **Disparos** (`analysis/audio.py: shots_per_second`, señal `shots`, opcional en la caché):
  golpes secos y fuertes del juego por segundo. Los tiroteos (`planning/fights.py: shootouts`) son
  ráfagas de ellos (`shot_second`, `shot_join`, `shot_peak`, `shot_total`).
- En un juego con bajas, el **resumen** solo lleva tiroteos (además de Shorts, bajas y fails); nada
  de relleno por cambio de imagen.
- En un juego con bajas, los **Shorts de acción** puntúan los segundos disparando en vez del cambio
  de imagen: un portal (el void) ya no cuenta como acción.
- **Perder una partida**: el fail acaba cuando caes (se va tu HUD), no en el cartel del puesto
  (`domain/deaths.py: fall_moments`), en el resumen y en el Short de fails.
- Sin voz y acabando en la tabla del puesto, el resumen de un juego por partidas no lleva
  «Despedida».

## Motor 3.27.0 / App 0.72.0 — 21 dic 2026 (Apex Legends: juegos por partidas)
- **Tus bajas** (`planning/kills.py`, `analysis/kill_reader.py`): se leen en pantalla los avisos
  «KNOCKED DOWN Fulano» / «ELIMINATED Fulano» (vocabulario de varios juegos, en inglés y
  español). Con 3 o más, cada Short de acción lleva al menos una, con lo de antes, y salen hasta
  llenar el máximo; en el resumen salen todas. Las de otro (mirando jugar, la repetición de cómo
  caes) no cuentan: ahí no se ve tu HUD. Primero se miran los 12 minutos más ruidosos: si el juego
  no las anuncia, no se sigue. Se guardan en `.cache/<vídeo>.bajas.json`.
- **Partidas** (`domain/matches.py`, `services/match_reader.py`): el cartel grande al salir de la
  sala abre una partida y el de resultado («PLACED #6», «Derrota») la cierra. Los capítulos son
  las partidas («Partida 3 · Trios · Storm Point · puesto 6») en vez de carteles de zona. Los
  capítulos tocados a mano no se cambian.
- Perder una partida es un fail (resumen y Short de fails), con 10 s de antes. En el Short, si hay
  pocos, cada uno dura hasta 9 s (antes, siempre 5).
- Jefes: en un vídeo con HUD, la barra tiene que verse con el HUD al menos la mitad del tiempo
  (`boss_min_hud`) y algún rato seguido de 15 s (`boss_min_run`). Apex daba 9 jefes falsos (menús, tablas, ver jugar a otro).
- Menús: una pelea con muchos avisos en pantalla ya no cuenta como menú si se ve el HUD.
- Audio: una pista aparte que solo suena en algún rato suelto no es tu voz (un vídeo abierto en el
  navegador). No se transcribe, y los Shorts y montajes llevan la pista del juego sola.
- Resumen en juegos con bajas: menos relleno (uno cada 3 min) y nada sin tu HUD. 700 tests.

## Motor 3.26.0 / App 0.71.0 — 20 dic 2026 (Witcher 1: todas las peleas y avisos en el resumen)
- Señal nueva `sharp` (`SIGNALS_VERSION` 12): parte de la energía del audio del juego por
  encima de 2,5 kHz, por segundo. Una pelea suena aguda (choques, golpes); andar, hablar o la
  música, grave. Witcher 1: peleas 3-5 veces lo normal del vídeo; andar o la taberna, 1-2.
- Peleas por el sonido (`planning/fights.py`): media de 9 s jugando (sin menús, cargas ni,
  si el vídeo tiene HUD, sin él) por encima de 3 × la mediana del propio vídeo, unidas a menos
  de 30 s y con al menos 15 s agudos. Witcher 1: las 4 peleas de verdad, ninguna falsa.
- Resumen por actos: cada pelea sale (la mejor jugada y una más por minuto de pelea) y cada
  aviso de misión sale unos 6 s (si cae junto a otro trozo, ese trozo se alarga); el aviso
  que abre un capítulo abre su acto.
- Negro = oscuro **y quieto** (o negro puro): las peleas en sitios oscuros (el hospital de
  Witcher, brillo 0,05) ya no se recortan; el Short de la emboscada se quedaba en 5 s.
- Avisos seguidos en el mismo sitio: se leen todas las cajas pequeñas, no solo las nuevas
  («New Quest: Suspect: Ramsmeat» tras «Quest Updated: The Crown Witness» parecía HUD fijo).
  También se buscan en conversaciones y escenas, solo las cajas pequeñas («Quest Completed»
  al acabar de hablar). Lecturas malas en plena pelea («ViziaConeal») se juntan con el aviso
  bien leído. Con avisos de misión, los «títulos» de escena no cuentan (un nombre flotante,
  «Cityguard», tapaba dos misiones). Caché de zonas v6.
- Al quitar negros al montar se queda el tramo con el momento importante (el golpe o el
  aviso), no siempre el más largo: un parpadeo negro de 0,4 s se comía un aviso.
- Witcher 1 (`witcher1 11 v2`): los 9 avisos del vídeo (antes 6) y las 4 peleas, todos en el
  resumen (7:23). Los capítulos del resumen llevan emojis (commit 56a2bc1). 667 tests.

## App 0.70.0 — 20 dic 2026 (Witcher 1: capítulos por misión)
- Avisos de misión: una línea «Cabecera: Nombre» («Quest Updated: The Crown Witness») cuya
  cabecera tiene algún nombre que vuelve a salir (la misión avanza). Cada aviso de otra misión
  abre un capítulo «❗ Nombre». No cuentan los catálogos (diario: casi todos los nombres
  empiezan igual, «Characters - …») ni los subtítulos. Erratas del lector juntadas.
- Nombres de la pantalla de carga: texto corto con forma de lugar en una pantalla sin HUD que
  se queda quieta («Dike», «Hairy Bear Inn»). Si los hay, los carteles sueltos (nombres de
  enemigos y objetos, «Thug», «Parcel Trunk») ya no se usan como zonas.
- Se leen de paso al buscar los carteles de zona: las cajas de texto pequeñas nuevas (solo el
  recorte). Witcher 1: 6 avisos, 5 capítulos de misión. Caché de zonas v4 (se vuelve a leer una vez).
  643 tests.

## App 0.69.0 — 20 dic 2026 (títulos con «·» y del vídeo en YouTube)
- Los títulos de los Shorts y del resumen salen de la serie y el número del vídeo completo en
  YouTube («Grand Theft Aero · GTA III #9» → «Resumen · GTA III #9»). En GTA 3 salió
  «Resumen | gta3 9», el nombre del archivo.
- Separador «·» en vez de «|» en todos los títulos («Mint · NTE #2»), como los pone Rezi.

## App 0.68.0 — 20 dic 2026 (ventana pequeña, icono, .exe y arranque rápido)
- La ventana se puede hacer pequeña (mínimo 460 × 380; antes ~1490 × 860 por Configuración):
  cada pantalla hace scroll si no cabe y la tarjeta de inicio se estrecha.
- Icono propio «del horizontal al vertical» (un Short naranja que sale de una partida horizontal, sobre violeta; Rezi lo eligió entre 9 propuestas) en la ventana, la barra de tareas
  y el .exe; la app pasa a llamarse «Gameplay Studio» en la ventana. El .exe es
  `dist\GameplayStudio\GameplayStudio.exe`; `tools/acceso_directo.py` crea el acceso directo.
- Arranque de ~2,5 s a ~1,4 s: las librerías de Google y el OCR se cargan al primer uso, no al
  abrir. 634 tests.

## Motor 3.25.0 / App 0.67.0 — 20 dic 2026 (primera grabación de The Witcher 1)
- En la penumbra la imagen cambia menos aunque pase lo mismo: el cambio de imagen se mide como
  si tuviera brillo 0,2 (`lit_change`, `dark_reference`). Un segundo oscuro que se mueve ya no
  es «pantalla muerta» (solo el negro puro, < 0,025). Witcher 1 de noche: las peleas (brillo
  0,05) no salían como acción; ahora sale la emboscada de 36:37. GTA 3 y NTE: los mismos
  tramos de acción.
- Una «barra de jefe» en una pantalla quieta (> 50 % de los segundos sin cambio) no es un
  combate: en Witcher salían dos «jefes» de 4 s (el mapa y la lista de partidas). NTE: ≤ 23 %.
  631 tests.

## App 0.66.0 — 20 dic 2026
- Títulos de Shorts: el nombre de la misión solo se usa si parece un título de misión (dos
  palabras o más, no todo en mayúsculas, sin paréntesis). En NTE salían «Grandiosa (1)»,
  «TAYGEDO» o «UITOP» (textos sueltos leídos al empezar una escena). 628 tests.

## App 0.65.0 — 20 dic 2026
- El título del resumen lleva el número del capítulo aunque el título del capítulo no lo tenga
  (es el primero): «Resumen | Neverness To Everness #1», como lo puso él. Rezi: «¿no le
  falta #1?». 627 tests.

## App 0.64.0 — 20 dic 2026
- Publicar: el resumen (y cualquier montaje) nunca sale el primer día de los Shorts, que es
  cuando sale el capítulo. En NTE salió a la vez, el 24 a las 20:00, porque solo quedaba 1 Short
  por subir; ahora iría al día siguiente. 626 tests.

## App 0.63.0 — 20 dic 2026
- Corregido: en NTE solo se subió 1 de 10 Shorts. Se habían borrado en YouTube Studio los
  vídeos viejos y los Shorts rehechos salieron idénticos (mismo nombre y tamaño), así que el
  registro de subidas los daba por subidos. Ahora Publicar pregunta al canal si lo que el
  registro da por subido sigue ahí; lo borrado se olvida y se vuelve a subir. 626 tests.

## App 0.62.0 — 20 dic 2026
- El resumen acaba con tu despedida (Rezi: «lo único que falta son los últimos 10 s»): desde el
  principio de la frase en la que te despides («pues gente, vamos a dejar aquí el episodio y nos
  vemos en el siguiente», de la transcripción) hasta el final, sin el negro; entre 8 y 30 s. Sin
  transcripción o sin despedida reconocible, los últimos 10 s. GTA 3: 8:14; NTE: 9:59. 624 tests.

## App 0.61.0 — 19 dic 2026
- Más rápido la primera vez: la búsqueda de carteles y menús (10-15 min) empieza en cuanto
  arranca la generación de Shorts, a la vez que el motor; al terminar los Shorts, el resumen
  ya no tiene que esperarla entera. Si aún no ha acabado, espera a esa misma búsqueda (no se
  lanza otra). 621 tests.

## App 0.60.0 — 19 dic 2026
- Resumen sin capítulos: un fallo ya no sale como capítulo de YouTube propio («01:57 Intento
  fallido»): va con el trozo de antes. Probado de punta a punta con la app (sin pantalla): tras
  los Shorts salen solos el resumen por actos y el Short de fails (GTA 3, 200 s).
- Publicar: el Short de fails va el último (es un extra; primero los mejores momentos).
- Corregido: la miniatura de un Short hecho de trozos (los de jefe, el de fails) se pedía en un
  segundo fuera del propio Short (fin − inicio en el vídeo original); ahora, la mitad de lo que
  dura de verdad. Y el aviso de «dos Shorts enseñan lo mismo» miraba de inicio a fin: el de
  fails (de 3:01 a 78:03) habría salido repetido con todos.
- Editor de Shorts: el de fails se vuelve a cortar siempre con fondo desenfocado (con recorte
  se perdía el cartel).
- La miniatura del Short de fails es el cartel («Wasted», «Mission failed») del fallo del medio. 619 tests.

## App 0.59.0 — 19 dic 2026
- El resumen se salta los menús (logros, equipo, atuendo…): en la misma búsqueda de carteles
  se cuentan las cajas de texto de cada fotograma, y uno con 12 o más es un menú (el HUD de
  juego tiene unas 5) durante al menos 2 s (uno suelto suele ser un cartel de la calle). En
  NTE se colaban «Logros» y «Atuendo» como si fueran juego. La caché guarda el texto de cada
  segundo (versión 5): la regla de menús se puede ajustar sin volver a buscar. 614 tests.

## App 0.58.0 — 19 dic 2026
- Short de muertes (Rezi: «sí»): tras el resumen la app hace sola un Short VERTICAL con fondo
  desenfocado con todas tus muertes y fallos seguidos (5 s cada una: el golpe y el cartel;
  si no caben en un minuto, repartidas por todo el vídeo; se corta antes de la pantalla de
  carga). Necesita al menos 5 (con 3 salía uno de 15 s). Se apunta en `informe_fails.csv`: sale en Publicar como
  «Todos mis fails | Serie #N». Rezi: «sin plantar muerte por ningún sitio» en YouTube: el
  archivo es `*_montaje_fails.mp4` y en los capítulos del resumen pone «Intento fallido».
- Corregido: un Short hecho de trozos (como el de muertes, de 3:00 a 78:00) ya no tapa todo lo
  de en medio para los montajes de Peleas e Historia: solo cuentan sus trozos. 610 tests.

## App 0.57.0 — 19 dic 2026
- Pines: la línea de tiempo marca también las muertes y fallos ya buscados (carteles), no solo
  las muertes contra jefes: se salta a ellas para poner un pin. 599 tests.

## App 0.56.0 — 19 dic 2026 (muertes y fallos dentro de su acto)
- Rezi: «los muertes o fallos se deberían poner en el acto, tipo cinemática, intento, fallo,
  intento, fallo…». Ya no hay tramo «Muertes» al final: cada muerte o fallo va en su sitio,
  dentro de su acto y con su nombre; sustituye al relleno que pise, y si ya sale en un Short o
  en una escena no se repite.
- También se buscan los carteles de fallar sin morir («Mission failed», «Misión fallida»…).
  «Wasted» y luego «Mission failed» cuentan una vez. La caché de muertes pasa a v3.
- gta3 9: 16 (13 muertes y 3 fallos sin morir); resumen de 8:07 con 60 trozos. 598 tests.

## App 0.55.0 — 19 dic 2026 (probado con NTE)
- Los Shorts de jefe también entran enteros en el resumen (por tramos, si el Short junta
  varios). En NTE 1 cada jefe salía con un solo corte de 6 s y el 3.º no salía. Si un corte del
  combate ya está en el Short, no se repite.
- Muertes contra jefes sin cartel (la barra se va y la pantalla se pone en negro; ya se medía
  para los capítulos): se suman a las del cartel con `all_deaths`. NTE 1: 0 carteles y 3
  muertes en el 4.º jefe.
- NTE 1: resumen de 10:09 con los 4 jefes como capítulos. gta3 9: igual que en 0.54. 597 tests.

## Motor 3.24.1 — 19 dic 2026 (arreglo)
- NTE 1: con pista de voz pero sin pista de juego reconocida, la línea «Audio: …» del registro
  hacía `None + 1` y el vídeo entero fallaba tras 17 min de análisis (0 Shorts). Ahora la
  escribe `audio_summary`, con test.
- En el mismo vídeo, el análisis anterior decía «voz» y este «juego» para la misma pista. Si a
  un trozo le faltaba una pista, todo lo de detrás se corría de sitio: ahora `merge_tracks`
  rellena esa pista con silencio en su trozo y lo avisa en el registro.

## App 0.54.0 — 19 dic 2026 (muertes más rápidas y completas; relleno con tus reacciones)
- Muertes: en vez de leer el fotograma entero (0,6 s), se lee solo el recorte de cada texto
  grande nuevo, sin detector (10 ms; `TextRecognizer.read_boxes`). Umbral de alto 0,07.
  Dos ffmpeg sacando fotogramas a la vez y sin filtro de bloques al decodificar. gta3 9:
  9 min (antes 13,5) y 13 muertes (antes 8; las 5 nuevas comprobadas: se escapaban porque al
  leer la imagen entera el «Wasted» salía mezclado o no salía). La caché pasa a v2.
- Montajes: tus exclamaciones («ostras», «vaya», «casi»…) suman 6 dB a los 3 s anteriores
  (`with_reactions`): el relleno del resumen pasa de tramos de conducir a momentos comentados.
- gta3 9: resumen de 8:00 (59 trozos, 13 muertes al final). 591 tests.

## App 0.53.0 — 19 dic 2026 (el resumen según Rezi)
- Rezi: «el resumen es un conjunto de mejores momentos (los Shorts realmente) ordenados
  cronológicamente, rellenados con más momentos». Los Shorts de acción y los pines entran
  enteros (hasta 30 s) en su sitio; el resto del acto se rellena con momentos de 5-7 s. Un acto
  sin Shorts se rellena igual.
- Un momento que sale en «Muertes» no se repite antes (los Shorts y las escenas, sí).
- Arreglado: con cortes cortos, los capítulos de YouTube del montaje pegaban cada acto al
  anterior (faltaban «Grand Theft Aero» y «Muertes»). Ahora se juntan primero los trozos del
  mismo nombre y luego los tramos de menos de 10 s.
- gta3 9: 7:26, 6 capítulos (Presentación, 4 misiones, Muertes), 8 muertes.

## App 0.52.0 — 19 dic 2026 (los Shorts y las muertes en el resumen; pedido por Rezi)
- «Te has dejado los mejores momentos que están en Shorts»: lo mejor de cada Short de acción
  y de cada pin (su jugada más fuerte, 5-7 s) entra en el resumen en su minuto, dentro de su
  acto, y cuenta como uno de los momentos del acto.
- «Que encuentre todos los sitios que mueres»: nuevo `domain/deaths.py` y
  `services/death_reader.py`. Se busca en todo el vídeo (un fotograma por segundo) el cartel
  de muerte del juego («Wasted», «You died», «Has muerto», «Game over»…, aproximado: «Wasced!»
  cuenta). Solo se lee un fotograma cuando aparece un texto grande nuevo. Se hace una vez por
  vídeo, en segundo plano, antes del resumen automático, y se guarda en `capitulos/muertes.json`.
- El resumen acaba con el tramo «Muertes»: todas, en orden, 6 s antes del cartel y el cartel.

## App 0.51.0 — 19 dic 2026 (resumen con guion; pedido por Rezi)
- Rezi: el resumen era «confuso» (103 cortes de 2-3 s que saltaban de sitio) y pedía un guion:
  presentación, cinemática de la misión (~7 s), sus mejores momentos, la siguiente misión…
- Con capítulos, el resumen va por actos (`scripted_summary`): cada capítulo (misión, zona o
  jefe) y cada cinemática es un acto, contado entero y en orden: la escena que lo abre (7 s,
  acabando en una pausa de la voz), los jefes que caen en él y sus mejores momentos (uno por
  cada 75 s, hasta 10, de 5 a 7 s). Delante, la presentación (los primeros 8 s con imagen).
- Cada trozo lleva el nombre de su acto: en YouTube, un capítulo por misión.
- Sin capítulos, el resumen de antes. gta3 9: 4:30 con 48 trozos (antes 7:46 con 103). 583 tests.

## Motor 3.24.0 — 19 dic 2026 (relleno solo si aporta; pedido por Rezi)
- Rezi, sobre `shorts_salida/gta3 9`: accion03 (24:08, esperar a que te atropellen), accion04
  (24:48) y accion08 (1:22:03, un choque suelto) «no aportan nada». Eran los tres Shorts de
  acción con menos puntuación (1,16-1,20 frente a 1,31-1,76), metidos para llenar hasta 10.
- Un Short de relleno (más allá de los `-n` de acción) ahora tiene que destacar: al menos el
  70 % de la puntuación del mejor tramo, o 2 exclamaciones tuyas dentro (`extra_min_share`).
  Mejor 8 buenos que 10 con relleno.
- Exclamaciones: Whisper a veces estira una palabra hasta la siguiente y se come la pausa
  (en esta transcripción «backflip» iba de 1616,1 a 1619,2 s, pegado a «perfecto me vale por
  eso…»), y el backflip dejaba de salir. Ahora una palabra dura como mucho lo que se tarda en
  decirla (0,25 s + 0,07 s por letra) al buscar pausas.
- Con el análisis de Rezi: 8 Shorts (2 cine + 6 acción), vuelve el backflip y salen los tres
  flojos. 579 tests.

## App 0.50.0 — 19 dic 2026 (cada vídeo en su carpeta; pedido por Rezi)
- La carpeta de salida elegida es ahora la «base»: los Shorts, montajes, miniatura, análisis
  y pines de cada vídeo van a `<base>/<nombre del vídeo>` (p. ej. `shorts_salida/gta3 9`).
  La base elegida se recuerda para la próxima vez.
- Sin anidar: si eliges ya la carpeta del vídeo, se usa tal cual. Un vídeo con salida de antes
  suelta en la base (análisis o informe) y sin carpeta propia sigue usándola. En lote (una
  carpeta de vídeos) todo va a la base, como antes.
- El análisis guardado también se busca en la propia base (salidas de antes), además de en las
  carpetas hermanas. 576 tests.

## App 0.49.1 — 19 dic 2026 (tercera tanda con GTA 3, de principio a fin)
- Publicar avisa (sin bloquear) cuando dos Shorts enseñan el mismo momento (comparten la mitad
  del más corto): en gta3 9 un pin en el backflip repetía su Short de acción.
- Probado sin subir nada: generar desde cero con las preferencias de la app (9:17, los mismos 10
  Shorts), resumen automático, 2 pines con subtítulos, plan de Publicar (12 Shorts en 4 días),
  cortar a medias y volver a generar (limpia los `.parcial`). 575 tests.

## App 0.49.0 — 19 dic 2026 (miniatura y títulos sin jefes; pedido por Rezi)
- Miniatura del vídeo largo sin jefes: el Short de acción que más destaca (antes, una
  cinemática), y de ±4 s a su alrededor el fotograma más nítido (varianza del laplaciano): en
  gta3 9 salía una cinemática movida con subtítulos; ahora un choque con la policía, nítido.
- Títulos de Shorts propuestos: los que no son de jefe ni tienen quién habla llevan la misión
  en la que caen («Plaster Blaster | GTA 3 #9»); varios en la misma, numerados («(1)», «(2)»).
- El informe trae la puntuación de cada Short a la app (`ShortCandidate.score`). 574 tests.

## Motor 3.23.2 + App 0.48.2 — 19 dic 2026 (segunda tanda de pruebas con GTA 3)
- Editor de Shorts y Pines: al volver a cortar un Short se perdían tus subtítulos. Ahora usan
  lo que el motor ya pasó a texto en esa salida (`--subtitulos`, sin volver a transcribir).
- Montajes: menos de 30 s no es un vídeo (la historia de gta3 9 fuera de los Shorts eran 11 s).
  «Crear los tres» se lo salta y lo dice; a mano se avisa y se puede crear igualmente.
- Títulos de misión: la ortografía se vota palabra a palabra entre lecturas («Grand Gheft
  Aero» → «Grand Theft Aero»), quitando letras sueltas y comillas o guiones del borde.
- Probado sin subir nada: resumen 7:46 (103 trozos), peleas 2:04, títulos de Shorts, capítulos
  para YouTube sin problemas, miniatura del vídeo largo. 571 tests.

## Motor 3.23.1 + App 0.48.1 — 19 dic 2026 (tus palabras, sacadas de tu comentario; pedido por Rezi)
- Analizado todo el comentario de gta3 9 (659 frases): qué dices justo cuando pasa algo (ruido
  del juego alto o que sube de golpe, o tu voz sube). De media, el 55 % de lo que dices cae
  cerca de algo; se quedan las palabras con ≥ 67 %: ostras (88 %), vaya (73 %), dios, madre mía,
  hostia, what the fuck, mierda, cuidado, corre, locura, qué ha pasado, qué susto, pero qué,
  ni de coña, no pasa nada, aguanto, dale caña, flipas, casi (+ backflip). Fuera «increíble»
  (40 %), «joder» (33 %) y «perfecto» (53 %, muletilla).
- Títulos de misión: el principio de cada cinemática se mira cada 0,25 s (antes 0,5): «Grand
  Theft Aero» solo se leía en un fotograma y a veces se perdía.
- Probado con GTA 3 (sin subir nada): 10 Shorts (2 cine + 8 acción), 4/4 misiones, 3 al día =
  4 + 3 + 3 (11:00-20:00), 79 tests de Publicar y subidas seguras en verde.

## Motor 3.23.0 + App 0.48.0 — 18 dic 2026 (tus exclamaciones; pedido por Rezi)
- Rezi: el backflip con el coche (gta3 9, 26:51) «estaba guapísimo» y no salía: casi sin ruido
  y «backflip» dicho tranquilo.
- **Exclamaciones** (`speech/exclamations.py`): tus palabras de reacción dichas sueltas (en una
  frase de hasta 3 palabras: «¡ostras!», «vaya hombre») suman al tramo (`weight_words` 0,6; entero
  con 2). Dichas dentro de un comentario largo no cuentan. Sin tildes ni mayúsculas.
- **Vídeo comentado = se llena el máximo:** tras los `action_clips` mejores, más acción hasta
  llenar el máximo de Shorts (`fill_when_commented`; Rezi: «si salen 8 me faltan 2»). Primero
  se probó «hasta 3 con exclamación» y se caía el lanzacohetes (4:00).
- Lista editable: app «Tus exclamaciones» (por comas), motor `--palabras-reaccion`. De serie:
  backflip, ostras, vaya, hostia, what the fuck, madre de dios, madre mía, increíble, flipas,
  joder, qué locura, por dios. La voz se pasa a texto también sin subtítulos si hay lista.
- GTA 3: 10 Shorts (2 cine + 8 acción); el backflip sale solo (0:26:37) y vuelve el 4:00.
- Tests: 558 → 562.

## Motor 3.22.0 + App 0.47.0 — 18 dic 2026 (vídeos comentados; pedido por Rezi)
- **Pistas de audio:** se mide cada pista (OBS: mezcla, juego, micro) y se decide sola qué es
  cada una (`analysis/audio.audio_roles`): la que suena casi siempre es el juego, la que suena a
  ratos es la voz; un micro apagado (NTE) no cuenta. Los momentos (acción, resumen, sugerencias)
  se miden **con el sonido del juego, sin tu voz**. Señales nuevas `voice_db` y `voice_track`
  (`SIGNALS_VERSION` 11: hay que volver a analizar).
- **Tus reacciones suman en la acción** (`weight_reaction`): segundos en que la voz sube 6 dB
  sobre cómo hablas ese rato (gritos, sorpresas; hablar alto todo el rato no cuenta).
- **Sin cortar frases:** los bordes de un Short de acción se mueven hasta 3 s a un silencio de
  la voz.
- **Subtítulos con tu voz** (motor `--subtitulos`, app «Tu voz», activada): la pista del micro
  se pasa a texto con Whisper (`faster-whisper`, modelo large-v3-turbo, en la tarjeta; gta3 9:
  1 h 33 min en 1 min 40 s) y se guarda en `.cache/<vídeo>.voz.json`. Trozos de hasta 4
  palabras, en mayúsculas, debajo del vídeo. Fuente incluida en `shorts/rendering/fonts`.
  Sin pista de micro o sin `faster-whisper`, los Shorts salen igual, sin subtítulos.
- GTA 3: los Shorts de acción cambian a momentos con reacción (0:04:00 el lanzacohetes, 0:45:10,
  0:52:45); el resumen ya no mete el mapa de pausa.
- Tests: 542 → 558.

## Motor 3.21.0 + App 0.46.0 — 18 dic 2026 (primera grabación de GTA 3, `gta3 9`; pedido por Rezi)
- **Cinemáticas sin bandas ni cortes («el HUD desaparece»).** Señal nueva `hud` (de
  `FixedEdgesAnalyzer`, `SIGNALS_VERSION` 10): parte de la pantalla con el HUD del juego (lo fijo
  35-90 % del vídeo). Si un vídeo tiene HUD casi siempre (mediana ≥ 0,6) y desaparece ≥ 15 s con
  imagen que se mueve, es cinemática. No cuenta: menú quieto, modo foto (barra de botones en la
  esquina) ni bordes negros. GTA 3: de 0 a 5 cinemáticas, todas de misión. NTE (HUD 0,52): la
  regla no actúa, mismos 10 Shorts.
- **Capítulo del nombre del archivo:** un número pegado a letras es parte del juego («gta3 9» es
  el 9, no el 3).
- **Opción «Escenas»** (app; motor `--modo-escenas`): cinemáticas y diálogos con fondo
  desenfocado (imagen entera, por defecto) aunque la acción vaya recortada; el recorte cortaba
  personajes y subtítulos.
- **Capítulos:** una cinemática con un trozo de diálogo dentro ya no se rompe en pedazos que
  acababan absorbidos por «Explorando».
- **Títulos de misión:** si la cinemática es corta (< 30 s) y no llega a capítulo, el título crea
  el suyo donde empieza. Títulos entre comillas («'grand theFt aeRo'»): pueden empezar en
  minúscula, se quitan las comillas y se ponen en mayúscula. El principio de cada cinemática se
  lee cada 0,5 s decodificando (el título animado se lee bien 1-2 s) y gana el texto más leído
  (no un subtítulo o un trozo de HUD). GTA 3: 4 de 4 misiones con su nombre.
- Test de `RealVideoTest` arreglado (ffmpeg `drawtext` sin fontconfig se colgaba en este PC).
- Tests: 540 → 542.

## App 0.45.1 — 17 dic 2026 (repaso: subidas más seguras y datos que no se pierden; pedido por Rezi)
- **Nunca dos veces lo mismo en YouTube:**
  - Si la carpeta de salida se mueve o se renombra, lo ya subido se sigue reconociendo (mismo
    nombre de archivo y mismo tamaño exacto). Antes se habría subido otra vez todo.
  - Si el registro de subidas está roto, no se sube nada y se explica (antes contaba como vacío:
    se habría subido todo otra vez y se habría escrito encima del registro).
  - Si un vídeo se sube pero no se puede apuntar en el registro (disco lleno…), se para y se
    enseña su enlace, en vez de seguir.
- **Si falla el vídeo completo, se para la subida.** Antes los Shorts seguían y salían sin la línea
  «Vídeo completo: …» (para siempre) y quizá antes que él. El mismo botón lo reintenta todo.
- **Calendario con la app abierta varios días:** el primer día libre leído del canal nunca cae
  antes de mañana (antes podía proponer horas ya pasadas y «Subir todo» decía «la fecha ya ha pasado»).
- **Escritura atómica** (temporal + renombrar, `services/atomic_file.py`) de preferencias,
  capítulos (también los escritos a mano), pines, borradores de Publicar, cachés de OCR y
  registro de subidas: un cierre o un corte de luz a mitad ya no deja el archivo vacío o roto.
- Cachés de OCR (`JsonCache`) seguras entre tareas de fondo a la vez (cerrojo).
- Publicar lee el registro de subidas una vez por cambio del archivo, no una vez por Short y tecla.
- 10 tests nuevos (`tests/test_upload_safety.py`).

## App 0.45.0 — 17 dic 2026 (títulos de misión; zonas que cambian demasiado; pedido por Rezi)
- Rezi: «en GTA todo el rato estás cambiando de ubicación… mejor el nombre de la misión, que
  en GTA 3 sale al empezar la cinemática». Reglas genéricas (nada de «modo GTA»):
  - **Título al empezar una cinemática** (5 s antes – 20 s después de su inicio) = título de
    misión: la cinemática toma ese nombre y se junta con los capítulos de serie que la siguen
    (explorar, conversación, cinemática) hasta el siguiente título, jefe o capítulo escrito a
    mano. Un capítulo por misión.
  - **Zonas que cambian demasiado** (más de 12 carteles por hora de explorar, mínimo 5) se
    ignoran: conducir por la ciudad no llena los capítulos de barrios.
- El lector mira también los primeros segundos de cada cinemática. Caché de zonas v2 (se vuelve
  a leer una vez).

## App 0.44.0 — 17 dic 2026 (varios Shorts al día; pedido por Rezi)
- Rezi: «uno al día es demasiado: 4 capítulos con 10 Shorts son 40 días». Configuración ›
  Publicar › Calendario tiene **«Shorts al día»** (1-6, 3 por defecto). Es del canal, no de un
  vídeo: se recuerda en las preferencias (`publicar.shorts_al_dia`).
- Horas: el último del día a las 20:00 y los demás cada 3 h antes (3 al día: 14:00, 17:00,
  20:00). Lo que no llena un día se reparte en vez de dejar un día con 1: tantos días como
  Shorts / por día redondeado, y el de más al principio (10 a 3 = 4 + 3 + 3; 11 a 3 =
  3 + 3 + 3 + 2). `domain/publishing.py`: `Schedule.per_day`, `day_loads`, `short_slots`.
- El vídeo completo («el mismo día») sale a la hora del primer Short; «el día antes», a las 20:00.
  Con el vídeo ya en YouTube y fecha (p. ej. estreno a las 20:00), ese día solo se usan las
  horas de después; el resto sigue al día siguiente.
- Los montajes siguen repartidos entre los días de los Shorts, a las 20:00.
- El resumen de «Subir todo» dice cuántos salen cada día: «10 Shorts en 3 días (4 + 3 + 3)…».
- 11 tests nuevos (`tests/test_shorts_per_day.py`); 512 en total.

## App 0.43.0 — 17 dic 2026 (nombre de la zona en los capítulos; pedido por Rezi)
- Los capítulos «Explorando» toman el nombre del cartel que muchos juegos sacan al entrar en
  una zona nueva («Necrópolis de Limgrave» en el centro, «Portland Harbor» abajo a la derecha
  en GTA). Se lee después de los nombres de jefe, en segundo plano, una vez por vídeo; el
  botón de leer nombres lo repite. Lo escrito a mano no se toca.
- Cómo (`domain/zone_names.py`, `services/zone_name_reader.py`): fotogramas clave de los tramos
  de explorar (sin decodificar el resto; si están a más de 2,5 s, uno cada 1,5 s decodificando),
  detector de texto rápido a 640 px (`TextRecognizer.locate`) y OCR solo si hay una caja de texto
  grande NUEVA (`BoxMemory`: lo que no se mueve en varios fotogramas es HUD). Vale el texto de
  1-5 palabras, con mayúscula y sin punto final, fuera de un par nombre + frase de subtítulo.
  Lo que sale en demasiados fotogramas es HUD; lo que va seguido de pantalla negra es un
  «Has muerto».
- Capítulos: un cartel al poco de empezar da nombre al capítulo; a mitad, lo parte (los dos
  trozos ≥ 30 s); sin cartel, se sigue en la última zona vista (vuelves de un jefe o una
  cinemática al mismo sitio).
- Caché en `%APPDATA%\ShortsGenerator\capitulos\zonas_leidas.json`.
- Nuevo documento `09-calibrar-por-juego.md`: qué revisar con la primera grabación de un juego.
- Límite conocido: en GTA el nombre del coche sale en el mismo sitio que el del barrio (plan:
  comprobarlo en la wiki del juego).

## Motor 3.20.0 + App 0.42.0 — 16 dic 2026 (otras cinco rondas de rendimiento; Rezi: «sin perder calidad»)
Medido en su PC con `nte 1`:
| Paso | 0.40 | 0.41 | Ahora |
|---|---|---|---|
| Analizar el vídeo entero | 20,3 min | 10,9 min | ~11 min (el disco, la CPU y la tarjeta ya van al límite) |
| Shorts (`--mejores 10`) | 67 s | 62 s | 59,5 s |
| Resumen (71 trozos, 4:48) | 234 s | 195 s | 131,6 s |
- **Negros apuntados en el análisis**: la misma miniatura a 30 fps que busca los cortes de plano
  apunta también las pantallas negras de todo el vídeo (`analysis/black_frames.py`, señal
  `blacks`). El resumen ya no relee cada trozo para quitarlas (45 s → 0). Comprobado en los 71
  trozos: los mismos recortes (±2 fotogramas a 60 fps). Los análisis guardados de antes siguen
  valiendo; con ellos se buscan como antes.
- **La tarjeta decodifica 2 de cada 3** clips o trozos (`gpu_decode_slots` = 2).
- **Transiciones del montaje**: de 3 en 3 por ffmpeg y en segundo plano mientras aún se hacen
  los trozos (`rendering/pair_scheduler.py`): 18 → 2 s. Fotograma a fotograma idéntico.
- **Shorts largos primero**: al final ya no queda uno largo solo.
- **Color del montaje con tablas** (`rendering/color_luts.py`): mismos píxeles que `eq` +
  `blend`; en el ffmpeg del PC tarda lo mismo, en otros (6.1) un 36 % menos.
- Medido y descartado: escalar con `fast_bilinear`/`area` en el análisis (cambia las señales),
  más hilos de decodificación, 4 trabajos a la vez y 6 transiciones a la vez (nada).

## Motor 3.19.0 + App 0.41.0 — 16 dic 2026 (cinco rondas de rendimiento pedidas por Rezi)
Medido en su PC (RTX 3080, 16 hilos) con `nte 1` (2 h 26 min, 1440p60), misma calidad:
| Paso | Antes | Ahora |
|---|---|---|
| Analizar el vídeo entero | 20,3 min | 10,9 min |
| Shorts (`--mejores 10`, con caché) | 67 s | 63 s |
| Resumen (71 trozos, 4:49) | 234 s | 191 s |
- **Análisis con la CPU y la GPU a la vez**: el vídeo se parte en trozos de 5 min que se van
  repartiendo entre un ffmpeg en la CPU y otro que decodifica en la GPU (`h264_cuvid`, reducido
  a 720p en la propia tarjeta); los resultados se juntan en orden (`FrameAnalyzer.absorb`). Si
  la GPU falla en un trozo, lo rehace la CPU. Vídeos de menos de 5 min: como antes.
- **Sin filtro de desbloqueo al analizar** (`-skip_loop_filter all`): un 12 % menos de CPU con
  los mismos cortes de plano (diferencia de imagen media 0,4 de 255).
- La caché del análisis sigue valiendo: estas opciones no cambian el resultado.
- **Shorts**: uno de los clips a la vez decodifica en la GPU (`gpu_decode_slots`), el resto en la
  CPU, con la CPU de respaldo.
- **Resumen**: cada trozo se recorta, se le quitan los negros y se le ponen los efectos leyendo
  directamente del vídeo original (antes se recortaba primero a un archivo aparte). Los negros
  se buscan en pequeño (320x180) en la GPU, y las esquinas oscuras salen de una máscara que se
  hace una vez (`esquinas.png`) en vez de calcularse en cada fotograma. Si algo falla, se monta
  como antes.
- Probado y rechazado (cambiaba lo que se detecta): saltar fotogramas (`-skip_frame noref`) y
  reducir a 640x360 en la GPU. Dos ffmpeg a la vez en la CPU (o en la GPU) no ganan nada.

## App 0.40.0 — 16 dic 2026 (tres rondas más de repaso pedidas por Rezi)
- **Menos cuota de YouTube**: el calendario y la búsqueda del capítulo anterior leían cada uno
  los últimos vídeos del canal (~110 unidades cada vez, y la búsqueda se repetía al escribir el
  título). Ahora se leen una vez y valen 2 min (`GoogleYouTubeAccount`, `RECENT_TTL_S`); el
  calendario siempre se lee de nuevo.
- **Esperar al procesado de las miniaturas**: una consulta para todos los vídeos cada 20 s, no
  una por vídeo (`VideoUploader.processing_states`).
- **Montajes viejos en la salida**: un montaje más viejo que los Shorts (otra versión de la app,
  p. ej. el de peleas del 13 dic con cámara lenta) ya no se sube; Publicar y el plan de inicio
  dicen por qué y cómo rehacerlo.
- **Inicio**: si hay algo en marcha desde Configuración, los botones dicen «espera a que acabe»
  en vez de no hacer nada; y «Subir todo» no arranca si al releer la salida aparece algo nuevo
  que preparar (nombres, miniaturas): avisa «Un momento…».

## App 0.39.1 — 16 dic 2026 (repaso pedido por Rezi)
- **Inicio sin abrir Publicar**: Publicar solo leía quién habla (títulos «Mint | …») y hacía las
  miniaturas al abrir su pestaña; desde inicio nunca se abría, así que «Subir todo» habría
  subido Shorts sin nombres. Ahora se prepara al arrancar la app.
- **«Subir todo» espera a que todo esté listo**: si aún se lee quién habla, se hacen las
  miniaturas o se busca el capítulo anterior, avisa «Un momento…» en vez de subir a medias.
- **El plan de inicio no salía al elegir el vídeo** (Publicar avisaba antes que inicio): ahora
  se guarda y se enseña al elegirlo.
- **Serie y número del vídeo de YouTube**: con el vídeo completo ya subido, el capítulo
  anterior y el «RESUMEN #N» salen de su título real, no del propuesto.
- Los fotogramas temporales de las miniaturas se borran al usarlos; un error al mirar si
  YouTube procesó un vídeo ya no sale repetido. Estados «leyendo…» que se quedaban colgados al
  cambiar de enlace o de título, arreglados.

## App 0.39.0 — 16 dic 2026 (Rezi: «en la pantalla principal, un resumen de todo lo que va a hacer»)
- Inicio enseña **«Al pulsar «Subir todo»»**: el vídeo completo (si se sube o si ya está), los
  Shorts (cuántos, del día X al Y, con miniatura), el resumen (día y miniatura «RESUMEN #N»), la
  lista, las etiquetas comunes y «sin promoción de pago, sin IA, no es para niños». Antes de
  crear: «Primero pulsa Crear todo». Se actualiza solo.
- `domain/plan_overview.py` (`describe_plan`, puro): lo usa también la pregunta de «Subir y
  programar» en Configuración › Publicar (una sola fuente de verdad).
- Al terminar de generar Shorts, Publicar vuelve a leer la salida (el plan de inicio se ve al momento).

## App 0.38.0 — 16 dic 2026 (Rezi: miniatura del resumen = la de la serie con «RESUMEN»)
- **Miniatura del resumen**: se descarga la miniatura de la serie (la del vídeo completo si
  ya está en YouTube; si no, la del capítulo anterior), se le pone «RESUMEN #N» grande
  («RESUMEN» en ámbar, el número en blanco; N = el número del capítulo) y se sube con el
  resumen. Queda en la salida como `miniatura_resumen_<vídeo>.jpg` y se ve en la lista de
  Publicar. Los capítulos completos NO cambian de miniatura (Rezi: sin número).
- **Capítulo anterior con los títulos reales del canal**: «Saqueo entre las ruinas · ARC
  Raiders #2» es la serie «arc raiders», capítulo 2 (lo que va tras el último «·» o «|»); sin
  número = capítulo 1 («Primer vistazo a Hethereau · Neverness To Everness»). Los montajes de
  la app («Resumen | …») no cuentan. En el capítulo 1 no se busca anterior.
- Arreglado: la cuenta de repuesto (sin librerías de Google) no tenía `previous_chapter`.

## App 0.37.1 — 16 dic 2026 (Rezi: «el nombre del juego, espacio y el número, sin el guion»)
- Shorts sin jefe ni personaje: «NTE #1 2» en vez de «NTE #1-2» (título del vídeo completo,
  espacio y número). Los de jefe o personaje siguen igual («Taygedo | NTE #1»).
- Al buscar el capítulo anterior se ignoran los Shorts (≤ 3 min): un Short «NTE 2» no es el
  capítulo 2.

## App 0.37.0 — 16 dic 2026 (Rezi: «el primer capítulo lo subo yo con etiquetas y en la lista del juego; los siguientes, que la app sepa dónde va cada cosa»)
- **Lista y etiquetas por serie**: con un título como «NTE #2», la app busca en el canal el
  capítulo anterior de la misma serie (mismo título, número menor; «Taygedo | NTE #1» o
  «NTE #1-3» no cuentan) y usa sus etiquetas y su lista para el capítulo nuevo, el resumen y
  los Shorts. Lista: la escrita > la del vídeo completo > la del capítulo anterior.
- Configuración › Publicar › «En YouTube» dice de qué capítulo las saca (o que no hay).
- Ya no se arrastran lista y etiquetas escritas de un vídeo al siguiente (con varios juegos
  pondría las de otro): ahora las da el capítulo anterior.

## App 0.36.0 — 16 dic 2026 (Rezi, revisando lo subido en YouTube Studio)
- **Estrenos**: la fecha del vídeo completo sale de `liveStreamingDetails.scheduledStartTime`
  mientras no se ha emitido (la API lo da como público con la fecha de subida). Antes, con un
  estreno el 24, se programaron Shorts el 22 y 23. También en el calendario del canal.
- **Miniaturas de Shorts y montajes**: un fotograma (la mitad del Short; el segundo 20 del
  montaje) con `FFmpegFrameMaker`; al final de la subida se espera a que YouTube los procese
  (`processingDetails`, hasta 20 min) y se pone cada una. Canal sin verificar: un aviso.
- **Lista de reproducción**: Configuración › Publicar › «En YouTube» › Lista (por nombre;
  vacío = las listas donde está el vídeo completo). Cada vídeo nuevo se añade al subirlo.
  Necesita el permiso `youtube.force-ssl`: con el permiso viejo la app pide reconectar.
- **Siempre**: `containsSyntheticMedia=false` (sin IA), `paidProductPlacementDetails.
  hasPaidProductPlacement=false` y no es para niños.
- **Etiquetas**: las escritas en «En YouTube» + las del vídeo completo + en cada Short el jefe
  o quién habla; sin repetidas y dentro de los 500 caracteres de YouTube. Lista y etiquetas
  pasan al vídeo siguiente.
- Fallos de lista o miniatura nunca paran la subida: se avisa una vez.

## App 0.35.0 — 16 dic 2026 (Rezi: «mejor 2 botones, uno para generar todo y otro para subir todo»)
- Inicio con **dos botones**: **Crear todo** (Shorts y, al terminar, el Resumen; no sube nada) y
  **Subir todo** (sube y programa lo que hay en la salida, sin preguntar; lo ya subido no se
  repite). Así se revisa lo creado antes de subirlo.
- `AutopilotPresenter`: `on_create` / `on_upload` (antes `on_go`), la vista `set_actions(crear, subir)`.
  «Subir todo» sirve también para lo creado en otra sesión: deja los otros pasos como están.

## App 0.34.1 — 16 dic 2026 (Rezi: «¿no habíamos quitado la cámara lenta?»)
- El montaje automático ya no deja un **Resumen viejo**: si el que hay en la salida es anterior
  a los Shorts que se acaban de generar (de otra generación, con efectos ya quitados como la
  cámara lenta), lo rehace. Antes lo daba por hecho y se quedaba el del 13 dic. Si es posterior
  a los Shorts, se queda (no se repite trabajo). Sustituir es seguro: el motor escribe a
  `.parcial.mp4` y renombra.

## App 0.34.0 — 13 dic 2026 (Rezi: «súper limpio: subir vídeo y un botón que genera resumen y Shorts y al terminar sube todo»)
- **Pantalla de inicio** (`ui/widgets/home_page.py`): elegir el vídeo (arrastrar o pulsar), el
  enlace del vídeo en YouTube si ya lo subió él (si no, lo sube la app) y un botón, **Crear y
  subir todo**. Debajo, los tres pasos (Shorts, Resumen, Subir a YouTube) con su estado y la
  barra de progreso del que está en marcha.
- **Configuración**: todo lo de antes (opciones, Pines y capítulos, Montajes, Publicar y la
  cuenta de YouTube), igual, detrás del botón «Configuración».
- El botón (`presenters/autopilot_presenter.py`, sin Qt) encadena lo que ya existía: genera
  los Shorts; al acabar, el montaje automático hace **solo el Resumen** (Peleas e Historia
  se crean a mano en Configuración); y después **sube y programa todo sin preguntar**
  (`PublishPresenter.upload_without_asking`). Si el resumen falla se suben igual los
  Shorts; si falta algo para subir (canal sin conectar…), lo dice y no sube nada.
- La raíz de composición conecta el botón con los presenters por un adaptador
  (`_AutopilotSteps`) y enseña su progreso en inicio con un decorador de vista
  (`_ProgressTee`). 412 tests.

## App 0.33.0 — 13 dic 2026 (Rezi vio el resumen: «bastante bien», pero quitaría la cámara lenta: «no funciona»)
- **Sin cámara lenta** en ningún montaje (peleas, historia, resumen). Las mejores jugadas y el
  golpe de gracia de cada jefe llevan zoom de impacto y destello. El motor la sigue sabiendo
  hacer (`PieceEffects.slow`), pero la app ya no la pide. Textos de ayuda al día. 395 tests.

## App 0.32.0 + motor 3.18.0 — 13 dic 2026 (probado entero en el PC antes de dárselo a Rezi)
- El resumen entero de 0.31 aún tenía 9 negros cortos (0,3-1,6 s): los fundidos de las escenas
  duran menos de un segundo y las señales son por segundo. Ahora el montaje los mira **al
  fotograma** en cada trozo ya recortado (`FFmpeg.black_runs`, `blackdetect` en pequeño) y se
  queda con el tramo seguido sin negro más largo (`montage_fx.black_trim`, nunca < 1 s);
  la cámara lenta se mueve con el nuevo inicio. Paso nuevo «Quitando negros». 394 tests.

## App 0.31.0 — 13 dic 2026 (Rezi: «testea tú mismo primero»)
- Probado el Resumen entero de nte 1 en el PC (1080p, NVENC): 71 cortes, 5:21, 570 MB, **3 min 53 s**
  (recortar 84 s, efectos 113 s, transiciones 19 s, unir 9 s). Jefes con nombre y Taygedo bien.
- Arreglado: salían pantallazos negros. Las pausas de voz de las escenas suelen ser fundidos a
  negro y `speech_cut` alargaba los cortes hasta ellos; y el golpe de gracia acababa, como su
  Short, tras el oscurecimiento. Ahora un corte nunca se alarga hacia un segundo negro
  (brillo < 0,08), el golpe de gracia acaba antes del negro y `trim_dark` quita los negros
  del principio y del final de cualquier corte. 391 tests.

## App 0.30.0 + motor 3.17.0 — 13 dic 2026 (Rezi: «el paso de efectos tarda demasiado»; fallos del Resumen)
- **Efectos ~5 veces más rápidos** (`montage_fx._strong_grade`): el color frío con brillo ya no
  pasa la imagen a RGB y vuelta (era lo que más tardaba, más que el desenfoque). Todo en YUV:
  el frío mueve el color (U +7, V −5) y el brillo se calcula a 1/8 del tamaño y solo sobre la
  luminancia (en YUV mezclar el color tiñe de violeta). Medido: 4 s a 1440p, 15,7 s → 2,8 s;
  se ve casi igual (`pruebas\app_0.20_prueba\montaje_v029\rapido_comparar_1.jpg`).
- **Resumen, jefes:** el golpe de gracia acaba donde acaba el del Short de ese jefe (mismo
  código, `BossClipBuilder`: trozos con la barra y la imagen moviéndose, fin del remate) y la
  otra jugada sale de esos trozos. Antes se buscaba el pico de los últimos 10 s del combate y
  en Taygedo caía en la conversación de después (parecía que faltaba el jefe).
- **Resumen, escenas:** cada corte empieza en una pausa de la voz y acaba tras la siguiente
  (`speech_cut`: 4 dB por debajo de lo normal de la escena), hasta 6 s: no corta frases.
  Conversaciones de 3 s como mínimo. nte 1: 71 cortes, ~5,5 min. 387 tests.

## App 0.29.0 — 13 dic 2026 (Rezi: «juntar todo… un resumen del vídeo entero», «lo que dure»)
- Nuevo montaje **Resumen** (`highlights.summary_cuts`): el vídeo entero a cortes y **en orden**,
  también lo que ya está en Shorts. Dura lo que salga (nte 1, 2 h 26 min: unos 4,5 min).
  - **Peleas:** cada pelea (zonas de pelea de la mitad mejor, unidas si están a < 10 s) da su
    mejor jugada de 3-5 s, hasta el remate, y una más por cada 45 s que dure.
  - **Jefes:** su mejor jugada y el golpe de gracia (siempre la última), con su nombre al entrar
    y el golpe de gracia a cámara lenta con destello.
  - **Escenas:** de cada cinemática, su mejor momento (4 s) y otro (3 s) si es larga; de cada
    conversación, 2 s (lo más aburrido, lo más corto).
  - Nada se repite: un jefe manda sobre una escena dentro de su combate.
- Mismo estilo que las peleas (color frío con brillo, transiciones rápidas) con título «RESUMEN».
- Se crea solo con los otros dos («Crear los tres») y Publicar lo programa como «Resumen | …».
  384 tests. Revisado con nte 1 (`pruebas\app_0.20_prueba\montaje_v029`).

## App 0.28.0 + motor 3.16.0 — 13 dic 2026 (Rezi enseñó un montaje de ejemplo; sin música, sonido del juego)
- **Peleas = jugadas enteras de 3 a 6 s** (`highlights.play_around`/`fight_cuts`): desde el primer
  golpe fuerte de la racha hasta 2 s después del último (picos ≥ 40 % del mejor a ≤ 4 s), una
  por zona de pelea y separadas ≥ 8 s. «Jugadas de hasta» 3-6 s (6 por defecto).
- **Intro con 3 planos de cine** de 2 s (`intro_shots`): el mejor momento de las escenas más
  intensas que no están en un Short, en orden del vídeo, sin efectos.
- **Color frío muy marcado con brillo** (`MontageLook.grade = "intenso"`): contraste, azules en
  sombras y un resplandor (desenfoque de las luces mezclado en «screen», en RGB para no teñir).
  Historia mantiene el color suave.
- **Transiciones rápidas** de 0,25 s: zoom, desenfoque, barridos y destello blanco; si el ffmpeg
  no conoce una (ffmpeg 4 no tiene `zoomin`) se usa un fundido. La primera jugada entra con destello.
- Revisado con nte 1 (`pruebas\app_0.20_prueba\montaje_v028`). Sigue el fallo conocido de
  conducir contado como pelea. 375 tests.

## App 0.27.0 — 13 dic 2026 (Rezi: «no entiendo lo de jefes, subimos todo de los jefes» → quitarlo)
- **Sin montaje de jefes:** los montajes son para aprovechar lo que NO se sube, y los jefes ya van
  enteros en sus Shorts. Quedan **Peleas** e **Historia**: pestaña Montajes, «Crear los dos», la
  tanda automática tras generar Shorts y Publicar (un `*_montaje_jefes.mp4` antiguo ya no se
  lista ni se programa; el archivo no se toca).
- Peleas e historia **siempre** sin nada que esté en un Short (antes era una casilla).
- Fuera el código que solo usaba ese montaje (`boss_cuts`, `boss_pieces`, estilo de jefes).
- Conocido: en nte 1 las peleas acaban con ~6 s conduciendo. El análisis no distingue conducir de
  pelear (mismo volumen, misma imagen en movimiento, sin cortes de plano); quitarlo con una regla
  propia de este juego rompería la regla de ser genérico. 371 tests.

## App 0.26.0 + motor 3.15.0 — 13 dic 2026 (Rezi: «es una mierda; los clips no deberían ser más de 3 s»)
- Los montajes ya no son trozos de 12 s con transiciones de diapositiva: son **cortes de 2-3 s
  centrados en golpes** (`domain/highlights.py`), a ritmo:
  - **Peleas:** el mejor golpe de cada una de las mejores zonas de pelea (la puntuación de
    acción de los Shorts en tramos de 12 s) y, dentro, el pico de volumen + imagen
    (`suggestions.moment_scores`). Buscar picos por todo el vídeo metía menús y escenas.
    Cortes secos; zoom y destello solo en el 40 % mejor y cámara lenta solo en el 15 % mejor.
  - **Jefes:** por jefe, hasta 4 golpes de su último intento (sin menús ni cinemáticas) y el
    golpe de gracia (el pico más fuerte de los últimos 10 s) a cámara lenta; nombre y destello
    al entrar cada jefe.
  - **Historia:** 1 momento de cada escena (2 si dura ≥ 40 s) con fundidos rápidos a negro: un tráiler.
- Opciones: «Duración» de peleas (1-10 min, 2 por defecto) y «Cortes de hasta» (2-3 s). Se
  renombraron en las preferencias (`reel_minutes`, `max_cut`): las viejas de 12 s no se arrastran.
- Motor: cortes secos sin transición con un fundido de audio de 0,03 s (sin chasquidos), título
  inicial limitado al primer corte, `--tramo inicio-fin@golpe~puntuación:tipo:nombre` (la
  puntuación decide qué cortes llevan efectos).
- Revisado con nte 1 (hojas de contacto en `pruebas\app_0.20_prueba\montaje_v026`). Fallos
  conocidos: el golpe de gracia de un jefe puede caer en una conversación in-engine con la barra
  aún puesta, y la pelea puede incluir un trozo de conducción (cuenta como acción). 375 tests.

## App 0.25.1 + motor 3.14.1 — 13 dic 2026 (Rezi: «parecía congelado, pero solo tardaba un montón»)
- Causa: el montaje con efectos de la 0.25.0 metía los 25 trozos en UN solo ffmpeg (una única
  cadena de transiciones, sin paralelo) y el zoom de impacto escalaba cada fotograma del trozo
  entero. A 1440p tardaba muchísimo, acumulaba memoria y no decía nada mientras tanto.
- Ahora se monta **por partes** (`MontageComposer`): un ffmpeg por trozo con sus efectos (3 a
  la vez), uno corto por cada transición y al final se unen sin recodificar el vídeo. Cada
  ffmpeg solo abre 1 o 2 trozos: memoria acotada.
- **Progreso visible**: «Montando: efectos 7 de 25», «transiciones 12 de 24», «uniendo» con su
  barra (líneas `Paso: … (n/N)` que lee `ProgressParser`). Cancelar sigue parando todo.
- El zoom de impacto solo trabaja el primer medio segundo (es donde se ve).
- Mismo resultado que la 0.25.0 (mismas transiciones, cámaras lentas, rótulos e índice). 372 tests.

## App 0.25.0 + motor 3.14.0 — 13 dic 2026 (Rezi: «montajes de verdad, con fundidos, transiciones y efectos; no pegar clips»)
- Los montajes ya no son trozos pegados: se **montan en una pasada de ffmpeg** con
  (`shorts/rendering/montage_fx.py`, `MontageComposer`):
  - **transiciones que van cambiando** entre trozos (`xfade`: destello blanco, deslizar, círculo,
    barrido, radial, fundido a negro, disolución…) con el **audio fundido** (`acrossfade`);
  - **cámara lenta** en el golpe (peleas: el segundo más fuerte de cada pelea; jefes: el golpe
    de gracia), con el sonido a la misma velocidad (`atempo`);
  - **zoom de impacto** al entrar en cada pelea y en cada jefe, **destellos**;
  - **rótulo con el nombre del jefe** al empezar su combate (raya ámbar + nombre, entra y sale);
  - **título grande al principio** («PELEAS», «TODOS LOS JEFES», «LA HISTORIA»), fundido desde
    negro al empezar y a negro al acabar; **retoque de color** y viñeta.
- Cada tipo tiene su estilo (`domain/montage_style.py`): peleas rápido (transiciones de 0,35 s),
  jefes épico (0,8 s, fundidos a negro), historia tranquilo (1 s, disoluciones, sin efectos).
  Todo automático y siempre igual para el mismo vídeo.
- Si algo de eso falla, el montaje sale igual pegando los trozos (y lo dice). Si el ffmpeg no
  sabe escribir textos, sale sin rótulos.
- El índice .txt y los capítulos para YouTube cuentan ya las cámaras lentas y las transiciones.
- Motor: `FFmpeg.run(cwd=…)` y `FFmpeg.probe_frame_rate`. `montage_maker --estilo/--titulo`,
  `--tramo inicio-fin@golpe:tipo:nombre`. 369 tests.

## App 0.24.1 — 13 dic 2026 (repaso pedido por Rezi)
- La miniatura del vídeo largo solo se hace al abrir Publicar: antes, con solo elegir una salida
  (también las antiguas) escribía `miniatura_<vídeo>.jpg` en ella.
- Un Short ya subido a YouTube tampoco se abre en el editor desde Automático o Pines (antes solo
  se bloqueaba desde Publicar): cambiarlo aquí no cambiaría el de YouTube.
- Publicar: la cabecera cuenta aparte los montajes («Qué se sube (10 Shorts, 3 montajes)») y el
  aviso de miniatura fallida ya no enseña el nombre técnico del error.
- Revisado sin cambios: montajes (proceso, índice, tanda automática), editor y copia original,
  subida con miniatura y montajes, pyflakes limpio. 361 tests.

## App 0.24.0 — 13 dic 2026 (Rezi: «sí» a programar también los montajes)
- **Los montajes se programan con los Shorts** (pestaña Publicar): salen al final de la lista
  («Montaje»), con título «Todos los jefes | NTE #1», «Peleas | …», «La historia | …» (editable con
  doble clic), sus capítulos para YouTube (los del .txt) y el enlace al vídeo completo. Se reparten
  entre los días de los Shorts a la misma hora (10 Shorts y 3 montajes: días 3, 6 y 8; nunca dos el
  mismo día). Se pueden desmarcar; lo ya subido no se repite. Al terminar un montaje, Publicar lo
  ve solo. Código: `UploadKind.MONTAGE`, `MontageCandidate`, `montage_days`, `montage_title`
  (domain/publishing.py), `services/montage_reader.py`. 360 tests.

## App 0.23.0 — 13 dic 2026 (Rezi: «no edito nada, subo la hora tal cual»: más automático)
- **Miniatura automática del vídeo largo** (pestaña Publicar, tarjeta «Vídeo completo»): fotograma del
  último jefe del vídeo 3 s antes del golpe de gracia, oscurecido abajo, con su nombre en grande
  (Barlow Condensed ExtraBold, contorno negro, raya ámbar). Sin jefe con nombre: sin texto. Sin
  jefes: un pin, una cinemática o el primer Short. Se guarda en la salida como
  `miniatura_<vídeo>.jpg` (1280×720, ~150 KB) para subirla a mano; se rehace sola si cambia el
  nombre del jefe. Clic en la imagen = verla grande. Código: `domain/long_thumbnail.py`,
  `services/long_thumbnail_maker.py` (ffmpeg + QImage, sin ventana).
- Si la app sube el vídeo completo, **pone la miniatura** (`thumbnails.set`, mismo permiso de subida).
  Si YouTube no deja (canal sin verificar con el teléfono) el vídeo queda subido igual y el registro
  lo dice. Casilla «Ponerla en YouTube al subir el vídeo completo».
- **Título del vídeo nuevo propuesto** a partir del último que escribiste o subiste: «NTE #1» y
  «nte 2.mkv» → «NTE #2» (sin número en el archivo: el siguiente).
- 353 tests.

## App 0.22.0 — 13 dic 2026
- **Nombres en los montajes:** cada trozo de jefe o escena lleva el nombre de su capítulo (el del jefe
  leído por OCR o escrito a mano en «Pines y capítulos»), en la lista y en el índice. Si cambias un
  nombre, la lista se actualiza sin perder lo que desmarcaste.
- El `.txt` del montaje trae ahora **capítulos listos para la descripción de YouTube** (trozos
  seguidos con el mismo nombre juntos, ninguno de menos de 10 s, solo si salen 3 o más) y, debajo,
  de dónde sale cada trozo. Ej. montaje de jefes: `00:00 Marco de cuadro / 03:12 Taygedo / …`.
- La línea de estado dice «Creando los montajes (pestaña Montajes)…» cuando se lanzan solos.
- `--tramo inicio-fin:tipo:nombre` en `montage_maker`. 342 tests.

## App 0.21.0 — 13 dic 2026 (Rezi: «el montaje automático mola; podré editar a mano, pero lo principal es automático»)
- **Montajes automáticos:** al terminar BIEN de generar los Shorts de un vídeo, la app crea sola los
  tres montajes (peleas, jefes e historia), uno detrás de otro, con los trozos que propone y las
  opciones de la pestaña. Casilla «Crearlos solos al generar los Shorts» (activada por defecto, se
  guarda). Nunca sustituye un montaje que ya exista (lo dice en el resultado); no salta tras «Analizar»,
  ni con un lote de vídeos, ni si la generación falló. Si un montaje falla o se cancela, no sigue.
- Botón **«Crear los tres»** para lanzarlos a mano (pregunta antes de sustituir). «Crear el montaje»
  sigue siendo el manual: el tipo elegido con los trozos que dejes marcados.
- Código: `MainPresenter.add_generated_listener`, tanda en `MontagePresenter` (`_Batch`),
  `domain.montage.AUTO_KINDS`, `MontageOptions.auto_after_shorts`. 337 tests.

## App 0.20.0 + motor 3.13.0 — 13 dic 2026 (Rezi: «edición de Shorts» y «montaje con las peleas random y las cinemáticas»)
- Nueva pestaña **Montajes**: un vídeo HORIZONTAL (16:9, 720/1080/1440p) con lo que no va en Shorts.
  Tres tipos: **Peleas** (los mejores trozos de pelea contra enemigos normales, de 6-30 s, hasta la
  duración pedida; nunca jefes ni escenas), **Historia** (todas las cinemáticas seguidas, con o sin
  conversaciones) y **Jefes** (cada combate entero, solo el intento que lo vence, sin los menús de
  pausa). «Sin lo que ya está en un Short» quita lo que sale en los Shorts de la salida. Los trozos
  se pueden desmarcar; doble clic = verlo en el reproductor. Sale `SHORT_1_montaje_peleas.mp4` en la
  salida, con un `.txt` que dice de dónde es cada trozo. nte 1: 25 peleas de 12 s (5 min), 22
  escenas (20 min), 4 jefes (21 min).
  Código: `domain/montage.py` (lógica pura), `services/montage_source.py` (con las piezas del
  motor: `ActionScorer`, `EventDetector`, `DeadTime`, `boss_attempts`), `presenters/montage_presenter.py`,
  `ui/widgets/montage_page.py` y el proceso `shorts_app/montage_maker.py` (`.exe --montaje`):
  cada trozo se codifica aparte (3 a la vez, GPU si hay, fundido a negro de 0,4 s) y se pegan sin
  recodificar. Probado en el PC con nte 1 real (3 trozos, 39 s, 1080p→720p).
- **Editar un Short**: clic derecho en cualquier lista de Shorts (Automático, Pines o Publicar) o
  botón «Editar inicio y fin». Ventana con el vídeo original alrededor del Short: «Inicio aquí» (I),
  «Fin aquí» (O), los tiempos a mano, «Desde el inicio» / «El final» (se para solo al acabar el
  Short). Guardar lo vuelve a cortar en el MISMO archivo (proceso `shorts_app/short_editor.py`,
  `.exe --editar`) y cambia su fila del informe: Publicar y el montaje lo ven solos. Un Short de
  jefe que se saltaba menús conserva esos saltos. La primera vez se guarda el original en
  `<salida>/.ediciones/` y «Volver al original» lo deja como estaba. Un Short ya subido no se edita.
  De 3 s a 3 min (más de 1 min se avisa). Probado en el PC con `jefe01` de v22 (copia en pruebas).
- Arreglo: la lista de Shorts salía vacía al abrir la app aunque la salida ya tuviera Shorts; ahora
  se leen al elegir el vídeo o la carpeta.
- Motor 3.13.0: composición `horizontal` (`HorizontalLayout`), fundido a negro opcional por clip
  (`RenderSettings.video_fade`, 0 en los Shorts: no cambian) y `ClipJoiner` (pegar clips). Sin
  cambios en la detección ni en la caché.
- 38 tests nuevos (326).

## Motor 3.12.0 — 12 dic 2026 (menos memoria, sin restos, análisis algo más rápido)
- Análisis: el vídeo se baja a 30 fps una sola vez antes de repartirlo entre fotogramas y
  cortes de plano, y ffmpeg usa hasta 8 hilos para los filtros (`filter_threads`). Medido en el
  PC de Rezi con 2 min de nte 1: 15,2 s → 14,7 s (~3 %), fotogramas y cortes idénticos (md5).
  La caché sigue valiendo. (Los 20 s de la primera medida eran con GPU, que el motor ya no usa:
  la mejora gorda ya estaba hecha.)
- Volumen: el audio se lee a trozos de 5 min en vez de entero (≈1,3 GB → ≈20 MB de memoria en
  un vídeo de 2 h 20 min). Mismo resultado.
- Limpieza: las carpetas temporales de análisis cancelados (`shorts_analisis_*`, y las viejas
  `shorts_*` que solo tienen audio.raw/ffmpeg.log/cortes.txt) y los `*.parcial.mp4` de más de
  1 h se borran solos al empezar. Solo restos nuestros; nunca vídeos ni salidas. Tests añadidos.

## Motor 3.11.2 — 12 dic 2026 (repaso: cancelar y guardar sin perder nada)
- Cada clip se escribe a `<nombre>.parcial.mp4` y se renombra al terminar
  (`ClipRenderer.render`): al cancelar desde la app (se mata el proceso) ya no queda un Short
  cortado con el nombre bueno. El recortador de pines usa lo mismo (antes lo hacía aparte).
- Si no se puede guardar la caché del análisis (disco lleno, permisos…), se avisa y se sigue
  con los clips en vez de perder el vídeo entero; y la caché se escribe de golpe (.tmp →
  renombrar), nunca a medias. Tests añadidos.

## App 0.19.2 — 12 dic 2026 (repaso, 2ª parte: que una subida no se corte)
- Subida: un corte de red de DNS/conexión (`httplib2.ServerNotFoundError`, que no es
  `OSError`) o al renovar el permiso (`TransportError`) tiraba el subidor sin mensaje. Ahora se
  reintenta con la espera creciente. Permiso retirado/caducado a mitad (`RefreshError`) → se
  para todo con «conecta otra vez el canal». 429 y `rateLimitExceeded` ya no paran la tanda:
  se espera y se repite (solo paran cuota diaria y límite de subidas). Tests añadidos.
- Pines: si el segundo paso del renombrado falla (clip abierto en un reproductor), el
  `.mover` vuelve a su nombre en vez de quedarse huérfano. Test añadido.
- Pines: si no se puede escribir el informe (CSV abierto en Excel) sale un mensaje claro en
  vez de un error de Python.

## App 0.19.1 — 12 dic 2026 (repaso pedido por Rezi: errores, mejoras, optimizaciones)
- Error: quién habla se guardaba por NOMBRE de archivo; otra salida con un Short que se
  llama igual (SHORT_1_dialogo01… en v21 y v22) heredaba los personajes de la otra. Ahora por
  ruta. Test añadido.
- Error: si se pegaba otro enlace de «Ya está en YouTube» mientras se leía el anterior y
  ese fallaba, su error tapaba al nuevo. Ahora se descarta cualquier respuesta vieja.
- Optimización: quién habla (OCR) solo se lee al abrir la pestaña Publicar, no al arrancar.
- Optimización: los nombres de jefe que no se pudieron leer ya no se vuelven a intentar
  (≈ 1 min de OCR) cada vez que se abre la app; el botón sí lo repite
  (`%APPDATA%\ShortsGenerator\capitulos\nombres_leidos.json`). Caché común
  `services/json_cache.py` para los dos lectores.
- Optimización: Publicar calcula el plan una vez por repintado (antes dos).
- `frame_grabber`: el momento se pasa con 3 decimales (antes `:g`, mala notación > 1e6 s).

## App 0.19.0 — 12 dic 2026 (Rezi: el nombre del NPC en el título o la descripción)
- Publicar: en los Shorts de conversación y cinemática se lee quién habla (OCR) y se pone en
  el título («Mint | LOTF #13», «Mint y Sakiri | …», como mucho 2) y en la descripción
  («Personajes: Mint, Sakiri», hasta 4). Si no se encuentra a nadie, queda como antes.
- Genérico (Rezi: «no en todos los juegos sale el nombre y no en el mismo sitio»): se lee el
  fotograma ENTERO y se busca el patrón «línea corta con pinta de nombre pegada a una frase
  más larga» (encima, aunque el texto aún se esté escribiendo) o «Nombre: frase». Para no
  confundir menús o botones, un nombre cuenta si sale en ≥ 2 fotogramas, salvo que esté en casi
  todos y siempre con la misma frase. El nombre empieza en mayúscula y no tiene otra línea
  justo encima (en v22 «de última hora», final de un subtítulo largo, salía como nombre).
- 10 fotogramas por Short en UNA llamada a ffmpeg (`services/frame_grabber.py`, que ahora
  usan también los nombres de jefe), en segundo plano y guardado en
  `%APPDATA%\ShortsGenerator\personajes\leidos.json`: no se vuelve a leer al reabrir.
- nte 1 (fotogramas reales): Mint, Sakiri, Nanally, Taygedo (y Rezi, el protagonista). En los
  Shorts de v22: dialogo01 Mint, dialogo02 Nanally y Adler; dialogo03 y las cinemáticas, nada.

## App 0.18.2 — 12 dic 2026 (Rezi: «¿se puede optimizar?»)
- Lectura de nombres de jefe: UNA llamada a ffmpeg por combate (8 recortes en la misma
  llamada, con `-filter_complex` y una salida por recorte) en vez de una por fotograma:
  nte 1 pasa de 32 llamadas a 4. Mismos nombres leídos. Solo se hace la primera vez que se
  abre un vídeo con jefes sin nombre; las miniaturas de Publicar se guardan y no se repiten.

## App 0.18.1 — 12 dic 2026 (arreglo: ventanas negras de ffmpeg)
- En Windows se abría una consola de ffmpeg.exe por cada llamada hecha desde la app
  (miniaturas, duración, y sobre todo la lectura de nombres de jefe: ~40 seguidas).
  `shorts/ffmpeg.py` lanza ahora todo con `CREATE_NO_WINDOW`. Test añadido.

## App 0.18.0 — 12 dic 2026 (Rezi: «¿no hay nada que lea texto y escriba?»)
- Capítulos: el nombre de cada jefe se lee de la pantalla (OCR local con RapidOCR, sin
  conexión) y sustituye a «Jefe N». Se hace solo, en segundo plano, la primera vez que se abre
  el vídeo; un botón lo repite. Solo cambia los capítulos que aún se llaman «Jefe N».
- Cómo (genérico): por combate, 8 fotogramas donde el análisis ve la barra; se recorta la franja
  de alrededor de la fila de la barra (`boss_row`), se lee, se unen las palabras de la misma
  línea, se quita el nivel («Nv.22», «Lv 5», «Level 3»…) y gana el texto que más se repite.
- Publicar: los Shorts de jefe se titulan con ese nombre («Taygedo | …») al momento.
- nte 1 (fotogramas reales): Marco de cuadro, Taygedo, MANISHFilm, Jinete sin Cabeza.
- Nueva dependencia: `rapidocr_onnxruntime` (requirements-app y .spec). Sin ella, la app
  funciona igual y el botón no aparece. Motor: `BOSS_ROW_BUCKETS` (sin cambio de caché).

## App 0.17.3 — 12 dic 2026 (Rezi: «así es complicado saber quién es»)
- Publicar: cada Short lleva su miniatura (fotograma de su mitad, `services/thumbnails.py`) y
  el momento del vídeo completo («40:17»); doble clic en ellos lo abre en el reproductor.
- Los Shorts de jefe se titulan con su capítulo aunque aún no tenga nombre («Jefe 2 | …», antes
  «…-3») y un aviso dice cuáles faltan por nombrar (no impide subir). Si la mitad del clip cae
  en un cambio de capítulo, se mira el final (golpe de gracia) y el inicio.
- Tabla más legible: Título primero, títulos en una línea, el enlace de lo ya subido en el día.

## App 0.17.2 — 12 dic 2026 (arreglo: calendario)
- El calendario no veía los Shorts programados (privados con fecha): la lista de subidas de la
  API no los devuelve. Ahora se juntan con `search.list` (`forMine`), que sí. En el canal de
  Rezi: último Short programado lun 21 dic → primer día libre mar 22 dic (antes salía el 13).

## App 0.17.1 — 12 dic 2026 (petición de Rezi: vídeo completo ya subido a mano)
- Publicar → Vídeo completo: «Lo sube la app» / «Ya está en YouTube (lo subí yo)» / «Sin vídeo
  completo». Con «Ya está en YouTube» se pega su enlace (youtu.be, watch?v=, Studio o el id):
  la app lee su título y fecha del canal, no lo vuelve a subir, pone ese enlace en los Shorts y
  no programa ningún Short antes de que se publique. Borradores de la 0.17.0 se siguen leyendo.

## App 0.17.0 — 12 dic 2026 (petición de Rezi: subir y programar en YouTube)
- Pestaña «Publicar»: conecta el canal (OAuth de escritorio, permisos de subir y leer), lee
  el último Short programado y propone el plan: vídeo completo con capítulos el primer día
  libre a las 20:00 (Madrid) y sus Shorts uno al día desde ese mismo día. Títulos propuestos
  («LOTF #13-1», jefes con nombre: «Nombre | LOTF #13»), enlace al vídeo completo en los Shorts.
- La subida la hace otro proceso (`shorts_app.uploader`, `.exe --subir`), reanudable a trozos
  de 32 MB, con registro de lo ya subido (nunca dos veces) y parada limpia si se acaba la cuota.
- Nuevas dependencias de la app: google-api-python-client, google-auth-oauthlib,
  google-auth-httplib2, tzdata. Guía en `08-publicar-en-youtube.md`. 33 tests nuevos.

## 3.11.1 — 12 dic 2026 (revisión de v21)
- El contexto de una escena se mide contra la escena ENTERA detectada, no contra su tramo de
  cinemática o de diálogo: una conversación que empieza a mitad de una escena ya no cuenta
  como «entera». En v21, `dialogo02` (45:35) empezaba a mitad de frase; ahora salen 1:13:22
  y 1:18:43 (principio de la escena de Taygedo) en vez de 45:35 y 1:19:04.

## 3.11.0 — 12 dic 2026 (petición de Rezi: 42 Shorts por vídeo son demasiados)
- Nuevo `--mejores N`: solo los N mejores Shorts por vídeo (0 = todos, como antes).
  `planning/selection.py` (`ClipSelector`, lógica pura): los jefes SIEMPRE (aunque pasen
  de N); después las cinemáticas y diálogos de mejor puntuación hasta su tope
  (`--max-cinematicas`, por defecto 2; `--max-dialogos`, 3), separados al menos 120 s
  entre sí; y la acción solo si aún queda hueco. Config: `SelectionSettings`.
- Cinemáticas y diálogos ya tienen puntuación (`planning/scenes.py`, `SceneScorer`): pesa
  sobre todo que se entiendan solos (escena entera 1 > primer trozo de una escena larga
  0,6 > trozo de en medio 0,3) y después volumen y movimiento (percentil dentro del vídeo)
  y duración cómoda (20-50 s). Sale en la columna `puntuacion` del informe.
- `nte 1` (caché de v20) con `--mejores 10`: 4 jefes + 2 cine + 3 diálogos + 1 acción
  (antes 46 clips).

## 3.10.0 — 12 dic 2026 (petición de Rezi: que tarde menos; salida v20)
- Render 4 veces más rápido (46 clips de `nte 1`: 23:18 → 6:28 desde la caché):
  - Codificación por GPU: nuevo `rendering/encoders.py` (Strategy: libx264, NVENC, Quick
    Sync, AMF). Con `auto` se prueba cada GPU codificando un fotograma y, si ninguna va,
    libx264. Si un clip falla con la GPU, se repite entero con la CPU.
  - Decodificación del original con la GPU al recortar solo cuando se codifica con la CPU
    (`hwaccel_decode` = None); con NVENC va mejor decodificar con la CPU.
  - Fondo desenfocado a 1/4 de resolución y ampliado (`blur_scale`): 2,5 veces más rápido.
    `format=yuv420p` antes del desenfoque: con fotogramas NV12 de la GPU salía verde (v19).
  - 3 clips a la vez (`workers`). Un clip que falla ya no para los demás (`ERROR en …`).
- El análisis decodifica con la CPU (`use_hwaccel` False): en el PC de Rezi era más rápido
  (6,6 s por minuto de vídeo frente a 9,6 s con `-hwaccel auto`).
- CLI: `--codificador {auto,libx264,h264_nvenc,h264_qsv,h264_amf}`, `--hilos N`;
  `--sin-gpu` ahora fuerza libx264 y decodificación por CPU.
- Log: línea `Codificador: …`; las líneas `h:mm:ss (N s) -> archivo` salen al terminar
  cada clip (pueden salir desordenadas).
- NVENC preset `p4` y fondo recortado al centro antes de reducirlo, con ampliación
  `bilinear` (medido por el hilo de la app: 3 clips 24,3 → 20,0 s; SSIM 0,995).
- NVENC con `cq` 26: ~13 Mb/s en 1080x1920 60 fps (x264 crf 20 daba ~8,4); los Shorts
  ocupan ~2 veces más.

## 3.9.0 — 11 dic 2026 (petición de Rezi, salida v17)
- Nuevo tipo de clip **`dialogo`**: conversación dentro del juego (in-engine), aparte de
  `cine`. Se reconoce por los botones del diálogo (auto, registro, saltar…) fijos en una
  esquina: nueva señal `corner_ui` de `FixedEdgesAnalyzer` (parte fija de la esquina más
  llena, 30 % x 12 % de la pantalla). `SIGNALS_VERSION` 9: hay que volver a analizar.
- Cada escena se parte en tramos de cinemática y de diálogo (`detection.split_by_flag`,
  mínimo 15 s por tramo); con bandas negras siempre es cinemática. `--tipos` acepta `dialogo`.
- `tools/senales.py` muestra la columna `esq` (corner_ui).
- Umbral `dialogue_ui_min` 0,11 tras revisar v17 (con 0,085 salían como diálogo 4 trozos
  de cinemática). Salida v18 (desde la caché de v17).
- 91 tests.

## 3.8.0 — 11 dic 2026 (revisión de Rezi de v15, salida v16)
- Acción sin ratos parados: un tramo con más de 2 s seguidos con la imagen casi quieta
  (`scene` < 0,2) no vale (`action_calm_scene`, `action_max_calm`). Fuera la antigua accion02
  (0:08:14), con ~6 s del personaje sin hacer nada.
- 80 tests.

## 3.7.0 — 11 dic 2026 (iteración 10, salida v15)
- Segundo nivel de cinemática sin bandas: escenas con algo fijo en pantalla (subtítulos que
  se quedan, botones de diálogo, planos lentos; `fixed_edges` < 0,5) si están muy montadas
  (≥ 8 cortes cada 30 s). Recupera la gran cinemática de 0:04-0:06 y las escenas de diálogo.
- La acción no coge tramos montados: como mucho 4 cortes de plano en 30 s
  (`action_max_cuts`); jugando con HUD hay 0-4.
- 78 tests.

## 3.6.0 — 11 dic 2026 (iteración 9, salida v14)
- Bordes de las cinemáticas sin bandas: empiezan donde se fue el HUD solo si fue con un corte
  o un negro (si no, 2 s antes del primer corte: fuera la exploración/conducción previa) y
  acaban en el último corte (la vuelta al juego).
- Un trozo montado necesita al menos 5 cortes aunque dure menos de 30 s (3 cortes seguidos
  al salir de un menú no son una cinemática).
- Si una cinemática empieza con el remate del jefe, el resto ya no se pierde: se quita lo que
  ocupa el clip del jefe y sale lo demás (`planner.free_parts`).
- `tools/senales.py` muestra también `fijo` (fixed_edges) y los cortes de plano.
- 76 tests.

## 3.5.0 — 11 dic 2026 (iteración 8, salida v13)
- Nuevo `analysis/shot_cuts.py` (`ShotCutSignal`): cortes de plano con el filtro `scdet` de
  ffmpeg a 30 fps en miniatura, en una rama del mismo proceso (sin segunda lectura).
  Señal `cuts`, `SIGNALS_VERSION` 8.
- Cinemáticas sin bandas: solo los trozos sin HUD que están montados (≥ 5 cortes cada 30 s,
  partidos por planos de más de 16 s). Fuera la exploración y la conducción sin HUD.
- `FFmpeg.popen(cwd=…)` y `FFmpeg.has_filter()`; aviso si ffmpeg no trae `scdet`.
- 71 tests.

## 3.4.0 — 10 dic 2026 (iteración 7, salida v12)
- Nuevo `FixedEdgesAnalyzer`: proporción de bordes que siguen en su sitio 2 s después
  (HUD/menú), ignorando marcas de agua presentes en todo el vídeo. `SIGNALS_VERSION` 7.
- Cinemáticas también SIN bandas negras: sin bordes fijos, con la imagen en movimiento y sin
  barra de jefe (medianas de 5 s).
- 65 tests.

## 3.3.0 — 10 dic 2026 (iteración 6, salida v11)
- Nuevo `planning/dead_time.py` (`DeadTime`): segundos muertos = imagen quieta (menú, aviso,
  carga, fundido a blanco) o negro puro.
- Cinemáticas y acción sin segundos muertos en sus bordes (+1 s de transición); una
  cinemática que baja de 15 s se descarta.
- La acción descarta tramos con más de 2 s muertos (`action_max_dead`).
- El remate de jefe que acaba en un aviso quita también el segundo en que entra (`dead_lead`).
- Solo cambia la decisión de clips: la caché v6 sirve. 56 tests.

## 3.2.0 — 9-10 dic 2026 (iteración 5, salidas v8, v9 y v10)
- Golpe de gracia (`planning/boss.py`, nuevo `BossClipBuilder` separado del planificador):
  - un solo segundo negro ya no corta el remate (corte de cámara); solo un negro de ≥ 2 s;
  - si la escena se oscurece ≥ 4 s después de la barra, el clip acaba justo tras ese oscurecimiento.
- Trozos de combate: huecos de hasta 4 s sin barra pero con movimiento cuentan como combate
  (ataques especiales); una imagen quieta (menú) los parte. Para rellenar hacia atrás solo
  trozos de ≥ 5 s (`boss_fill_min_part`), sin sus últimos 3 s (`boss_fill_trim`: el menú
  abriéndose), y sin fragmentos sueltos para llegar a 30 s.
- `generar_shorts.bat` usa `py` si existe (Windows) y si no `python`. Docs con `py`.
- Herramienta `tools/senales.py`: plan y señales de la caché, sin vídeo.
- Solo cambia la decisión de clips: la caché v6 sirve. 50 tests.

## 3.1.0 — 9 dic 2026 (iteración 4, salida v7)
- Clips de jefe con varios tramos: saltan los menús de pausa (se unen con `concat`).
- Señales nuevas: `boss_seen_row` (barra vista de pasada) y `brightness`. `SIGNALS_VERSION` 6.
- El combate se alarga mientras la barra se siga viendo en su fila tras un menú largo.
- Remate de hasta 12 s, que para en imagen quieta, fogonazo, negro o cinemática.
- Cinemáticas de menos de 15 s descartadas (no compensan). CSV con columna `tramos`. 44 tests.

## 3.0.0 — 9 dic 2026 (iteraciones v3-v6)
- Barra de jefe: fina (borde contrario a 2-8 px), continua (`min_fill`), ancho 22-65 %,
  franjas 0-13 % / 80-97 %, persistente en ventana de 10 s.
- HUD del jugador por bloques de tiempo (> 80 % de los bloques de 10 min).
- Un clip por combate: une tramos con la barra en la misma fila (huecos ≤ 90 s).
- Clip de jefe = último tramo con barra visible ≥ 60 % + remate de hasta 8 s, que para en
  pantallas estáticas o cinemáticas.
- Cinemáticas: negro puro y borde nítido (los menús oscurecidos ya no cuentan); las largas
  se parten en trozos cortados en cambios de plano.
- La acción evita combates de jefe completos.
- `SIGNALS_VERSION` 5 (nueva señal `boss_row`). 34 tests.
- Estructura de proyecto: documentación en la raíz, código en `src/`, herramienta
  `tools/hojas_contacto.py` para revisar.

## 2.0.0 — 9 dic 2026
- Análisis en una sola lectura (audio + fotogramas), con GPU si está disponible. Requiere numpy.
- Detectores de barra de jefe, bandas de cine y cambio de imagen (Observer).
- Planificador: jefes → cinemáticas → acción. Clips de 30 s por defecto, sin zoom.
- Filtro de subtítulos (`min_fill`). Prefijo por defecto `SHORT`. Progreso línea a línea.

## 1.x — 9 dic 2026
- 1.0: volumen + escenas (ffmpeg), 5 clips de 50 s, 9:16 blur/crop, CSV. Solo librería estándar.
- 1.1: solo la 1.ª pista de audio, caché del análisis, `--zoom`.
