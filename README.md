# Luz Verde: escanea, paga y sal

Proyecto para el **Hackatón México 2026** (pagos digitales con CoDi y la API de pey).

El cliente escanea los productos con su celular mientras compra, paga con CoDi desde ese mismo celular y recibe un **QR de salida**. En la puerta, un guardia lo escanea y ve un **semáforo**: verde (pase libre) o "revisar" (comparar el carrito contra lo que lleva). Sin filas en caja y sin hardware caro: solo un celular y una página web.

- **Demo:** https://luz-verde.onrender.com (en modo práctica se puede probar sin dinero).
- **Video (2:25, con cobro CoDi real):** https://www.youtube.com/watch?v=wvOliUaemz4
- **Instrucciones de prueba:** [entrega/INSTRUCCIONES.md](entrega/INSTRUCCIONES.md)

## El problema

En México, 85.2% paga principalmente en efectivo las compras de hasta $500, y solo cerca de 5 de cada 100 personas han usado CoDi (ENIF 2024). Cifras y fuentes: [entrega/PROBLEMA.md](entrega/PROBLEMA.md).

## Qué hace

- **Escaneo** de códigos de barras desde el navegador del celular (sin instalar nada).
- **Pago real con CoDi** por dos caminos: enlace de pago de pey o QR de cobro.
- **Confirmación desde el servidor**: el QR de salida solo existe después de que pey confirma el pago (webhook firmado y consulta de respaldo a la API).
- **Semáforo del guardia** con revisiones al azar según el historial de cada cliente. El cliente no ve su score.
- **Ticket digital** de la compra (no es factura fiscal).
- **Catálogo propio**: el personal lo sube con un CSV (`codigo`, `nombre`, `precio`). Modelo de piloto: una tienda, una instalación, sus credenciales de pey.

## Cómo usa la API de pey

| Llamada | Cuándo | Para qué |
|---|---|---|
| `POST /codi/qr` | "Pagar con QR en monitor de autocobro" | Crea el cobro; vence en 10 minutos |
| `GET /transaction/codi/qr/{id}` | Mientras se espera y antes de crear otro QR | Saber si ya se pagó aunque el webhook no llegue |
| `POST /payment-link/create` | "Pagar en este celular" | Crea el enlace de pago |
| `POST /payment-link/update` | El carrito cambió y ya tenía enlace | Ajusta el monto del mismo enlace |
| `GET /payment-link/{id}` | Al volver, al llegar el aviso y mientras se espera | Estado y monto del enlace |
| Webhook `codi.qr.payment_received` | Pago de un QR | Confirma el cobro; firma Standard Webhooks |
| Webhook `payment_link.status_updated` | Cambia un enlace | Dispara la consulta del enlace |

## Casos difíciles

Webhook perdido, avisos repetidos o falsos, montos distintos, pagos dobles, QR vencido y QR de salida reusado: [entrega/CASOS_DIFICILES.md](entrega/CASOS_DIFICILES.md).

Lo que es propio y lo que es de terceros: [COMPONENTES.md](COMPONENTES.md).

## Prueba con personas

Cinco personas compraron sin instrucciones, en 1 a 2 minutos cada una. Se encontró exceso de texto, botones sin color, falla de la cámara en iPhone y un pago con enlace que no entregó el QR de salida. Todo quedó corregido y verificado.

## Límites conocidos

- CoDi depende del banco: el número del cliente debe estar registrado en CoDi en la app de su banco.
- El enlace de pago de pey solo ofrece CoDi y muestra un cargo extra de unos 2 pesos sobre el monto.
- El historial del cliente vive en la cookie de su navegador: otro celular, borrar datos o 30 días sin usarlo lo reinician.
- La app no detecta en la puerta un producto que no se escaneó; disuade con revisiones al azar. Detectarlo requeriría hardware (etiquetas antirrobo o RFID).
- Los carritos viven en memoria y se guardan en disco, por eso el servidor corre con un solo proceso.
- Para el demo, los precios están en centavos y `MONTO_MAXIMO` rechaza cobros mayores a $1.00.

## Stack

Python 3.13, Flask, gunicorn, `qrcode`, `standardwebhooks`, API de pey. Desplegable en Render (`render.yaml`).

## Correr en local (Windows, Git Bash)

```bash
python -m venv venv
source venv/Scripts/activate
pip install -r requirements.txt
```

Crea un archivo `.env` (está en `.gitignore`, nunca lo subas):

```
SECRET_KEY=una-cadena-larga-y-aleatoria
PEY_API_KEY=...
PEY_WEBHOOK_SECRET=...
GUARDIA_TOKEN=un-token-largo-para-el-guardia
BASE_URL=https://tu-direccion-publica
MONTO_MAXIMO=1.00
```

Arranca el servidor:

```bash
flask --app app run
```

pey necesita una dirección pública para el webhook. En local se usa un túnel (`ngrok http 5000`), se pone esa dirección en `BASE_URL` y como webhook de la API key en el portal de pey.

### Variables de entorno

| Variable | Para qué sirve |
|---|---|
| `SECRET_KEY` | Firma las sesiones. Obligatoria. |
| `PEY_API_KEY` | Llave de la API de pey. |
| `PEY_WEBHOOK_SECRET` | Verifica la firma de los webhooks. |
| `GUARDIA_TOKEN` | Da acceso a la vista del guardia (`/acceso-guardia?token=...`). |
| `BASE_URL` | Dirección pública del servidor (webhook y QR de salida). |
| `MONTO_MAXIMO` | Tope de cobro por carrito (por defecto 1.00). |
| `DATOS_DIR` | Carpeta donde se guardan carritos, folios y scores. |
| `MODO_PRACTICA` | Con `1` aparece el botón "Pago de práctica" (sin dinero). |

## Pruebas sin dinero

Estos scripts no necesitan Flask corriendo ni gastan dinero:

```bash
for p in catalogo catalogo_csv consulta_qr flujo_enlace flujo_qr flujo_salida persistencia practica revision sesion ticket enlace_mayusculas; do
  python probar_$p.py
done
```

**`probar_enlace.py`, `probar_qr.py` y `probar_qr_nuevo.py` llaman a la API real de pey.** Sin `.env` hay que definir `SECRET_KEY`, `PEY_API_KEY`, `GUARDIA_TOKEN`, `PEY_WEBHOOK_SECRET` (`whsec_` + base64) y `MODO_PRACTICA=1`.

## Archivos principales

| Archivo | Contenido |
|---|---|
| `app.py` | Rutas de cliente, guardia, pagos y webhook |
| `pey.py` | Llamadas a la API de pey (enlace de pago y QR de cobro) |
| `tienda.py`, `productos.json` | Catálogo y cuentas del carrito |
| `score.py` | Score del cliente y decisión de revisar |
| `almacen.py`, `folios.py` | Guardado en disco y folios numéricos |
| `PLAN.md` | Plan, decisiones y avance del proyecto |

## Seguridad

- Llaves y tokens solo en variables de entorno; `.env` fuera del repo.
- Webhooks con firma Standard Webhooks verificada; los avisos con firma inválida se rechazan.
- Antes de generar el QR de salida se exige un pago confirmado (webhook firmado o consulta a pey) con el mismo monto y los mismos productos.
- La vista del guardia está protegida con `GUARDIA_TOKEN`.
- Sin datos reales de clientes en el demo.
