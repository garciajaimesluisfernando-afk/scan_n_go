import os
import requests
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("PEY_API_KEY")


url = "https://api.pey.mx/payment-link/create"

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
}

datos = {
    "amount": 0.1,
    "successUrl": "https://babbling-stamina-justness.ngrok-free.dev/exito",
    "backUrl": "https://babbling-stamina-justness.ngrok-free.dev/cancelado",
    "hasTip": False,
    "clientReferenceId": "carrito-prueba-1",
}

respuesta = requests.post(url, json=datos, headers=headers)
print(respuesta.status_code)
print(respuesta.text)