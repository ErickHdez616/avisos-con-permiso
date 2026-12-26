# Avisos con permiso

**[Ver los folios](https://erickhdez616.github.io/avisos-con-permiso/)** · [Contrato de la API](API.md) · [Controles de concurrencia](test_dispatch.py)

Un taller termina un pedido y el mismo evento llega dos veces. En otro caso, el comprador retira el permiso después de la aprobación. Diseñé una cola que separa el permiso del destinatario, la aprobación del operador y el resultado de la entrega. Cada decisión queda registrada por folio.

![Cola interactiva de cien órdenes con la secuencia de un reintento](preview.jpg)

## Qué ocurrió con las 100 órdenes

Construí un lote de 100 órdenes con permisos, reintentos y bajas. Lo procesé a través de la API HTTP local. De 305 peticiones de eventos, 25 eran repeticiones. Quedaron 280 eventos únicos y **cero mensajes enviados al exterior**.

| Resultado final | Órdenes | Tratamiento |
|---|---:|---|
| Acuse local | 69 | Un caso se recuperó tras esperar 60 segundos en el reloj del lote. |
| Falta de permiso | 10 | Bloqueo inmediato. |
| Permiso retirado | 10 | Cancelación antes del envío. |
| Aprobación pendiente | 10 | Espera hasta revisión o vencimiento. |
| Fallo definitivo | 1 | Revisión del operador. |

El folio **13** obtuvo acuse al segundo intento. En el **2** la baja llegó tras la aprobación. En el **14** el rechazo cerró la orden. La distribución de eventos la fijé al construir el lote.

## Reproducción local

Python 3.10 o posterior. Solo biblioteca estándar. No se requieren cuentas, secretos ni conexiones de pago. El tablero también se puede abrir desde `docs/index.html`.

```sh
python -m unittest -v
python lote.py
python lote.py --export
```

El último comando reconstruye `docs/run.js` a partir de respuestas HTTP y de la bitácora de SQLite. La interfaz lee este historial guardado.

Inicia `python api.py` y usa los eventos de [API.md](API.md). El servidor escucha solo en la interfaz local. La cola avanza únicamente al pedir un paso de la cola.

## Decisiones de diseño

- **Eventos repetidos.** Un identificador y el mismo contenido devuelven la respuesta inicial. La consulta de estado indica el resultado actual. Un contenido distinto con la misma clave genera un conflicto.
- **Permiso vigente.** Las revisiones crecen de forma monótona. Una concesión atrasada no puede deshacer una baja. Volver a conceder el permiso tampoco revive avisos cancelados.
- **Control independiente del modelo.** La cola admite tres plantillas y referencias estructuradas. Una sugerencia de IA puede ayudar a clasificar el motivo en un sistema previo. El proceso exige aprobación y no acepta texto libre, teléfonos ni direcciones como destinatarios.
- **Concurrencia.** Una transacción de escritura serializa la selección y el recibo local. El control de concurrencia lanza hasta ocho trabajadores y verifica persistencia al reiniciar.
- **Ventana de operación.** De 08:00 inclusive a 20:00 exclusiva en un reloj fijo UTC−06. Ante dos fallos transitorios, el siguiente intento se habilita después de 60 y 120 segundos respectivamente, sujeto al próximo paso y a la ventana. En cada paso de proceso (`tick`) marco los vencimientos antes de elegir una orden. Si llega una baja antes de ese paso, un aviso activo puede quedar cancelado en lugar de vencido. Ambos estados impiden un recibo.

## Continuidad entre turnos

Ejecuta `python overnight.py ../registro-local` después de las 20:00 o antes de las 08:00 UTC−06. Repite el comando con la misma carpeta antes y después de la apertura, antes de las 20:00. Se reinicia el proceso y se reproducen los mismos nueve eventos. Debe aparecer un solo recibo para la orden aprobada, ninguno para la cancelada y ninguno para la que sigue en revisión. El registro queda en `observations.jsonl`. No se instala un programador de tareas.

## Alcance de los acuses

La cola y los acuses comparten una transacción local. En un canal externo, una respuesta perdida puede ocultar una entrega. Antes de conectar ese canal reconciliaría las claves de envío con cada acuse del proveedor y acordaría reglas de retención, control de acceso y huso horario. Descarté el contacto automático cuando el permiso no está vigente.

## English summary

I built a local notification outbox with a permission ledger, a human approval step and a local receipt adapter. A 100-order run processed 305 HTTP event requests, recognized 25 replays and produced 69 local receipts. Ten opt-outs cancelled previously approved notices. The queue has no external transport. Use `python lote.py` to reproduce the figures or inspect an order in the [interactive audit trail](https://erickhdez616.github.io/avisos-con-permiso/).

Proyecto personal de Erick Hernández, desarrollado con apoyo de IA. Los folios se generan por código.
