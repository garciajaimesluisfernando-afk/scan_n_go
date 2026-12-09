"""Prueba el ticket digital SIN dinero.

Uso:  python probar_ticket.py     (no necesita Flask corriendo)
"""
import os
import tempfile

carpeta = tempfile.mkdtemp()
os.environ["DATOS_DIR"] = carpeta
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


ana = servidor.app.test_client()
beto = servidor.app.test_client()
num = ana.post("/carrito/nuevo").get_json()["num_ref"]
ana.post(f"/carrito/{num}/agregar", json={"codigo": CHICLES})
ana.post(f"/carrito/{num}/agregar", json={"codigo": CHICLES})

r = ana.get(f"/ticket/{num}")
revisar("sin pagar no hay ticket", (r.status_code, r.headers["Location"].endswith(f"/carrito/{num}")), (302, True))

ana.post(f"/carrito/{num}/pago-practica")
r = ana.get(f"/ticket/{num}")
html = r.get_data(as_text=True)
revisar("pagado: hay ticket", r.status_code, 200)
revisar("trae producto, total y número", ("2 x Chicles" in html, "$0.02" in html, num in html), (True, True, True))
revisar("dice que no es factura", "No es una factura fiscal" in html, True)
revisar("dice que fue de práctica", "sin dinero" in html, True)
revisar("la pantalla del carrito enlaza al ticket", f"/ticket/{num}" in ana.get(f"/carrito/{num}").get_data(as_text=True), True)
revisar("otro celular no lo ve", beto.get(f"/ticket/{num}").status_code, 302)

print("\nTODO BIEN" if not fallas else f"\n{len(fallas)} fallas: {fallas}")
raise SystemExit(1 if fallas else 0)
