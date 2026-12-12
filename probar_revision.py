"""Prueba cómo se resuelve un carrito en revisión. Sin pey y sin dinero.

Uso:  python probar_revision.py     (no necesita Flask corriendo)
"""
import json
import os
import tempfile
from datetime import datetime, timezone

# Carritos y score en una carpeta temporal, para no tocar los de verdad
CARPETA = tempfile.mkdtemp()
os.environ["CARRITOS_ARCHIVO"] = os.path.join(CARPETA, "carritos.json")

from pathlib import Path

import score
import app as servidor

score.ARCHIVO = Path(CARPETA) / "scores.json"
servidor.crear_qr = lambda num_ref, monto, duracion: ("QR-PRUEBA", "texto-de-prueba")
servidor.crear_enlace = lambda num_ref, monto, base: (f"ENLACE-{num_ref}", "https://example.com")
servidor.consultar_enlace = lambda enlace_id: {"status": "paid", "amount": 9.99}

cliente = servidor.app.test_client()
guardia = servidor.app.test_client()
with guardia.session_transaction() as s:
    s["es_guardia"] = True
    s["guardia_hasta"] = 9e9
fallas = []
CHICLES = "7622210571328"


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


def aviso(num, monto=0.01, transaccion="A"):
    cuerpo = json.dumps({
        "type": "codi.qr.payment_received",
        "numRef": num,
        "amount": monto,
        "transactionId": f"{transaccion}-{num}",
    })
    ahora = datetime.now(timezone.utc)
    return cliente.post("/webhook", data=cuerpo, headers={
        "Content-Type": "application/json",
        "Webhook-Id": "msg_prueba",
        "Webhook-Timestamp": str(int(ahora.timestamp())),
        "Webhook-Signature": servidor.verificador.sign("msg_prueba", ahora, cuerpo),
    }).get_data(as_text=True)


def carrito(metodo="pagar-qr"):
    num = cliente.post("/carrito/nuevo").get_json()["num_ref"]
    cliente.post(f"/carrito/{num}/agregar", json={"codigo": CHICLES})
    assert cliente.post(f"/carrito/{num}/{metodo}").status_code == 200
    return num


def en_revision():
    num = carrito()
    aviso(num, 0.5)  # monto distinto
    return num


def resolver(num, accion, quien=guardia):
    return quien.post(f"/guardia/{num}/resolver", data={"accion": accion}).status_code


def estado(num):
    return servidor.carritos[num]["estado"]


def ver(num):
    return guardia.get(f"/guardia/{num}").get_data(as_text=True)


# 1. Pantalla del guardia
n = en_revision()
html = ver(n)
revisar("botones de pago", ("Pago verificado" in html, "Anular compra" in html), (True, True))
revisar("sin botones que bajen el score", "Hubo problema" in html, False)
r = guardia.post(f"/guardia/{n}/marcar", data={"resultado": "hubo_problema"})
revisar("no se puede marcar en revisión", (r.status_code, score.ARCHIVO.exists()), (403, False))
revisar("el cliente no puede resolverlo", (resolver(n, "verificado", cliente), estado(n)),
        (401, "en_revision"))

# 2. Pago verificado
resolver(n, "verificado")
revisar("verificado: queda pagado", estado(n), "pagado")
revisar("el cliente recibe su QR de salida", cliente.get(f"/qr-salida/{n}").status_code, 200)
revisar("reintento del aviso no lo regresa", (aviso(n, 0.5), estado(n)), ("duplicado", "pagado"))
resolver(n, "anular")
revisar("ya resuelto no se anula", estado(n), "pagado")

# 3. Anular
n = en_revision()
resolver(n, "anular")
revisar("anulado", estado(n), "anulado")
revisar("anulado: sin QR de salida", cliente.get(f"/qr-salida/{n}").status_code, 403)
revisar("el cliente lo ve", "Compra anulada" in cliente.get(f"/carrito/{n}").get_data(as_text=True), True)
revisar("el guardia lo ve", "ANULADO" in ver(n), True)
revisar("no se puede volver a pagar", cliente.post(f"/carrito/{n}/pagar-qr").status_code, 409)
revisar("pago tardío no lo revive", (aviso(n, transaccion="B"), estado(n)),
        ("carrito anulado", "anulado"))
revisar("el guardia se entera del pago tardío", "después de anular" in ver(n), True)

# 4. Pago repetido después de salir
n = carrito()
aviso(n)
token = servidor.carritos[n]["token_salida"]
guardia.get(f"/salida/{token}")
aviso(n, transaccion="B")
revisar("pago repetido: en revisión", estado(n), "en_revision")
revisar("ya salió: no se ofrece anular", "Anular compra" in ver(n), False)
revisar("ya salió: no se puede anular", resolver(n, "anular"), 409)
resolver(n, "verificado")
revisar("conserva el mismo QR, ya usado",
        (servidor.carritos[n]["token_salida"] == token, guardia.get(f"/salida/{token}").status_code),
        (True, 410))

# 5. Enlace con monto distinto: verificado no se deshace al consultar otra vez
n = carrito("pagar")
cliente.get(f"/pago/exito/{n}")
revisar("enlace con monto distinto", estado(n), "en_revision")
resolver(n, "verificado")
cliente.get(f"/pago/exito/{n}")
revisar("sigue pagado tras consultar el enlace", estado(n), "pagado")

print("\nTODO BIEN" if not fallas else f"\n{len(fallas)} fallas: {fallas}")
raise SystemExit(1 if fallas else 0)
