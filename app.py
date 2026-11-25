import io
import os
import qrcode
from dotenv import load_dotenv
from flask import Flask, request, redirect, url_for, send_file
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
    form {{ margin-top: 30px; display: flex; flex-direction: column; gap: 14px; width: 100%; max-width: 320px; }}
    button {{
      font-size: 1.4rem;
      padding: 16px;
      border: none;
      border-radius: 12px;
      background: white;
      color: #222;
      font-weight: bold;
    }}
  </style>
</head>
<body>
  <h1>{titulo}</h1>
  <p>{mensaje}</p>
  <p class="ref">Carrito {num_ref} · Total ${total:.2f}</p>
  {extra}
</body>
</html>"""

TEXTO_RESULTADO = {
    "todo_bien": "Todo bien",
    "hubo_problema": "Hubo problema",
}


def html_botones(num_ref):
    # El formulario manda un POST a /guardia/<num_ref>/marcar
    destino = url_for("marcar", num_ref=num_ref)
    return f"""
  <form method="post" action="{destino}">
    <button type="submit" name="resultado" value="todo_bien">Todo bien</button>
    <button type="submit" name="resultado" value="hubo_problema">Hubo problema</button>
  </form>"""


@app.route("/guardia/<num_ref>")
def guardia(num_ref):
    carrito = carritos.get(num_ref)

    if carrito is None:
        html = PAGINA_GUARDIA.format(
            color="#d83a3a",
            titulo="REVISAR",
            mensaje="Carrito no encontrado.",
            num_ref=escape(num_ref),
            total=0,
            extra="",
        )
        return html, 404

    estado = carrito.get("estado", "")
    datos = SEMAFORO.get(estado, SEMAFORO["en_revision"])

    extra = ""
    if estado in ("pagado", "en_revision"):
        ya_marcado = carrito.get("resultado_guardia")
        if ya_marcado:
            extra = f'<p class="ref">Ya marcado: {TEXTO_RESULTADO[ya_marcado]}</p>'
        else:
            extra = html_botones(num_ref)

    html = PAGINA_GUARDIA.format(
        color=datos["color"],
        titulo=datos["titulo"],
        mensaje=datos["mensaje"],
        num_ref=escape(num_ref),
        total=float(carrito.get("total", 0)),
        extra=extra,
    )
    return html


@app.route("/guardia/<num_ref>/marcar", methods=["POST"])
def marcar(num_ref):
    carrito = carritos.get(num_ref)
    if carrito is None:
        return "Carrito no encontrado", 404

    # Solo se puede marcar un carrito pagado o en revisión
    if carrito.get("estado") not in ("pagado", "en_revision"):
        return "Este carrito todavía no se puede marcar", 403

    # Si ya se marcó, no se vuelve a marcar (evita doble clic o reenvío)
    if carrito.get("resultado_guardia"):
        return redirect(url_for("guardia", num_ref=num_ref))

    resultado = request.form.get("resultado")
    if resultado not in TEXTO_RESULTADO:
        return "Resultado inválido", 400

    carrito["resultado_guardia"] = resultado
    return redirect(url_for("guardia", num_ref=num_ref))