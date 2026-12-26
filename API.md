# Contrato de la API de avisos

`python api.py --port 8172 --db avisos.db` inicia el servidor local. Usa solo referencias sin datos personales. Las horas de los eventos se expresan en segundos desde el inicio de la época Unix, en UTC. La ventana fija de operación se aplica al ejecutar cada paso.

| Método y ruta | Función |
|---|---|
| POST `/v1/events` | Registra permiso, orden, aprobación o cancelación. |
| GET `/v1/messages/E-Q1` | Devuelve estado, intentos y vista previa de la referencia. |
| GET `/v1/counts` | Resume estados y recibos locales. |
| POST `/v1/sandbox/tick` | Procesa como máximo una orden elegible con el resultado indicado. |

El cuerpo debe ser un objeto JSON de 1 a 4,096 bytes. Usa `application/json`. No se permiten campos adicionales ni claves JSON repetidas. La API está pensada para un cliente de terminal local. Rechaza peticiones de páginas web con cabecera `Origin`.

## Ciclo de autorización y acuse

Ejecuta el siguiente código en otro proceso mientras el servidor esté activo y con una base vacía.

```python
from http.client import HTTPConnection
import json
from time import time

def post(data, path="/v1/events"):
    conn = HTTPConnection("127.0.0.1", 8172, timeout=5)
    try:
        conn.request("POST", path, json.dumps(data), {"Content-Type": "application/json"})
        response = conn.getresponse()
        print(response.status, json.loads(response.read()))
    finally:
        conn.close()

now = int(time())
post(dict(id="E-G1", op="consent", contact="C-1", revision=1, allowed=True))
item = dict(id="E-Q1", op="queue", contact="C-1", reference="R-9",
            template="pickup", due=now, expires=now+86400)
post(item)
post(item)  # Repetición de la solicitud original.
post(dict(id="E-A1", op="approve", message="E-Q1"))
post({"outcome": "ok"}, "/v1/sandbox/tick")
```

Fuera de la ventana el resultado es `quiet`. Registra una baja antes de un paso con `post(dict(id="E-R1", op="consent", contact="C-1", revision=2, allowed=False))`. Para cancelar solo un aviso usa `post(dict(id="E-X1", op="cancel", message="E-Q1"))`. Ninguna de esas operaciones deshace una aceptación previa.

- Identificadores con prefijo `E-` para eventos, `C-` para contactos y `R-` para referencias. El sufijo contiene de 1 a 16 letras mayúsculas sin acento o dígitos.
- Plantillas enumeradas en `dispatch.py`. Valores disponibles `pickup`, `appointment` y `delivery`.
- Un mismo contacto, referencia y plantilla solo admite una orden. Si el caso requiere una nueva comunicación, una persona debe revisar la causa y autorizar una referencia distinta.
- Intervalo de vigencia positivo de hasta siete días, con vencimiento antes de 2100. Se incluyen las órdenes con vencimiento futuro y llegada a su hora programada.
- El receptor local acepta `ok`, `temporary` o `permanent`. Los estados `expired`, `failed`, `cancelled`, `blocked` y `accepted` son terminales.

| Respuesta | Interpretación |
|---|---|
| 201 | Evento incorporado. La decisión puede ser de bloqueo. |
| 200 | Repetición exacta, consulta o paso del receptor. |
| 400, 413, 415, 422 | Revisar formato, tamaño, tipo o contenido. |
| 403 | Origen o host no admitido en esta API local. |
| 404 | Referencia o ruta inexistente. |
| 409 | Datos incompatibles con un identificador, revisión o estado anterior. |
| 408, 503 | Tiempo agotado o almacenamiento no disponible. Consultar estado antes de repetir con la misma clave. |
