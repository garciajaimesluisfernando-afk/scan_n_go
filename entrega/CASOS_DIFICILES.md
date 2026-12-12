# Casos difíciles resueltos

| Qué puede pasar | Qué hace Luz Verde |
|---|---|
| El webhook no llega o se atrasa | La pantalla del cliente consulta a pey (QR o enlace) y confirma el pago. |
| El mismo aviso llega dos veces | Se identifica por `transactionId` y se cuenta una sola vez. |
| Llega un aviso falso | La firma no coincide: se rechaza con 401. |
| El monto pagado no es el del carrito | No hay QR de salida: pasa a revisión. |
| Los productos cambiaron después de tocar Pagar | Pasa a revisión, aunque el total coincida. |
| Se paga dos veces el mismo carrito | Pasa a revisión para que el personal decida. |
| Un enlace queda en `partial` | No cuenta como pagado: pasa a revisión. |
| Un pago se queda en `processing` más de 15 minutos | Pasa a revisión. |
| El QR de cobro vence (10 minutos) | Antes de crear otro, se revisa si el anterior ya se pagó. |
| Doble toque en Pagar | El carrito se bloquea con el primer toque. |
| Alguien reusa una captura del QR de salida | El segundo escaneo dice "YA USADO". |
| Llega dinero de una compra anulada | El personal ve que hay que devolverlo. |
| Se reinicia el servidor | Los carritos se recuperan del disco. |
| La tienda sube un catálogo con errores | No se guarda nada; se muestra qué fila corregir. |
| La tienda cambia precios después de una venta | El ticket conserva lo que se compró. |
