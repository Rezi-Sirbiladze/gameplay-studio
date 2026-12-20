# 1. Contexto y objetivo

## El problema

Rezi tiene en YouTube series de gameplay (p. ej. LOTF, 27 capítulos) con vídeos de **más de
1 hora**, **sin comentarios de voz** y casi siempre **sin transcripción**. Quiere sacar Shorts
de ellos invirtiendo el mínimo tiempo posible.

## Qué se descartó y por qué

| Opción | Por qué no |
|---|---|
| Opus Clip, Vizard y similares | Eligen los momentos a partir de la voz/transcripción. Sin voz no funcionan bien. |
| Eklipse | Conectar YouTube es de pago. |
| Editar a mano | Es justo lo que se quiere evitar. |

**Decisión:** un script propio, gratis y local, con **Python + ffmpeg** (multiplataforma;
el PC de Rezi es Windows x64).

## Requisitos que han ido saliendo (en orden)

1. Detectar los momentos de acción sin voz: volumen del juego + cambios de imagen.
2. Salida vertical 9:16 (1080x1920). Por defecto con **fondo desenfocado y sin zoom**.
3. Procesar un archivo o una carpeta entera; dejar los clips en una carpeta para elegir.
4. **Clips de 30 s** (más ligeros y rápidos de generar que los 50 s iniciales).
5. **Todas las cinemáticas** ("son Shorts gratis").
6. **Todos los combates contra jefes**: en casi todos los juegos llevan una barra de vida larga.
7. **Nada específico de un juego**: el script tiene que valer para cualquier juego.
8. Mejorar por iteraciones: generar → revisar → mejorar.

## Lo que mejor funciona en el canal

Las peleas contra jefes (con el nombre del jefe en el título) son los Shorts que mejor
funcionan. Por eso los clips de jefe tienen prioridad y terminan en el remate.

## Preferencias de código de Rezi

Desarrollador Laravel. Quiere buenas prácticas y separación de responsabilidades clara,
patrones de diseño cuando tengan sentido, y código mantenible, legible y escalable.
