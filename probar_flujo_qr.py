"""Prueba el pago con QR de cobro SIN llamar a pey y sin gastar dinero.

Uso:  python probar_flujo_qr.py     (no necesita Flask corriendo)
"""
import json
import os
import tempfile
from datetime import datetime, timezone

# Carritos en una carpeta temporal, para no tocar carritos.json
os.environ["CARRITOS_ARCHIVO"] = os.path.join(tempfile.mkdtemp(), "carritos.json")

import app as servidor

falso = {"creados": 0, "caido": False}


def crear_qr(num_ref, monto, duracion):
    if falso["caido"]:
        raise servidor.ErrorPey("pey caído (simulado)")
    falso["creados"] += 1
    return f"QR-{falso['creados']}", "texto-de-prueba"


servidor.crear_qr = crear_qr
cliente = servidor.app.test_client()
caja = servidor.app.test_client()  # otro navegador: la pantalla de cobro
with caja.session_transaction() as s:
    s["es_guardia"] = True
    s["guardia_hasta"] = 9e9
fallas = []
CHICLES, GLADE = "7622210571328", "7503036165383"


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


def carrito_con_pan():
    num = cliente.post("/carrito/nuevo").get_json()["num_ref"]
    cliente.post(f"/carrito/{num}/agregar", json={"codigo": CHICLES})
    return num


def carrito_en_pago():
    num = carrito_con_pan()
    r = cliente.post(f"/carrito/{num}/pagar-qr")
    assert r.status_code == 200, r.get_json()
    return num


def aviso(num, monto=0.01, transaccion=None):
    cuerpo = json.dumps({
        "type": "codi.qr.payment_received",
        "numRef": num,
        "amount": monto,
        "transactionId": transaccion or f"PRUEBA-QR-{num}",
    })
    ahora = datetime.now(timezone.utc)
    return cliente.post("/webhook", data=cuerpo, headers={
        "Content-Type": "application/json",
        "Webhook-Id": "msg_prueba",
        "Webhook-Timestamp": str(int(ahora.timestamp())),
        "Webhook-Signature": servidor.verificador.sign("msg_prueba", ahora, cuerpo),
    }).get_data(as_text=True)


def estado(num):
    return servidor.carritos[num]["estado"]


def pantalla(num):
    return caja.get(f"/cobro/{num}").get_data(as_text=True)


n = carrito_en_pago()
revisar("pantalla de cobro muestra el QR", "data:image/png" in pantalla(n), True)
revisar("el cliente no entra a /cobro", cliente.get(f"/cobro/{n}").status_code, 401)
revisar("pago correcto", (aviso(n), estado(n)), ("ok", "pagado"))
revisar("aviso repetido", (aviso(n), estado(n)), ("duplicado", "pagado"))
revisar("la caja ve el pago", "Pago recibido" in pantalla(n), True)
revisar("segundo pago distinto", (aviso(n, transaccion="OTRA"), estado(n)),
        ("pago repetido", "en_revision"))

n = carrito_en_pago()
revisar("monto distinto", (aviso(n, 0.5), estado(n)), ("monto distinto", "en_revision"))

n = carrito_en_pago()
servidor.carritos[n]["productos"] = {GLADE.lstrip("0"): 1}
revisar("mismo total, otro producto", (aviso(n), estado(n)),
        ("productos distintos", "en_revision"))

n = carrito_en_pago()
antes = falso["creados"]
cliente.get(f"/pago/cancelado/{n}")
revisar("cancelar reabre el carrito", estado(n), "abierto")
cliente.post(f"/carrito/{n}/pagar-qr")
revisar("QR vigente se reutiliza", falso["creados"] - antes, 0)
servidor.carritos[n]["qr"]["vence"] = 0
revisar("QR vencido no se muestra", "Sin QR vigente" in pantalla(n), True)
cliente.get(f"/pago/cancelado/{n}")
cliente.post(f"/carrito/{n}/pagar-qr")
revisar("QR vencido: se crea otro", falso["creados"] - antes, 1)

n = carrito_con_pan()
falso["caido"] = True
revisar("pey caído al crear el QR",
        (cliente.post(f"/carrito/{n}/pagar-qr").status_code, estado(n)), (502, "abierto"))

print("\nTODO BIEN" if not fallas else f"\n{len(fallas)} fallas: {fallas}")
raise SystemExit(1 if fallas else 0)
