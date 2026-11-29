# XR DATA LAB — Contexto integral de la conversación y traspaso a Codex

> **Documento de handoff técnico y pedagógico.**  
> Última actualización del contexto: **9 de noviembre de 2026**.  
> Idioma de trabajo: español.  
> **Uso recomendado:** colocar este archivo en la misma carpeta que `quest-webxr-poc.zip` y `quest-webxr-poc-v2.zip`, abrir esa carpeta con VS Code/Codex y pedirle que lea este documento y examine ambos ZIP antes de cambiar el código.

---

## 0. Lee esto primero: qué sabemos y qué falta

**Objetivo actual:** continuar una prueba de concepto (`POC`) que convierte unas **Meta Quest** en dispositivos de telemetría XR, para reutilizar la misma base técnica en dos talleres universitarios de tercero de Ciencia de Datos: **Infraestructura y Computación en la Nube** y **Aprendizaje Automático y Deep Learning**.

**Dato empírico confirmado por el usuario:** la **primera versión (`quest-webxr-poc.zip`) FUNCIONÓ en una Meta Quest real**, desplegada desde un repositorio de GitHub a Render. El usuario confirmó literalmente: «¡funciona!!». Esa versión demostró que el navegador de las Quest puede entrar en WebXR inmersivo, obtener la posición/orientación del visor y de los mandos, recibir valores de botones/gatillos y enviarlos por WebSocket a un backend FastAPI alojado en Render. El servidor puede responder con ACK. No tenemos mediciones de carga, latencia ni compatibilidad con un modelo exacto de Quest, pero sí confirmación práctica del circuito mínimo.

**Estado de la v2 (`quest-webxr-poc-v2.zip`):** se creó para añadir **identificación por gafa, HUD dentro de VR y dashboard en el PC para visualizar varias gafas**. **No consta que el usuario la haya desplegado ni probado aún**. Su existencia como código no equivale a validación del renderizado en gafas ni del uso con múltiples dispositivos. El siguiente paso es examinar, desplegar y probar la v2 de manera incremental, preservando la v1 que ya funciona.

**No hacer ahora sin que el usuario lo pida:** reescribir el proyecto en Unity, React, un motor 3D grande, base de datos, Kafka, Docker o una arquitectura escalable. La prioridad sigue siendo **una demostración que funcione**, comprensible y sencilla. Se puede evolucionar después.

**No inventar:** URL real de Render, nombre del repositorio, modelo exacto de Quest, número disponible de gafas o resultados de la v2. Esos datos no figuran aquí. No presuponer que las gafas están físicamente conectadas al PC mediante USB: la comunicación es por Internet mediante navegador web.

---

## 1. Contexto docente y motivación

El usuario es docente/coordinador del **Grado en Ciencia de Datos**. Quiere introducir experiencias con Meta Quest en dos asignaturas de **3.º**:

1. **Infraestructura y Computación en la Nube**: streaming, recepción de telemetría, servicios cloud, WebSockets, time-series, observabilidad, monitorización, concurrencia de clientes, resiliencia y eventualmente colas / bases de datos de series temporales.
2. **Aprendizaje Automático y Deep Learning (AA/DL)**: que cada estudiante enseñe a la IA a reconocer gestos que hace con un mando, capturando sus propias trayectorias 3D, entrenando modelos y probándolos de nuevo en VR.

Se habían discutido otras ideas (edge vs. cloud y percepción de latencia; microservicios que fallan; generación de datasets sintéticos; imitation learning; predicción de movimiento de cabeza; detección de anomalías; humano vs. RL). **Las dos elegidas para desarrollar primero fueron**:

- **Telemetría XR**: headset y mandos transmiten constantemente posición y orientación a Python/cloud. En un taller completo podría almacenarse en PostgreSQL/TimescaleDB o InfluxDB y mostrarse en Grafana, analizar tasas de mensajes, jitter y fallos; pero la POC no necesita esas piezas.
- **«Enséñale un gesto a una IA»**: el estudiante realiza, por ejemplo, círculo, swipe izquierda, swipe derecha, arriba o abajo con un **Touch Controller**. Se registran ventanas temporales de posición/orientación y posibles inputs de trigger, se etiquetan por gesto, se entrenan modelos de ML/DL (Random Forest, SVM, CNN 1D, LSTM/GRU) y se realiza inferencia en vivo en una Quest.

El usuario **ya había realizado actividades de visualización de fronteras de decisión de ML** y no quiere repetir ese enfoque.

### Filosofía del proyecto

- Empezar con el **mínimo stack que ya funciona**; las mejoras visuales deben apoyar la confianza en la captura.
- Una **sola app y una sola URL** deben poder servir para los dos talleres y varias gafas.
- Reutilizar la misma fuente de datos (`head` y `controllers`) para observabilidad y para construir datasets.
- La VR debe ser **funcional**, no una simple animación decorativa: sus sensores generan datos que realmente llegan al backend.
- Pensar más adelante en trabajo por grupos, comparación entre estudiantes, generalización entre sujetos y arquitecturas edge/cloud.
- Instrucciones muy detalladas, en español, para la **operación física de las Quest**, porque el usuario no es experto en VR/WebXR. Evitar saltarse pasos básicos.

---

## 2. Decisiones técnicas tomadas

### 2.1. Stack mínimo elegido

| Capa | Tecnología | Motivo |
|---|---|---|
| Hardware XR | Meta Quest + mandos Touch | Dispositivos y sensores disponibles |
| Cliente | Meta Quest Browser | Sin instalar APK |
| API XR | WebXR estándar en JavaScript | Pose del visor, poses de controladores, botones |
| Renderizado POC | HTML + WebGL/WebXR sin motor 3D pesado | Dependencias mínimas |
| Transmisión | WebSocket (`wss://`) | Datos continuos y ACK bidireccional |
| Servidor | Python + FastAPI + Uvicorn | Fácil de enseñar y evolucionar a ML |
| Hosting | Render Web Service | Desplegar desde GitHub con HTTPS automático |
| Desarrollo/repositorio | GitHub + VS Code + Codex | Código versionado y despliegue automático |
| Estado actual | Diccionarios Python en memoria | Suficiente para POC, no durable |

### 2.2. Se descartó usar Cloudflare Tunnel en esta prueba

Al principio se propuso `localhost` + FastAPI + Cloudflare Quick Tunnel para depurar localmente con HTTPS. **El usuario prefirió desplegar directamente en Render**, porque ya podía hacerlo desde un repositorio sin apenas coste. Esa decisión se respetó y la v1 alojada en Render funcionó.

Se comparó Render con Vercel: para el stack Python + FastAPI + WebSockets se eligió **Render** por sencillez. No hace falta separar frontend y backend: FastAPI sirve el mismo HTML y el endpoint WebSocket en un único dominio, evitando CORS y dos deployments.

### 2.3. No requiere herramientas nativas de Quest para el objetivo elegido

La POC usa una **página HTTPS abierta dentro de Meta Quest Browser**. Para esta ruta web no hubo necesidad de instalar Unity, crear una APK, activar Developer Mode, configurar ADB/SideQuest o conectar por USB el dispositivo al ordenador. El usuario sí debe ponerse las gafas, usar los mandos y pulsar explícitamente **ENTRAR EN VR** en la página.

WebXR inmersivo requiere un contexto seguro (HTTPS para el servicio remoto); Render proporciona HTTPS y `wss://`. `navigator.xr.isSessionSupported('immersive-vr')` es la comprobación de compatibilidad. En un navegador normal de escritorio es perfectamente posible que WebXR inmersivo aparezca como no disponible; eso no invalida la app en Quest Browser.

### 2.4. Mandos, no esqueletos de manos, para la primera versión de ML

Se consideró usar hand tracking. Para el primer taller se eligió **trayectoria del Touch Controller** por facilidad, calidad de señales y menor complejidad de uso/política de datos.

Para reconocimiento de gestos bastan datos de:

- Posición `(x, y, z)` del mando.
- Orientación `(qx, qy, qz, qw)` como cuaternión.
- Tiempo relativo o timestamp.
- Gatillo (`trigger`) y grip (`squeeze`) si interesa segmentar un gesto.

Los datos de movimiento son datos sensibles en el contexto de una aplicación docente. Cuando se pase de POC a uso real con estudiantes, revisar condiciones de plataforma, privacidad institucional, información/consentimiento aplicable, minimización, retención y acceso. **No empezar a guardar señales de manos o biometría por defecto.** Los ID Q01/Q02 no constituyen por sí solos anonimización garantizada.

---

## 3. Trayectoria cronológica de la conversación

### Etapa A — Ideación de talleres

1. Se solicitó cómo utilizar unas gafas VR para los dos cursos de 3.º.
2. Se propusieron talleres cloud (Edge vs Cloud VR, resiliencia de microservicios, cold starts, telemetría XR, escalado y despliegue WebXR) y talleres de ML (gestos, imitation learning, predicción de pose, datasets sintéticos, anomalías, RL).
3. Se seleccionaron **Telemetría XR** y **«Enséñale un gesto a una IA»**.
4. Se decidió crear una base tecnológica compartida que pudiera reutilizarse entre ambas asignaturas.

### Etapa B — Viabilidad y permisos

5. El usuario preguntó si sería posible con Meta Quest, si podía crear una app y conectarla, y qué permisos se requerían.
6. Se escogió **WebXR en Quest Browser** como alternativa inicial más simple a Unity/OpenXR nativo.
7. Se confirmó la viabilidad conceptual de leer visor y mandos desde una web; no usar cámara/micrófono/eye tracking para estos objetivos.
8. Se aclaró que el flujo no es conectar un cable al PC: el navegador de las gafas abre la URL de una app desplegada; los paquetes viajan por WebSocket a Python.

### Etapa C — Prueba de humo

9. El usuario pidió una POC **mínima** para verificar físicamente que los sensores se leen y transmiten; nada profesional/escalable.
10. Se creó código sencillo HTML/WebXR + FastAPI WebSocket, inicialmente descrito con ejecución local y túnel HTTPS.
11. El usuario decidió: «vamos a hacer la poc ya en render».
12. Se generó **`quest-webxr-poc.zip`** para subir su contenido a la **raíz del repositorio GitHub**, crear un servicio Web de Render y abrir la URL en Quest Browser.
13. La prueba incluyó un endpoint `/latest` para inspeccionar desde el PC el último paquete recibido y `/health` para validar el backend.
14. El usuario probó físicamente la v1 y comunicó: **«funciona!!»**. Ese es el hito técnico más importante de todo el proyecto.

### Etapa D — Varias Quest

15. El usuario preguntó si se necesitaba una app por gafa.
16. Se aclaró que **una misma app y un mismo backend pueden admitir varios clientes WebSocket simultáneos**.
17. Se detectó que la v1 no distinguía el origen de los paquetes: usaba un único `latest_packet`; si enviaran varios dispositivos, se sobrescribiría.
18. Se propuso asignar a cada Quest un identificador `Q01`, `Q02`, `Q03`… y mantener estado por dispositivo, con rutas como `/devices` y un dashboard.

### Etapa E — Visor con HUD + dashboard web

19. El usuario pidió **no ver todo oscuro al entrar en VR**: quiere leer en las propias gafas `(x, y, z)`, `trigger` y similares, de modo que sea evidente que el tracking funciona.
20. También pidió un **dashboard en el navegador normal del PC**, donde ver en tiempo real qué gafa envía cada dato.
21. Se preparó **`quest-webxr-poc-v2.zip`** con identificadores, HUD WebGL sobre un fondo oscuro y dashboard en `/dashboard` conectado por WebSocket al backend.
22. **No hay confirmación posterior de que v2 esté desplegada o validada físicamente**. Es precisamente la versión desde la que conviene continuar ahora.

### Etapa F — Traspaso a Codex (esta petición)

23. El usuario va a colocar ambos ZIP en una carpeta de trabajo para **Codex**.
24. Pide este archivo Markdown con el contexto necesario para que Codex comprenda lo conversado, lo que ya funciona, el estado del código y los próximos pasos sin tener que reconstruir la conversación.

---

## 4. Qué contienen los dos ZIP que acompañan a este documento

Se inspeccionaron ambos archivos, presentes en el entorno al elaborar este Markdown.

### 4.1. `quest-webxr-poc.zip` — v1 VALIDADA

Archivos reales:

```text
main.py
index.html
requirements.txt
render.yaml
README.md
```

**`main.py`:**

- `GET /` devuelve `index.html`.
- `GET /health` devuelve `{ "ok": true }`.
- `GET /latest` devuelve `latest_packet` (último mensaje recibido, en memoria).
- `WS /ws` acepta datos JSON desde las gafas, incrementa contador, imprime una muestra de los paquetes (el primero y cada diez recibidos) y responde `{ "ack": counter, "server_time": ... }`.

**`index.html`:**

- Comprueba `navigator.xr` y `isSessionSupported('immersive-vr')`.
- Conecta por `ws(s)://${location.host}/ws`.
- Botón `ENTRAR EN VR`; crea sesión `immersive-vr`.
- Crea contexto WebGL + `XRWebGLLayer`.
- Usa espacio de referencia `local-floor`, con fallback `local`.
- Lee `frame.getViewerPose(referenceSpace)` para el visor.
- Lee `xrSession.inputSources`, `input.gripSpace || input.targetRaySpace` y `frame.getPose(...)` para los mandos.
- Extrae `gamepad.buttons[0].value` como `trigger` y `gamepad.buttons[1].value` como `squeeze` cuando están disponibles.
- Envía aproximadamente **10 muestras por segundo**.
- Renderiza únicamente un fondo oscuro, que motivó la mejora v2.
- Muestra el contador de ACK en la página HTML; dentro de VR no había un HUD útil.

**Estado:** una versión con este enfoque **fue probada satisfactoriamente en las gafas reales**. Mantenerla como punto de referencia o fallback; no sustituirla sin poder revertir.

### 4.2. `quest-webxr-poc-v2.zip` — PROPUESTA NO VALIDADA EN QUEST

Archivos reales:

```text
main.py
index.html
 dashboard.html
requirements.txt
render.yaml
README.md
```

(Nota: el espacio anterior a `dashboard.html` es solo de presentación; el nombre real del archivo es `dashboard.html`.)

**`main.py`:**

- `GET /` sirve `index.html`.
- `GET /dashboard` sirve `dashboard.html`.
- `GET /health` sirve la respuesta de salud.
- `GET /devices` devuelve un diccionario JSON con el último estado de cada gafa.
- `WS /ws?device_id=Q01` recibe datos de la Quest que use el ID elegido.
- `WS /dashboard-ws` admite uno o varios dashboards web de observación.
- Mantiene `devices = {}` y `dashboard_clients = set()` **en memoria**.
- Publica mensajes `device_update` a los dashboards cuando llega nueva telemetría.
- Envía `snapshot` de dispositivos cuando un dashboard abre la conexión.
- Responde a cada Quest con un ACK que incluye `ack`, `device_id` y `server_time`.
- Imprime una muestra de datos en logs aproximadamente 1 vez/segundo por Quest si se capturan 10 Hz.
- Marca el dispositivo como desconectado cuando finaliza su conexión WebSocket.

**`index.html`:**

- Formulario **Identifica esta gafa** con ID como `Q01`, `Q02`…
- Botón **CONECTAR ESTA GAFA** (abre WebSocket con el ID en querystring).
- Persiste el ID en `localStorage` de ese navegador Quest.
- Botón **ENTRAR EN VR** solo cuando WebXR está disponible y el WebSocket está conectado.
- Lee visor y mandos con el mismo esquema WebXR que v1.
- Construye un HUD dibujado a un canvas 2D de **1024 × 512**, convertido en textura WebGL y dibujado como un quad para cada ojo.
- Muestra título, `device_id`, contador de ACK, posición XYZ de `HEAD`, `LEFT`, `RIGHT`, y `trigger`/`grip` de los mandos.
- Actualiza HUD y envía telemetría aproximadamente a **10 Hz**.
- El fondo sigue siendo oscuro: ahora debe haber **datos visibles sobre él**. No es una escena 3D compleja.

**`dashboard.html`:**

- Página web de PC accesible desde `/dashboard`.
- Se conecta a `wss://<host>/dashboard-ws`.
- Recibe `snapshot` inicial y mensajes `device_update`.
- Muestra una **tarjeta por gafa** con estado conectado/desconectado, contador de paquetes y tabla de valores XYZ/trigger/grip del visor y los dos mandos.
- Incluye una barra visual para el gatillo derecho.
- Reintenta la conexión al dashboard si se desconecta.

**Importante:** v2 conserva lo fundamental de v1 pero añade una ruta de UI WebGL y manejo multicliente que **todavía hay que validar en hardware**.

### 4.3. Dependencias y configuración de Render en ambos ZIP

`requirements.txt`:

```text
fastapi==0.116.1
uvicorn[standard]==0.35.0
```

`render.yaml`:

```yaml
services:
  - type: web
    name: quest-webxr-poc
    runtime: python
    plan: free
    buildCommand: pip install -r requirements.txt
    startCommand: uvicorn main:app --host 0.0.0.0 --port $PORT
```

No hay dependencia de Node.js ni de Three.js en estas versiones, ni Docker, ni necesidad de instalar un SDK de Meta. **La validación en Render sucedió desde el GitHub del usuario**. El `render.yaml` permite además un flujo tipo Blueprint, pero el servicio original se configuró como Web Service conectado al repo. No asumir que el usuario usa Blueprints.

---

## 5. Arquitectura actual y dirección de los datos

### 5.1. V1 (comprobada)

```text
Meta Quest / Quest Browser
    │
    │ HTTPS → GET /
    │
    ├── WebXR API
    │     ├── cabeza: XYZ + cuaternión
    │     └── controladores: XYZ + cuaternión + botones
    │
    └── WebSocket WSS /ws  [~10 Hz]
                         │
                         ▼
                   Render Web Service
                         │
                         ▼
                        FastAPI
                         │
             ┌───────────┴───────────┐
             │                       │
         Logs Render             GET /latest
             │                       │
             └───────── PC ──────────┘
```

### 5.2. V2 (prevista, pendiente de probar)

```text
        Meta Quest Q01                       Meta Quest Q02
   / → WebXR + HUD local               / → WebXR + HUD local
             │                                   │
             └──── WSS /ws?device_id=Q01         └── WSS /ws?device_id=Q02
                       │                                   │
                       └────────────────┬──────────────────┘
                                        │
                                        ▼
                                 FastAPI en Render
                                        │
                         devices = {Q01: ..., Q02: ...}
                                        │
                            broadcast 'device_update'
                                        │
                                        ▼
                              WSS /dashboard-ws
                                        │
                                        ▼
                      Navegador PC → GET /dashboard
                                        │
                            tarjetas Q01, Q02… en vivo
```

**El HUD de la Quest no requiere traer los datos de vuelta del servidor:** lee sensores localmente y los dibuja; el contador `ACK` sí confirma que Render ha recibido y respondido a mensajes. Esto evita confundir visualización local con transmisión exitosa.

### 5.3. Esquema aproximado de mensaje XR

El payload real enviado por v1/v2 incluye `client_time_ms`, `head`, `controllers`. La v2 identifica el dispositivo en la URL del WebSocket; el ID no tiene por qué estar dentro de cada mensaje:

```json
{
  "client_time_ms": 1234567.89,
  "head": {
    "x": 0.02, "y": 1.68, "z": -0.11,
    "qx": 0.01, "qy": 0.31, "qz": 0.02, "qw": 0.95
  },
  "controllers": {
    "left": {
      "x": -0.29, "y": 1.23, "z": -0.39,
      "qx": 0.0, "qy": 0.2, "qz": 0.1, "qw": 0.97,
      "trigger": 0.0, "squeeze": 0.0
    },
    "right": {
      "x": 0.35, "y": 1.28, "z": -0.42,
      "qx": 0.1, "qy": 0.4, "qz": 0.0, "qw": 0.91,
      "trigger": 0.72, "squeeze": 0.0
    }
  }
}
```

Valores **ilustrativos**, no datos reales medidos en las Quest del usuario.

`client_time_ms` proviene de `performance.now()` del navegador, **no es un timestamp Unix ni es comparable directamente entre Quest distintas**. Para guardar datasets reales o medir latencias debe diseñarse el esquema temporal apropiado, incluyendo timestamp de recepción en servidor e identificación de sesión. La referencia WebXR (`local-floor` o `local`) define coordenadas locales, no un espacio global común a todas las gafas ni un sistema calibrado entre estudiantes.

---

## 6. Instrucciones operativas ya acordadas (muy simples y explícitas)

Estas instrucciones son importantes porque el usuario pidió «muy muy para tontos» en la parte de las gafas. Codex debe mantener ese nivel de claridad en cualquier README o nueva versión.

### 6.1. Subir/deployar a Render

1. Descomprimir el ZIP elegido.
2. Subir **los archivos internos directamente a la raíz** del repositorio GitHub existente, no subir el ZIP como único archivo ni crear subcarpetas innecesarias.
3. Hacer commit y push.
4. En Render, usar el Web Service del mismo repositorio (no crear uno nuevo si ya existe).
5. Comprobar que el servicio hace build/deploy con:

   ```bash
   pip install -r requirements.txt
   ```

   Start Command:

   ```bash
   uvicorn main:app --host 0.0.0.0 --port $PORT
   ```

6. Abrir desde un navegador normal del PC `https://<URL-REAL-RENDER>/health`; esperar `{ "ok": true }`.
7. Para v1: abrir `/latest` y ver si hay un paquete. Para v2: abrir `/devices` y después `/dashboard`.
8. En PC puede salir WebXR «no disponible» (normal si el navegador/PC no soporta VR inmersiva).

### 6.2. Conectar una Meta Quest a la web (sin cable)

1. Encender las Meta Quest y **ponérselas**.
2. Comprobar que tienen acceso a Internet; si están en la misma Wi-Fi que el PC, bien, pero la conexión funciona a través del servicio en Render y no necesita descubrir el PC en la red local.
3. Encender/tener disponibles los dos Touch Controllers.
4. Abrir la app **Browser / Meta Quest Browser** dentro de las gafas.
5. En la barra de direcciones escribir la **misma URL HTTPS de Render** que abre en el PC. No `/health`, `/ws` ni `/dashboard`.
6. En v2: escribir un ID único, por ejemplo `Q01`, y pulsar **CONECTAR ESTA GAFA**.
7. Confirmar: `WebSocket: CONECTADO` y `WebXR: IMMERSIVE-VR DISPONIBLE`.
8. Apuntar con el mando y pulsar **ENTRAR EN VR**.
9. Aceptar una posible confirmación de entrada en modo inmersivo que muestre el navegador.
10. Mover la cabeza, subir y bajar los mandos, hacer círculos con la mano y apretar el gatillo derecho.
11. En v1 se veía un fondo oscuro (esperado). En v2 **se espera** ver el HUD con los números cambiando, pero hay que comprobarlo en Quest real.
12. En el PC, abrir `/dashboard` (v2) para ver Q01 y la telemetría que llega al backend. Repetir con `Q02` en otra Quest si hay una segunda disponible.
13. Si Render gratuito se había dormido, abrir la URL primero en PC puede ayudar a que el servicio vuelva a estar disponible. No usar «CONECTADO» como sinónimo de «está enviando datos XR» si no se ha entrado realmente en VR.

### 6.3. Prueba física mínima aceptable

- Al mover físicamente el mando derecho, cambian los campos `RIGHT x/y/z`.
- Al levantarlo o bajarlo, cambia normalmente `y`, pero la referencia exacta depende de espacio y postura.
- Al apretar el gatillo, `trigger` debería progresar aproximadamente de 0 a 1 si el perfil del control lo expone de ese modo.
- Al mover la cabeza cambian los valores de posición y/o orientación del `HEAD`; **girar sin trasladarse** cambia sobre todo cuaterniones, no necesariamente XYZ.
- Los ACK crecen y Render recibe datos del dispositivo.
- Con dos Quest, el dashboard distingue Q01 de Q02 y actualiza la tarjeta correcta.
- Cuando una Quest se desconecta, el dashboard puede reflejarlo.

---

## 7. Qué quiere el usuario ahora mismo de la v2

### Requisito A — no entrar a una pantalla visualmente vacía

El usuario dijo (parafraseado): «Cuando se conecten las gafas no quiero verlo todo oscuro; quiero ver los datos recogidos, porque si está negro parece que no funciona».

**Objetivo visual concreto dentro de VR**:

```text
┌───────────────────────────────────────────────────────────┐
│ XR TELEMETRY · Q01                                        │
│ Render ACK: 183                                           │
│                                                           │
│ HEAD  x 0.013   y 1.683    z -0.104                       │
│ LEFT  x -0.294  y 1.234    z -0.391  trigger 0.00         │
│ RIGHT x 0.347   y 1.281    z -0.417  trigger 0.72         │
│                                                           │
│ Mueve visor y mandos: los valores deben cambiar            │
└───────────────────────────────────────────────────────────┘
```

El HUD implementado en v2 muestra también grip (`squeeze`) y debe ponerse a prueba por legibilidad, comodidad estereoscópica y actualización. Un HUD que solo actualice localmente **no prueba** conectividad; conservar indicador de ACK o un indicador explícito de streaming al backend.

### Requisito B — visualizar en tiempo real desde el navegador del PC

El usuario dijo (parafraseado): «Quiero que en mi navegador pueda ver en tiempo real los datos que se envían desde las gafas y qué gafa los envía».

**Objetivo web**:

- URL simple `https://<SERVICIO>/dashboard`.
- Tarjetas `Q01`, `Q02`, `Q03`…
- Indicador de conexión/streaming (idealmente distinguir **conectada por WS** de **enviando telemetría ahora**).
- Posición XYZ de visor, mando izquierdo, mando derecho; trigger y grip.
- Número de paquetes por dispositivo.
- Actualización sin refrescar la página mediante WebSocket.
- Posibilidad de observar simultáneamente varias gafas con una única instancia de Render.

La v2 ya tiene una implementación tentativa de todo esto. Antes de ampliar el alcance, probar lo existente.

---

## 8. Checklist para validar la v2 en Quest reales

**Prueba 1: no romper lo validado.**

- [ ] Tras desplegar la v2 en Render, `GET /health` responde correctamente.
- [ ] La web `/` abre en Quest Browser.
- [ ] WebXR indica `IMMERSIVE-VR DISPONIBLE`.
- [ ] `CONECTAR ESTA GAFA` abre WS con `device_id=Q01`.
- [ ] `ENTRAR EN VR` inicia sesión sin excepción.
- [ ] Aparece un HUD **legible** dentro de las Quest; no pantalla vacía/negra.
- [ ] `HEAD`, `LEFT`, `RIGHT` se actualizan al mover dispositivos.
- [ ] `trigger` y `grip` se reflejan al pulsar mandos.
- [ ] `Render ACK` crece al mandar telemetría.

**Prueba 2: dashboard en PC.**

- [ ] `GET /dashboard` abre la página.
- [ ] `Dashboard WS: CONECTADO`.
- [ ] Al conectar Q01 aparece tarjeta.
- [ ] Al entrar en VR llegan datos con valores cambiantes y contador incremental.
- [ ] Si Q01 sale de VR pero deja WS abierto, no confundir «conectado» con «streaming activo».
- [ ] Al cerrar el WebSocket, cambia de estado.

**Prueba 3: multigafa.**

- [ ] Abrir la **misma URL** en otra Quest.
- [ ] Asignar `Q02` sin reutilizar `Q01`.
- [ ] Ambas tarjetas se ven por separado.
- [ ] Mover solo Q02 modifica sus datos y no los de Q01.
- [ ] Conectar/desconectar Q01 no cambia incorrectamente el estado de Q02.

**Prueba 4: tolerancia mínima a fallos.**

- [ ] Si Render se reinicia o se corta la red, el usuario ve un indicador entendible.
- [ ] Volver a cargar la página permite recuperar la experiencia.
- [ ] No quedan datos de sesiones antiguas presentados como streaming actual.

**Si algo falla:** comparar con la v1 que sí está validada para aislar si el problema lo introdujo el HUD WebGL, la identificación de Quest o el broadcast del dashboard.

---

## 9. Limitaciones y aspectos técnicos importantes (para Codex)

Estos no son requisitos de reingeniería inmediata; son **advertencias para no confundir POC con producto final**.

### 9.1. Estado en memoria y una sola instancia

`devices` y `dashboard_clients` viven en la memoria del proceso Python. Por tanto:

- Al reiniciar/redeployar Render se pierde el estado.
- En una instancia única de FastAPI/Uvicorn puede funcionar bien para una POC.
- **No** se puede asumir que el estado sea coherente entre múltiples workers/réplicas; para escalar sería necesario un broker o estado compartido.
- El backend no conserva datasets ni series históricas todavía.
- `/devices` es un snapshot del proceso, no una API de almacenamiento duradero.

### 9.2. ID duplicados

El usuario elige manualmente Q01, Q02, etc. En el `main.py` de v2, dos conexiones simultáneas con **el mismo ID** pueden sobrescribir el mismo registro; la desconexión de una podría marcar la otra como desconectada. Esto necesita al menos una política sencilla: IDs únicos durante la sesión y, si se desea, manejo de colisiones o `connection_id` interno. No confundir `device_id` con identificador permanente, autenticado, de hardware.

### 9.3. Conectada vs. emitiendo datos

En v2 la conexión WebSocket se establece al pulsar **CONECTAR ESTA GAFA**, **antes** de entrar en VR. Por eso una Quest puede aparecer como «CONECTADA» y tener `message_number=0`. Idealmente el dashboard debería distinguir:

- WS abierto / cliente disponible.
- XR activo y llegando telemetría reciente.
- WS cerrado o datos obsoletos.

Un simple `last_seen`/`last_telemetry_at` + intervalo desde último paquete ayuda a evitar malinterpretaciones.

### 9.4. Reconexión del cliente Quest

La v2 actual **no implementa reconexión automática robusta del WebSocket de la Quest**. El dashboard sí intenta reconectar, pero si Render se reinicia y cae el WS de la gafa, puede ser necesario pulsar otra vez conectar/refrescar. Mejorar con prudencia, sin introducir bucles de reconexión múltiples o mostrar estados falsos.

### 9.5. HTML/JavaScript y seguridad básica

El prototipo está deliberadamente simplificado. El dashboard v2 construye HTML dinámicamente con `innerHTML` incluyendo `device_id`, que llega de un cliente. **Antes de utilizarlo con estudiantes o hacerlo público, validar/restringir el ID y usar APIs DOM seguras (`textContent`) para texto no confiable**. También considerar límite de tamaño y frecuencia de mensajes y separar acceso de estudiantes y profesor si se usa con datos reales.

Actualmente `/dashboard`, `/devices` y WebSockets no tienen autenticación. **Cualquiera que conozca la URL podría ver información**. Para una POC aislada es una limitación conocida; para clases reales, protección de acceso y política de datos.

### 9.6. HUD estereoscópico v2

La v2 pinta el panel mediante un **rectángulo en coordenadas clip-space (`gl_Position`) para cada ojo**, no un panel 3D situado a una distancia física cómoda en el mundo virtual. Puede resultar poco natural, plano, demasiado cerca, incómodo o no dibujarse correctamente según runtime. **No se ha probado en las Quest reales.** Si hay problemas, considerar un HUD colocado correctamente en 3D con proyección/pose de referencia o una biblioteca ligera WebXR, manteniendo la prioridad de simplicidad. No introducir Three.js solo por estética si el shader actual se ve y cumple el objetivo.

Además, la v2 dibuja datos XYZ y botones. Aunque el backend envía quaterniones, el HUD no imprime orientaciones. Se puede ampliar después si conviene, pero el requisito inmediato es que XYZ y trigger sean visibles.

### 9.7. Frequencia de muestras y estadísticas

La POC transmite aproximadamente **10 Hz** para no inundar logs, suficiente para validar conectividad y mostrar cambios. Para entrenar reconocimiento de gestos se deberá evaluar si hacen falta 20/30/50/60 Hz o más y registrar tasas efectivas, muestras perdidas y duración de ventanas. No hay garantía estricta de 10 Hz constante: la ejecución depende de `requestAnimationFrame`, actividad XR, renderizado y red.

No afirmar que se está midiendo latencia de ida automáticamente: `ack` confirma recepción y respuesta, pero para medir RTT se necesita correlación de tiempo de envío y llegada. La latencia unidireccional requiere sincronización de relojes o metodología apropiada.

### 9.8. Perfiles y coordenadas de mandos

La asignación `gamepad.buttons[0]` a trigger y `[1]` a grip suele ser útil con controladores comunes, pero **conviene comprobar el perfil concreto de los mandos**; no es garantía universal para cualquier dispositivo XR.

`local-floor` se intenta primero y se cae a `local` si falla. En `local`, el origen y la altura relativa pueden ser diferentes; los datos no sirven para comparaciones absolutas entre usuarios sin normalización/alineación. Las trayectorias de ML deberían modelarse con coordenadas relativas, centrar la trayectoria, considerar escalado, rotación y segmentación por gesto, según las preguntas docentes.

### 9.9. Render gratuito

Para la POC el usuario ya usó Render con éxito. Un plan gratuito puede tener suspensión por inactividad, cold starts y límites de CPU/RAM; una conexión abierta enviando datos mantiene actividad, pero no se deben prometer cifras de capacidad multigafa sin pruebas. Una app por gafa **no** es necesaria. Es preferible una app con conexiones concurrentes e identificación explícita.

---

## 10. Evolución pedagógica prevista, una vez validada la v2

### 10.1. Taller A: Telemetría XR para Infraestructura y Computación en la Nube

**Objetivo:** experimentar con un productor de datos real, transmisión continua y múltiples clientes concurrentes.

**Versión 1 (ya casi disponible con la v2):**

```text
Quest Q01 / Q02 / ...
      │
      ├── WebXR tracking
      │
      └── WebSocket
             │
             ▼
           FastAPI en Render
             │
             ├── /devices: estado actual
             └── /dashboard: monitor en tiempo real
```

**Evolución futura, no implementada**:

```text
Meta Quest
  → WebSocket ingestion service
  → cola o broker (Redis Streams / RabbitMQ / Kafka / NATS)
  → consumidor
  → TimescaleDB / InfluxDB
  → Grafana
```

Conceptos de taller:

- Diferencia entre posición leída, mensaje enviado, mensaje aceptado y dato persistido.
- Frecuencia de muestreo vs. tamaño de paquete vs. throughput.
- Latencia RTT y jitter; medir correctamente.
- Desconexión de Quest y recuperación.
- Caída del servicio de base de datos, buffering y backlog.
- Concurrencia y separación por `device_id` / `session_id`.
- Escalado y límites de servicios cloud.
- Comparación posterior local/edge/cloud.

Ejemplo docente: si varios estudiantes mueven los mandos, visualizar los flujos de manera individual y luego medir tasa de eventos y uso de recursos. Con simulaciones se pueden introducir más clientes si faltan Quest reales.

### 10.2. Taller B: «Enséñale un gesto a una IA» para AA/DL

**Objetivo:** aprender clasificación de series temporales a partir de movimientos capturados por los propios estudiantes.

Gestos de ejemplo:

- `circle` (círculo con mando).
- `swipe_left`.
- `swipe_right`.
- `up`.
- `down`.

**Flujo docente esperado**:

1. Entrar en modo «Record Gesture».
2. Seleccionar clase/etiqueta del gesto.
3. Iniciar captura mediante botón (idealmente trigger o UI en VR).
4. Realizar varias repeticiones (inicialmente 15–20 por clase y alumno como orden de magnitud, sujeto a calidad de datos).
5. Guardar cada intento como una trayectoria/secuencia con metadatos mínimos (`device_id` pseudónimo, `session_id`, `gesture_label`, `repetition_id`, timestamps, datos del mando).
6. Exportar CSV/JSON de manera simple o almacenar datos de forma controlada.
7. Crear ventanas/secuencias y aplicar limpieza, resampling y normalización.
8. Entrenar baseline clásico (Random Forest sobre características estadísticas, SVM, etc.).
9. Entrenar un modelo secuencial (CNN 1D, LSTM/GRU y opcionalmente Transformer pequeño).
10. Evaluar con particiones que eviten fuga de datos, matriz de confusión y pruebas entre sujetos.
11. Implementar inferencia online: la Quest manda una trayectoria a FastAPI/model service, recibe clase/confianza y la muestra en VR.

Comparaciones pedagógicas especialmente deseables:

- Modelo de un estudiante probado por otro: generalización entre sujetos.
- Modelo individual vs. modelo conjunto de la clase.
- Cambios de escala/velocidad/rotación: robustness y domain shift.
- Random train/test a nivel de fotograma **no** es una evaluación válida de generalización de trayectorias: hay dependencia temporal. Partir por repetición y, cuando proceda, por estudiante.

**Importante:** ninguna funcionalidad de grabación, dataset, entrenamiento o inferencia ML está implementada en los ZIP v1/v2. Son objetivos futuros.

### 10.3. Integración opcional de los dos talleres

Una app «XR Data Lab» con modos:

```text
XR DATA LAB
  ├── TELEMETRY MODE
  ├── RECORD GESTURE MODE
  └── LIVE INFERENCE MODE
```

Arquitectura posible en el futuro:

```text
Quest / WebXR
     │
     ▼
WebSocket + FastAPI
     ├── telemetría → almacenamiento → dashboard
     └── gesto → modelo sklearn/PyTorch → predicción → Quest
```

No construir la arquitectura final todavía: primero consolidar v2 y su uso real con varias gafas.

---

## 11. Petición práctica recomendada para la siguiente sesión con Codex

Copiar o adaptar este prompt en Codex, una vez puestos los ZIP y este Markdown en la misma carpeta:

> Lee **completamente** `CONTEXTO_PARA_CODEX_XR_DATA_LAB.md`. Inspecciona y compara `quest-webxr-poc.zip` (v1, que YA se ha probado con éxito en Quest real y Render) y `quest-webxr-poc-v2.zip` (HUD en VR + identificación multigafa + dashboard, aún NO validada). Extrae la v2 a un directorio de proyecto editable, mantén una copia de v1 como referencia y examina el código. Priorizamos una POC pequeña y comprensible en FastAPI + HTML/JS + WebXR/WebGL + WebSocket alojada en Render. **No introduzcas Unity, frameworks complejos, bases de datos ni Docker por ahora.** Primero revisa riesgos/bloqueos concretos de v2 y haz solo las correcciones imprescindibles para que al entrar en VR se vea claramente un HUD legible con HEAD/LEFT/RIGHT XYZ y trigger, y para que `/dashboard` muestre en vivo los datos de varias Quest identificadas. Preserva las rutas de despliegue y proporciona instrucciones de prueba en Meta Quest Browser muy detalladas. Indica expresamente lo que has verificado estáticamente y lo que necesita prueba física real. No supongas que ya se ha probado la v2.

Opcionalmente, cuando la v2 funcione, continuar con una secuencia incremental:

1. Identificación única por gafa + estado real de streaming.
2. HUD cómodo/legible y métricas básicas.
3. Dashboard multigafa con tasas de mensajes.
4. Grabación de gestos etiquetados.
5. Exportación de datasets.
6. Entrenamiento / evaluación.
7. Inferencia del gesto en la Quest.
8. Persistencia/observabilidad cloud didáctica si se decide montar el taller extendido.

---

## 12. Convenciones, aceptación y límites de alcance

**Mantener como prioridades:**

- Código **mínimo** que un profesor de ciencia de datos pueda explicar.
- Toda operación de Quest explicada paso por paso.
- Una misma URL Render para todas las Quest.
- Sin instalación en las gafas para la POC.
- HUD que haga evidente al usuario que captura sensores.
- Dashboard web que reciba verdaderos datos del backend, no simulaciones.
- No perder la v1 funcional.
- Sin afirmar que «probado» significa «código generado».

**Aceptación de la siguiente iteración:**

1. Desde Quest Browser abrir la página, entrar en VR y **leer dentro de las gafas** números claros que cambian al mover cabeza y mandos.
2. Ver un indicador de que **Render ha recibido** mensajes (`ACK` o equivalente).
3. Desde PC entrar a `/dashboard` y ver una tarjeta Q01 con datos que evolucionan mientras se mueve la Quest.
4. Conectar Q02 a la **misma URL** y ver una segunda tarjeta independiente, si se dispone de dos gafas.
5. Poder diagnosticar con claridad el punto de fallo si alguna etapa no funciona.

**Lo que todavía NO puede afirmarse:**

- Que el HUD v2 ya se vea en Meta Quest (falta validación real).
- Que el dashboard v2 ya se haya probado con dos gafas simultáneas.
- Que exista una base de datos o un sistema persistente de telemetría.
- Que se pueda registrar y entrenar gestos con el código actual.
- Que haya cifras reales de RTT, capacidad de Render, pérdida de mensajes o frecuencia sostenida de muestreo.

---

## 13. Anexo: rutas y comandos de referencia

### Archivos del proyecto

```text
XR-LAB-CONTEXTO/
├── CONTEXTO_PARA_CODEX_XR_DATA_LAB.md    ← este documento
├── quest-webxr-poc.zip                   ← v1 confirmada
└── quest-webxr-poc-v2.zip                ← v2 propuesta
```

Recomendación cuando Codex comience a trabajar: extraer a subcarpetas (`reference-v1/`, `xr-lab/`) y trabajar sobre `xr-lab/` en vez de editar dentro del ZIP.

### Endpoints v1

| Método | Ruta | Uso |
|---|---|---|
| GET | `/` | Página Quest |
| GET | `/health` | Comprobación backend |
| GET | `/latest` | Último paquete global |
| WS | `/ws` | Flujo Quest ↔ servidor |

### Endpoints v2

| Método | Ruta | Uso |
|---|---|---|
| GET | `/` | Página Quest con identificación + HUD |
| GET | `/health` | Comprobación backend |
| GET | `/devices` | Snapshot en memoria por dispositivo |
| GET | `/dashboard` | Página del profesor |
| WS | `/ws?device_id=Q01` | Flujo específico de una Quest |
| WS | `/dashboard-ws` | Broadcast en tiempo real al dashboard |

### Puesta en marcha local opcional para depurar frontend/backend

Desde el directorio extraído:

```bash
python -m pip install -r requirements.txt
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

Después abrir `http://localhost:8000/health` en el PC. **Esto valida FastAPI pero no permite, por sí solo, entrar a WebXR desde una Quest apuntando al HTTP de la IP del PC.** Para las Quest usar el servicio HTTPS real de Render (la vía elegida).

### Configuración de Render si se necesitara replicar

```text
Servicio: Render Web Service (Python)
Rama: main (si esa es la rama del repositorio)
Root Directory: vacío si los archivos están en la raíz
Build Command: pip install -r requirements.txt
Start Command: uvicorn main:app --host 0.0.0.0 --port $PORT
```

La URL HTTPS de Render se obtiene del dashboard real del usuario; **no se conoce aquí**.

---

## 14. Resumen de una frase para Codex

**Tenemos una POC v1 de WebXR → FastAPI/WebSocket → Render que el usuario probó con éxito en Meta Quest; la v2 añade un HUD de telemetría dentro de VR y un dashboard multigafa pero está pendiente de prueba real. Hay que continuar desde estos ZIP, priorizar que la v2 funcione y se pueda diagnosticar fácilmente, y solo después avanzar hacia streaming/cloud observability y clasificación de gestos con ML.**
