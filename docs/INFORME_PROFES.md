# XR Data Lab: qué cambia para la sesión de las gafas

¡Hola! Os cuento rápido cómo queda. La app de las Quest es la misma que ya probamos (una web, cada
gafa con su ID: Q01, Q02…). Ahora está montada para generar un dataset de números escritos en el aire.

**En VR**
- Tienen una pizarra con cuadrícula de referencia (opcional, no hace falta usarla) y una botonera
  con 0–9 a la derecha. Las dos se pueden mover con el mando.
- Flujo: aprietan el gatillo y dibujan un número, sueltan, apuntan a la botonera y pulsan qué número
  han escrito. Al clasificar se borra la tinta y a por el siguiente. Si clasifican mal, problema suyo :)

**Qué se registra**
- Telemetría continua del visor y de los dos mandos (posición + orientación, gatillo, grip),
  60 muestras/s mientras dibujan y 20/s el resto del tiempo.
- Eventos intercalados en ese flujo: inicio de trazo, fin de trazo, número elegido, borrados, etc.
- No les damos los números ya cortados: tienen que encontrar en el flujo dónde empieza y dónde acaba
  cada uno, y a qué etiqueta corresponde.

**Cómo se guardan los datos**
- Cada grupo abre en su portátil la página de grabación de su gafa (la misma URL de la app +
  `/dashboard?gafa=Q03`). Ahí ven en 3D lo que hace su compañero y se van guardando CSV automáticamente
  cada 10 minutos en una carpeta del portátil. Nadie tiene que parar.
- Yo grabo todas las gafas a la vez como respaldo.
- Dónde los cargan después para el ETL lo decide Pablo.

**Lo que viene después**
- Parte de Pablo (ETL): con esos datos crudos, sacar dos datasets: (1) posiciones en el tiempo de cada
  número etiquetado y (2) apilado de desplazamientos dx/dy/dz con su etiqueta.
- Parte de AA/DL: entrenar modelos con los dos datasets y comparar. Eso viene más adelante.

**Mañana**: 4 horas con las gafas sacando números. Hay una radio lo-fi en la sala para amenizar y…
que no pulsen el joystick.
