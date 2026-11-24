PLAN: Scan & Go con semáforo de salida

Borrador v3 (23 nov 2026). Hackatón México 2026: pago digital con CoDi y la API de pey.

1. Problema

Visitar un supermercado toma mucho tiempo, sobre todo por las filas en caja. Quien compra pocos productos espera lo mismo que quien compra un carrito lleno.

2. Solución

El cliente escanea los productos con su celular mientras compra, paga desde el mismo celular con CoDi (API de pey) y, una vez confirmado el pago, recibe un QR de salida que un guardia revisa en segundos.

Pensado para supermercados, aunque cualquier tienda pequeña podría usarlo.

2.1 Posicionamiento y plataforma
Historia: lo que hoy solo pueden tener las cadenas grandes, ahora lo puede tener cualquier tienda: sin hardware caro, solo un celular y una página web.
Plataforma: aplicación web que funciona bien en el celular (sin instalar nada). Tres vistas: cliente, guardia y panel del dueño.
Limitación verificada: CoDi depende del banco del cliente, y el número del que paga tiene que estar registrado en CoDi en la app de su banco. Si no lo está, el pago con número no se puede completar. Mantener visible en el pitch.
Verificado: en nuestra cuenta, la página del enlace de pago de pey solo ofrece CoDi (sin tarjeta). No hay otro método de pago como alternativa por ahora.
3. Qué lo hace distinto
Semáforo de salida: el guardia escanea el QR de salida y ve verde (pase libre) o "revisar" (comparar el carrito contra lo que lleva).
Historial interno: el guardia marca el resultado de cada revisión ("todo bien" o "diferencia encontrada") y eso alimenta un historial por cliente, que el cliente no ve. Con historial limpio se revisa menos y con diferencias se revisa más.
Pago confirmado desde el servidor: el QR de salida solo existe después de que el webhook confirma el cobro.
4. Flujo principal
El cliente inicia sesión (correo o teléfono, necesario para el historial).
Escanea productos con el celular y se arma el carrito.
Presiona "Pagar": se crea un cobro con la API de pey y paga en el mismo celular (enlace de pago o notificación CoDi; por confirmar en docs.pey.mx).
pey avisa por webhook. El servidor valida el aviso y marca la compra como pagada.
La app muestra el QR de salida (solo si el pago está confirmado).
El guardia lo escanea y ve el semáforo. Si es "revisar", compara el carrito con lo que lleva.
El guardia registra el resultado y se actualiza el historial del cliente.
4.0 Un solo QR (el de salida) y pago con enlace

El cliente nunca tiene que escanear un QR de pago con el mismo celular en el que lo ve. Método elegido: enlace de pago de pey (docs.pey.mx).

Autenticación: encabezado Authorization: Bearer con la API key. El monto (amount) va en pesos con decimales (se probó con 0.1).
El servidor llama a POST https://api.pey.mx/payment-link/create con amount, successUrl, backUrl, hasTip: false, clientReferenceId (id del carrito, o carrito + participante) y metadata.
La respuesta trae id y url. El botón "Pagar" abre esa url en el mismo celular.
Verificado: la página del enlace pide el número de celular (no muestra QR) y exige que esté registrado en CoDi.
Observado, sin explicar: la página mostró un cargo extra de unos 2.50 sobre el monto. Por confirmar si es una comisión fija del enlace y quién la paga.
Al terminar, pey redirige a successUrl o a backUrl. Esas pantallas no prueban el pago: solo informan.
La confirmación real es el webhook (ver 4.4).
Alternativas: notificación CoDi por número de celular (POST /codi/pn, por probar) o QR de cobro (ver 4.6). El único QR que se muestra al cliente en el flujo de enlace es el de salida, y solo aparece cuando el pago está confirmado.
En estudio: ofrecer dos opciones de pago (por número y con QR), como en la versión de cuenta compartida. Ver 4.6.
Pendiente de decidir (23 nov): el código actual de la semana 1 usa el QR de cobro (4.6), no el enlace. Decidir cuál es el camino principal del demo y ajustar el título de esta sección.
4.1 Casos que hay que resolver
Webhook repetido: el QR de salida se genera una sola vez (idempotencia).
Pago tardío: el carrito queda "pendiente" y el QR aparece cuando llegue la confirmación. Se espera hasta 15 minutos a que el pago se refleje (puede depender del banco).
Pago fallido o cancelado: el carrito vuelve a estar editable, sin QR de salida.
Devolución: por definir (qué pasa con el QR y con el historial).
Webhook falso: validar que el aviso venga realmente de pey. Hecho (ver 4.4).
Pago repetido (23 nov): si llega un pago nuevo (otro transactionId) para un carrito que ya está "pagado", hoy el código lo vuelve a marcar "pagado" sin avisar. Debe pasar a en_revision.
4.2 Compra compartida (cuenta compartida dentro del scan & go)

Varias personas llenan un carrito juntas (familia, roomies) y cada una paga su parte con su propio cobro.

Cada producto escaneado se asigna a una persona (o se divide entre varias).
Cada participante tiene su cobro y su estado (pendiente o pagado).
El QR de salida solo aparece cuando todas las partes están pagadas, o por cada persona si se quiere salir por separado (por definir).
El carrito sigue abierto mientras no se liquide.
4.3 Principios de navegación (cliente, guardia y dueño)

Aprendidos de la primera versión de cuenta compartida:

Inicio con carritos abiertos: pantalla fija con todos los carritos que siguen abiertos y dos opciones claras: "Crear nuevo" o "Entrar a uno abierto".
Navegación visible: botón explícito de "Inicio" o "Volver" en todas las pantallas, siempre en el mismo lugar. El logo clicable no basta.
Nunca dejar al usuario sin siguiente paso: tras marcar su consumo, mostrar confirmación con botones como "Agregar el consumo de otra persona", "Ver cómo va la cuenta" e "Ir al inicio".
Probar con alguien que no programe: donde se pierda, hay que corregir.
4.4 Confirmación por webhook (pey)

Evento del enlace: payment_link.status_updated, con paymentLinkId, status (paid, pending o processing), clientReferenceId y transactions.

Solo paid genera el QR de salida.
Firma: pey firma con Standard Webhooks (encabezados Webhook-Id, Webhook-Timestamp y Webhook-Signature, verificado). Verificar la firma con el secreto del webhook usando el cuerpo sin procesar. Rechazar los avisos con firma inválida. Hecho (19 nov): implementado en app.py con la librería standardwebhooks y probado con un pago real de 1 centavo.
Idempotencia: por ahora se deduplica por transactionId (diccionario en memoria) y se guarda solo cuando el pago quedó validado (carrito encontrado y monto correcto). Más adelante, guardar también el encabezado Webhook-Id y pasar a una base de datos para que no se pierda al reiniciar. Si llega repetido, no generar otro QR.
Respaldo (Get Payment Link, GET /payment-link/{id}): devuelve status (pending, processing, paid o partial), amount, paymentMethods, clientReferenceId y transactions. Antes de generar el QR de salida, el servidor consulta el enlace y exige status = paid y amount igual al total del carrito, sin fiarse solo del webhook. También se consulta cuando el cliente llega a successUrl y mientras el carrito está en confirmando_pago (por ejemplo, cada pocos segundos hasta 15 minutos), por si el webhook se retrasa o no llega.
Estado partial: aparece en Get Payment Link, pero no está explicado en la documentación que vimos ni en el webhook. Tratarlo como NO pagado: no hay QR de salida y el carrito pasa a en_revision. Por probar qué lo provoca.
Secretos: API key y secreto del webhook en variables de entorno, nunca en el repo ni en el código del celular. Hecho: API key nueva para este proyecto y secreto del webhook guardados en .env (ignorado por git). También BASE_URL (dirección pública del servidor) vive en .env.
Una API key solo puede tener un webhook: se usa una API key nueva para este proyecto, para no romper el de la cuenta compartida.
Depuración: portal.mipey.mx/developers, botón "Webhook Logs", y la interfaz de ngrok en http://127.0.0.1:4040.
Dos o tres eventos por el mismo endpoint (una API key tiene un solo webhook): separar por el campo type.
payment_link.status_updated: trae status y clientReferenceId. Hoy el webhook lo ignora (solo procesa codi.qr.payment_received). Si se usa el enlace de pago, hay que implementarlo.
codi.pn.payment_received: se dispara cuando el pago de la notificación push CoDi se completó. No trae status ni clientReferenceId; trae amount, transactionId, concept y metadata. Para ligarlo al carrito hay que usar concept o metadata (por confirmar cómo se llenan al crear la notificación).
codi.qr.payment_received (verificado, ver 4.6): trae numRef, que es la referencia que mandamos al crear el QR.
Un evento con type desconocido nunca se trata como pagado. Hecho: se ignora con 200.
Validar el monto: amount debe coincidir con el total del carrito. Si no, no generar el QR de salida y marcar la compra para revisión. Hecho (23 nov): comparación redondeada a 2 decimales; si no coincide, el carrito pasa a en_revision.
Deduplicar también por transactionId en los avisos de CoDi (push y QR). Hecho para el QR.
Por ahora el enlace de pago y el QR de cobro son los caminos a probar; la notificación push CoDi es opcional (semana 3 si sobra tiempo).
Verificado: el enlace de nuestra cuenta no muestra tarjeta. Falta confirmar si se puede activar (en repos ajenos aparece Stripe, sin confirmar en la documentación oficial).
4.5 Estados del carrito en nuestra app

Los estados de pey (pending, processing, paid) los asigna pey. Los del carrito son nuestros y cambian según lo que llegue por el webhook:

abierto: se están escaneando productos.
esperando_pago: se creó el enlace y el cliente aún no paga. Pantalla: "Completa tu pago". Decidido: un solo enlace por carrito, sin temporizador (idea de Luis Fernando). Según la documentación, POST /payment-link/update solo cambia el amount y solo mientras el enlace está en pending. Entonces, si el cliente agrega o quita productos, se actualiza el monto del mismo enlace (misma URL), sin crear otro ni versionar el clientReferenceId. Si el enlace ya pasó de pending (en proceso o pagado), el carrito no se puede editar y se muestra "Confirmando tu pago…". No vimos un endpoint para cancelar enlaces, así que un enlace abandonado puede pagarse después: si llega paid, se valida el monto contra el carrito y, si no coincide, pasa a en_revision. Por probar: qué responde la API cuando falla la actualización (la documentación lista un 409 sin explicarlo) y si la página de pago muestra el monto nuevo al recargarla.
confirmando_pago: pey reporta processing. Pantalla: "Confirmando tu pago…" (nunca dejar al cliente sin saber qué pasa). Decidido: se espera hasta 15 minutos a que el pago se refleje; si pasa ese tiempo sin confirmación, pasa a en_revision.
pagado: llegó paid con el monto correcto. Se genera el QR de salida. Hecho en el prototipo (23 nov): /qr-salida/<num_ref> solo genera el QR si el carrito está pagado.
pago_fallido o cancelado: el cliente llegó a backUrl o el pago falló. El carrito vuelve a ser editable.
en_revision: el monto no coincidió, el enlace quedó en partial, llegó un pago repetido o hubo un aviso raro. No hay QR de salida hasta revisar.
salida_verificada: el guardia registró el resultado. La revisión la hace el guardia en la salida, como en un Sam's.
Decidido: el carrito se conserva tras un pago cancelado o vencido.
Por confirmar con pruebas: cuándo exactamente manda pey pending y processing (revisar Webhook Logs en el portal).
Si se usa el QR de cobro (4.6): el QR creado equivale a esperando_pago, y vence a los 10 minutos (expiration: 600), por lo que el carrito vuelve a ser editable o se genera un QR nuevo con otro numRef. No hay estado processing en este camino: el aviso solo llega cuando el pago ya se completó.
4.6 Cobro con QR CoDi (verificado el 18 nov 2026)
Endpoint: POST https://api.pey.mx/codi/qr, con Authorization: Bearer.
Cuerpo: amount (pesos), concept (texto), expiration (segundos; se probó con 600) y numRef.
numRef debe ser numérico, de máximo 7 dígitos. Un texto como "carrito-1" da error 400. Por eso los carritos necesitan un id numérico corto (contador) o una tabla que traduzca ese número al id real.
Respuesta 201 con id (id del cobro) y qrString (texto con el que se arma la imagen del QR, por ejemplo con la librería qrcode de Python).
Webhook codi.qr.payment_received, verificado con un pago real de 10 centavos: trae amount, apiKeyId, bankAccountId, codiQrId, concept, datePaid, numRef (como texto), transactionId, type y metadata.
No trae status ni clientReferenceId. Que llegue este evento significa pago completado.
Llegó un solo aviso, unos 2 segundos después del pago.
El metadata que llega son datos bancarios del pagador (CLABE, clave de rastreo). Tratarlos como sensibles: no guardarlos ni mostrarlos en el demo.
Por confirmar: que codiQrId sea el mismo id que devuelve la creación del QR.
Un QR no se puede escanear desde el mismo celular donde se ve. Sirve para una pantalla aparte (compu, pantalla de la tienda o del guardia); el pago desde el mismo celular va por enlace o notificación push.
En estudio: ofrecer dos opciones (por número y con QR), reutilizando la lógica de cobro y webhook de la versión de cuenta compartida.
4.7 QR de salida y vista del guardia (prototipo, 23 nov 2026)
/qr-salida/<num_ref>: genera una imagen PNG con un QR que contiene la dirección BASE_URL/guardia/<num_ref>. Solo funciona si el carrito está en estado pagado; si no, responde 403 ("carrito no pagado"), y 404 si el carrito no existe.
/guardia/<num_ref>: marcador por ahora; muestra "VERDE: pagado" o "REVISAR: <estado>". Probado con el celular a través de ngrok.
Falta: semáforo con colores, botones del guardia y score (ver sección 5).
Seguridad pendiente: cualquiera que adivine /guardia/1003 ve el resultado. Falta un token dentro del QR o una sesión de guardia.
5. Score del cliente y semáforo

Decidido:

Todos los clientes empiezan con un score de 10.
Un resultado bueno deja el score como está. Uno malo (diferencia encontrada en la revisión) lo resta.
Si el cliente salió en rojo una vez, la siguiente compra siempre se revisa.

Decidido (números iniciales, ajustables tras probar):

Una diferencia encontrada resta 3 puntos.
Si el guardia marca "error sin mala fe", no resta, pero queda anotado en el historial.
Se recupera 1 punto por cada 3 compras limpias, sin pasar de 10.
Frecuencia de revisión: con 8 o más puntos se revisa 1 de cada 10; de 5 a 7, 1 de cada 3; con 4 o menos, siempre.
Después de salir en rojo una vez, la siguiente compra siempre se revisa.

Por confirmar:

Que "rojo" signifique "diferencia encontrada tras la revisión".
El semáforo lo decide la regla y lo confirma el guardia. Ninguna IA castiga ni decide sola sobre personas.
6. Alcance mínimo para el demo
Catálogo de 10 a 20 productos con código de barras y precio.
Escaneo desde el navegador del celular.
Pago real con pey (monto pequeño) y webhook funcionando.
Vista del guardia con semáforo.
3 o 4 clientes de prueba: uno limpio, uno con un strike y uno que siempre se revisa.
Panel del dueño (diferenciador): compras marcadas, resultados de las revisiones, qué tan seguido hay diferencias, y a qué hora y en qué productos se concentran.
7. Extra si sobra tiempo
Pulir la compra compartida más allá de lo básico (ver 4.2).
Resumen para el dueño escrito por un modelo de IA a partir de las revisiones.
Reconocimiento de productos a granel con foto.
8. Seguridad
Llaves de pey y authtoken de ngrok en variables de entorno o configuración local; .env fuera del repo. Nunca pegar llaves ni tokens en chats.
Resetear el authtoken de ngrok si se expuso. Pendiente: se pegó una vez en un chat; decisión del 23 nov: dejarlo para después (riesgo bajo, pero no olvidarlo antes de hacer público el repo).
Validar origen del webhook (firma Standard Webhooks). Hecho.
No usar datos reales de clientes en el demo; el metadata del aviso trae datos bancarios del pagador.
Proteger la vista del guardia (token o sesión), ver 4.7.
9. Pendientes por confirmar
Si pey reintenta los webhooks fallidos y cuántas veces (no aparece en la introducción de webhooks).
Significado del error 409 de "Update Payment Link" y del estado partial de "Get Payment Link".
Origen y quién paga el cargo extra de unos 2.50 en la página del enlace de pago.
Si el enlace puede aceptar tarjeta además de CoDi (hoy solo ofrece CoDi) y qué detalla "Get Transaction" (aún por leer).
Si pey tiene modo de pruebas (sandbox) o forma de simular pagos, para no depender de que cada probador tenga CoDi.
Campos y comportamiento de POST /codi/pn (notificación push por número).
Cómo ligar el carrito en los avisos CoDi más allá de numRef (el metadata que llega es del banco, no el nuestro).
Que codiQrId coincida con el id devuelto al crear el QR.
Criterios de evaluación del hackatón y fecha exacta de entrega (la parte remota se entrega el 12 dic 2026).
Cómo se identifica al cliente en el demo.
Camino principal de pago del demo: QR de cobro, enlace de pago o ambos (ver 4.0).
Qué hacer con un pago repetido para un carrito ya pagado: pasarlo a en_revision (ver 4.1).

Verificado el 18 nov 2026: ver 2.1, 4.0, 4.4 y 4.6 (enlace solo con CoDi, numRef numérico de máximo 7 dígitos, forma del aviso codi.qr.payment_received).

10. Calendario (4 semanas, a ajustar)
Semana 1: plan, repo, pago y webhook idempotente.
Semana 2: escaneo, carrito y QR de salida.
Semana 3: semáforo, historial y panel del dueño.
Semana 4: pruebas, README, video demo y pitch.
Avance al 18 nov (semana 1)

Hecho: repo privado en GitHub, servidor Flask recibiendo webhooks, túnel ngrok, API key y secreto del webhook en .env, enlace de pago creado, cobro con QR creado y pagado, aviso real recibido.

Avance al 23 nov (semana 1-2)

Hecho: webhook con firma Standard Webhooks verificada (pago real de 1 centavo), filtro por type, control de duplicados por transactionId, carritos en diccionario con búsqueda por numRef y validación de monto (estados esperando_pago, pagado y en_revision), QR de salida (/qr-salida/<num_ref>, solo si el carrito está pagado) y vista básica del guardia (/guardia/<num_ref>), probado con el celular a través de ngrok. Sigue: semáforo con colores, botones del guardia y score, carritos con id numérico corto, escaneo de productos, panel del dueño, despliegue público, README, video y pitch.