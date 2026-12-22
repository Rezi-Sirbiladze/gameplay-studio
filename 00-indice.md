# Documentación del generador de Shorts

Esta carpeta es **la carpeta de trabajo del proyecto**: la documentación en la raíz y el
código (con sus tests) en `src/`. Las próximas iteraciones se hacen sobre ella.

```
gameplay-studio/
├── 00-indice.md … 09-calibrar-por-juego.md   documentación
├── README.md        instalación y uso
├── CHANGELOG.md     cambios por versión
├── CLAUDE.md        reglas para trabajar en el proyecto
├── generar_shorts.bat   arrastrar y soltar (Windows)
└── src/             código: shorts/ (paquete), tests/, tools/, requirements.txt
```

| Documento | Para qué leerlo |
|---|---|
| [01-contexto-y-objetivo.md](01-contexto-y-objetivo.md) | Qué problema resuelve, restricciones y decisiones de partida (qué se descartó y por qué) |
| [02-arquitectura.md](02-arquitectura.md) | Módulos, patrones de diseño, flujo de datos y puntos de extensión |
| [03-algoritmos.md](03-algoritmos.md) | Cómo funciona cada detector (jefe, cinemática, acción) y qué significa cada parámetro |
| [04-historial.md](04-historial.md) | Versiones v1 → v20: qué falló en cada una, qué se cambió y con qué resultado |
| [05-como-iterar.md](05-como-iterar.md) | El ciclo generar → revisar → mejorar, comandos, caché, tests y reglas a respetar |
| [06-pendientes-y-limites.md](06-pendientes-y-limites.md) | Límites conocidos e ideas para las próximas iteraciones |
| [07-app-escritorio.md](07-app-escritorio.md) | App de escritorio (ventana para elegir el vídeo y generar): uso y arquitectura |
| [08-publicar-en-youtube.md](08-publicar-en-youtube.md) | Subir y programar en YouTube desde la app: preparación de Google Cloud (una vez), uso y límites |
| [09-calibrar-por-juego.md](09-calibrar-por-juego.md) | Qué revisar y ajustar con la primera grabación de cada juego nuevo, y el estado de cada juego |
| [CHANGELOG.md](CHANGELOG.md) | Resumen de cambios por versión |
| [CLAUDE.md](CLAUDE.md) | Reglas para cualquier sesión de Claude que trabaje en esta carpeta |
| [README.md](README.md) | Instalación y uso |

## Estado actual (22 dic 2026)

- 775 tests (motor 3.33.0 + app 0.77.1), todos en verde (desde `src`:
  `py -m unittest discover -s tests -t .`). Qué trae cada versión: [CHANGELOG.md](CHANGELOG.md).
- Probado con NTE 1, GTA III 9 (comentado), The Witcher 11 y Apex Legends 75 (por partidas).
- Vídeo de referencia: `nte 1.mkv` (2 h 26 min, 1440p60, 65 GB, 3 pistas de audio).
- Tipos de clip: `jefe`, `cine`, `dialogo` (conversación in-engine), `accion` (solo con pelea de
  verdad) y, aparte, los Shorts de fails y de bajas.
- Uso normal: la app, «Crear todo» (Shorts + resumen) y «Subir todo». Cada vídeo va en su
  carpeta dentro de la salida elegida.
- Tiempo: análisis de un vídeo nuevo ~11-14 min; con él hecho, Shorts ~1 min y resumen 2,5-4 min.

## Dónde vive

- **Carpeta de trabajo:** `%USERPROFILE%\Videos\gameplay-studio` (antes `Videos\Shorts\shorts-generator`; renombrada el 20 dic 2026). Salidas de la app: `%USERPROFILE%\Videos\gameplay-studio-salida\<vídeo>`; las pruebas, en carpetas nuevas aparte.
- **Control de versiones:** repositorio git en esta carpeta (ver `.gitignore`: sin salidas, cachés ni credenciales).
- Carpeta `Videos` ordenada (12 dic 2026):
  - `nte 1.mkv` y la última salida (`shorts_salida_v20`) siguen junto al vídeo. No mover
    el vídeo: la caché del análisis va ligada a su ruta. La app busca análisis reutilizables
    en las carpetas que están al lado del vídeo (`*/.cache`).
  - `_historial_shorts\`: salidas v2-v19 y sus logs.
  - `_pruebas_shorts\`: pruebas de la app, de los pines y de velocidad.
  - `_scripts_antiguos\`: `shorts-script` (v1), `shorts-script-v2` y su backup.
