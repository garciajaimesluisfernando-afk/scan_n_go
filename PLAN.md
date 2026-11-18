# PLAN: Scan & Go con semáforo de salida

Borrador v1 (17 nov 2026). Hackatón México 2026: pago digital con CoDi y la API de pey.

## 1. Problema
Visitar un supermercado toma mucho tiempo, sobre todo por las filas en caja. Quien compra pocos productos espera lo mismo que quien compra un carrito lleno.

## 2. Solución
El cliente escanea los productos con su celular mientras compra, paga desde el mismo celular con CoDi (API de pey) y, una vez confirmado el pago, recibe un QR de salida que un guardia revisa en segundos.

Pensado para supermercados, aunque cualquier tienda pequeña podría usarlo.

## 2.1 Posicionamiento y plataforma
- **Historia:** lo que hoy solo pueden tener las cadenas grandes, ahora lo puede tener cualquier tienda: sin hardware caro, solo un celular y una página web.
- **Plataforma:** aplicación web que funciona bien en el celular (sin instalar nada). Tres vistas: cliente, guardia y panel del dueño.
- **Limitación a considerar:** CoDi depende de que el banco del cliente lo soporte. Revisar en la API de pey si hay otros métodos de pago como alternativa.

## 3. Qué lo hace distinto
- **Semáforo de salida:** el guardia escanea el QR de salida y ve verde (pase libre) o "revisar" (comparar el carrito contra lo que lleva).
- **Historial interno:** el guardia marca el resultado de cada revisión ("todo bien" o "diferencia encontrada") y eso alimenta un historial por cliente, que el cliente no ve. Con historial limpio se revisa menos y con diferencias se revisa más.
- **Pago confirmado desde el servidor:** el QR de salida solo existe después de que el webhook confirma el cobro.

## 4. Flujo principal
1. El cliente inicia sesión (correo o teléfono, necesario para el historial).
2. Escanea productos con el celular y se arma el carrito.
3. Presiona "Pagar": se crea un cobro con la API de pey y paga en el mismo celular (enlace de pago o notificación CoDi; por confirmar en docs.pey.mx).
4. pey avisa por webhook. El servidor valida el aviso y marca la compra como pagada.
5. La app muestra el QR de salida (solo si el pago está confirmado).
6. El guardia lo escanea y ve el semáforo. Si es "revisar", compara el carrito con lo que lleva.
7. El guardia registra el resultado y se actualiza el historial del cliente.

## 4.0 Un solo QR (el de salida) y pago con enlace
El cliente nunca tiene que escanear un QR de pago con el mismo celular en el que lo ve. Método elegido: **enlace de pago de pey** (docs.pey.mx).
- El servidor llama a `POST https://api.pey.mx/payment-link/create` con `amount`, `successUrl`, `backUrl`, `hasTip: false`, `clientReferenceId` (id del carrito, o carrito + participante) y `metadata`.
- La respuesta trae `id` y `url`. El botón "Pagar" abre esa `url` en el mismo celular.
- Al terminar, pey redirige a `successUrl` o a `backUrl`. Esas pantallas **no prueban el pago**: solo informan.
- La confirmación real es el webhook (ver 4.4).
- Alternativas por si hacen falta: notificación CoDi por número de celular (la API tiene webhooks de CoDi push) o QR en una pantalla de la tienda.
El único QR que se muestra al cliente es el de salida, y solo aparece cuando el pago está confirmado.

## 4.4 Confirmación por webhook (pey)
- Evento: `payment_link.status_updated`, con `paymentLinkId`, `status` (`paid`, `pending` o `processing`), `clientReferenceId` y `transactions`.
- Solo `paid` genera el QR de salida.
- **Firma:** pey firma con Standard Webhooks. Verificar la firma con el secreto del webhook usando el cuerpo sin procesar. Rechazar los avisos con firma inválida.
- **Idempotencia:** guardar el encabezado `webhook-id`. Si llega repetido, no generar otro QR.
- **Respaldo (Get Payment Link, `GET /payment-link/{id}`):** devuelve `status` (`pending`, `processing`, `paid` o `partial`), `amount`, `paymentMethods`, `clientReferenceId` y `transactions`. Antes de generar el QR de salida, el servidor consulta el enlace y exige `status = paid` y `amount` igual al total del carrito, sin fiarse solo del webhook. También se consulta cuando el cliente llega a `successUrl` y mientras el carrito está en `confirmando_pago` (por ejemplo, cada pocos segundos hasta 15 minutos), por si el webhook se retrasa o no llega.
- **Estado `partial`:** aparece en Get Payment Link, pero no está explicado en la documentación que vimos ni en el webhook. Tratarlo como NO pagado: no hay QR de salida y el carrito pasa a `en_revision`. Por probar qué lo provoca.
- **Secretos:** API key y secreto del webhook en variables de entorno, nunca en el repo ni en el código del celular.
- Una API key solo puede tener un webhook: usar una **API key nueva** para este proyecto, para no romper el de cuenta compartida.
- Depuración: portal.mipey.mx/developers, botón "Webhook Logs".
- **Dos eventos por el mismo endpoint** (una API key tiene un solo webhook): separar por el campo `type`.
  - `payment_link.status_updated`: trae `status` (`paid`, `pending` o `processing`) y `clientReferenceId`.
  - `codi.pn.payment_received`: se dispara solo cuando el pago de la notificación push CoDi se completó. No trae `status` ni `clientReferenceId`; trae `amount`, `transactionId`, `concept` y `metadata` (con `externalMetadata`). Para ligarlo al carrito hay que usar `metadata.externalMetadata` o `concept` (por confirmar cómo se llenan al crear la notificación).
  - Un evento con `type` desconocido nunca se trata como pagado.
- **Validar el monto:** `amount` debe coincidir con el total del carrito. Si no, no generar el QR de salida y marcar la compra para revisión.
- Deduplicar también por `transactionId` en los avisos de CoDi push.
- Por ahora el enlace de pago es el camino principal; la notificación push CoDi es opcional (semana 3 si sobra tiempo).
- Por probar: el ejemplo de la documentación muestra `paymentMethod: "CARD"`, lo que sugiere que el enlace acepta tarjeta además de CoDi. Confirmarlo con un enlace de prueba.

## 4.1 Casos que hay que resolver
- **Webhook repetido:** el QR de salida se genera una sola vez (idempotencia).
- **Pago tardío:** el carrito queda "pendiente" y el QR aparece cuando llegue la confirmación. Se espera hasta 15 minutos a que el pago se refleje (puede depender del banco).
- **Pago fallido o cancelado:** el carrito vuelve a estar editable, sin QR de salida.
- **Devolución:** por definir (qué pasa con el QR y con el historial).
- **Webhook falso:** validar que el aviso venga realmente de pey.

## 4.2 Compra compartida (cuenta compartida dentro del scan & go)
Varias personas llenan un carrito juntas (familia, roomies) y cada una paga su parte con su propio cobro.
- Cada producto escaneado se asigna a una persona (o se divide entre varias).
- Cada participante tiene su cobro y su estado (pendiente o pagado).
- El QR de salida solo aparece cuando **todas** las partes están pagadas, o por cada persona si se quiere salir por separado (por definir).
- El carrito sigue abierto mientras no se liquide.

## 4.3 Principios de navegación (cliente, guardia y dueño)
Aprendidos de la primera versión de cuenta compartida:
- **Inicio con carritos abiertos:** pantalla fija con todos los carritos que siguen abiertos y dos opciones claras: "Crear nuevo" o "Entrar a uno abierto".
- **Navegación visible:** botón explícito de "Inicio" o "Volver" en todas las pantallas, siempre en el mismo lugar. El logo clicable no basta.
- **Nunca dejar al usuario sin siguiente paso:** tras marcar su consumo, mostrar confirmación con botones como "Agregar el consumo de otra persona", "Ver cómo va la cuenta" e "Ir al inicio".
- **Probar con alguien que no programe:** donde se pierda, hay que corregir.

## 4.5 Estados del carrito en nuestra app
Los estados de pey (`pending`, `processing`, `paid`) los asigna pey. Los del carrito son nuestros y cambian según lo que llegue por el webhook:
- `abierto`: se están escaneando productos.
- `esperando_pago`: se creó el enlace y el cliente aún no paga. Pantalla: "Completa tu pago". **Decidido:** un solo enlace por carrito, sin temporizador (idea de Luis Fernando). Según la documentación, `POST /payment-link/update` solo cambia el `amount` y solo mientras el enlace está en `pending`. Entonces, si el cliente agrega o quita productos, se actualiza el monto del **mismo** enlace (misma URL), sin crear otro ni versionar el `clientReferenceId`. Si el enlace ya pasó de `pending` (en proceso o pagado), el carrito no se puede editar y se muestra "Confirmando tu pago…". No vimos un endpoint para cancelar enlaces, así que un enlace abandonado puede pagarse después: si llega `paid`, se valida el monto contra el carrito y, si no coincide, pasa a `en_revision`. Por probar: qué responde la API cuando falla la actualización (la documentación lista un 409 sin explicarlo) y si la página de pago muestra el monto nuevo al recargarla.
- `confirmando_pago`: pey reporta `processing`. Pantalla: "Confirmando tu pago…" (nunca dejar al cliente sin saber qué pasa). **Decidido:** se espera hasta 15 minutos a que el pago se refleje; si pasa ese tiempo sin confirmación, pasa a `en_revision`.
- `pagado`: llegó `paid` con el monto correcto. Se genera el QR de salida.
- `pago_fallido` o `cancelado`: el cliente llegó a `backUrl` o el pago falló. El carrito vuelve a ser editable.
- `en_revision`: el monto no coincidió, el enlace quedó en `partial` o hubo un aviso raro. No hay QR de salida hasta revisar.
- `salida_verificada`: el guardia registró el resultado. La revisión la hace el guardia en la salida, como en un Sam's.
- **Decidido:** el carrito se conserva tras un pago cancelado o vencido.
Por confirmar con pruebas: cuándo exactamente manda pey `pending` y `processing` (revisar Webhook Logs en el portal).

## 5. Score del cliente y semáforo
**Decidido:**
- Todos los clientes empiezan con un score de **10**.
- Un resultado bueno deja el score como está. Uno malo (diferencia encontrada en la revisión) lo resta.
- Si el cliente salió en rojo una vez, **la siguiente compra siempre se revisa**.

**Decidido (números iniciales, ajustables tras probar):**
- Una diferencia encontrada resta **3 puntos**.
- Si el guardia marca "error sin mala fe", **no resta**, pero queda anotado en el historial.
- Se recupera **1 punto por cada 3 compras limpias**, sin pasar de 10.
- Frecuencia de revisión: con 8 o más puntos se revisa 1 de cada 10; de 5 a 7, 1 de cada 3; con 4 o menos, siempre.
- Después de salir en rojo una vez, la siguiente compra siempre se revisa.

**Por confirmar:**
- Que "rojo" signifique "diferencia encontrada tras la revisión".
- El semáforo lo decide la regla y lo confirma el guardia. Ninguna IA castiga ni decide sola sobre personas.

## 6. Alcance mínimo para el demo
- Catálogo de 10 a 20 productos con código de barras y precio.
- Escaneo desde el navegador del celular.
- Pago real con pey (monto pequeño) y webhook funcionando.
- Vista del guardia con semáforo.
- 3 o 4 clientes de prueba: uno limpio, uno con un strike y uno que siempre se revisa.
- Panel del dueño (diferenciador): compras marcadas, resultados de las revisiones, qué tan seguido hay diferencias, y a qué hora y en qué productos se concentran.

## 7. Extra si sobra tiempo
- Pulir la compra compartida más allá de lo básico (ver 4.2).
- Resumen para el dueño escrito por un modelo de IA a partir de las revisiones.
- Reconocimiento de productos a granel con foto.

## 8. Seguridad
- Llaves de pey en variables de entorno; `.env` fuera del repo.
- Validar origen del webhook.
- No usar datos reales de clientes en el demo.

## 9. Pendientes por confirmar
- Si pey reintenta los webhooks fallidos y cuántas veces (no aparece en la introducción de webhooks).
- Significado del error 409 de "Update Payment Link" y del estado `partial` de "Get Payment Link".
- Qué trae el campo `paymentMethods` de un enlace (para saber si acepta tarjeta además de CoDi) y qué detalla "Get Transaction" (aún por leer).
- Criterios de evaluación del hackatón y fecha exacta de entrega.
- Cómo se identifica al cliente en el demo.

## 10. Calendario (4 semanas, a ajustar)
- Semana 1: plan, repo, pago y webhook idempotente.
- Semana 2: escaneo, carrito y QR de salida.
- Semana 3: semáforo, historial y panel del dueño.
- Semana 4: pruebas, README, video demo y pitch.
