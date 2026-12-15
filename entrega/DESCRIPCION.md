# Luz Verde: escanea, paga y sal

**El problema.** En México, 85.2% de la gente paga principalmente en efectivo las compras de hasta $500. Solo 38% de las personas de 18 a 70 años conoce CoDi y, de ellas, 12.8% lo ha usado: cerca de 5 de cada 100 (ENIF 2024). Desde noviembre de 2026, la Ley de Economía Digital impulsa los pagos electrónicos. Falta una razón cotidiana para usar CoDi. Saltarse la fila puede serlo.

**La solución.** El cliente escanea sus productos con su celular, paga con CoDi y recibe un QR de salida. En la puerta, el personal lo escanea y ve un semáforo. No se instala ninguna app ni se compra hardware especial.

**Cómo usa CoDi y la API de pey**

| Llamada | Para qué |
|---|---|
| `POST /codi/qr` | QR de cobro en un monitor de autocobro |
| `GET /transaction/codi/qr/{id}` | Confirmar el pago si el webhook no llega |
| `POST /payment-link/create` | Pagar en el mismo celular |
| `POST /payment-link/update` | Ajustar el monto si el carrito cambia |
| `GET /payment-link/{id}` | Verificar estado y monto del enlace |
| Webhook con firma | Recibir la confirmación de ambos caminos |

El QR de salida solo existe cuando pey confirma el pago. El navegador del cliente nunca decide precios ni si pagó.

**Casos difíciles resueltos**

- Webhook ausente: la app consulta a pey.
- Aviso repetido: se cuenta una sola vez.
- Monto o productos distintos, o segundo pago: pasa a revisión y el personal decide.
- QR de cobro vencido: antes de crear otro, se revisa si el anterior ya se pagó.
- Captura del QR de salida: sirve una sola vez.

**Confianza sin castigar a todos.** Algunas compras se revisan al azar. Encontrar una diferencia aumenta la frecuencia; las compras limpias la reducen. El cliente no ve su puntaje.

**Para la tienda.** El personal sube su catálogo con un CSV, muestra los cobros y resuelve pagos dudosos desde una página. Modelo de piloto: una tienda, una instalación, sus propias credenciales de pey.

**Prueba con personas.** Cinco personas compraron sin instrucciones, en 1 a 2 minutos. Vimos exceso de texto, botones sin color, falla de cámara en iPhone y un pago con enlace sin QR de salida; todo quedó corregido.

**Límites honestos**

- El historial del cliente vive en su navegador: cambiar de celular, borrar datos o pasar 30 días sin usarlo lo reinicia.
- No detecta un producto sin escanear; disuade con revisiones.
- La demo admite cobros de máximo $1.00.

**Componentes previos y de terceros.** No reutiliza código ni diseños previos: se construyó durante el hackatón. Terceros: API de pey, Flask, gunicorn, requests, standardwebhooks, python-dotenv, qrcode, Pillow, html5-qrcode, JsBarcode, Google Fonts y Render. Programado con ayuda de Claude; clip inicial generado con Gemini.

**Siguientes pasos**

1. Piloto en una tienda pequeña.
2. Inicio de sesión para conservar el historial.
3. Dividir la cuenta entre varias personas.
4. Factura CFDI y panel para el dueño.
