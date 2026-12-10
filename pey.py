"""Llamadas a la API de pey: enlace de pago y QR de cobro (docs.pey.mx)."""
import os

import requests

API = "https://api.pey.mx"


class ErrorPey(Exception):
    def __init__(self, mensaje, status=None):
        super().__init__(mensaje)
        self.status = status


def _pedir(metodo, ruta, cuerpo=None):
    llave = os.getenv("PEY_API_KEY")
    if not llave:
        raise ErrorPey("Falta PEY_API_KEY en el .env")
    try:
        r = requests.request(
            metodo,
            API + ruta,
            headers={"Authorization": f"Bearer {llave}"},
            json=cuerpo,
            timeout=10,
        )
    except requests.RequestException as e:
        raise ErrorPey(f"Sin conexión con pey: {type(e).__name__}")
    if not r.ok:
        raise ErrorPey(f"pey respondió {r.status_code}: {r.text[:300]}", r.status_code)
    try:
        return r.json()
    except ValueError:
        raise ErrorPey("pey no devolvió JSON", r.status_code)


def crear_enlace(num_ref, monto, base_url):
    """Devuelve (id, url) del enlace nuevo."""
    datos = _pedir("POST", "/payment-link/create", {
        "amount": monto,
        "successUrl": f"{base_url}/pago/exito/{num_ref}",
        "backUrl": f"{base_url}/pago/cancelado/{num_ref}",
        "hasTip": False,
        "clientReferenceId": num_ref,
    })
    if not datos.get("id") or not datos.get("url"):
        raise ErrorPey("La respuesta de pey no trae id y url")
    return datos["id"], datos["url"]


def actualizar_enlace(enlace_id, monto):
    """Cambia el monto. pey solo lo permite si el enlace sigue en pending."""
    _pedir("POST", "/payment-link/update", {"paymentLinkId": enlace_id, "amount": monto})


def consultar_enlace(enlace_id):
    return _pedir("GET", f"/payment-link/{enlace_id}")


def crear_qr(num_ref, monto, duracion):
    """Crea un cobro con QR CoDi. Devuelve (id, texto del QR)."""
    datos = _pedir("POST", "/codi/qr", {
        "amount": monto,
        "concept": "prueba scan n go",
        "expiration": duracion,  # segundos
        "numRef": num_ref,  # numérico, máximo 7 dígitos
    })
    if not datos.get("id") or not datos.get("qrString"):
        raise ErrorPey("La respuesta de pey no trae id y qrString")
    return datos["id"], datos["qrString"]


def consultar_pagos_qr(qr_id):
    """Transacciones de un QR CoDi (GET /transaction/codi/qr/{id}).

    Sirve de respaldo si el webhook no llega. Devuelve la lista de
    transacciones; pey las entrega de 20 en 20 con nextToken.
    """
    pagos, token = [], None
    for _ in range(5):  # un QR de una compra no debería tener más de unas cuantas
        ruta = f"/transaction/codi/qr/{qr_id}"
        if token:
            ruta += f"?nextToken={token}"
        datos = _pedir("GET", ruta)
        pagos += datos.get("items") or []
        token = datos.get("nextToken")
        if not token:
            break
    return pagos
