# 8. Publicar en YouTube (pestaña «Publicar»)

Cierra el flujo: **grabas → metes el vídeo en la app → saca los Shorts y los capítulos →
la app lo sube todo a tu canal y lo deja programado**.

- Sube el **vídeo completo** con tu texto y los **capítulos** (pestaña «Pines y capítulos») en
  la descripción, y sus **Shorts** (los automáticos y los de pines de la carpeta de salida).
- Calendario: **«Shorts al día»** (Calendario, 3 por defecto; Rezi, 17 dic 2026: uno al día
  eran 40 días para 4 capítulos). El último del día sale a las 20:00 (hora de Madrid) y los
  demás cada 3 h antes (3 al día: 14:00, 17:00 y 20:00). Lo que no llena un día se reparte:
  10 Shorts a 3 al día = 4 + 3 + 3 (el día de más, al principio); 11 = 3 + 3 + 3 + 2; nunca
  más de los que caben desde las 00:00 (con 6 al día, 8 Shorts = 4 + 4). Se empieza
  el día siguiente al último Short que ya tienes programado en el canal (lo mira la app). El
  vídeo completo sale **a la vez que su primer Short** (decisión de Rezi, 12 dic 2026); se
  puede cambiar a «un día antes» (a las 20:00) o «en cuanto se suba». Si el vídeo completo ya
  está en YouTube con fecha, ese día solo se usan las horas de después de su estreno.
- Resumen y montajes: repartidos entre los días de los Shorts, nunca el mismo día que el capítulo
  (tampoco cuando no se sube ningún Short, como en Apex).
- ¿Subes tú el vídeo completo desde YouTube Studio (suele ir más rápido)? En «Vídeo completo»
  elige **«Ya está en YouTube (lo subí yo)»** y pega su enlace. La app lee su título y fecha,
  no lo vuelve a subir, pone ese enlace en los Shorts y no programa ningún Short antes de que
  se publique (si es un **estreno**, cuenta el día del estreno). Los capítulos los pegas tú en
  su descripción («Copiar»): la app no edita vídeos con fecha o públicos.
- **Lista y etiquetas de cada juego**: sube tú el **primer capítulo** («NTE #1») con sus
  etiquetas y en la lista del juego. En los siguientes («NTE #2»…), la app busca en el canal el
  capítulo anterior y usa su lista y sus etiquetas para el capítulo, el resumen y los Shorts
  (en cada Short, además, el jefe, el enemigo o quién habla). En Configuración › Publicar › «En YouTube»
  puedes escribir otra lista o más etiquetas.
- **Miniatura del resumen**: la misma de la serie (la del vídeo completo si ya está en YouTube;
  si no, la del capítulo anterior) con «RESUMEN #N» grande. La hace y la pone la app sola.
- Los títulos tienen que acabar en la serie y el número: «Episodio · ARC Raiders #3» (el
  primero puede ir sin número).
- Todo sale declarado **sin promoción de pago**, **sin contenido alterado o sintético (IA)** y
  **no es para niños**. Los Shorts y montajes llevan **miniatura** (un fotograma): se pone al
  final, cuando YouTube los ha procesado (se espera hasta 20 min; si no, se avisa).
- Todo se sube **privado con fecha**: YouTube lo publica solo ese día a esa hora.
- Títulos propuestos: el vídeo completo con el título que escribas («LOTF #13»); los Shorts
  numerados («LOTF #13 1», «LOTF #13 2»…) y los de jefes con nombre en los capítulos, con el
  nombre del jefe («Congregador de Carroña | LOTF #13»); si aún no tiene nombre sale «Jefe 2 |
  LOTF #13» y un aviso. Los de acción, con el enemigo si el juego escribe su nombre sobre él
  («Ghoul · The Witcher #11»); en juegos por partidas no, serían otros jugadores. Cada fila lleva una miniatura y el momento del vídeo («40:17»): doble
  clic en ellos para ver el Short. Doble clic en el título para cambiarlo.
- Cada Short lleva en la descripción «Vídeo completo: https://youtu.be/…» (se puede quitar).
- **Nunca sube dos veces lo mismo:** cada vídeo subido se apunta al terminar. Si cancelas o
  se va internet, vuelve a pulsar «Subir y programar» y sigue por donde iba (el vídeo que
  estaba a medias empieza de nuevo).

## Preparación (una sola vez, ~10 min)

YouTube solo deja subir con una «app» registrada a tu nombre en Google Cloud. Es gratis.

1. **Proyecto.** Entra en <https://console.cloud.google.com/> con la cuenta de Google de tu
   canal. Arriba, en el selector de proyectos → **Proyecto nuevo** → nombre «Generador de
   Shorts» → **Crear**. Comprueba que queda seleccionado arriba.
2. **Activar la API.** Menú ☰ → **APIs y servicios → Biblioteca** → busca
   **YouTube Data API v3** → **Habilitar**.
3. **Pantalla de permisos.** Menú ☰ → **Google Auth Platform** (o «APIs y servicios →
   Pantalla de consentimiento de OAuth») → **Empezar**:
   - Nombre de la app: «Generador de Shorts». Correo de asistencia: el tuyo.
   - Público: **Externo**. Información de contacto: tu correo. Acepta y **Crear**.
4. **Tú como usuario.** En **Público** (Audience) → **Usuarios de prueba** → **Add users** →
   tu correo (el de la cuenta del canal) → Guardar.
   - Opcional: en esa misma página, **Publicar app** (pasa a «En producción»). Así el permiso
     no caduca. Si el botón sale desactivado, no pasa nada: se queda en «Prueba» y Google
     pide conectar otra vez cada 7 días (la app te avisa y es un clic).
5. **Credenciales.** **Clientes** → **Crear cliente** → Tipo de aplicación:
   **App de escritorio** → nombre «App de Shorts» → **Crear** → **Descargar JSON**.
6. **En la app**, pestaña **Publicar** → **Elegir archivo…** → el JSON descargado →
   **Conectar con YouTube**. Se abre el navegador:
   - Elige tu cuenta (si el canal es de una cuenta de marca, elige el **canal**).
   - Aviso «Google no ha verificado esta app»: es tu propia app → **Continuar**.
   - Marca los permisos (subir vídeos, ver tu cuenta y gestionar tu cuenta de YouTube, este
     último para las listas de reproducción) → **Continuar**.
   - Desde la app 0.36.0 hace falta el permiso de listas: si conectaste antes, la app pide
     **Desconectar** y **Conectar con YouTube** otra vez (una sola vez).
   - «Listo: ya puedes cerrar esta pestaña». La app dice «Conectado: <tu canal>».

### Seguridad

- La app copia el JSON a `%APPDATA%\ShortsGenerator\youtube\cliente_oauth.json` y guarda el
  permiso en `permiso.json` en esa misma carpeta: fuera de `Videos` y de la carpeta del
  proyecto. Solo tu usuario de Windows puede leerla. **Después de elegirlo en la app, borra el
  JSON de Descargas.** No lo mandes por chat ni lo subas a ningún sitio.
- Permisos que pide: **subir vídeos** y **ver tu cuenta de YouTube** (para leer el calendario).
  La app no borra ni comenta, y solo edita borradores (los que tú le digas en «Preparar borradores» y los que
  «Subir todo» encuentre ya subidos).
- El inicio de sesión es el estándar de Google para apps de escritorio: en tu navegador, con
  PKCE y un servidor que solo escucha en `localhost` mientras das permiso. La app nunca ve tu
  contraseña.
- El permiso no sale del PC: el proceso de subida lo lee de esa carpeta. No va en la línea de
  comandos, ni en el registro, ni en el plan de subida.
- «Desconectar» retira el permiso en Google y lo borra del PC. También se puede quitar en
  <https://myaccount.google.com/permissions>.
- Si alguna vez crees que el JSON se ha filtrado: en Google Cloud → Clientes → borra el cliente
  y crea otro (el permiso viejo deja de valer).
- Todo se sube como **privado con fecha** y siempre pide confirmación con el resumen antes.

## Uso

1. Elige el vídeo a la izquierda y genera sus Shorts / recorta los pines como siempre.
2. Pon los nombres en los capítulos (pestaña «Pines y capítulos»).
3. Pestaña **Publicar**: revisa el título del vídeo completo, el texto de la descripción, la
   lista (marca lo que se sube, títulos, orden con las flechas) y el primer día.
4. **Subir y programar N vídeos** → te enseña el resumen (qué, a qué canal y qué días) y pide
   confirmación. El progreso y el enlace de cada vídeo salen abajo; la columna «YouTube»
   abre cada vídeo subido (doble clic en «Abrir»).

## Subirlo tú a mano: «Preparar borradores»

Para cuando hay muchos vídeos y subirlos desde la app tarda demasiado (Rezi, 25 dic):

1. Sube los archivos de la carpeta de salida en YouTube Studio, **sin cambiarles el nombre**, y déjalos en
   **borrador** (o guardados como «Privado»: para la app es lo mismo).
2. En inicio, con ese vídeo elegido, pulsa **«Preparar borradores»**. La app enseña los que reconoce, con su título y su
   fecha. Si dices que sí, les pone título, descripción, etiquetas, lista, miniatura y fecha. Lo que tuvieran escrito
   se sustituye.

- Mejor todos de una vez: las fechas se reparten entre los que haya en ese momento.
- Solo toca los que coinciden en nombre **y** tamaño exacto con un archivo de la salida. Los demás, los repetidos y los que
  ya tienen fecha o son públicos se quedan como están.
- Un vídeo rehecho después de subirlo pesa otra cosa: no se reconoce.
- «Subir todo» también los mira: lo que ya esté en borrador lo completa en vez de subirlo otra vez.
- Gasta unas 150 unidades de cuota por vídeo (unos 60 al día).

## Montajes viejos

Un montaje más viejo que `informe_shorts.csv` es de otros Shorts (otra versión de la app): no se
sube, y Publicar y el plan de inicio lo dicen. «Crear todo» rehace el resumen; los otros, en
Configuración › Montajes.

## Límites

- **Cuota de YouTube** (dic. 2026): 100 subidas al día gratis por proyecto y 10 000 unidades
  para lo demás (leer el calendario del canal gasta ~110; la búsqueda del capítulo anterior
  reutiliza esa lectura 2 min; esperar al procesado de las miniaturas, 1 por cada 20 s). Un vídeo + 10 Shorts = 11 subidas. Se reinicia a
  las 9:00 (medianoche en California). Si se acaba, la subida se para y sigue otro día.
- **Tiempo:** el vídeo completo pesa mucho (`nte 1.mkv` son 65 GB): con 50 Mbit/s de subida
  son ~3 h. Sube a trozos de 32 MB y reintenta solo si se corta un momento.
- Por eso el primer día es, como pronto, **mañana**: el hueco de hoy podría pasar mientras se sube.
- Los capítulos solo se ven en YouTube si cumplen sus reglas (la app avisa antes de subir).
- De lo que ya está en el canal solo toca los borradores que reconoce: sube vídeos nuevos, les pone miniatura
  y los añade a la lista. El permiso de listas (`youtube.force-ssl`, el único que YouTube admite
  para eso) permitiría más, pero la app no borra nada ni edita lo programado o publicado.

## Arquitectura

```
domain/publishing.py        lógica pura: calendario, títulos, descripciones, plan y sus problemas
presenters/publish_presenter.py   la pestaña (sin Qt): junta vídeo, capítulos, Shorts y canal
ui/widgets/publish_page.py  la vista Qt (cumple PublishView): solo pinta y emite señales
services/contracts.py       YouTubeAccount, VideoUploader, UploadRegistry, PublishDraftStore,
                            UploadJobFactory, BackgroundTasks, PublishError / PublishStopped
services/youtube/           implementación con las librerías de Google (OAuth y Data API v3)
services/upload_plan.py     el plan en JSON (`%APPDATA%\ShortsGenerator\subidas\plan.json`)
services/upload_registry.py lo ya subido (`subidas\registro.json`; clave = ruta + tamaño)
services/upload_progress.py líneas del subidor → barra de progreso
services/background.py      trabajos de red fuera del hilo de la UI (QThreadPool)
services/thumbnails.py      miniatura de cada Short (ffmpeg en un hilo de fondo)
uploader.py                 el subidor: proceso aparte (`py -m shorts_app.uploader`, `.exe --subir`)
```

- Igual que el motor y los pines: la subida corre en **otro proceso**, la ventana no se
  congela y «Parar la subida» lo mata. Lo que tarda poco (conectar, leer el calendario) va en
  un hilo de fondo con `BackgroundTasks`.
- La ventana solo conoce los contratos; `main.py` decide las implementaciones. Si faltan las
  librerías de Google, la app abre igual y la pestaña explica qué instalar.
- Tests sin red ni Qt: `tests/test_publishing.py` (cuenta, subidor y tareas falsas).
