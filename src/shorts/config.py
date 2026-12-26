"""Configuración central del generador de Shorts.

Todos los parámetros ajustables viven aquí, en objetos inmutables,
para que el resto de módulos no tengan valores "mágicos".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import FrozenSet, Optional, Tuple

VIDEO_EXTENSIONS = (".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".ts")

CLIP_KINDS = ("jefe", "cine", "dialogo", "accion")


@dataclass(frozen=True)
class AnalysisSettings:
    """Parámetros de la fase de análisis (una sola lectura del vídeo)."""

    audio_sample_rate: int = 8000          # Hz: suficiente para medir energía.
    sharp_cutoff_hz: float = 2500.0        # Hz: lo de encima cuenta como agudo (choques de una pelea).
    max_audio_tracks: int = 4              # Pistas de audio que se miden (OBS: mezcla, juego, micro…).
    frame_fps: int = 2                     # Fotogramas/s analizados.
    frame_width: int = 640                 # Resolución de análisis (gris).
    frame_height: int = 360
    analyze_frames: bool = True            # False = solo audio (mucho más rápido).
    use_hwaccel: bool = False              # Decodificar con la GPU. Medido en el PC de Rezi
                                           # (RTX 3080, h264 1440p60): 60 s de vídeo en 6,6 s con
                                           # la CPU y 9,6 s con -hwaccel auto (bajar los fotogramas
                                           # de la GPU cuesta más que decodificarlos).
    detect_cuts: bool = True               # Medir cortes de plano (rama aparte del mismo ffmpeg).
    cut_fps: int = 30                      # Fotogramas/s para los cortes: a 2 fps un giro de
                                           # cámara y un corte se confunden.
    cut_threshold: float = 10.0            # Umbral del filtro scdet de ffmpeg (0-100).
    cut_merge: float = 1.0                 # Detecciones a menos de esto (s) = un solo corte.
    filter_threads: int = 8                # Hilos para los filtros (-filter_complex_threads).
                                           # Sin esto ffmpeg usaba ~3 de 16 hilos (PC de Rezi).
    skip_deblock: bool = True              # Decodificar sin el filtro antibloques de h264
                                           # (-skip_loop_filter all): medido en el PC de Rezi
                                           # (16 dic, 2 min de nte 1): 14,2 → 12,7 s, mismos 55
                                           # cortes y fotogramas casi iguales (diferencia media
                                           # 0,39 de 255) a 640x360. No vale saltarse fotogramas
                                           # (-skip_frame noref): −35 % pero cambia los cortes.
    gpu_decode: bool = True                # Si la GPU sabe decodificar el vídeo (NVIDIA: cuvid),
                                           # se reparte con la CPU. PC de Rezi (nte 1, 2 h 26 min):
                                           # 20,3 → 11,2 min; mismos Shorts (un jefe empieza 2 s antes).
    chunk_seconds: int = 300               # Trozos que se van repartiendo la CPU y la GPU.
    gpu_min_seconds: int = 300             # Vídeos más cortos: no compensa arrancar dos ffmpeg.
    detect_blacks: bool = True             # Apuntar las pantallas negras de paso (misma miniatura que los
                                           # cortes, casi gratis): los montajes ya no releen cada trozo
                                           # para quitarlas (~45 s menos en el resumen de nte 1).


@dataclass(frozen=True)
class DetectionSettings:
    """Cómo convertir señales por segundo en eventos (jefes, cinemáticas)."""

    boss_min_duration: int = 20            # Un combate de jefe dura al menos esto (s) CON barra.
    boss_max_gap: int = 8                  # Huecos sin barra que se toleran (remates, animaciones).
    boss_merge_gap: int = 90               # Une tramos con la barra en la misma fila separados
                                           # por hasta esto (s): un solo combate (cargas, reintentos).
    boss_seen_gap: int = 150               # Tras el último tramo seguro, sigue el combate si la barra
                                           # vuelve a VERSE (aunque sea de pasada) antes de esto (s):
                                           # menús de pausa largos en mitad del combate.
    boss_max_still: float = 0.5            # Más de esta parte del combate con la imagen quieta: no es
                                           # un combate, es un mapa o un menú con un borde de barra.
    boss_min_hud: float = 0.5              # En un vídeo con HUD, un combate se juega con el HUD a la vista
                                           # en al menos esta parte de los segundos con barra: menús, tablas
                                           # y ver jugar a otro (Apex 75: 9 «jefes», ≤ 0,34) no lo son.
    boss_min_run: int = 15                 # Y con algún rato seguido con barra (huecos cortos aparte) de
                                           # al menos esto (s): la brújula de Apex parecía una barra a
                                           # ratos de 12 s que juntos pasaban del mínimo.
    boss_min_part: int = 3                 # Trozo mínimo de combate (s): el final del combate.
    boss_fill_min_part: int = 5            # Trozo mínimo (s) para rellenar hacia atrás: los trozos
                                           # más cortos dan un Short a saltos y suelen ser la
                                           # animación de un menú que se abre o se cierra.
    boss_fill_trim: int = 3                # A esos trozos se les quitan los últimos segundos: si
                                           # el combate se interrumpió, suele ser porque se abrió
                                           # un menú, y su animación de entrada deja ver la barra.
    boss_part_gap: int = 4                 # Segundos sin barra pero CON movimiento entre dos
                                           # avistamientos (ataques especiales, la barra tapada por
                                           # efectos) que siguen contando como combate.
    boss_tail: int = 12                    # Golpe de gracia: hasta estos segundos tras la última barra.
    boss_static_scene: float = 0.06        # El remate se corta si la imagen se queda quieta
                                           # (menú, aviso de recompensa): cambio de imagen < esto.
    boss_flash_bright: float = 0.92        # ...o si llega un fogonazo blanco (brillo > esto).
    boss_flash_dark: float = 0.06          # Negro puro (brillo < esto)...
    boss_black_min: int = 2                # ...que dura al menos esto (s): fundido a negro, se corta.
                                           # Un solo segundo negro es un corte de cámara del remate.
    boss_dip_dark: float = 0.15            # Oscurecimiento (brillo < esto) con el que termina la
    boss_finisher_min: int = 4             # animación de muerte, si llega al menos esto (s) tras la
                                           # última barra; se incluye en el clip y ahí acaba.
    dead_scene: float = 0.06               # Segundo "muerto": imagen quieta (menú, aviso, pantalla de
    dead_black: float = 0.06               # carga, fundido a blanco) o negro puro. Ninguno de estos al
    dead_pure_black: float = 0.025         # Un segundo oscuro (< dead_black) que SE MUEVE no está muerto
    dark_reference: float = 0.2            # (Witcher 1 de noche, peleas a brillo 0,05): solo el negro
                                           # puro lo está. En la penumbra la imagen cambia menos aunque
                                           # pase lo mismo: el cambio se mide como si tuviera este brillo.
    fight_sharp_ratio: float = 3.0         # Pelea por el sonido: los agudos del juego (`sharp`) a más de
                                           # esto × lo normal del vídeo (mediana jugando). Witcher 1: peleas
                                           # 3-5×; andar o la taberna, 1-2×.
    fight_sharp_window: int = 9            # s de media móvil de los agudos (un golpe suelto no es pelea).
    fight_live_share: float = 0.6          # De esa ventana, al menos esta parte jugando (sin menús ni cargas).
    fight_join: int = 30                   # Une tramos de pelea separados por hasta esto (s): la misma pelea.
    fight_min_sharp: int = 15              # Una pelea tiene al menos estos segundos agudos (Witcher: andar
                                           # por la ciudad daba rachas de 6-7 s; las peleas, 30 o más).
    fight_hit_share: float = 0.1           # …y en al menos esta parte de sus segundos suena algún golpe seco
                                           # (`shots`). Witcher 1 y Apex: 18-60 %. GTA 3 (22 dic): el motor de
                                           # la avioneta, la lluvia o los neumáticos suenan agudos pero sin un
                                           # solo golpe (0 %) y no son peleas. Sin la señal (cachés viejas), no se mira.
    shot_second: int = 2                   # Tiroteo por el sonido: segundos con al menos estos golpes secos
    shot_join: int = 3                     # (`shots`), unidos si hay hasta estos s sin ellos,
    shot_peak: int = 6                     # con algún segundo de ráfaga (Apex 75: antes de una baja, 5-13;
    shot_total: int = 14                   # andando, 0-1) y estos golpes en total.
    video_hud_share: float = 0.3           # El vídeo «tiene HUD» si se ve en al menos esta parte de los segundos.
    fight_hud: float = 0.5                 # Jugando = HUD visible por encima de esto (si el vídeo tiene HUD).
    edge_window: int = 4                   # principio ni al final de un Short: se recortan si caen en
                                           # sus primeros o últimos `edge_window` s (cine y acción).
    dead_lead: int = 1                     # Al cortar junto a un tramo muerto se quitan también estos
                                           # segundos: la animación del menú/aviso o el fundido.
    cinematic_min_duration: int = 15       # Menos de esto no compensa como Short.
    cinematic_fixed_max: float = 0.25      # Cinemática SIN bandas: casi ningún borde fijo (no hay
    cinematic_scene_min: float = 0.10      # HUD ni menú: `fixed_edges` < esto), la imagen cambia
    cinematic_smooth: int = 5              # (`scene` ≥ esto) y no hay barra de jefe. Ambas señales
                                           # se suavizan con la mediana de `cinematic_smooth` s.
    cinematic_min_cuts: float = 5.0        # Cinemática SIN bandas: al menos estos cortes de plano
                                           # cada 30 s. Jugando sin HUD (explorar, conducir) la
                                           # cámara es un plano continuo: 0-4 cortes cada 30 s.
    cinematic_ui_fixed_max: float = 0.5    # Segundo nivel: escenas con algo fijo en pantalla
    cinematic_ui_min_cuts: float = 8.0     # (subtítulos largos, botones de diálogo, planos lentos)
                                           # valen si están MUY montadas: ≥ esto cortes/30 s.
    cinematic_hud_video_min: float = 0.6   # Tercer camino (GTA 3: sin bandas y planos oscuros y quietos
    cinematic_hud_max: float = 0.3         # que no dan cortes): el HUD del vídeo desaparece. Solo en
    cinematic_hud_scene_min: float = 0.03  # vídeos con HUD claro (mediana de `hud` ≥ el 1.º); sin HUD
                                           # (`hud` < el 2.º, mediana de `cinematic_smooth` s) al menos
                                           # `cinematic_min_duration` s y con la imagen viva (mediana
                                           # de `scene` ≥ el 3.º: un menú está quieto). En gta3 9:
                                           # jugando ~0,9; cinemáticas 0,03-0,07; menú 0,013 de cambio.
    cinematic_silence_db: float = -60.0    # …y sin ser una pausa: el juego en pausa (el mapa, gta3 10 a
                                           # 55:36) deja el sonido a cero (mediana -90; cinemáticas -29
                                           # a -47)…
    cinematic_frozen: int = 4              # …ni un menú: estos s seguidos con TODA la imagen fija.
    cinematic_frozen_edges: float = 0.95   # (bordes fijos ≥ esto y sin cambio: menú de gta3 10 a 35:32)
    away_silence_db: float = -55.0         # Fuera del juego (mapa, «¿reintentar?», carga): un rato sin HUD con
                                           # algún segundo así de callado (gta3 10: de -59 a -90).
    dialogue_ui_min: float = 0.11          # Conversación in-engine: la esquina con botones fijos
                                           # (`corner_ui`) tiene al menos esto. Medido en `nte 1`
                                           # (mediana por clip): conversaciones 0,116-0,166;
                                           # cinemáticas 0,053-0,108 (icono de saltar ~0,05, más
                                           # paisaje quieto en una esquina).
    dialogue_smooth: int = 9               # Mediana de estos segundos para decidir cada segundo.
    cinematic_max_shot: int = 16           # Más de esto (s) sin cortes = juego: parte el tramo.
    cinematic_shot_margin: int = 10        # Para contar cortes/30 s: el primer y el último plano
                                           # duran como mucho esto (s).
    cinematic_transition: int = 3          # Corte o negro a ± esto (s) del borde del tramo sin HUD
                                           # = la cinemática empieza (o acaba) justo ahí.
    cinematic_lead: int = 2                # Si no, empieza esto (s) antes del primer corte.
    cinematic_max_gap: int = 3
    cinematic_max_duration: int = 60       # Las cinemáticas más largas se parten en trozos de hasta esto.
    cinematic_cut_search: int = 8          # Busca el cambio de plano a ± estos segundos del corte ideal.


@dataclass(frozen=True)
class Zone:
    """Una parte de la imagen: ancho, alto y dónde empieza (fracciones, 0-1)."""

    width: float
    height: float
    left: float
    top: float

    @property
    def crop(self) -> str:
        """La expresión de `crop` de ffmpeg."""
        return f"iw*{self.width:g}:ih*{self.height:g}:iw*{self.left:g}:ih*{self.top:g}"


@dataclass(frozen=True)
class KillSettings:
    """Cómo se leen en pantalla tus bajas (ver `analysis.kill_reader`)."""

    block: int = 60                        # Se lee por trozos de esto (s)...
    block_min_playing: float = 0.2         # ...con al menos esta parte jugando (con el HUD a la vista).
    probe_blocks: int = 8                  # Primero los de más disparos: sin una baja ahí, no se sigue.
    every: float = 2.0                     # Un fotograma cada tanto: el aviso dura 3-4 s...
    closer_shots: int = 2                  # ...pero a veces se tapa antes (otra ventana, el inventario): si has
                                           # disparado o han sonado estos golpes secos, se mira también el de en medio.
    width: int = 1280                      # Ancho al que se lee: el aviso mide un 2,5 % del alto.
    center: Zone = Zone(0.5, 0.36, 0.25, 0.49)       # La franja central baja: ahí salen los avisos.
    feed: Zone = Zone(0.3125, 0.17, 0.6875, 0.075)   # Arriba a la derecha, el registro de bajas...
    ammo: Zone = Zone(0.1875, 0.17, 0.8125, 0.83)    # ...y abajo a la derecha, las balas. Las dos van en
                                           # una fila bajo la franja: juntas, igual de anchas que ella.
    workers: int = 5
    burst_shots: int = 3                   # Sin ráfagas de disparos (segundos con estos golpes secos)...
    min_bursts: int = 10                   # ...al menos estas en todo el vídeo, no hay bajas que leer.
                                           # Apex 75: 613; NTE 1: 344; Witcher 1: 174; GTA 3 9: 0.
    min_hud: float = 0.47                  # Baja tuya = con tu HUD a la vista (media de ±`hud_around` s).
    hud_around: int = 4                    # Ver jugar a otro da 0,43 y la repetición de cómo caes, 0,24;
                                           # las tuyas, de 0,51 para arriba (Apex 75, 15 avisos).


@dataclass(frozen=True)
class ScoringSettings:
    """Pesos y reglas para elegir los tramos de acción."""

    clip_duration: int = 30                # Segundos de cada Short de jefe/acción.
    action_clips: int = 3                  # Shorts de "acción" extra por vídeo.
    min_gap: int = 10                      # Separación mínima entre clips (s).
    skip_start: int = 30                   # Ignorar intro (s) para los de acción.
    skip_end: int = 30                     # Ignorar final (s) para los de acción.
    intense_percentile: float = 0.70       # Umbral de "segundo intenso".
    action_max_dead: int = 2               # Un tramo de acción con más segundos muertos (menús,
                                           # avisos, cargas) que esto no vale.
    action_max_cuts: int = 4               # Ni con más cortes de plano que esto: jugando con HUD
                                           # hay 0-4 cada 30 s; más es una cinemática montada.
    action_calm_scene: float = 0.2        # Segundo "parado": la imagen casi no cambia.
    action_max_calm: int = 2               # Más segundos parados seguidos que esto = el personaje
                                           # no hace nada: el tramo no vale como acción.
    weight_loudness: float = 0.45          # Volumen medio del tramo.
    weight_sustained: float = 0.35         # % de segundos intensos (acción sostenida).
    weight_scenes: float = 0.20            # Cuánto cambia la imagen.
    # Vídeos comentados (la voz en su propia pista): tus reacciones también cuentan.
    weight_reaction: float = 0.25          # Extra por reaccionar en el tramo (gritos, «¡ostras!»).
    reaction_db: float = 6.0               # Reacción = la voz sube esto sobre tu tono de ese rato...
    reaction_window: int = 60              # ...(mediana de lo que hablas ±60 s: si al principio
                                           # hablas más alto, no gana todo el principio).
    reaction_full: int = 4                 # Segundos de reacción que dan el extra entero.
    speech_snap: int = 3                   # Un clip no empieza ni acaba a media frase: se mueve
                                           # el borde hasta 3 s a un silencio de la voz.
    # Exclamaciones: tus palabras de reacción dichas sueltas («¡ostras!», «backflip»), aunque no
    # grites. Rezi (18 dic): el backflip del 26:51 de gta3 9 no salía (coche casi sin ruido y
    # «backflip» dicho tranquilo). Se editan en la app («Tu voz»).
    # Sacadas del comentario de gta3 9 (19 dic): las que más dices justo cuando pasa algo
    # (≥ 67 % de las veces con ruido del juego o tu voz subiendo; al hablar en general, 55 %).
    # Fuera «increíble» y «joder» (40 % y 33 %: comentario) y «perfecto» (53 %: muletilla).
    reaction_words: Tuple[str, ...] = ("backflip", "ostras", "vaya", "dios", "madre mía", "hostia",
                                       "what the fuck", "mierda", "cuidado", "corre", "locura",
                                       "qué ha pasado", "qué susto", "pero qué", "ni de coña",
                                       "no pasa nada", "aguanto", "dale caña", "flipas", "casi")
    weight_words: float = 0.6              # Extra por exclamación en el tramo...
    words_full: int = 2                    # ...entero con 2.
    exclamation_max_words: int = 3         # «Suelta» = en una frase de hasta 3 palabras: «ostras
                                           # a ver» sí; «increíble que cloud ha…» (comentario) no.
    exclamation_pause: float = 0.6         # Una pausa así separa frases.
    extra_min_share: float = 0.7           # Un Short de relleno: al menos esto de la puntuación del
                                           # mejor, o `words_full` exclamaciones en él.
    fill_when_commented: bool = True       # Vídeo comentado (con exclamaciones): tras los
                                           # `action_clips` mejores, más acción hasta llenar el
                                           # máximo de Shorts (Rezi: «si salen 8 me faltan 2»).
    # Tus bajas, si el juego las anuncia (`planning.kills`): son lo que de verdad ha pasado.
    weight_kill: float = 0.6               # Extra por baja en el tramo...
    kills_full: int = 2                    # ...entero con 2.
    kill_lead: int = 6                     # La baja cuenta si se ven al menos estos s de antes...
    kill_tail: int = 3                     # ...y estos de después.
    kill_hud_gone: float = 0.25            # Sin el HUD (por debajo de esto) es el inventario o la tabla
                                           # del final: segundos muertos en un Short con bajas.
    kills_min: int = 3                     # Con al menos estas bajas en el vídeo, un Short de acción
                                           # tiene que llevar `kills_short`, y se hacen hasta llenar el máximo.
    kills_short: int = 2                   # Bajas tuyas que necesita ese Short: una racha. Rezi (22 dic, Apex):
                                           # «si no es algo flipante no tiene sentido», «2 kills seguidas o
                                           # más mejor»; una suelta no es un Short. Sin rachas, ninguno.
    streak_gap: int = 20                   # La racha sale entera: otra baja a menos de esto (s) de la primera o de
                                           # la última del tramo lo alarga (Rezi, Apex 78: «se corta, falta
                                           # otro kill»: la tercera era 19 s después)...
    streak_max: int = 75                   # ...hasta esta duración (s).
    # Peleas por el sonido (`planning.fights`): si el vídeo las tiene, son la acción de verdad.
    fight_overlap: int = 10                # Un Short de acción tiene que pillar al menos estos s de
                                           # pelea... (Rezi, 22 dic, Witcher 1: de 7, cinco «no tienen
                                           # sentido, no hay acción»: andar, la taberna; las otras dos
                                           # eran las peleas). Sin peleas en el vídeo, no se pide.
    fight_same: int = 30                   # Ratos de pelea a menos de esto (s): la misma pelea, un Short.
    action_window: int = 900               # Sin peleas ni bajas que lo digan, la acción se elige por el
    action_per_window: int = 2             # ruido: como mucho estos Shorts en este rato (s). En gta3 10,
                                           # 6 de 7 eran intentos de la misma misión, casi iguales. Uno
                                           # en el que reaccionas mucho (`fight_free_words`) no cuenta.
    fight_free_words: int = 3              # ...salvo que te oigas reaccionar mucho en él (GTA: el
                                           # backflip). Witcher: los rechazados tenían 1 exclamación.
    # Puntuación de cinemáticas y diálogos (0-1): cuál se entiende mejor suelto en un Short.
    scene_weight_context: float = 0.40     # Escena entera (1) > su primer trozo (0,6) > un trozo
                                           # de en medio (0,3): sin el principio no se entiende.
    scene_weight_loudness: float = 0.25    # Volumen medio (música, golpes, gritos) frente al vídeo.
    scene_weight_motion: float = 0.15      # Cuánto cambia la imagen frente al resto del vídeo.
    scene_weight_length: float = 0.20      # Duración cómoda para un Short.
    scene_ideal_min: int = 20              # Duración cómoda (s): más corta se queda en nada...
    scene_ideal_max: int = 50              # ...y más larga cansa.


@dataclass(frozen=True)
class SelectionSettings:
    """Cuántos Shorts salen por vídeo: solo los mejores, no todo lo que se encuentra.

    Orden: los jefes SIEMPRE (aunque pasen del máximo); después las mejores cinemáticas y
    diálogos, hasta su tope; y si aún queda hueco, la acción, la última.
    """

    max_shorts: int = 0                    # Máximo por vídeo. 0 = todos (como antes).
    max_cinematics: int = 2                # Tope de cinemáticas (las de mejor puntuación).
    max_dialogues: int = 3                 # Tope de diálogos.
    scene_spacing: int = 120               # Entre dos escenas elegidas, al menos esto (s): que no
                                           # salgan dos trozos del mismo momento de la historia.


@dataclass(frozen=True)
class RenderSettings:
    """Parámetros de la conversión a vertical 9:16."""

    width: int = 1080
    height: int = 1920
    mode: str = "blur"                     # "blur" (fondo desenfocado) o "crop".
    scene_mode: str = ""                   # Cinemáticas y conversaciones: "blur", "crop" o "" (= `mode`).
                                           # Rezi (18 dic): en GTA 3 los personajes hablan en los
                                           # laterales y el recorte enseñaba un hombro y medio subtítulo.
    zoom: float = 1.0                      # Solo blur: 1.0 = vídeo entero; >1 acerca y recorta laterales.
    crf: int = 17                          # Calidad x264 (menor = mejor).
    preset: str = "veryfast"
    encoder: str = "auto"                  # "auto" (GPU si la hay, si no libx264), "libx264",
                                           # "h264_nvenc", "h264_qsv" o "h264_amf".
    gpu_quality: int = 19                  # Calidad de los codificadores de GPU (menor = mejor). Rezi
                                           # (23 dic): «la calidad quiero el original o casi»; con 26 se
                                           # perdían las texturas (muros, suelo).
    hwaccel_decode: Optional[bool] = None  # Decodificar el original con la GPU al recortar.
                                           # None = solo si se codifica con la CPU: con x264
                                           # libera CPU (14 → 11 s), pero con NVENC y 3 a la
                                           # vez va un 10 % más lento (PC de Rezi).
    workers: int = 3                       # Clips que se codifican a la vez.
    gpu_decode_slots: int = 2              # De esos, cuántos decodifica la GPU (`*_cuvid`, ver
                                           # shorts/gpu_decode.py) en vez de la CPU, que ya va
                                           # llena. 0 = todos con la CPU. PC de Rezi (ronda 7):
                                           # 2 de 3 = Shorts 62 → 59 s, resumen 143 → 140 s.
    transition_workers: Optional[int] = None  # Transiciones de los montajes a la vez (None = como
                                           # `workers`); casi todo es arrancar ffmpeg (ronda 7).
    audio_bitrate: str = "160k"
    blur_strength: int = 25                # Desenfoque del fondo, en píxeles de la salida.
    blur_scale: int = 4                    # El fondo se desenfoca a 1/4 de resolución y se
                                           # amplía: se ve igual y es ~2,5 veces más rápido.
    video_fade: float = 0.0                # Fundido a negro (s) al principio y al final de cada
                                           # clip. 0 en los Shorts; los montajes lo usan para
                                           # pasar de un trozo a otro sin saltos.


@dataclass(frozen=True)
class SpeechSettings:
    """La voz de un vídeo comentado (pista aparte del micro): subtítulos en los Shorts."""

    subtitles: bool = False                # Poner lo que dices como subtítulos en los Shorts.
    model: str = "large-v3-turbo"          # Modelo de Whisper: rápido en GPU y bueno en español.
    language: str = "es"                   # Idioma del comentario ("" = que lo adivine).
    device: str = "auto"                   # "auto" (GPU si puede), "cuda" o "cpu".


@dataclass(frozen=True)
class Settings:
    """Agrupa toda la configuración de una ejecución."""

    output_dir: Path = Path("shorts_salida")
    prefix: str = "SHORT"
    dry_run: bool = False                  # Solo analiza y genera el informe.
    kinds: FrozenSet[str] = frozenset(CLIP_KINDS)
    analysis: AnalysisSettings = field(default_factory=AnalysisSettings)
    detection: DetectionSettings = field(default_factory=DetectionSettings)
    scoring: ScoringSettings = field(default_factory=ScoringSettings)
    selection: SelectionSettings = field(default_factory=SelectionSettings)
    render: RenderSettings = field(default_factory=RenderSettings)
    speech: SpeechSettings = field(default_factory=SpeechSettings)
    kills: KillSettings = field(default_factory=KillSettings)
