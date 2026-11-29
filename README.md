# XR DATA LAB v4

Meta Quest → WebXR → WebSocket → FastAPI en Render (capa gratuita) → dashboard en el PC.

## Novedad de la v4: «vista desde la gafa» en el dashboard
El dashboard ya no muestra un plano 2D: **reconstruye en 3D lo que ve cada persona**, en directo.
No se transmite vídeo. Con la posición y la orientación del visor y de los mandos (~20 paquetes/s, lo mismo que en la v3) el PC vuelve a dibujar la misma sala blanca, las estelas y la tinta.

- **Tres cámaras por gafa:**
  - **Ojos**: lo que ve la persona, con una retícula en el centro de su mirada.
  - **Hombro**: cámara detrás de la persona, con el avatar del visor, los mandos y la pirámide de su campo de visión.
  - **Dron**: vista desde arriba de la zona de juego (el anillo es el círculo de 1 m alrededor del origen).
- **Modo proyección**: oculta tablas y métricas y deja solo el mosaico de vistas, pensado para el proyector del aula.
- **Pantalla completa** por gafa (botón en la esquina de cada vista).
- Superposición «EN DIRECTO / SIMULADOR / PAUSA», latencia y paquetes por segundo sobre cada vista; «SIN SEÑAL» si la gafa deja de enviar datos.
- Movimiento suavizado entre paquetes y trazos de tinta redondeados (curvas Catmull-Rom).
- Un único contexto WebGL dibuja todas las vistas, así que aguanta muchas gafas a la vez.
- Atajos de teclado: `1` Ojos · `2` Hombro · `3` Dron · `P` modo proyección.
- Se mantienen la tabla de posiciones, *Limpiar dibujo*, *Ampliar* y *Descargar CSV*.

Limitación: es una recreación, no vídeo. Se ve exactamente la escena de la app, pero no el paso-a-través de la cámara ni los menús del sistema de Meta. Si el dashboard se abre a mitad de sesión, no aparece la tinta que se dibujó antes.

**No hay cambios en la gafa ni en el servidor**: solo cambia `dashboard.html` (y el título de `main.py`).

## Archivos
| Archivo | Para qué |
|---|---|
| `main.py` | Servidor FastAPI (solo reenvía datos; guarda el último estado en memoria) |
| `index.html` + `static/xr.js` | Página de la gafa y escena 3D (three.js desde CDN) |
| `dashboard.html` | Panel del profesor en `/dashboard` |
| `requirements.txt`, `render.yaml` | Dependencias y configuración de Render |

## Probar en local
```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Abre http://localhost:8000 (simulador) y http://localhost:8000/dashboard.
WebXR en la Quest necesita HTTPS, así que en las gafas usa la URL de Render.

## Render
Build: `pip install -r requirements.txt` · Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
Para actualizar el servicio actual (`quest-webxr-poc`) basta con sustituir `dashboard.html` (y `main.py`) en el repositorio desde el que despliega.
