"""Prueba el pago con enlace SIN llamar a pey y sin gastar dinero.

Uso:  python probar_flujo_enlace.py     (no necesita Flask corriendo)
"""
import json
import os
import tempfile
from datetime import datetime, timezone

# Carritos en una carpeta temporal, para no tocar carritos.json
os.environ["CARRITOS_ARCHIVO"] = os.path.join(tempfile.mkdtemp(), "carritos.json")

import app as servidor

# pey falso: aquí se decide qué "responde" cada consulta
falso = {"status": "pending", "amount": 0.0, "caido": False}


def crear(num_ref, monto, base_url):
    falso.update(status="pending", amount=monto, caido=False)
    return f"ENLACE-{num_ref}", "https://example.com/pagar"


def actualizar(enlace_id, monto):
    falso["amount"] = monto


def consultar(enlace_id):
    if falso["caido"]:
        raise servidor.ErrorPey("pey caído (simulado)")
    return {"id": enlace_id, "status": falso["status"], "amount": falso["amount"]}


servidor.crear_enlace = crear
servidor.actualizar_enlace = actualizar
servidor.consultar_enlace = consultar
cliente = servidor.app.test_client()
fallas = []


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


def carrito_en_pago():
    num = cliente.post("/carrito/nuevo").get_json()["num_ref"]
    cliente.post(f"/carrito/{num}/agregar", json={"codigo": "7506495016180"})
    r = cliente.post(f"/carrito/{num}/pagar")
    assert r.status_code == 200, r.get_json()
    return num


def aviso(num, enlace_id=None):
    cuerpo = json.dumps({
        "type": "payment_link.status_updated",
        "paymentLinkId": enlace_id or f"ENLACE-{num}",
        "clientReferenceId": num,
        "status": "paid",  # a propósito: la app no debe creerle sin consultar
    })
    ahora = datetime.now(timezone.utc)
    return cliente.post("/webhook", data=cuerpo, headers={
        "Content-Type": "application/json",
        "Webhook-Id": "msg_prueba",
        "Webhook-Timestamp": str(int(ahora.timestamp())),
        "Webhook-Signature": servidor.verificador.sign("msg_prueba", ahora, cuerpo),
    })


def estado(num):
    return servidor.carritos[num]["estado"]


n = carrito_en_pago()
aviso(n)
revisar("aviso dice paid pero pey dice pending", estado(n), "esperando_pago")
falso["status"] = "paid"
aviso(n)
revisar("pey confirma paid y monto", estado(n), "pagado")
decision = servidor.carritos[n]["revisar"]
aviso(n)
revisar("aviso repetido no cambia nada",
        (estado(n), servidor.carritos[n]["revisar"]), ("pagado", decision))

n = carrito_en_pago()
falso.update(status="paid", amount=9.99)
aviso(n)
revisar("monto distinto", estado(n), "en_revision")

n = carrito_en_pago()
falso["status"] = "partial"
aviso(n)
revisar("pago parcial", estado(n), "en_revision")

n = carrito_en_pago()
falso["status"] = "processing"
aviso(n)
revisar("en proceso", estado(n), "confirmando_pago")
servidor.carritos[n]["procesando_desde"] -= 16 * 60
aviso(n)
revisar("más de 15 minutos en proceso", estado(n), "en_revision")

n = carrito_en_pago()
falso["caido"] = True
revisar("pey caído al confirmar", aviso(n).status_code, 503)
cliente.get(f"/pago/cancelado/{n}")
revisar("cancelar con pey caído no reabre", estado(n), "esperando_pago")

n = carrito_en_pago()
revisar("enlace ajeno", aviso(n, "OTRO").get_data(as_text=True), "enlace desconocido")
cliente.get(f"/pago/exito/{n}")
revisar("llegar a /pago/exito sin pagar", estado(n), "esperando_pago")
cliente.get(f"/pago/cancelado/{n}")
revisar("cancelar reabre el carrito", estado(n), "abierto")
cliente.post(f"/carrito/{n}/agregar", json={"codigo": "7506495016180"})
falso["status"] = "paid"  # pagó el monto viejo después de cambiar productos
aviso(n)
revisar("pagó monto viejo tras editar", estado(n), "en_revision")

n = carrito_en_pago()
cliente.get(f"/pago/cancelado/{n}")
cliente.post(f"/carrito/{n}/agregar", json={"codigo": "7506495016180"})
cliente.post(f"/carrito/{n}/pagar")
revisar("volver a pagar actualiza el monto", falso["amount"], 0.02)
falso["status"] = "paid"
cliente.get(f"/pago/exito/{n}")
revisar("exito + pey paid (sin aviso)", estado(n), "pagado")

print("\nTODO BIEN" if not fallas else f"\n{len(fallas)} fallas: {fallas}")
raise SystemExit(1 if fallas else 0)
