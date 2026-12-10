"""Prueba el botón "Generar nuevo QR" SIN llamar a pey y sin gastar dinero.

Uso:  python probar_qr_nuevo.py     (no necesita Flask corriendo)
"""
import os
import tempfile

carpeta = tempfile.mkdtemp()
os.environ["DATOS_DIR"] = carpeta  # no toca tus archivos de verdad
os.environ["CARRITOS_ARCHIVO"] = os.path.join(carpeta, "carritos.json")

import app as servidor

creados = []


def qr_falso(num_ref, monto, duracion):
    creados.append(monto)
    return f"QR-{len(creados)}", "texto-de-prueba"


def pey_caido(num_ref, monto, duracion):
    raise servidor.ErrorPey("pey caído (simulado)")


servidor.crear_qr = qr_falso
# Antes de crear otro QR se consulta a pey: aquí el viejo nunca se pagó
servidor.consultar_pagos_qr = lambda qr_id: []
CHICLES = "7622210571328"
fallas = []


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


cliente = servidor.app.test_client()
num = cliente.post("/carrito/nuevo").get_json()["num_ref"]
cliente.post(f"/carrito/{num}/agregar", json={"codigo": CHICLES})
cliente.post(f"/carrito/{num}/pagar-qr")
carrito = servidor.carritos[num]
pantalla = lambda: cliente.get(f"/carrito/{num}").get_data(as_text=True)
nuevo = lambda c=cliente: c.post(f"/carrito/{num}/qr-nuevo").status_code

revisar("QR vigente: no sale el botón", 'id="qr-nuevo">' in pantalla(), False)
revisar("QR vigente: no se crea otro", (nuevo(), len(creados)), (409, 1))

carrito["qr"]["vence"] = 0  # se simula que pasaron los 10 minutos
revisar("vencido: sale el botón", 'id="qr-nuevo">' in pantalla(), True)
revisar("otro celular no puede", nuevo(servidor.app.test_client()), 404)

servidor.crear_qr = pey_caido
revisar("pey caído: se puede reintentar", (nuevo(), servidor.qr_vencido(carrito)), (502, True))

servidor.crear_qr = qr_falso
revisar("se genera el nuevo", (nuevo(), carrito["qr"]["id"], creados[-1]), (200, "QR-2", 0.01))
revisar("el botón desaparece", 'id="qr-nuevo">' in pantalla(), False)
revisar("doble toque: no crea otro", (nuevo(), len(creados)), (409, 2))
revisar("sigue sin QR de salida", cliente.get(f"/qr-salida/{num}").status_code, 403)

print("\nTODO BIEN" if not fallas else f"\n{len(fallas)} fallas: {fallas}")
raise SystemExit(1 if fallas else 0)
