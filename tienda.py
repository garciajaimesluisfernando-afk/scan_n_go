"""Catálogo de productos y cuentas del carrito."""
import json
from pathlib import Path

with open(Path(__file__).with_name("productos.json"), encoding="utf-8") as f:
    # Se quitan los ceros iniciales: algunos lectores los omiten o los agregan
    CATALOGO = {codigo.lstrip("0"): datos for codigo, datos in json.load(f).items()}


def normalizar(codigo):
    return str(codigo).strip().lstrip("0")


def cambiar_cantidad(carrito, codigo, cambio):
    """Suma o resta piezas y recalcula el total. False si el producto no existe."""
    codigo = normalizar(codigo)
    if codigo not in CATALOGO:
        return False
    productos = carrito["productos"]
    cantidad = productos.get(codigo, 0) + cambio
    if cantidad > 0:
        productos[codigo] = cantidad
    else:
        productos.pop(codigo, None)
    carrito["total"] = round(
        sum(CATALOGO[c]["precio"] * n for c, n in productos.items()), 2
    )
    return True


def lineas(carrito):
    """Lista de productos lista para mostrar."""
    return [
        {"codigo": c, "cantidad": n, **CATALOGO[c]}
        for c, n in carrito.get("productos", {}).items()
    ]
