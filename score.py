"""Score oculto del cliente (sección 5 de PLAN.md), guardado en scores.json."""
import json
import os
import random
import threading
from datetime import datetime
from pathlib import Path

ARCHIVO = Path(os.getenv("DATOS_DIR") or Path(__file__).parent) / "scores.json"

SCORE_INICIAL = 10
SCORE_MAX = 10
SCORE_MIN = 0
CASTIGO = 3
LIMPIAS_PARA_SUBIR = 3

_candado = threading.Lock()  # evita que dos peticiones escriban a la vez


def _leer():
    if not ARCHIVO.exists():
        return {}
    with open(ARCHIVO, encoding="utf-8") as f:
        return json.load(f)


def _guardar(datos):
    # Se escribe en un temporal y luego se reemplaza, para no dejar el JSON a medias
    temporal = ARCHIVO.with_suffix(".tmp")
    with open(temporal, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=2, ensure_ascii=False)
    os.replace(temporal, ARCHIVO)


def _nuevo_cliente():
    return {
        "score": SCORE_INICIAL,
        "limpias": 0,
        "revisar_siguiente": False,
        "historial": [],
    }


def obtener_cliente(cliente_id):
    with _candado:
        return _leer().get(cliente_id, _nuevo_cliente())


def probabilidad_revision(score):
    if score >= 8:
        return 1 / 10
    if score >= 5:
        return 1 / 3
    return 1.0


def decidir_revision(cliente_id):
    """True si a esta compra le toca revisión. Llamar UNA vez, al pagarse."""
    cliente = obtener_cliente(cliente_id)
    if cliente["revisar_siguiente"]:
        return True
    return random.random() < probabilidad_revision(cliente["score"])


def registrar_resultado(cliente_id, num_ref, resultado):
    """resultado: "todo_bien", "hubo_problema" o "error_sin_mala_fe"."""
    if resultado not in ("todo_bien", "hubo_problema", "error_sin_mala_fe"):
        raise ValueError(f"Resultado desconocido: {resultado}")

    with _candado:
        datos = _leer()
        cliente = datos.get(cliente_id, _nuevo_cliente())

        if resultado == "hubo_problema":
            cliente["score"] = max(SCORE_MIN, cliente["score"] - CASTIGO)
            cliente["limpias"] = 0
            cliente["revisar_siguiente"] = True
        else:
            # Esta compra ya se revisó, se cumple la revisión obligatoria
            cliente["revisar_siguiente"] = False
            if resultado == "todo_bien":
                cliente["limpias"] += 1
                if cliente["limpias"] >= LIMPIAS_PARA_SUBIR:
                    cliente["score"] = min(SCORE_MAX, cliente["score"] + 1)
                    cliente["limpias"] = 0
            # "error_sin_mala_fe": no suma ni resta, solo queda en el historial

        cliente["historial"].append({
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "carrito": num_ref,
            "resultado": resultado,
        })
        datos[cliente_id] = cliente
        _guardar(datos)
        return cliente
