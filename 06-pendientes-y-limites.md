# 6. Límites conocidos e ideas

## Límites

- **Vídeo casi entero de un solo jefe:** si la barra aparece en más del 80 % de los bloques
  de 10 min, se toma por HUD del jugador y se descarta.
- **Barras raras:** si un juego pone la barra del jefe en un lateral, en vertical o sin un
  borde que contraste con el fondo, no se detecta (habría que ajustar `BossBarAnalyzer`).
- **Cinemáticas sin bandas:** falta de HUD (`fixed_edges`) + montaje (≥ 5 cortes de plano
  cada 30 s). Una cinemática de planos muy largos (diálogo con 1-2 planos en 30 s) no sale;
  un juego con cámara que salta de plano (cámaras fijas tipo survival horror) podría colarse.
  Si un vídeo es casi todo juego con el HUD en ≥ 97 % de los fotogramas, el HUD se tomaría
  por marca de agua. Necesita ffmpeg ≥ 4.4 (filtro `scdet`); si no, solo cinemáticas con bandas.
- **Escenas de diálogo** (v15) salen si están muy montadas; desde v17 como tipo `dialogo`
  si tienen botones fijos en una esquina. Para no sacarlas: `--tipos jefe,cine,accion`.
  Una conversación sin botones en pantalla sale como `cine`; una cinemática con un icono
  grande fijo en una esquina podría salir como `dialogo`.
- **Jefe que muere en una cinemática:** el clip de jefe no tiene remate, pero la
  cinemática sale aparte.
- **Probado con cuatro juegos** (dic 2026): NTE 1, GTA III 9 (comentado, con voz aparte),
  The Witcher 11 y Apex Legends 75 (por partidas). Un juego nuevo puede necesitar calibrar
  (ver `09-calibrar-por-juego.md`); para ver si una regla cambia otros juegos:
  `src/tools/comparar_juegos.py`.
- El análisis de un vídeo nuevo tarda ~11-14 min (NTE 1): CPU y GPU al 100 %, el cuello de
  botella es decodificar. Con el análisis hecho, Shorts ~1 min y resumen 2,5-4 min.
- **Nombres de NPC sin subtítulos con nombre** (las conversaciones de Witcher): no se leen.
  Con Google Cloud Vision se podría; aparcado (pide prepago).
- **Estrenos:** la API de YouTube no deja marcar un vídeo como estreno; se marca a mano en Studio.
- **Capítulos de menos de 30 s** (p. ej. cinemáticas de 15-29 s) se unen al vecino a propósito.

## Ideas para próximas iteraciones

- [x] **Probar con otros juegos:** GTA III, The Witcher y Apex (dic 2026). Falta LOTF (barra abajo).
- [x] **Nombre del jefe en el título:** OCR junto a la barra (app 0.18); también el enemigo en
      los Shorts de acción (app 0.76).
- [ ] **Velocidad del análisis** (~11-14 min; el render ya va con GPU). Probado y descartado:
      `scale_cuda`, cuvid a 640×360 y `-skip_frame noref` (cambian los cortes), dos ffmpeg a la
      vez, leer las bajas con la GPU (más lento).
- [ ] **Modo carpeta en paralelo:** analizar el siguiente vídeo mientras se renderiza el actual.
- [ ] **Hojas de contacto automáticas** al terminar (`--revision`).
- [x] **Subir a YouTube y programar** (app 0.17 en adelante: «Subir todo»).
- [ ] **Nombres de zona validados con la wiki del juego** (Fandom API), opcional.
