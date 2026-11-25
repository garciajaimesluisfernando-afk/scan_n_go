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
# Uso:  python simular_aviso.py <caso> <num_ref>
# Ejemplo:  python simular_aviso.py bueno 2001
CASO = "bueno"
if len(sys.argv) > 1:
    CASO = sys.argv[1]
NUM_REF = sys.argv[2] if len(sys.argv) > 2 else None
if CASO != "desconocido" and NUM_REF is None:
    print("Falta el número de carrito. Ejemplo: python simular_aviso.py bueno 2001")
    sys.exit(1)

CASOS = {
    # Todo coincide: el carrito pasa a "pagado" (verde)
    "bueno": {
        "type": "codi.qr.payment_received",
        "numRef": NUM_REF,
        "amount": 0.01,
        "transactionId": f"PRUEBA-BUENO-{NUM_REF}",
    },
    # El monto no coincide con el total del carrito: pasa a "en_revision" (rojo)
    "monto_distinto": {
        "type": "codi.qr.payment_received",
        "numRef": NUM_REF,
        "amount": 5.00,
        "transactionId": f"PRUEBA-MONTO-{NUM_REF}",
    },
    # El numRef no existe en carritos: responde "carrito desconocido"
    "desconocido": {
        "type": "codi.qr.payment_received",
        "numRef": "9999999",
        "amount": 0.01,
        "transactionId": "PRUEBA-DESCONOCIDO",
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