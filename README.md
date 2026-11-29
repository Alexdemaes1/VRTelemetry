# XR DATA LAB v5 — números escritos en el aire

Meta Quest → WebXR → WebSocket → FastAPI en Render → dashboard/grabadora en los portátiles.

Los alumnos dibujan números en el aire con el mando, los clasifican en una botonera 0–9 y la app
registra la telemetría continua (visor + mandos) con **eventos** intercalados. Con esos datos crudos
construyen un ETL y dos datasets (posiciones en el tiempo por número / desplazamientos dx, dy, dz).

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

**Opcional** (si hay tiempo): poner `static/jumpscares/house.png` y `static/img/poster_mj_et.jpg`
(sin ellas salen imágenes genéricas; la app funciona igual).

## Una app, dos páginas
| Dónde | URL | Qué hace |
|---|---|---|
| Gafa (Quest Browser) | `https://<app>.onrender.com/` | Escribe el ID (Q01, Q02…), **CONECTAR**, **ENTRAR EN VR**. Envía datos. |
| Portátil de cada grupo | `https://<app>.onrender.com/dashboard?gafa=Q03` | Ve en 3D lo que hace esa gafa y **graba sus CSV**. |
| Portátil del profe | `https://<app>.onrender.com/dashboard` | Ve todas las gafas y las graba todas (respaldo). |

Render solo reenvía: no guarda muestras. **Quien graba es la pestaña del dashboard**, así que debe
quedarse abierta (y el portátil sin suspender).

## Dentro de VR
1. **Gatillo** mantenido: dibuja un número (la pizarra con cuadrícula es solo referencia).
2. Suelta, **apunta a la botonera** (a tu derecha) y pulsa con el gatillo el número que has escrito.
   La tinta se borra sola. Un número puede tener varios trazos: clasifica al terminarlo.
3. **Grip**: coge y mueve la pizarra, la botonera o la radio (la radio cae al suelo al soltarla).
4. **Radio**: apúntala + gatillo = siguiente emisora (OFF → 3 emisoras lo-fi → tus mp3).
5. **A/X** borra la tinta de ese mando · **B/Y** oculta el panel · **joystick (pulsarlo)**: mejor no.

Simulador (sin gafas, en `/`): ratón para dibujar, clic en la botonera o teclas `0`–`9` para
clasificar, `C` borra, `R` radio, `J` susto.

## Datos que se envían
Paquete (20/s en reposo, **60/s mientras se dibuja**; se fuerza un envío en cuanto hay un evento):
```json
{ "t": 151045.1, "seq": 102,
  "head": {"x","y","z","qx","qy","qz","qw"},
  "controllers": {"right": {"x","y","z","qx","qy","qz","qw","tx","ty","tz","trigger","squeeze","ink","speed"}},
  "events": [{"type": "stroke_start", "n": 5, "t": 151045.1, "hand": "right"}],
  "objs": {"board": {...}, "keypad": {...}, "radio": {...}},
  "stats": {"mode","fps","hz","rtt","clears","labels","radio"} }
```
`t` = reloj de la gafa en ms · `seq` = contador de paquetes (huecos = paquetes perdidos) ·
`x..qw` = pose del mando (grip) · `tx,ty,tz` = punta del pincel (lo que se dibuja).

Eventos (`type`): `stroke_start`, `stroke_end` (gatillo), `label` (`label`: "0"–"9"),
`clear` (`reason`: label / keypad / button / keyboard), `grab` / `release` (`obj`), `music`, `jumpscare`.
`n` es un contador propio de eventos. **No hay id de dibujo**: segmentar es parte del trabajo.

## CSV que graba el dashboard
Un fichero por gafa y por trozo: `xr_Q03_2026-11-30_09-15_parte001.csv`, `…parte002.csv`, …
(cada 10 min por defecto; botón **Guardar ahora**). Con **Elegir carpeta** (Chrome/Edge) se escriben
directamente en una carpeta; si no, van a Descargas (el navegador pedirá permitir descargas múltiples).

Columnas: `iso_time, server_time, device_id, seq, t_device, head_x…head_qw,
left_x…left_qw, left_tip_x/y/z, left_trigger, left_grip, left_ink, right_… , events`
(`events` = JSON entre comillas, vacío en la mayoría de filas).

Copia de seguridad de los eventos en el servidor (en memoria, se pierde si Render reinicia):
`GET /events/Q03`.

## Personalizar
- **Jumpscare**: `static/jumpscares/house.png` (+ otras imágenes o sonidos, listados en `manifest.json`).
  Si no hay imagen, sale una cara generada por código.
- **Música**: `.mp3` libres de derechos en `static/music/` y en `manifest.json` → `{"tracks": ["x.mp3"]}`.
- **Póster lejano**: `static/img/poster_mj_et.jpg` (está detrás del usuario, a ~25 m, por el hueco de la pared).

## Archivos
| Archivo | Para qué |
|---|---|
| `main.py` | Servidor FastAPI (repetidor; dashboards filtrados por gafa; copia de eventos) |
| `index.html` + `static/xr.js` | Página de la gafa y escena WebXR |
| `static/room.js` | Sala, carteles, pizarra, botonera y radio (compartido con el dashboard) |
| `static/audio.js` | Radio lo-fi generada con Web Audio y grito del jumpscare |
| `dashboard.html` | Vista 3D + grabadora CSV |
| `requirements.txt`, `render.yaml` | Dependencias y configuración de Render |
| `docs/` | Contexto del proyecto e informe para los profes |

## Probar en local
```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python -m uvicorn main:app --reload --port 8000
```
Abre http://localhost:8000 (simulador) y http://localhost:8000/dashboard?gafa=Q01.
WebXR en la Quest necesita HTTPS: en las gafas usa la URL de Render.

## Render
Build: `pip install -r requirements.txt` · Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`.
Apunta el servicio a este repositorio (rama `main`). Ojo: la capa gratuita se duerme tras un rato sin
tráfico; abre la URL unos minutos antes de empezar.
