# Avisos con permiso

**[Abrir el tablero interactivo](https://erickhdez616.github.io/avisos-con-permiso/)** · [Contrato de la API](API.md) · [Pruebas](test_dispatch.py)

Un taller termina un pedido y el mismo evento llega dos veces. En otro caso, el comprador retira el permiso después de la aprobación. Diseñé una cola que separa el permiso del destinatario, la aprobación del operador y el resultado de la entrega. Cada decisión queda registrada por folio.

![Cola interactiva de cien órdenes con la secuencia de un reintento](preview.jpg)

## Resultado reproducible

Ejecuté una prueba con 100 órdenes sintéticas en una API HTTP local. De 305 peticiones de eventos, 25 eran repeticiones. Quedaron 280 eventos únicos y **cero mensajes enviados al exterior**.

| Resultado final | Órdenes | Tratamiento |
|---|---:|---|
| Recibo del simulador | 69 | Un caso se recuperó tras esperar 60 segundos de reloj simulado. |
| Falta de permiso | 10 | Bloqueo inmediato. |
| Permiso retirado | 10 | Cancelación antes del envío. |
| Aprobación pendiente | 10 | Espera hasta revisión o vencimiento. |
| Fallo definitivo | 1 | Revisión del operador. |

Elige el folio **13** para ver el reintento, el **2** para ver una baja posterior a la aprobación y el **14** para ver un error definitivo. Las proporciones están construidas para ejercitar el sistema. No estiman la tasa de entrega de un canal real.

## Reproducción local

Python 3.10 o posterior. Solo biblioteca estándar. No se requieren cuentas, secretos ni conexiones de pago. El tablero también se puede abrir desde `docs/index.html`.

```sh
python -m unittest -v
python demo.py
python demo.py --export
```

El último comando reconstruye `docs/run.js` a partir de respuestas HTTP y de la bitácora de SQLite. El panel visualiza esa ejecución guardada. No está conectado al servidor de pruebas.

Para experimentar, inicia `python api.py` y usa los eventos de [API.md](API.md). El servidor escucha solo en la interfaz local. La cola avanza únicamente al pedir un paso del simulador.

## Decisiones de diseño

- **Eventos repetidos.** Un identificador y el mismo contenido devuelven la respuesta inicial. La consulta de estado indica el resultado actual. Un contenido distinto con la misma clave genera un conflicto.
- **Permiso vigente.** Las revisiones crecen de forma monótona. Una concesión atrasada no puede deshacer una baja. Volver a conceder el permiso tampoco revive avisos cancelados.
- **Control independiente del modelo.** La cola admite tres plantillas y referencias estructuradas. Una sugerencia de IA puede ayudar a clasificar el motivo en un sistema previo. El proceso exige aprobación y no acepta texto libre, teléfonos ni direcciones como destinatarios.
- **Concurrencia.** Una transacción de escritura serializa la selección y el recibo local. El banco de pruebas lanza hasta ocho trabajadores y verifica persistencia al reiniciar.
- **Ventana de operación.** De 08:00 inclusive a 20:00 exclusiva en un reloj fijo UTC−06. Ante dos fallos transitorios, el siguiente intento se habilita después de 60 y 120 segundos respectivamente, sujeto al próximo paso y a la ventana. En cada paso de proceso (`tick`) marco los vencimientos antes de elegir una orden. Si llega una baja antes de ese paso, un aviso activo puede quedar cancelado en lugar de vencido. Ambos estados impiden un recibo.

## Prueba entre turnos

Ejecuta `python overnight.py ../ensayo-local` después de las 20:00 o antes de las 08:00 UTC−06. Repite el comando con la misma carpeta antes y después de la apertura, antes de las 20:00. Se reinicia el proceso y se reproducen los mismos nueve eventos. Debe aparecer un solo recibo para la orden aprobada, ninguno para la cancelada y ninguno para la que sigue en revisión. El registro queda en `observations.jsonl`. No se instala un programador de tareas.

## Límites y siguiente paso

El simulador escribe su recibo en la misma base de datos. Una entrega externa podría producirse aunque se perdiera la respuesta. En ese entorno habría que reconciliar recibos con el proveedor, usar claves de idempotencia que este respete, separar credenciales y perfiles de acceso, documentar el origen del permiso, definir retención y acordar una zona horaria por destinatario. Esta demostración no acredita cumplimiento normativo ni incluye autenticación de producción.

Para evaluar un piloto mediría avisos duplicados, bajas respetadas y tiempo de revisión durante una semana en paralelo, sin habilitar envíos. Una sola salida sin autorización sería motivo de detener la prueba.

## English summary

I built a local notification outbox with a permission ledger, a human approval step and a simulated delivery adapter. A 100-order run processed 305 HTTP event requests, recognized 25 replays and produced 69 local receipts. Ten opt-outs cancelled previously approved notices. The simulation contacted nobody. Use `python demo.py` to reproduce the figures or inspect an order in the [interactive audit trail](https://erickhdez616.github.io/avisos-con-permiso/).

Proyecto personal de Erick Hernández, desarrollado con apoyo de IA. Todo el material de prueba es sintético.
