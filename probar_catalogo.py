"""Prueba el catálogo de la demo: botones de Agregar y página de códigos de barras. Sin dinero.

Uso:  python probar_catalogo.py     (no necesita Flask corriendo)
"""
import os
import tempfile

carpeta = tempfile.mkdtemp()
os.environ["DATOS_DIR"] = carpeta  # no toca tus archivos de verdad
os.environ["CARRITOS_ARCHIVO"] = os.path.join(carpeta, "carritos.json")
os.environ["MODO_PRACTICA"] = "1"

import app as servidor
from tienda import CATALOGO

fallas = []


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


def digito_valido(codigo):
    """Dígito verificador de EAN-13 (un UPC de 12 dígitos lleva un 0 al frente)."""
    d = [int(x) for x in codigo]
    s = sum(x * (3 if i % 2 == 0 else 1) for i, x in enumerate(reversed(d[:-1])))
    return d[-1] == (10 - s % 10) % 10


celular = servidor.app.test_client()
html = celular.get("/catalogo").get_data(as_text=True)
revisar("el catálogo tiene productos", len(CATALOGO) >= 10, True)
revisar("todos los códigos son válidos", all(digito_valido(c.zfill(13)) for c in CATALOGO), True)
revisar(
    "la página muestra cada código de barras",
    all(f'data-codigo="{c.zfill(13)}"' in html for c in CATALOGO),
    True,
)

num = celular.post("/carrito/nuevo").get_json()["num_ref"]
pantalla = celular.get(f"/carrito/{num}").get_data(as_text=True)
revisar(
    "el carrito trae un botón Agregar por producto",
    all(f'data-agregar="{c}"' in pantalla for c in CATALOGO),
    True,
)

total = 0
for codigo, datos in CATALOGO.items():
    r = celular.post(f"/carrito/{num}/agregar", json={"codigo": codigo})
    total = round(total + datos["precio"], 2)
    if r.status_code != 200 or r.get_json()["total"] != total:
        fallas.append(f"agregar {datos['nombre']}")
        print("FALLA agregar", datos["nombre"], r.status_code)
revisar("los botones suman el total correcto", servidor.carritos[num]["total"], total)

# Los códigos con el cero al frente (como los dibuja la página) también valen
r = celular.post(f"/carrito/{num}/agregar", json={"codigo": "0667559082804"})
revisar("el código a 13 dígitos se acepta", r.status_code, 200)

# En la tienda real (sin práctica) no se muestran ni el catálogo ni los botones
servidor.MODO_PRACTICA = False
revisar("sin práctica el catálogo redirige", celular.get("/catalogo").status_code, 302)
pantalla = celular.get(f"/carrito/{num}").get_data(as_text=True)
revisar("sin práctica no hay botones de ejemplo", "data-agregar=\"" in pantalla, False)

print()
print("TODO BIEN" if not fallas else f"FALLARON: {', '.join(fallas)}")
