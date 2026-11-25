import io
import os
import qrcode
from dotenv import load_dotenv
from flask import Flask, request, send_file
from standardwebhooks import Webhook
from markupsafe import escape

load_dotenv()
app = Flask(__name__)
verificador = Webhook(os.getenv("PEY_WEBHOOK_SECRET"))
procesados = {}
carritos = {
    "1003": {"total": 0.01, "estado": "esperando_pago"}
}
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:5000")


@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        verificador.verify(request.get_data(), dict(request.headers))
    except Exception:
        return "firma invalida", 401
    print("firma valida")
    datos = request.get_json()
    if datos["type"] != "codi.qr.payment_received":
        return "ignorado", 200
    if datos["transactionId"] in procesados:
        return "duplicado", 200
    carrito = carritos.get(datos["numRef"])
    if carrito is None:
        return "carrito desconocido", 200

    if round(datos["amount"], 2) != round(carrito["total"], 2):
        carrito["estado"] = "en_revision"
        return "monto distinto", 200

    carrito["estado"] = "pagado"
    procesados[datos["transactionId"]] = True
    return "ok", 200


@app.route("/qr-salida/<num_ref>")
def qr_salida(num_ref):
    carrito = carritos.get(num_ref)
    if carrito is None:
        return "carrito desconocido", 404
    if carrito["estado"] != "pagado":
        return "carrito no pagado", 403
    imagen = qrcode.make(f"{BASE_URL}/guardia/{num_ref}")
    buffer = io.BytesIO()
    imagen.save(buffer, format="PNG")
    buffer.seek(0)
    return send_file(buffer, mimetype="image/png")

# Colores y textos del semáforo según el estado del carrito
SEMAFORO = {
    "pagado": {
        "color": "#2e9e4f",
        "titulo": "VERDE",
        "mensaje": "Pagado. Puede salir.",
    },
    "esperando_pago": {
        "color": "#e0b000",
        "titulo": "REVISAR",
        "mensaje": "Todavía no se confirma el pago.",
    },
    "en_revision": {
        "color": "#d83a3a",
        "titulo": "REVISAR",
        "mensaje": "Hay una diferencia en el pago. Revisar el carrito.",
    },
}

PAGINA_GUARDIA = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Semáforo de salida</title>
  <style>
    body {{
      margin: 0;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      background: {color};
      color: white;
      font-family: Arial, sans-serif;
      text-align: center;
      padding: 20px;
      box-sizing: border-box;
    }}
    h1 {{ font-size: 4rem; margin: 0 0 10px 0; }}
    p  {{ font-size: 1.5rem; margin: 6px 0; }}
    .ref {{ opacity: 0.85; font-size: 1.1rem; margin-top: 24px; }}
  </style>
</head>
<body>
  <h1>{titulo}</h1>
  <p>{mensaje}</p>
  <p class="ref">Carrito {num_ref} · Total ${total:.2f}</p>
</body>
</html>"""


@app.route("/guardia/<num_ref>")
def guardia(num_ref):
    carrito = carritos.get(num_ref)

    # Carrito que no existe: pantalla roja
    if carrito is None:
        html = PAGINA_GUARDIA.format(
            color="#d83a3a",
            titulo="REVISAR",
            mensaje="Carrito no encontrado.",
            num_ref=escape(num_ref),
            total=0,
        )
        return html, 404

    estado = carrito.get("estado", "")
    datos = SEMAFORO.get(estado, SEMAFORO["en_revision"])  # estado raro = rojo

    html = PAGINA_GUARDIA.format(
        color=datos["color"],
        titulo=datos["titulo"],
        mensaje=datos["mensaje"],
        num_ref=escape(num_ref),
        total=float(carrito.get("total", 0)),
    )
    return html