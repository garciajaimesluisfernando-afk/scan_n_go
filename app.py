import os
from dotenv import load_dotenv
from flask import Flask, request
from standardwebhooks import Webhook

load_dotenv()
app = Flask(__name__)
verificador = Webhook(os.getenv("PEY_WEBHOOK_SECRET"))

@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        verificador.verify(request.get_data(), dict(request.headers))
    except Exception:
        return "firma invalida", 401
    print("firma valida")
    datos = request.get_json()
    print(datos["type"], datos["numRef"], datos["amount"], datos["transactionId"])          # aquí va tu print
    return "ok", 200