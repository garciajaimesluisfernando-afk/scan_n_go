"""Guarda los carritos en carritos.json para que no se borren al reiniciar Flask."""
import json
import os
import threading
from pathlib import Path

# Las pruebas usan CARRITOS_ARCHIVO para no tocar tus carritos de verdad
# En el servidor, DATOS_DIR apunta al disco que no se borra
DATOS = Path(os.getenv("DATOS_DIR") or Path(__file__).parent)
ARCHIVO = Path(os.getenv("CARRITOS_ARCHIVO") or DATOS / "carritos.json")

_candado = threading.Lock()  # una sola escritura a la vez
_ultimo = None  # lo último que se escribió, para no repetir escrituras


def cargar():
    """Devuelve (carritos, procesados). Vacíos si todavía no hay archivo."""
    if not ARCHIVO.exists():
        return {}, {}
    # Si el archivo está dañado, es mejor que Flask no arranque a perder datos
    with open(ARCHIVO, encoding="utf-8") as f:
        datos = json.load(f)
    return datos["carritos"], datos["procesados"]


def guardar(carritos, procesados, candado_datos):
    global _ultimo
    with _candado:
        with candado_datos:  # nadie cambia los carritos mientras se copian
            texto = json.dumps(
                {"carritos": carritos, "procesados": procesados},
                indent=2,
                ensure_ascii=False,
            )
        if texto == _ultimo:
            return
        # Se escribe en un temporal y luego se reemplaza, para no dejarlo a medias
        temporal = ARCHIVO.with_suffix(".tmp")
        with open(temporal, "w", encoding="utf-8") as f:
            f.write(texto)
        os.replace(temporal, ARCHIVO)
        _ultimo = texto
