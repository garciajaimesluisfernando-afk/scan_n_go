import os
from dotenv import load_dotenv
from flask import Flask, request
from standardwebhooks import Webhook

load_dotenv()
app = Flask(__name__)
verificador = Webhook(os.getenv("PEY_WEBHOOK_SECRET"))
procesados = {}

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
    procesados[datos["transactionId"]] = datos["numRef"]
    print(datos["type"], datos["numRef"], datos["amount"], datos["transactionId"])
    return "ok", 200