"""Prueba el pago de práctica y que cada celular tenga su propio score. Sin dinero.

Uso:  python probar_practica.py     (no necesita Flask corriendo)
"""
import os
import tempfile

carpeta = tempfile.mkdtemp()
os.environ["DATOS_DIR"] = carpeta  # no toca tus archivos de verdad
os.environ["CARRITOS_ARCHIVO"] = os.path.join(carpeta, "carritos.json")
os.environ["MODO_PRACTICA"] = "1"

import app as servidor

CHICLES = "7622210571328"
fallas = []


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


def carrito(celular):
    num = celular.post("/carrito/nuevo").get_json()["num_ref"]
    celular.post(f"/carrito/{num}/agregar", json={"codigo": CHICLES})
    return num


ana = servidor.app.test_client()
beto = servidor.app.test_client()
a1, a2, b1 = carrito(ana), carrito(ana), carrito(beto)
dueno = lambda n: servidor.carritos[n]["cliente_id"]
revisar("el mismo celular conserva su identificador", dueno(a1) == dueno(a2), True)
revisar("otro celular tiene otro identificador", dueno(a1) != dueno(b1), True)

revisar("nadie paga el carrito de otro", beto.post(f"/carrito/{a1}/pago-practica").status_code, 404)
revisar("el botón aparece", "pagar-practica" in ana.get(f"/carrito/{a1}").get_data(as_text=True), True)
r = ana.post(f"/carrito/{a1}/pago-practica")
revisar("pago de práctica", (r.status_code, r.get_json()["estado"]), (200, "pagado"))
revisar("recibe QR de salida", ana.get(f"/qr-salida/{a1}").status_code, 200)
revisar("no se paga dos veces", ana.post(f"/carrito/{a1}/pago-practica").status_code, 409)

guardia = servidor.app.test_client()
with guardia.session_transaction() as s:
    s["es_guardia"] = True
    s["guardia_hasta"] = 9e9
revisar("el guardia ve que es práctica",
        "sin dinero" in guardia.get(f"/guardia/{a1}").get_data(as_text=True), True)

servidor.MODO_PRACTICA = False
revisar("apagado: la ruta no existe", ana.post(f"/carrito/{a2}/pago-practica").status_code, 404)
revisar("apagado: no hay botón",
        'id="pagar-practica" disabled' in ana.get(f"/carrito/{a2}").get_data(as_text=True), False)

print("\nTODO BIEN" if not fallas else f"\n{len(fallas)} fallas: {fallas}")
raise SystemExit(1 if fallas else 0)
