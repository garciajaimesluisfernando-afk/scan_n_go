"""Prueba que los carritos sobreviven al reiniciar Flask. Sin pey y sin dinero.

Uso:  python probar_persistencia.py     (no necesita Flask corriendo)
"""
import importlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# Carritos en una carpeta temporal, para no tocar carritos.json
ARCHIVO = Path(tempfile.mkdtemp()) / "carritos.json"
os.environ["CARRITOS_ARCHIVO"] = str(ARCHIVO)

import almacen
import app as servidor

fallas = []
CHICLES = "7622210571328"


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


def preparar():
    """pey falso; se repite tras cada reinicio."""
    servidor.crear_qr = lambda num_ref, monto, duracion: ("QR-PRUEBA", "texto-de-prueba")


def reiniciar():
    """Vuelve a cargar la app desde cero, como al cerrar y abrir Flask."""
    global servidor
    importlib.reload(almacen)
    servidor = importlib.reload(servidor)
    preparar()


def navegador(cookies_de=None, guardia=False):
    nuevo = servidor.app.test_client()
    with nuevo.session_transaction() as s:
        if cookies_de:
            s["mis_carritos"] = cookies_de
        if guardia:
            s["es_guardia"] = True
            s["guardia_hasta"] = 9e9
    return nuevo


def aviso(cliente, num):
    cuerpo = json.dumps({
        "type": "codi.qr.payment_received",
        "numRef": num,
        "amount": 0.01,
        "transactionId": f"PRUEBA-PERSISTE-{num}",
    })
    ahora = datetime.now(timezone.utc)
    return cliente.post("/webhook", data=cuerpo, headers={
        "Content-Type": "application/json",
        "Webhook-Id": "msg_prueba",
        "Webhook-Timestamp": str(int(ahora.timestamp())),
        "Webhook-Signature": servidor.verificador.sign("msg_prueba", ahora, cuerpo),
    }).get_data(as_text=True)


preparar()
cliente = navegador()

# 1. Carrito abierto
num = cliente.post("/carrito/nuevo").get_json()["num_ref"]
cliente.post(f"/carrito/{num}/agregar", json={"codigo": CHICLES})
revisar("se creó el archivo", ARCHIVO.exists(), True)
reiniciar()
cliente = navegador([num])  # el celular conserva su cookie
revisar("el carrito abierto sigue ahí",
        (cliente.get(f"/carrito/{num}/datos").get_json() or {}).get("total"), 0.01)

# 2. Pago confirmado
cliente.post(f"/carrito/{num}/pagar-qr")
revisar("pago", aviso(cliente, num), "ok")
token = servidor.carritos[num]["token_salida"]
reiniciar()
cliente = navegador([num])
revisar("sigue pagado", servidor.carritos[num]["estado"], "pagado")
revisar("conserva el código de salida", servidor.carritos[num].get("token_salida"), token)
revisar("aviso repetido tras reiniciar",
        (aviso(cliente, num), servidor.carritos[num]["estado"]), ("duplicado", "pagado"))

# 3. QR de salida gastado
revisar("primer escaneo", navegador(guardia=True).get(f"/salida/{token}").status_code, 302)
reiniciar()
revisar("tras reiniciar, el QR sigue gastado",
        navegador(guardia=True).get(f"/salida/{token}").status_code, 410)

# 4. Los números no se repiten
otro = navegador().post("/carrito/nuevo").get_json()["num_ref"]
revisar("el carrito nuevo no pisa al anterior", (otro != num, num in servidor.carritos), (True, True))

print("\nTODO BIEN" if not fallas else f"\n{len(fallas)} fallas: {fallas}")
raise SystemExit(1 if fallas else 0)
