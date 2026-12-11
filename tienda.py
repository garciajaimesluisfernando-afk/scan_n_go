"""Catálogo de productos y cuentas del carrito.

El catálogo de la tienda vive en el disco (catalogo.json). Si todavía no hay uno,
se usan los productos de ejemplo de productos.json. El dueño lo cambia subiendo un CSV.
"""
import csv
import io
import json
import os
import threading
from decimal import Decimal, InvalidOperation
from pathlib import Path

DATOS = Path(os.getenv("DATOS_DIR") or Path(__file__).parent)
# Las pruebas usan CATALOGO_ARCHIVO para no tocar el catálogo de verdad
ARCHIVO = Path(os.getenv("CATALOGO_ARCHIVO") or DATOS / "catalogo.json")
SEMILLA = Path(__file__).with_name("productos.json")

MAX_PRODUCTOS = 2000
MAX_BYTES = 512 * 1024
PRECIO_MAXIMO = Decimal("100000")

_candado = threading.Lock()


def normalizar(codigo):
    return str(codigo).strip().lstrip("0")


def _leer(ruta):
    with open(ruta, encoding="utf-8") as f:
        # Se quitan los ceros iniciales: algunos lectores los omiten o los agregan
        return {normalizar(c): d for c, d in json.load(f).items()}


# Un solo diccionario que se modifica por dentro, para que quien lo importó vea los cambios
CATALOGO = {}
# True si la tienda sigue con los productos de ejemplo
usa_ejemplo = True


def cargar():
    global usa_ejemplo
    if ARCHIVO.exists():
        nuevo, usa_ejemplo = _leer(ARCHIVO), False
    else:
        nuevo, usa_ejemplo = _leer(SEMILLA), True
    CATALOGO.clear()
    CATALOGO.update(nuevo)


cargar()


# ---------- Carga por CSV ----------

_COLUMNAS = {
    "codigo": ("codigo", "código", "codigo de barras", "código de barras", "barras", "ean", "upc", "sku"),
    "nombre": ("nombre", "producto", "descripcion", "descripción"),
    "precio": ("precio", "precio de venta", "importe", "costo"),
}


def _columna(encabezado):
    limpio = encabezado.strip().lower()
    for clave, alias in _COLUMNAS.items():
        if limpio in alias:
            return clave
    return None


def leer_csv(contenido):
    """Convierte el CSV en {código: {nombre, precio}}.

    Devuelve (productos, errores). Si hay errores, no se debe guardar nada:
    es todo o nada, para no dejar la tienda con un catálogo a medias.
    """
    if len(contenido) > MAX_BYTES:
        return {}, ["El archivo es demasiado grande (máximo 500 KB)."]
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            texto = contenido.decode("cp1252")  # así guarda Excel en Windows
        except UnicodeDecodeError:
            return {}, ["No se pudo leer el archivo. Guárdalo como CSV."]

    primera = texto.splitlines()[0] if texto.strip() else ""
    separador = ";" if primera.count(";") > primera.count(",") else ","
    filas = list(csv.reader(io.StringIO(texto), delimiter=separador))
    filas = [f for f in filas if any(c.strip() for c in f)]
    if not filas:
        return {}, ["El archivo está vacío."]

    columnas = {_columna(c): i for i, c in enumerate(filas[0]) if _columna(c)}
    faltan = [n for n in ("codigo", "nombre", "precio") if n not in columnas]
    if faltan:
        return {}, [
            "La primera fila debe tener los encabezados: codigo, nombre, precio. "
            f"Falta: {', '.join(faltan)}."
        ]

    productos, errores = {}, []
    filas = filas[1:]
    if not filas:
        return {}, ["El archivo no trae productos."]
    if len(filas) > MAX_PRODUCTOS:
        return {}, [f"Máximo {MAX_PRODUCTOS} productos por archivo."]

    for n, fila in enumerate(filas, start=2):  # la fila 1 son los encabezados
        def celda(clave):
            i = columnas[clave]
            return fila[i].strip() if i < len(fila) else ""

        codigo = celda("codigo")
        nombre = celda("nombre")
        precio_txt = celda("precio").replace("$", "").replace(" ", "")
        if separador == ";":
            precio_txt = precio_txt.replace(",", ".")

        if not codigo.isdigit() or not 8 <= len(codigo) <= 14:
            errores.append(f"Fila {n}: el código '{codigo}' debe tener solo números (8 a 14 dígitos).")
            continue
        if not nombre or len(nombre) > 60:
            errores.append(f"Fila {n}: el nombre debe tener entre 1 y 60 letras.")
            continue
        try:
            precio = Decimal(precio_txt)
        except InvalidOperation:
            errores.append(f"Fila {n}: el precio '{celda('precio')}' no es un número.")
            continue
        if not precio.is_finite() or precio <= 0 or precio > PRECIO_MAXIMO:
            errores.append(f"Fila {n}: el precio debe ser mayor a 0 y máximo {PRECIO_MAXIMO}.")
            continue
        if precio != precio.quantize(Decimal("0.01")):
            errores.append(f"Fila {n}: el precio '{celda('precio')}' lleva más de 2 decimales.")
            continue
        clave = normalizar(codigo)
        if clave in productos:
            errores.append(f"Fila {n}: el código {codigo} está repetido.")
            continue
        productos[clave] = {"nombre": nombre, "precio": float(precio)}
        if len(errores) >= 10:
            errores.append("Hay más errores; corrige estos primero.")
            break
    return ({}, errores) if errores else (productos, [])


def guardar_catalogo(productos):
    """Reemplaza el catálogo completo (disco y memoria)."""
    global usa_ejemplo
    with _candado:
        temporal = ARCHIVO.with_suffix(".tmp")
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(productos, f, indent=2, ensure_ascii=False)
        os.replace(temporal, ARCHIVO)  # nunca queda un archivo a medias
        CATALOGO.clear()
        CATALOGO.update(productos)
        usa_ejemplo = False


def restaurar_ejemplo():
    """Vuelve a los productos de ejemplo."""
    with _candado:
        if ARCHIVO.exists():
            ARCHIVO.unlink()
        cargar()


# ---------- Cuentas del carrito ----------

def _recalcular(carrito):
    carrito["total"] = round(
        sum(_datos(carrito, c)["precio"] * n for c, n in carrito["productos"].items()), 2
    )


def _datos(carrito, codigo):
    # Cada carrito guarda el nombre y precio de lo que el cliente vio al agregarlo;
    # así un ticket viejo no cambia si luego se sube un catálogo nuevo
    return (
        carrito.get("detalle", {}).get(codigo)
        or CATALOGO.get(codigo)
        or {"nombre": "Producto retirado", "precio": 0}
    )


def cambiar_cantidad(carrito, codigo, cambio):
    """Suma o resta piezas y recalcula el total. False si el producto no existe."""
    codigo = normalizar(codigo)
    productos = carrito["productos"]
    if codigo not in CATALOGO and codigo not in productos:
        return False
    if codigo not in CATALOGO and cambio > 0:
        return False  # producto retirado: se puede quitar, no agregar
    if codigo in CATALOGO:
        carrito.setdefault("detalle", {})[codigo] = dict(CATALOGO[codigo])
    cantidad = productos.get(codigo, 0) + cambio
    if cantidad > 0:
        productos[codigo] = cantidad
    else:
        productos.pop(codigo, None)
        carrito.get("detalle", {}).pop(codigo, None)
    _recalcular(carrito)
    return True


def actualizar_abierto(carrito):
    """Tras subir un catálogo nuevo: el carrito abierto se ajusta a la tienda de ahora."""
    for codigo in list(carrito["productos"]):
        if codigo in CATALOGO:
            carrito.setdefault("detalle", {})[codigo] = dict(CATALOGO[codigo])
        else:
            del carrito["productos"][codigo]
            carrito.get("detalle", {}).pop(codigo, None)
    _recalcular(carrito)


def lineas(carrito):
    """Lista de productos lista para mostrar."""
    return [
        {"codigo": c, "cantidad": n, **_datos(carrito, c)}
        for c, n in carrito.get("productos", {}).items()
    ]
