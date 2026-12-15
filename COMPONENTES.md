# Componentes de Luz Verde

## Hecho en este proyecto

| Parte | Archivo |
|---|---|
| Rutas de cliente y personal, pagos, webhook y semáforo | `app.py` |
| Llamadas a la API de pey | `pey.py` |
| Catálogo, carga por CSV y cuentas del carrito | `tienda.py`, `productos.json` |
| Historial del cliente y revisiones | `score.py` |
| Guardado en disco y número de carrito | `almacen.py`, `folios.py` |
| Pantallas | `templates/` |
| Pruebas | `probar_*.py`, `simular_aviso.py` |

El proyecto se empezó de cero para este hackatón. El código se escribió con ayuda de Claude (Anthropic) como asistente de programación. La app no usa IA al funcionar.

## Material del video

El clip inicial del video (una fila en caja) fue generado con Gemini (Google) y se indica en pantalla como "Imagen generada con IA". Es solo ilustración, no una grabación real.

## Servicios externos

| Servicio | Uso |
|---|---|
| API de pey (CoDi) | Cobro con QR, enlace de pago, consultas y webhooks |
| Render | Servidor y disco de la demo |
| Google Fonts | Tipografías |
| unpkg y cdnjs | Entrega de librerías del navegador |

## Librerías de terceros

| Librería | Versión | Uso | Licencia |
|---|---|---|---|
| Flask | 3.1.3 | Servidor web | BSD-3-Clause |
| gunicorn | 23.0.0 | Servidor en producción | MIT |
| requests | 2.34.2 | Llamadas a pey | Apache-2.0 |
| standardwebhooks | 1.3.0 | Verificar la firma del webhook | MIT |
| python-dotenv | 1.2.4 | Variables de entorno | BSD-3-Clause |
| qrcode | 8.2 | Dibujar los QR | BSD |
| Pillow | 13.0.0 | Imágenes de los QR | MIT-CMU |
| html5-qrcode | 2.3.8 | Leer códigos con la cámara | Apache-2.0 |
| JsBarcode | 3.12.3 | Códigos de barras de ejemplo | MIT |
| Bricolage Grotesque, Figtree | | Tipografías | SIL OFL |

La lista completa de dependencias de Python está en `requirements.txt`.
