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
- **Validado con un solo juego** (`nte 1`). Falta probar con LOTF y otros.
- El análisis de un vídeo 1440p60 de 2,5 h tarda ~25 min: el cuello de botella es decodificar.

## Ideas para próximas iteraciones

- [ ] **Probar con capítulos de LOTF** (barra de jefe abajo) y otro juego distinto.
- [ ] **Nombre del jefe en el título:** OCR del texto encima de la barra (los Shorts con el
      nombre del jefe son los que mejor funcionan).
- [ ] **Velocidad del análisis** (~16-25 min el vídeo de 2,5 h; el render ya va con GPU):
      decodificar y escalar en la GPU (`scale_cuda`; la primera prueba falló) o analizar
      a 1 fps cuando no hace falta más.
- [ ] **Modo carpeta en paralelo:** analizar el siguiente vídeo mientras se renderiza el actual.
- [ ] **Hojas de contacto automáticas** al terminar (`--revision`).
- [ ] **Subir a YouTube** como privados con el título `<PREFIJO> #<capítulo>` para que
      luego se programen.
