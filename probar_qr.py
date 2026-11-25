import os
import io
import sys
import base64
import requests
import qrcode
from dotenv import load_dotenv

load_dotenv()

API = "https://api.pey.mx/codi/qr"


def crear_cobro(num_ref, monto, concepto):
    r = requests.post(
        API,
        headers={"Authorization": f"Bearer {os.getenv('PEY_API_KEY')}"},
        json={
            "amount": monto,
            "concept": concepto,
            "expiration": 600,
            "numRef": str(num_ref),
        },
        timeout=15,
    )
    print(r.status_code, r.text)
    r.raise_for_status()
    data = r.json()
    buf = io.BytesIO()
    qrcode.make(data["qrString"]).save(buf, format="PNG")
    png = base64.b64encode(buf.getvalue()).decode()
    return data["id"], "data:image/png;base64," + png


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Falta el número de carrito. Ejemplo: python probar_qr.py 2001")
    r = requests.get(f"http://localhost:5000/carrito/{sys.argv[1]}/datos", timeout=10)
    if r.status_code != 200:
        sys.exit("Ese carrito no existe (Flask debe estar corriendo).")
    total = r.json()["total"]
    # Freno de seguridad: es dinero real
    if not 0 < total <= 1:
        sys.exit(f"Total ${total:.2f}: las pruebas con dinero real son de máximo $1.00")
    cobro_id, imagen = crear_cobro(sys.argv[1], total, "prueba scan n go")
    print("id del cobro:", cobro_id)

    # Guardar el QR como imagen para escanearlo
    with open("qr.png", "wb") as f:
        f.write(base64.b64decode(imagen.split(",")[1]))
    print("QR guardado en qr.png")