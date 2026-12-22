# 5. Cómo seguir iterando

El ciclo que funcionó: **generar → revisar → mejorar → volver a generar**.

## 1. Generar

Desde `src/`:

```powershell
py -m shorts "%USERPROFILE%\Videos\nte 1.mkv" -o "%USERPROFILE%\Videos\pruebas\salida_vN" --prefijo NTE
```

- Usa una carpeta de salida nueva en cada iteración (`_v7`, `_v8`…) para poder comparar.
- La caché vive en `<salida>\.cache`. Para reutilizar el análisis de otra iteración, copia
  su `.cache` a la salida nueva: si `SIGNALS_VERSION` y los ajustes de análisis no cambiaron,
  se salta la parte lenta (~6 min en lugar de ~30).
- `--solo-analizar` escribe el informe sin generar vídeos: útil para ver la lista de clips al momento.

## 2. Revisar

```powershell
py tools\hojas_contacto.py "%USERPROFILE%\Videos\pruebas\salida_vN"
```

Crea `<salida>\_revision\<clip>.jpg` con 10 fotogramas (uno cada 3 s) del vídeo horizontal
recortado del centro. Para cada clip apunta:

- **jefe:** ¿es un jefe real? ¿termina en el remate? Si es falso, **qué elemento de la
  pantalla se confundió con la barra** (posición, grosor, ancho).
- **cine:** ¿es una cinemática o un menú? ¿empieza y termina bien?
- **dialogo:** ¿es una conversación dentro del juego (con los botones del diálogo)?
- **accion:** ¿es acción de verdad? ¿repite algo de otro clip?

Resume en una tabla (como en [04-historial.md](04-historial.md)) y añade una fila a la tabla de métricas.

## 3. Mejorar

- **Si solo hay que cambiar qué clips se eligen** (jefes, cinemáticas, acción), afina sobre
  la caché sin tocar el vídeo: `py tools\senales.py "<salida>\.cache\<video>.json"` imprime
  el plan, y con `--desde 0:43:20 --hasta 0:43:45` las señales segundo a segundo de ese tramo.
  Compáralo con lo que se ve en los fotogramas y ajusta hasta que cuadre.
- **Probar el cambio en todos los juegos antes de darlo por bueno:** `py tools\comparar_juegos.py
  "<salida>\nte 1" "<salida>\gta3 9" "<salida>\witcher1 11" "<salida>\apex 75"` lista los Shorts
  que saldrían en cada uno desde sus cachés (en segundos). Guarda la salida antes y después del
  cambio y compáralas: una regla afinada con un solo juego puede estropear otro (motor 3.30.2:
  la de peleas cambió los 7 Shorts de acción de GTA 3 a peor). `--sin-peleas` apaga la regla de
  peleas por el sonido.
- **Medir antes de cambiar:** extrae el fotograma problemático del vídeo original a
  640x360 en gris y pásalo por el analizador para ver qué filas disparan y con qué valores.
- **Cambios genéricos siempre** (ver [CLAUDE.md](CLAUDE.md)): nada de colores, textos ni
  posiciones de un juego concreto.
- Si cambia lo que produce un analizador, **sube `SIGNALS_VERSION`** en `analysis/signals.py`.
  Si solo cambian el planificador o `detection.py`, no hace falta: la caché sigue valiendo.
- Cada regla nueva lleva **un test** con fotogramas o señales sintéticas que falle sin la regla.

## 4. Verificar y registrar

```powershell
cd src
py -m unittest discover -s tests -t .
```

- Todos los tests en verde.
- Apunta la iteración en [04-historial.md](04-historial.md) y en [CHANGELOG.md](CHANGELOG.md),
  y sube `__version__` en `src/shorts/__init__.py`.
- Haz un commit en git con el cambio (`git add -A` y `git commit`).
