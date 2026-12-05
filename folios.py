"""Número corto para cada carrito (numRef de pey: máximo 7 dígitos)."""
import json
import os
import threading
from pathlib import Path

ARCHIVO = Path(os.getenv("DATOS_DIR") or Path(__file__).parent) / "contador.json"
INICIO = 2000  # el primer carrito será 2001
MAXIMO = 9_999_999

_candado = threading.Lock()


def siguiente_num_ref():
    """Devuelve un número nuevo, como texto. No se repite al reiniciar Flask."""
    with _candado:
        ultimo = INICIO
        if ARCHIVO.exists():
            with open(ARCHIVO, encoding="utf-8") as f:
                ultimo = json.load(f)["ultimo"]

        nuevo = ultimo + 1
        if nuevo > MAXIMO:
            raise RuntimeError("Se acabaron los números de carrito")

        temporal = ARCHIVO.with_suffix(".tmp")
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump({"ultimo": nuevo}, f)
        os.replace(temporal, ARCHIVO)
        return str(nuevo)
