"""Prueba el respaldo del webhook: la app le pregunta a pey si el QR ya se pagó.

SIN llamar a pey y sin gastar dinero.
Uso:  python probar_consulta_qr.py     (no necesita Flask corriendo)
"""
import json
import os
import tempfile
from datetime import datetime, timezone

carpeta = tempfile.mkdtemp()
os.environ["DATOS_DIR"] = carpeta  # no toca tus archivos de verdad
os.environ["CARRITOS_ARCHIVO"] = os.path.join(carpeta, "carritos.json")

import app as servidor

creados = []
pagos = {}  # id del QR -> transacciones que "devuelve pey"
pey = {"caido": False, "consultas": 0}


def qr_falso(num_ref, monto, duracion):
    creados.append(monto)
    return f"QR-{len(creados)}", "texto-de-prueba"


def consulta_falsa(qr_id):
    pey["consultas"] += 1
    if pey["caido"]:
        raise servidor.ErrorPey("pey caído (simulado)")
    return pagos.get(qr_id, [])


servidor.crear_qr = qr_falso
servidor.consultar_pagos_qr = consulta_falsa
CHICLES = "7622210571328"
fallas = []


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


cliente = servidor.app.test_client()


def carrito_en_pago():
    num = cliente.post("/carrito/nuevo").get_json()["num_ref"]
    cliente.post(f"/carrito/{num}/agregar", json={"codigo": CHICLES})
    cliente.post(f"/carrito/{num}/pagar-qr")
    return num


def estado(num):
    return servidor.carritos[num]["estado"]


def pantalla(num):
    # El celular pregunta cómo va; se borra la espera mínima entre consultas
    servidor.carritos[num]["ultima_consulta"] = 0
    return cliente.get(f"/carrito/{num}/datos").get_json()["estado"]


def pagado(qr_id, monto=0.01, transaccion=None):
    pagos.setdefault(qr_id, []).append(
        {"id": transaccion or f"TX-{qr_id}", "status": "PAID", "amount": monto})


def aviso(num, monto=0.01, transaccion=None):
    cuerpo = json.dumps({
        "type": "codi.qr.payment_received",
        "numRef": num,
        "amount": monto,
        "transactionId": transaccion or f"AVISO-{num}",
    })
    ahora = datetime.now(timezone.utc)
    return cliente.post("/webhook", data=cuerpo, headers={
        "Content-Type": "application/json",
        "Webhook-Id": "msg_prueba",
        "Webhook-Timestamp": str(int(ahora.timestamp())),
        "Webhook-Signature": servidor.verificador.sign("msg_prueba", ahora, cuerpo),
    }).get_data(as_text=True)


# 1. Sin pago, la consulta no cambia nada
n = carrito_en_pago()
qr = servidor.carritos[n]["qr"]["id"]
revisar("sin pago sigue esperando", pantalla(n), "esperando_pago")

# 2. Pendiente no cuenta como pagado
pagos[qr] = [{"id": "TX-P", "status": "PENDING", "amount": 0.01}]
revisar("PENDING no es pago", pantalla(n), "esperando_pago")

# 3. El webhook no llega pero pey dice PAID: se pone verde solo
pagado(qr)
revisar("sin webhook, la consulta lo confirma", pantalla(n), "pagado")
revisar("hay QR de salida", cliente.get(f"/qr-salida/{n}").status_code, 200)

# 4. Llega el webhook tarde (con otro id): no manda a revisión
revisar("webhook tardío no estorba", (aviso(n), estado(n)), ("ya confirmado por consulta", "pagado"))
revisar("un segundo pago sí se revisa", (aviso(n, transaccion="OTRO"), estado(n)),
        ("pago repetido", "en_revision"))

# 5. Monto distinto por consulta: a revisión
n = carrito_en_pago()
pagado(servidor.carritos[n]["qr"]["id"], monto=0.5)
revisar("consulta con monto distinto", pantalla(n), "en_revision")

# 6. Pey caído: no cambia nada
n = carrito_en_pago()
pey["caido"] = True
revisar("pey caído: sigue esperando", pantalla(n), "esperando_pago")
pey["caido"] = False

# 7. No se consulta a pey en cada recarga (cada 10 s como mínimo)
antes = pey["consultas"]
cliente.get(f"/carrito/{n}/datos")
cliente.get(f"/carrito/{n}/datos")
revisar("no satura a pey", pey["consultas"] - antes, 0)

# 8. QR vencido que SÍ se pagó: "Generar nuevo QR" no cobra otra vez
n = carrito_en_pago()
viejo = servidor.carritos[n]["qr"]["id"]
servidor.carritos[n]["qr"]["vence"] = 0
pagado(viejo)
antes = len(creados)
r = cliente.post(f"/carrito/{n}/qr-nuevo")
revisar("vencido y pagado: no crea otro QR", (r.status_code, len(creados) - antes, estado(n)),
        (200, 0, "pagado"))

# 9. QR vencido sin pagar: sí crea otro, y se siguen revisando los dos
n = carrito_en_pago()
viejo = servidor.carritos[n]["qr"]["id"]
servidor.carritos[n]["qr"]["vence"] = 0
r = cliente.post(f"/carrito/{n}/qr-nuevo")
nuevo = servidor.carritos[n]["qr"]["id"]
revisar("vencido sin pagar: crea otro", (r.status_code, nuevo != viejo), (200, True))
revisar("guarda los dos QR", servidor.ids_qr(servidor.carritos[n]), [viejo, nuevo])
pagado(viejo)  # el banco reflejó tarde el pago del viejo
revisar("pago tardío del QR viejo cuenta", pantalla(n), "pagado")

# 10. Pey caído al generar nuevo QR: no deja cobrar a ciegas
n = carrito_en_pago()
servidor.carritos[n]["qr"]["vence"] = 0
pey["caido"] = True
antes = len(creados)
r = cliente.post(f"/carrito/{n}/qr-nuevo")
revisar("pey caído: no crea otro QR", (r.status_code, len(creados) - antes), (503, 0))
pey["caido"] = False

# 11. Lo que resolvió el guardia no lo cambia la consulta
n = carrito_en_pago()
servidor.carritos[n]["estado"] = "anulado"
pagado(servidor.carritos[n]["qr"]["id"])
servidor.intentar_revisar_qr(n)
revisar("carrito anulado no se toca", estado(n), "anulado")

print("\nTODO BIEN" if not fallas else f"\n{len(fallas)} fallas: {fallas}")
raise SystemExit(1 if fallas else 0)
