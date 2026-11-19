import json
import os
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv
from standardwebhooks import Webhook

load_dotenv()
verificador = Webhook(os.getenv("PEY_WEBHOOK_SECRET"))

aviso = {
    "type": "codi.qr.payment_received",
    "numRef": "1003",
    "amount": 0.01,
    "transactionId": "PRUEBA-0001",
}
cuerpo = json.dumps(aviso)
msg_id = "msg_prueba_1"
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
print(r.status_code, r.text)