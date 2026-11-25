import json
import os
import sys
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv
from standardwebhooks import Webhook

load_dotenv()
verificador = Webhook(os.getenv("PEY_WEBHOOK_SECRET"))

# Elige el caso: "bueno", "monto_distinto" o "desconocido"
# También puedes pasarlo al correr:  python simular_aviso.py monto_distinto
CASO = "bueno"
if len(sys.argv) > 1:
    CASO = sys.argv[1]

CASOS = {
    # Todo coincide: el carrito pasa a "pagado" (verde)
    "bueno": {
        "type": "codi.qr.payment_received",
        "numRef": "1003",
        "amount": 0.01,
        "transactionId": "PRUEBA-0001",
    },
    # El monto no coincide con el total del carrito: pasa a "en_revision" (rojo)
    "monto_distinto": {
        "type": "codi.qr.payment_received",
        "numRef": "1003",
        "amount": 5.00,
        "transactionId": "PRUEBA-0002",
    },
    # El numRef no existe en carritos: responde "carrito desconocido"
    "desconocido": {
        "type": "codi.qr.payment_received",
        "numRef": "9999",
        "amount": 0.01,
        "transactionId": "PRUEBA-0003",
    },
}

if CASO not in CASOS:
    print(f"Caso '{CASO}' no existe. Opciones: {', '.join(CASOS)}")
    sys.exit(1)

aviso = CASOS[CASO]
cuerpo = json.dumps(aviso)
msg_id = f"msg_prueba_{CASO}"
ahora = datetime.now(timezone.utc)
firma = verificador.sign(msg_id, ahora, cuerpo)

r = requests.post(
    "http://localhost:5000/webhook",
    data=cuerpo,
    headers={
        "Content-Type": "application/json",
        "Webhook-Id": msg_id,
        "Webhook-Timestamp": str(int(ahora.timestamp())),
        "Webhook-Signature": firma,
    },
)
print(f"Caso: {CASO} -> {r.status_code} {r.text}")