# Luz Verde: escanea, paga y sal

Proyecto para el **Hackatón México 2026** (pagos digitales con CoDi y la API de pey).

El cliente escanea los productos con su celular mientras compra, paga con CoDi desde ese mismo celular y recibe un **QR de salida**. En la puerta, un guardia lo escanea y ve un **semáforo**: verde (pase libre) o "revisar" (comparar el carrito contra lo que lleva). Sin filas en caja y sin hardware caro: solo un celular y una página web.

## Qué hace

- **Escaneo** de códigos de barras desde el navegador del celular (sin instalar nada).
- **Pago real con CoDi** por dos caminos: enlace de pago de pey o QR de cobro.
- **Confirmación desde el servidor**: el QR de salida solo existe después de que pey confirma el pago (webhook firmado y consulta de respaldo a la API).
- **Semáforo del guardia** con revisiones al azar según el historial de cada cliente. El cliente no ve su score.
- **Ticket digital** de la compra (no es factura fiscal).

## Límites conocidos

- CoDi depende del banco: el número del cliente debe estar registrado en CoDi en la app de su banco.
- El enlace de pago de pey solo ofrece CoDi y muestra un cargo extra de unos 2 pesos sobre el monto.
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

Los scripts `probar_*.py` no necesitan Flask corriendo ni gastan dinero, por ejemplo:

```bash
python probar_practica.py
python probar_flujo_enlace.py
python probar_flujo_salida.py
```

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
- El pago se valida contra la API de pey (estado `paid` y monto igual al del carrito) antes de generar el QR de salida.
- La vista del guardia está protegida con `GUARDIA_TOKEN`.
- Sin datos reales de clientes en el demo.
