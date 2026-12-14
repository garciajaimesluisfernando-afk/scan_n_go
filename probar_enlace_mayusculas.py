"""pey devuelve el estado del enlace en mayúsculas ("PAID"). Sin dinero ni pey."""
import os
import tempfile

os.environ["DATOS_DIR"] = tempfile.mkdtemp()
os.environ["CARRITOS_ARCHIVO"] = os.path.join(os.environ["DATOS_DIR"], "carritos.json")

import app as m

cliente = m.app.test_client()
n = cliente.post("/carrito/nuevo").get_json()["num_ref"]
codigo = next(iter(m.CATALOGO))
cliente.post(f"/carrito/{n}/agregar", json={"codigo": codigo})
carrito = m.carritos[n]
carrito.update(estado="esperando_pago", enlace_id="x", metodo="enlace",
               cobrado=dict(carrito["productos"]))
m.consultar_enlace = lambda _id: {"status": "PAID", "amount": carrito["total"]}
m.revisar_enlace(n)
bien = carrito["estado"] == "pagado" and bool(carrito.get("token_salida"))
print("TODO BIEN" if bien else f"FALLA: quedó {carrito['estado']}")
raise SystemExit(0 if bien else 1)
