"""Prueba el QR de salida de un solo uso SIN llamar a pey y sin gastar dinero.

Uso:  python probar_flujo_salida.py     (no necesita Flask corriendo)
"""
import json
import os
import tempfile
import threading
from datetime import datetime, timezone

# Carritos en una carpeta temporal, para no tocar carritos.json
os.environ["CARRITOS_ARCHIVO"] = os.path.join(tempfile.mkdtemp(), "carritos.json")

import app as servidor

# pey falso: solo importa que el QR de cobro "se cree"
servidor.crear_qr = lambda num_ref, monto, duracion: ("QR-PRUEBA", "texto-de-prueba")

# Se guarda el texto de cada QR que dibuja la app, para ver qué contiene
dibujados = []
dibujar = servidor.qrcode.make


def espiar(texto, *args, **kwargs):
    dibujados.append(texto)
    return dibujar(texto, *args, **kwargs)


servidor.qrcode.make = espiar

cliente = servidor.app.test_client()
fallas = []
CHICLES = "7622210571328"


def nuevo_guardia():
    navegador = servidor.app.test_client()
    with navegador.session_transaction() as s:
        s["es_guardia"] = True
        s["guardia_hasta"] = 9e9
    return navegador


guardia = nuevo_guardia()


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


def aviso(num, monto=0.01, transaccion=None):
    cuerpo = json.dumps({
        "type": "codi.qr.payment_received",
        "numRef": num,
        "amount": monto,
        "transactionId": transaccion or f"PRUEBA-SALIDA-{num}",
    })
    ahora = datetime.now(timezone.utc)
    return cliente.post("/webhook", data=cuerpo, headers={
        "Content-Type": "application/json",
        "Webhook-Id": "msg_prueba",
        "Webhook-Timestamp": str(int(ahora.timestamp())),
        "Webhook-Signature": servidor.verificador.sign("msg_prueba", ahora, cuerpo),
    }).get_data(as_text=True)


def carrito_pagado():
    """Crea un carrito, lo paga con QR (simulado) y devuelve (número, código de salida)."""
    num = cliente.post("/carrito/nuevo").get_json()["num_ref"]
    cliente.post(f"/carrito/{num}/agregar", json={"codigo": CHICLES})
    assert cliente.post(f"/carrito/{num}/pagar-qr").status_code == 200
    assert aviso(num) == "ok"
    return num, servidor.carritos[num]["token_salida"]


# 1. Qué lleva el QR
num, token = carrito_pagado()
imagen = cliente.get(f"/qr-salida/{num}")
revisar("el cliente baja su QR", (imagen.status_code, imagen.mimetype), (200, "image/png"))
texto = dibujados[-1]
revisar("el QR lleva el código secreto", texto.endswith(f"/salida/{token}"), True)
revisar("el QR no lleva el número de carrito",
        "/guardia/" in texto or texto.endswith("/" + num), False)

# 2. Quien no es guardia (por ejemplo, la cámara normal de otro celular) no gasta el QR
r = cliente.get(f"/salida/{token}")
revisar("un cliente no puede escanearlo",
        (r.status_code, "qr_usado_en" in servidor.carritos[num]), (401, False))

# 3. Primer escaneo del guardia
r = guardia.get(f"/salida/{token}")
revisar("primer escaneo del guardia",
        (r.status_code, r.headers["Location"].endswith(f"/guardia/{num}")), (302, True))
revisar("el QR queda gastado", "qr_usado_en" in servidor.carritos[num], True)

# 4. Segundo escaneo del mismo QR
r = guardia.get(f"/salida/{token}")
revisar("segundo escaneo", (r.status_code, "YA USADO" in r.get_data(as_text=True)), (410, True))
revisar("el guardia aún puede ver el carrito", guardia.get(f"/guardia/{num}").status_code, 200)
revisar("el cliente ya no puede bajar el QR", cliente.get(f"/qr-salida/{num}").status_code, 410)
pantalla = cliente.get(f"/carrito/{num}").get_data(as_text=True)
revisar("el cliente ve 'Salida registrada' y no el QR",
        ("Salida registrada" in pantalla, "/qr-salida/" in pantalla), (True, False))

# 5. Códigos inventados
r = guardia.get("/salida/codigo-inventado-1234567890")
revisar("código inventado", (r.status_code, "NO VÁLIDO" in r.get_data(as_text=True)), (404, True))
revisar("el número de carrito no sirve como código", guardia.get(f"/salida/{num}").status_code, 404)

# 6. Cada carrito tiene su propio código
otro, otro_token = carrito_pagado()
revisar("cada carrito tiene su código", otro_token != token, True)
revisar("gastar un QR no gasta el de otro carrito", "qr_usado_en" in servidor.carritos[otro], False)

# 7. Muchos escaneos a la vez: solo uno pasa
resultados = []


def escanear():
    resultados.append(nuevo_guardia().get(f"/salida/{otro_token}").status_code)


hilos = [threading.Thread(target=escanear) for _ in range(20)]
for h in hilos:
    h.start()
for h in hilos:
    h.join()
revisar("20 escaneos a la vez (primero, repetidos)",
        (resultados.count(302), resultados.count(410)), (1, 19))

# 8. Carrito que pasó a revisión (pago repetido): el escaneo no gasta el QR
rev, rev_token = carrito_pagado()
aviso(rev, transaccion="OTRA")
revisar("pago repetido manda a revisión", servidor.carritos[rev]["estado"], "en_revision")
r = guardia.get(f"/salida/{rev_token}")
revisar("en revisión: va al semáforo sin gastar el QR",
        (r.status_code, "qr_usado_en" in servidor.carritos[rev]), (302, False))
revisar("en revisión: el cliente no recibe QR", cliente.get(f"/qr-salida/{rev}").status_code, 403)

# 9. Un carrito sin pagar no tiene código
sin_pagar = cliente.post("/carrito/nuevo").get_json()["num_ref"]
revisar("sin pagar no hay código", "token_salida" in servidor.carritos[sin_pagar], False)
revisar("sin pagar no hay QR", cliente.get(f"/qr-salida/{sin_pagar}").status_code, 403)

print("\nTODO BIEN" if not fallas else f"\n{len(fallas)} fallas: {fallas}")
raise SystemExit(1 if fallas else 0)
