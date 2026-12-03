# XR DATA LAB v5 — números escritos en el aire

Meta Quest → WebXR → WebSocket → FastAPI en Render → dashboard/grabadora en los portátiles.

Los alumnos dibujan números en el aire con el mando, los clasifican en una botonera 0–9 y la app
registra la telemetría continua (visor + mandos) con **eventos** intercalados. El explorador
reconstruye los números etiquetados y exporta dos CSV para el entrenamiento.

## ⏳ Pendiente de verificar (mañana, con las Quest)
Estado al 29/11/2026: desplegado en Render y probado **solo en el simulador del PC** (entorno, dibujo,
botonera con teclas 0–9, eventos y grabación CSV OK). Falta probarlo con gafas reales:

**Antes de empezar**
- [ ] Abrir la URL de Render 5 min antes (la capa gratuita se duerme y tarda ~1 min en despertar).
- [ ] Desde el otro PC no hay que instalar nada: solo Chrome/Edge y la URL.

**En la Quest** (navegador de las gafas → URL → ID `Q01` → CONECTAR → ENTRAR EN VR)
- [ ] Se ven la pizarra (delante), la botonera 0–9 (a la derecha) y el panel (a la izquierda).
- [ ] **Radio**: está **en el suelo, a la izquierda, un poco por delante** (en el simulador del PC casi no
      se ve porque queda fuera de cuadro). Apuntarla + gatillo → suena la música; grip → cogerla y soltarla.
- [ ] Gatillo dibuja en el aire; al apuntar a la botonera aparece el rayo y el gatillo pulsa (no dibuja).
- [ ] Al pulsar un número: destello «N ✓», se borra la tinta y sube el contador.
- [ ] Grip mueve la pizarra y la botonera.
- [ ] **Jumpscare**: pulsar el joystick (hundirlo). Comprobar imagen, grito y vibración.
      En el simulador del PC se prueba con la tecla `J` (hay que hacer clic antes en la vista para activar el sonido).
- [ ] A/X borra, B/Y oculta el panel.
- [ ] El panel marca ~60 paquetes/s mientras se dibuja y ~20/s en reposo.

**Grabación**
- [ ] `/dashboard?gafa=Q01` en un portátil: se ve la gafa, salen los eventos y el contador de etiquetas.
- [ ] «Elegir carpeta» → con «guardar cada 1 min» aparece `xr_Q01_..._parte001.csv` en la carpeta.
- [ ] `/dashboard` (profesor) a la vez: también ve y graba la Q01.
- [ ] Varias gafas a la vez (Q01, Q02…) sin que se mezclen sus datos.
- [ ] Abrir un CSV y comprobar que la columna `events` tiene `stroke_start`, `stroke_end` y `label`.

**Opcional** (si hay tiempo): subir en `/shitpost` el cartel, la imagen y el sonido del jumpscare
y alguna canción para la radio (sin nada subido salen el cartel original, una cara generada por
código, un grito sintetizado y las emisoras generadas; la app funciona igual).

## Páginas del laboratorio
| Dónde | URL | Qué hace |
|---|---|---|
| Gafa (Quest Browser) | `https://<app>.onrender.com/` | Escribe el ID (Q01, Q02…), **CONECTAR**, **ENTRAR EN VR**. Envía datos. |
| Portátil de cada grupo | `https://<app>.onrender.com/dashboard?gafa=Q03` | Ve en 3D lo que hace esa gafa y **graba sus CSV**. |
| Portátil del profe | `https://<app>.onrender.com/dashboard` | Ve todas las gafas y las graba todas (respaldo). |
| Explorador de datasets | `https://<app>.onrender.com/demo` | Reproduce ejemplos y capturas del servidor, revisa etiquetas y descarga los dos CSV. |
| Procesar CSV | `https://<app>.onrender.com/procesar-csv` | Importa los CSV crudos del dashboard y genera los dos datasets. |
| Entregas (portátil del grupo) | `https://<app>.onrender.com/entregas` | El grupo escribe el ID de sus gafas y sube su ETL y su modelo. En las gafas, **PREDECIR** enseña lo que dice su modelo. |
| Galería shitpost | `https://<app>.onrender.com/shitpost` | Sube y elige el cartel del taller, la imagen y el sonido del jumpscare y las canciones de la radio. Con **Lanzar jumpscare** salta a la vez en todas las gafas conectadas, sin cortar el envío de datos. |

Para abrir el explorador, el procesador o la galería, entra directamente en su URL.

El servidor archiva los eventos y las muestras tomadas al dibujar en `.recordings/packets.jsonl`.
El explorador puede recuperarlas tras reiniciar el proceso si el archivo sigue en disco. Define
`XR_RECORDINGS_DIR` si usas un volumen persistente. El servicio gratuito de Render tiene un
sistema de archivos efímero. Para conservar los datos allí, guarda los CSV del dashboard en el
portátil y luego impórtalos en **Procesar CSV**. La grabación de CSV crudos requiere que la
pestaña del dashboard esté abierta y el portátil activo.

## Demo y exportación

1. Abre [la demo local](http://127.0.0.1:8000/demo). **Ejemplo** carga 12 dibujos simulados con las
   10 cifras, trazos múltiples, etiquetas repetidas y correcciones.
2. Selecciona un dibujo. Cambia el plano XY, XZ o YZ y usa el control de reproducción para recorrer
   sus muestras. El gráfico temporal muestra X, Y y Z.
3. Para ver tus capturas, abre la app en las gafas o usa el simulador, conecta con un ID, dibuja
   y pulsa un número. En la demo elige **Capturas** y pulsa **Actualizar**.
4. Descarga **posiciones.csv** y **desplazamientos.csv** del origen seleccionado.

## Procesar los CSV grabados

1. En el dashboard pulsa **Guardar ahora** para guardar también el último tramo de la grabación.
2. Abre [Procesar CSV](http://127.0.0.1:8000/procesar-csv). Selecciona juntas todas las partes
   `xr_…_parteNNN.csv` que quieras transformar. Un dibujo puede empezar en una parte y
   recibir la etiqueta en la siguiente.
3. Revisa los trazos, la etiqueta final, las correcciones y la vista previa de los datasets.
   Descarga **posiciones.csv** y **desplazamientos.csv**. Cada descarga incluye todos los dibujos
   etiquetados de los archivos seleccionados.

La página envía los archivos al servidor de XR Data Lab para procesarlos. Esas filas no se
añaden al archivo de capturas del servidor.

### Cómo se transforman los datos en crudo

1. **Lectura y orden.** El importador lee CSV separados por comas con cabecera
   `device_id, seq, t_device, events` y toma `left_tip_x/y/z`, `right_tip_x/y/z` y sus
   columnas `*_ink` como muestras de las dos manos. La columna `events` contiene una lista
   JSON, o se trata como lista vacía si la celda está en blanco. Las filas de todas las partes se
   ordenan por `server_time`, con `iso_time` como respaldo. Las filas sin ambas marcas se
   procesan al final, en orden de nombre de fichero y de fila. La hora de llegada ordena la
   lectura y el reloj de la gafa, `t_device`, sitúa cada muestra.
2. **Sesiones y reenvíos.** Se procesa cada par `device_id` + `session_id` por separado.
   En los CSV antiguos sin sesión explícita, se infiere una sesión `legacy-N` por gafa cuando
   `seq` retrocede o se repite y, a la vez, vuelve a 1 o retrocede `t_device`. En esos archivos,
   una fila con el mismo `device_id`, `seq` y `t_device` se asigna a la sesión en la que ya
   apareció. Dentro de cada sesión se conserva la primera aparición de cada paquete `seq`
   y de cada evento `n` para que las partes solapadas y los reenvíos se procesen una sola vez.
   Los eventos de un paquete se leen en el orden de la lista `events`.
3. **Reconstrucción del trazo.** `stroke_start` abre un trazo de la mano indicada y
   `stroke_end` lo cierra. Los puntos intermedios se toman de la punta de esa mano mientras
   la columna `*_ink` está activa. En los extremos se usa `tip` y la hora `t` del evento
   cuando están disponibles. Si falta `t`, se usa `t_device`. En las capturas antiguas,
   el extremo puede venir de la posición del mismo paquete si queda a 50 ms o menos del
   evento, este es la última transición de esa mano en el paquete y el estado de `ink`
   coincide con el inicio o final. Si se ha añadido un punto de inicio a 50 ms o menos del
   tiempo del paquete, se omite la muestra de esa mano que lo acompaña. Cada trazo conserva
   las posiciones finitas originales, con sus tiempos de captura en orden estrictamente
   creciente.
4. **Clasificación.** El evento `label` recoge la cifra elegida en la botonera o con el teclado
   del simulador. Esa elección manual asigna la clase a todos los trazos con muestras pendientes,
   incluso si se hicieron con manos distintas. En una grabación antigua, si la etiqueta precede a los cierres
   de trazo en el mismo paquete, esos cierres se aplican antes de clasificar. El identificador
   `drawing_id` se forma con la gafa, la sesión y el evento de inicio del primer trazo conservado.
   Se usa el ordinal del trazo si falta el número del evento.
5. **Duplicados, correcciones y descartes.** Tras etiquetar, otra pulsación de la misma cifra
   se contabiliza como duplicada. Una cifra distinta actualiza la etiqueta del mismo dibujo y
   queda en el historial de la vista previa. Iniciar otro trazo o borrar manualmente cierra ese
   periodo de corrección. Al etiquetar un nuevo dibujo se crea otro ejemplo, aunque la cifra
   sea la misma. Solo se aplican pulsaciones a un dibujo con muestras pendientes o cuyo
   periodo de corrección siga abierto.
   El borrado A/X descarta los trazos pendientes de esa mano. **Borrar**
   en la botonera y **C** en el simulador descartan el dibujo pendiente completo. El borrado
   automático tras etiquetar, `clear` con `reason=label`, conserva el dibujo y permite
   corregirlo. El cierre con `lost=true` descarta el trazo que perdió seguimiento.
   Los CSV contienen trazos con muestras de dibujos etiquetados.

### Qué incluye cada dataset

Ambos CSV incluyen `drawing_id, device_id, session_id, label, stroke, hand, sample, t_ms`.
`label` es la última cifra válida del dibujo. `stroke` y `sample` empiezan en 0.
`t_ms` mide desde la primera muestra conservada de todo el dibujo, incluso al cambiar de trazo.
Las filas se apilan por dibujo, orden de inicio del trazo y orden de muestra.
Los CSV conservan la frecuencia de muestreo original y las coordenadas en metros.

- **posiciones.csv** añade `x, y, z` en metros y conserva una fila por punto.
- **desplazamientos.csv** añade `dx, dy, dz` en metros. Para cada muestra se resta el punto
  anterior del mismo trazo, con el tiempo e índice de la muestra de llegada. La primera muestra
  de cada trazo solo aparece en **posiciones.csv**.

Por ejemplo, si un trazo empieza en `(0.10, 0.20, -0.40)` a los 1000 ms del reloj de la gafa
y sigue en `(0.13, 0.18, -0.40)` a los 1016 ms, **posiciones.csv** tiene dos filas con
`t_ms=0` y `t_ms=16`. **desplazamientos.csv** tiene una fila con `sample=1`, `t_ms=16`
y `(dx, dy, dz) = (0.03, -0.02, 0)`. Si hay otro trazo, las diferencias empiezan de nuevo
al llegar a su segunda muestra.

## Entregas: vuestro modelo en las gafas

La entrega oficial de la actividad (la ETL de Infraestructura y el modelo de Aprendizaje
Automático) se hace en **Canvas**. `/entregas` sirve para verla funcionar en las gafas:

1. En el portátil, el grupo abre `/entregas`, escribe el ID de sus gafas y sube `etl.py`,
   `modelo.py` y un único archivo de modelo (`.joblib`, `.pkl` u `.onnx`). Para cambiar de
   modelo se sube otro archivo, que sustituye al anterior. Sin `etl.py` se usa `datasets.py`.
2. Al subir, se prueba todo con `entregas/ejemplos/muestra.csv`: % de coincidencia de su ETL
   con `datasets.py` y aciertos del modelo con las etiquetas ocultas. Solo pasa a las gafas si
   funciona; si no, las gafas siguen con la versión anterior.
3. En las gafas (con la app abierta) dibujan y pulsan **PREDECIR**: sale un popup con la
   predicción. Las predicciones seguidas forman una cuenta (`1`, `2`, `+`, `5` da `12 + 5 = 17`)
   y **C** empieza otra. En el simulador: <kbd>Enter</kbd> o <kbd>P</kbd> predice y <kbd>N</kbd> es C.

Lo que se reparte a los alumnos es corto: `docs/CONTRATO_DE_DATOS.md` (qué entra y qué sale),
las plantillas `entregas/plantillas/etl.py` y `modelo.py` (vacías), `muestra.csv` y
`entregas/requirements-alumnos.txt`. Todo se descarga desde la propia página.

Cómo funciona por dentro: las gafas mandan un evento `predict`. El servidor guarda las últimas
filas de cada gafa en el mismo formato que el CSV del dashboard, recorta las del dibujo actual
(desde la última etiqueta, borrado o predicción), cambia el `predict` por un `label` con `"?"` y
ejecuta la ETL y el modelo del grupo. El resultado vuelve a las gafas en el ACK (campo `pred`).
El código de los alumnos nunca se importa en el servidor: `entregas/ejecutor.py` lo ejecuta en
un subproceso `python -I -B` con entorno vacío, límite de tiempo, un hook de auditoría que
bloquea red, procesos y archivos fuera de la entrega y, en Linux, límites de memoria y CPU. Solo
corre una ejecución a la vez. El evento `predict` y su `clear` (`reason: predict`) quedan en los
CSV grabados; `datasets.py` descarta ese dibujo porque no tiene etiqueta.

Variables de entorno opcionales: `CODIGO_CLASE` (si se define, hace falta para subir o quitar),
`ENTREGAS_DIR`, `ENTREGAS_TIMEOUT` (120 s), `PREDICCION_TIMEOUT` (30 s), `ENTREGAS_MEM_MB` (2048).

**Ojo con Render gratis:** el disco es efímero. Al reiniciar o redesplegar se borra lo subido en
`/entregas` y los grupos tienen que volver a subirlo (para eso está la entrega de Canvas). Con un
disco persistente, apunta `ENTREGAS_DIR` a él.

Para probar: `entregas/ejemplos/entrega_ejemplo/` (`modelo.py` y `modelo.onnx`, una red densa
sobre desplazamientos) y `entregas/ejemplos/cnn_imagenes/` (`modelo.py` y `modelo.onnx`, una CNN
que pinta cada dibujo en una imagen de 28 x 28 con numpy; `entrenar_cnn.py` la entrena en PyTorch
y la exporta a ONNX). Se suben esos dos archivos con etl.py vacío. Para el profesorado:
`entregas/ejemplos/etl_profesorado.py` es una ETL que llama a `datasets.py` (la usan los tests;
no se puede subir), `entrenar_ejemplo.py` reentrena la red densa con los CSV de clase y
`generar_muestra.py` regenera `muestra.csv`.

En Linux (Render), las ejecuciones salen de un proceso que ya tiene cargadas numpy, pandas,
sklearn y onnxruntime y se clona para cada una, con los mismos límites y el mismo aislamiento.
Así cada predicción no paga el arranque de Python. Si ese proceso falla, se vuelve solo al
subproceso normal; `ENTREGAS_PRECARGA=0` lo desactiva.

## Dentro de VR
1. **Gatillo** mantenido: dibuja un número (la pizarra con cuadrícula es solo referencia).
2. Suelta, **apunta a la botonera** (a tu derecha) y pulsa con el gatillo lo que has escrito:
   un número `0`–`9` o un signo de operación `+ − × ÷`. La tinta se borra sola. Un dibujo puede
   tener varios trazos: clasifica al terminarlo.
3. **Grip**: coge y mueve la pizarra, la botonera, la radio o el panel de telemetría. Nada se puede
   meter bajo el suelo (la radio cae al suelo al soltarla). El panel sigue la vista hasta que lo
   coges: entonces se queda fijo donde lo sueltes. Su botón **FIJAR AQUÍ / SEGUIR VISTA** (gatillo)
   alterna entre las dos cosas.
4. **Radio**: apúntala + gatillo = siguiente emisora (OFF → 3 lo-fi → jazz → bossa → synthwave →
   chiptune → ambient → las canciones subidas en la galería, que suenan seguidas como una lista).
5. **A/X** borra la tinta de ese mando · **B/Y** oculta el panel · **joystick (pulsarlo)**: susto.

Simulador (sin gafas, en `/`): ratón para dibujar, clic en la botonera o teclas `0`–`9`,
`+ - * /` (o `x`) para clasificar, `C` borra, `R` radio, `J` susto.

## Datos que se envían
Se envían unos 20 paquetes/s en reposo y **60/s mientras se dibuja**. Los eventos fuerzan el
siguiente envío. Esta es la parte de un paquete que se usa para reconstruir el dibujo.

```json
{
  "session_id": "e820f503b6a54161bc86bfec9bf533c9",
  "t": 151045.1,
  "seq": 102,
  "controllers": {"right": {"tx": 0.10, "ty": 0.20, "tz": -0.40, "ink": true}},
  "events": [
    {"type": "stroke_start", "n": 5, "t": 151045.1, "hand": "right", "tip": {"x": 0.10, "y": 0.20, "z": -0.40}}
  ]
}
```
`t` = reloj de la gafa en ms · `seq` = contador de paquetes (huecos = paquetes perdidos) ·
`x..qw` = pose del mando (grip) · `tx,ty,tz` = punta del pincel (lo que se dibuja).

Eventos (`type`): `stroke_start`, `stroke_end` (gatillo), `label` (`label`: "0"–"9" o un signo
`+`, `-`, `*`, `/`; en la botonera se ven como + − × ÷), `clear` (`reason`: label / keypad / button /
keyboard), `grab` / `release` (`obj`: board / keypad / radio / panel), `panel` (`anchored`), `music`,
`jumpscare`. En los CSV de los datasets la columna `label` lleva el mismo valor, así que una
expresión reconocida (p. ej. `7`, `*`, `3`) se puede calcular directamente.
`n` es un contador propio de eventos. Cada página envía un `session_id` que se mantiene al
reconectar. La exportación asigna un `drawing_id` a cada dibujo que se reconstruye.

## CSV que graba el dashboard
Un fichero por gafa y por trozo: `xr_Q03_2026-11-30_09-15_parte001.csv`, `…parte002.csv`, …
(cada 10 min por defecto; botón **Guardar ahora**). Con **Elegir carpeta** (Chrome/Edge) se escriben
directamente en una carpeta; si no, van a Descargas (el navegador pedirá permitir descargas múltiples).

Columnas: `iso_time, server_time, device_id, session_id, seq, t_device, head_x…head_qw,
left_x…left_qw, left_tip_x/y/z, left_trigger, left_grip, left_ink, right_… , events`
(`events` = JSON entre comillas, vacío en la mayoría de filas).

Copia de seguridad de los eventos en el servidor (en memoria, se pierde si Render reinicia):
`GET /events/Q03`.

## Personalizar

Todo se personaliza desde [la galería](http://127.0.0.1:8000/shitpost) (`/shitpost`). Solo se usa
lo que se sube ahí; no hay imágenes ni canciones predefinidas. Cada archivo subido tiene **Borrar**.
Las gafas, el simulador y el dashboard del mismo servidor recogen los cambios en unos segundos.

- **Póster del taller** (pared delantera derecha): JPG, PNG, WebP o GIF de hasta 10 MB (de los GIF
  se usa el primer fotograma). **Póster original** vuelve al cartel de XR Data Lab.
- **Jumpscare · imagen**: igual que el póster. Sin ninguna elegida sale una cara generada por código.
- **Jumpscare · sonido**: MP3, OGG, WAV, M4A, WebM o FLAC de hasta 8 MB. Sin ninguno elegido suena
  un grito sintetizado.
- **Música de la radio**: canciones de hasta 30 MB (mismos formatos). Cada una es una emisora más y,
  al acabar, pasa a la siguiente. Las listas de YouTube/Spotify no se pueden usar: no dejan sacar el
  audio para reproducirlo dentro de la sala, así que hay que subir los archivos.
- **Póster lejano**: `static/img/poster_mj_et.jpg` (está detrás del usuario, a ~25 m, por el hueco de la pared).

La selección se guarda en `.poster-selection.json` y los archivos subidos en `.gallery-uploads/`,
junto a ese archivo. Usa `XR_POSTER_STATE_FILE` para guardar ambos en un volumen persistente:
en el plan gratuito de Render el disco se borra al reiniciar o redesplegar, y con él lo subido.

## Archivos
| Archivo | Para qué |
|---|---|
| `main.py` + `recordings.py` | Servidor FastAPI y archivo de eventos y muestras |
| `datasets.py` | Reconstrucción de los dibujos y exportación de los dos CSV |
| `demo.html` + `static/demo.js` | Explorador de trazos y procesador de CSV |
| `gallery.py` + `gallery.html` + `static/gallery.js` | Galería: subir, elegir y borrar cartel, jumpscare y música |
| `index.html` + `static/xr.js` | Página de la gafa y escena WebXR |
| `static/room.js` | Sala, carteles, pizarra, botonera (0-9 y + − × ÷) y radio (compartido con el dashboard) |
| `static/audio.js` | Radio (8 emisoras generadas con Web Audio + canciones subidas) y grito del jumpscare |
| `dashboard.html` | Vista 3D + grabadora CSV |
| `entregas/` | Página `/entregas`, ejecutor aislado, plantillas, `muestra.csv` y entrega de ejemplo |
| `requirements.txt`, `render.yaml` | Dependencias y configuración de Render |
| `docs/` | Contexto del proyecto e informe para los profes |

## Probar en local
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```
Abre [el explorador](http://127.0.0.1:8000/demo), [el procesador de CSV](http://127.0.0.1:8000/procesar-csv),
[el simulador](http://127.0.0.1:8000/) o [el dashboard de Q01](http://127.0.0.1:8000/dashboard?gafa=Q01).
WebXR en la Quest necesita HTTPS: en las gafas usa la URL de Render.

## Render
Build: `pip install -r requirements.txt` · Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`.
Apunta el servicio a este repositorio (rama `main`). Ojo: la capa gratuita se duerme tras un rato sin
tráfico; abre la URL unos minutos antes de empezar.
