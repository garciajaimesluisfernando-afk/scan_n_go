"""Prueba la carga de catálogo por CSV. Sin dinero y sin Flask corriendo.

Uso:  python probar_catalogo_csv.py
"""
import io
import json
import os
import tempfile

carpeta = tempfile.mkdtemp()
os.environ["DATOS_DIR"] = carpeta  # no toca tus archivos de verdad
os.environ["CARRITOS_ARCHIVO"] = os.path.join(carpeta, "carritos.json")
os.environ["CATALOGO_ARCHIVO"] = os.path.join(carpeta, "catalogo.json")
os.environ["MODO_PRACTICA"] = "1"
os.environ["GUARDIA_TOKEN"] = "tokenDePrueba123"

import app as servidor
import tienda

fallas = []


def revisar(nombre, obtenido, esperado):
    bien = obtenido == esperado
    if not bien:
        fallas.append(nombre)
    print(f"{'OK   ' if bien else 'FALLA'} {nombre}: {obtenido}")


def csv_bytes(texto, codificacion="utf-8"):
    return texto.encode(codificacion)


# ---------- Lectura del CSV (sin servidor) ----------
ok, err = tienda.leer_csv(csv_bytes("codigo,nombre,precio\n7501234567890,Galletas,18.50\n7509876543210,Refresco,17\n"))
revisar("CSV válido", (len(ok), err), (2, []))
revisar("el precio queda como número", ok["7501234567890"]["precio"], 18.5)

ok, err = tienda.leer_csv(csv_bytes("﻿Código;Producto;Precio\n7501234567890;Café;$18,50\n"))
revisar("Excel de México: BOM, punto y coma, coma decimal y $", (ok.get("7501234567890"), err), ({"nombre": "Café", "precio": 18.5}, []))

ok, err = tienda.leer_csv(csv_bytes("codigo,nombre,precio\n7501234567890,Jalapeño,5\n", "cp1252"))
revisar("CSV guardado por Excel en Windows (cp1252)", ok.get("7501234567890", {}).get("nombre"), "Jalapeño")

ok, err = tienda.leer_csv(csv_bytes("codigo,nombre,precio\n0012345678905,Con cero,5\n"))
revisar("el cero inicial se normaliza igual que el escáner", list(ok), ["12345678905"])

malos = {
    "archivo vacío": "",
    "faltan columnas": "codigo,nombre\n7501234567890,X\n",
    "solo encabezado": "codigo,nombre,precio\n",
    "código con letras": "codigo,nombre,precio\nABC12345678,X,5\n",
    "código corto": "codigo,nombre,precio\n123,X,5\n",
    "nombre vacío": "codigo,nombre,precio\n7501234567890,,5\n",
    "precio no numérico": "codigo,nombre,precio\n7501234567890,X,barato\n",
    "precio cero": "codigo,nombre,precio\n7501234567890,X,0\n",
    "precio negativo": "codigo,nombre,precio\n7501234567890,X,-5\n",
    "precio NaN": "codigo,nombre,precio\n7501234567890,X,NaN\n",
    "precio infinito": "codigo,nombre,precio\n7501234567890,X,Infinity\n",
    "demasiados decimales": "codigo,nombre,precio\n7501234567890,X,5.999\n",
    "código repetido": "codigo,nombre,precio\n7501234567890,X,5\n7501234567890,Y,6\n",
    "repetido por cero inicial": "codigo,nombre,precio\n7501234567890,X,5\n07501234567890,Y,6\n",
}
for nombre, texto in malos.items():
    ok, err = tienda.leer_csv(csv_bytes(texto))
    revisar(f"rechaza: {nombre}", (ok, bool(err)), ({}, True))

ok, err = tienda.leer_csv(b"x" * (tienda.MAX_BYTES + 1))
revisar("rechaza archivo gigante", (ok, bool(err)), ({}, True))
ok, err = tienda.leer_csv(b"\xff\xfe\x00\x00" + bytes(range(128, 256)))
revisar("archivo binario no truena", isinstance(err, list), True)

# ---------- Rutas ----------
cliente = servidor.app.test_client()
revisar("sin ser guardia, /guardia/catalogo está bloqueado", cliente.get("/guardia/catalogo").status_code, 401)
revisar(
    "sin ser guardia, no se puede subir",
    cliente.post("/guardia/catalogo/subir", data={"archivo": (io.BytesIO(b"codigo,nombre,precio\n7501234567890,X,5\n"), "c.csv")}).status_code,
    401,
)
revisar("sin ser guardia, no se puede restaurar", cliente.post("/guardia/catalogo/restaurar").status_code, 401)
revisar("el catálogo no cambió", len(tienda.CATALOGO), 11)

guardia = servidor.app.test_client()
guardia.get("/acceso-guardia?token=tokenDePrueba123")
revisar("el guardia ve la pantalla", guardia.get("/guardia/catalogo").status_code, 200)
revisar("el guardia ve el enlace en su página", "Administrar catálogo" in guardia.get("/guardia").get_data(as_text=True), True)
revisar("la plantilla se descarga", guardia.get("/guardia/catalogo/plantilla.csv").status_code, 200)

# Un cliente con carritos: uno abierto con productos de ejemplo, uno pagado
celular = servidor.app.test_client()
abierto = celular.post("/carrito/nuevo").get_json()["num_ref"]
celular.post(f"/carrito/{abierto}/agregar", json={"codigo": "7503036165383"})  # Glade 0.01
celular.post(f"/carrito/{abierto}/agregar", json={"codigo": "7622210571328"})  # Chicles 0.01
pagado = celular.post("/carrito/nuevo").get_json()["num_ref"]
celular.post(f"/carrito/{pagado}/agregar", json={"codigo": "7503036165383"})
servidor.carritos[pagado]["estado"] = "pagado"

# Subida con error: no cambia nada
r = guardia.post("/guardia/catalogo/subir", data={"archivo": (io.BytesIO(b"codigo,nombre,precio\n7501234567890,X,mucho\n"), "c.csv")})
revisar("subida con error redirige", r.status_code, 302)
pantalla = guardia.get("/guardia/catalogo").get_data(as_text=True)
revisar("se muestran los errores y 'No se guardó nada'", "No se guardó nada" in pantalla and "Fila 2" in pantalla, True)
revisar("tras un error el catálogo sigue igual", len(tienda.CATALOGO), 11)
revisar("tras un error no se creó archivo", os.path.exists(os.environ["CATALOGO_ARCHIVO"]), False)

# Subida sin archivo
r = guardia.post("/guardia/catalogo/subir", data={})
revisar("subida sin archivo no truena", r.status_code, 302)

# Subida buena: Glade se queda con otro precio, Chicles desaparece, entra un producto nuevo
nuevo = "codigo,nombre,precio\n7503036165383,Glade,0.05\n7501234567890,Galletas,0.50\n"
r = guardia.post("/guardia/catalogo/subir", data={"archivo": (io.BytesIO(nuevo.encode()), "c.csv")})
revisar("subida buena redirige", r.status_code, 302)
revisar("el catálogo nuevo tiene 2 productos", sorted(tienda.CATALOGO), ["7501234567890", "7503036165383"])
revisar("se guardó en disco", sorted(json.load(open(os.environ["CATALOGO_ARCHIVO"], encoding="utf-8"))), ["7501234567890", "7503036165383"])
revisar("el aviso confirma", "Catálogo guardado: 2 productos" in guardia.get("/guardia/catalogo").get_data(as_text=True), True)

# El carrito abierto se ajusta: Chicles sale, Glade toma el precio nuevo
revisar("carrito abierto: sale el producto retirado", list(servidor.carritos[abierto]["productos"]), ["7503036165383"])
revisar("carrito abierto: precio nuevo", servidor.carritos[abierto]["total"], 0.05)
# El pagado conserva lo que compró, al precio de entonces
revisar("carrito pagado: total intacto", servidor.carritos[pagado]["total"], 0.01)
lin = servidor.lineas(servidor.carritos[pagado])
revisar("carrito pagado: sigue mostrando su producto y precio", (lin[0]["nombre"], lin[0]["precio"]), ("Glade", 0.01))

# El escáner y los botones usan el catálogo nuevo
revisar("producto viejo ya no se agrega", celular.post(f"/carrito/{abierto}/agregar", json={"codigo": "7622210571328"}).status_code, 404)
r = celular.post(f"/carrito/{abierto}/agregar", json={"codigo": "7501234567890"})
revisar("producto nuevo se agrega", (r.status_code, r.get_json()["total"]), (200, 0.55))
r = celular.post(f"/carrito/{abierto}/agregar", json={"codigo": "07501234567890"})
revisar("con cero al frente también", r.status_code, 200)
revisar("el precio sale del servidor", servidor.carritos[abierto]["total"], 1.05)
revisar("/catalogo muestra los 2 productos nuevos", celular.get("/catalogo").get_data(as_text=True).count('data-codigo='), 2)
revisar("la pantalla del carrito muestra el aviso de máximo en guardia", "más que el máximo" in guardia.get("/guardia/catalogo").get_data(as_text=True), False)

# Reiniciar el servidor (recargar) conserva el catálogo subido
tienda.cargar()
revisar("tras reiniciar sigue el catálogo subido", len(tienda.CATALOGO), 2)

# Producto retirado dentro de un carrito: se puede quitar, no agregar
carrito = {"productos": {"999999999": 1}, "total": 0}
revisar("quitar un producto retirado no truena", tienda.cambiar_cantidad(carrito, "999999999", -1), True)
revisar("carrito legacy sin detalle ni catálogo no truena", tienda.lineas({"productos": {"888888888": 2}})[0]["nombre"], "Producto retirado")

# Restaurar
r = guardia.post("/guardia/catalogo/restaurar")
revisar("restaurar redirige", r.status_code, 302)
revisar("vuelven los 11 ejemplos", len(tienda.CATALOGO), 11)
revisar("se borró el archivo del disco", os.path.exists(os.environ["CATALOGO_ARCHIVO"]), False)

print()
print("TODO BIEN" if not fallas else f"FALLARON: {', '.join(fallas)}")
