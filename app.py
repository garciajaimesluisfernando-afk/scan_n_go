import os
from dotenv import load_dotenv
from flask import Flask, request
from standardwebhooks import Webhook

load_dotenv()
app = Flask(__name__)
verificador = Webhook(os.getenv("PEY_WEBHOOK_SECRET"))
procesados = {}
carritos = {
    "1003": {"total": 0.01, "estado": "esperando_pago"}
}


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