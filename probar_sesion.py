"""Sesión del cliente (30 días) y permiso del personal (12 horas). Sin dinero ni pey."""
import os
import tempfile
import time

carpeta = tempfile.mkdtemp()
os.environ["DATOS_DIR"] = carpeta
os.environ["CARRITOS_ARCHIVO"] = os.path.join(carpeta, "carritos.json")
os.environ["GUARDIA_TOKEN"] = "tokenDePrueba123"

from app import app

errores = 0


def revisa(nombre, bien):
    global errores
    errores += not bien
    print("ok " if bien else "MAL", nombre)


revisa("la sesión del cliente dura 30 días", app.permanent_session_lifetime.days == 30)

guardia = app.test_client()
guardia.get("/acceso-guardia?token=tokenDePrueba123")
revisa("el personal entra", guardia.get("/guardia").status_code == 200)

with guardia.session_transaction() as s:
    s["mis_carritos"] = ["1"]
    s["guardia_hasta"] = time.time() - 1
revisa("a las 12 horas sin uso se cierra", guardia.get("/guardia").status_code == 401)
with guardia.session_transaction() as s:
    revisa("los carritos del cliente se conservan", s.get("mis_carritos") == ["1"])

print("TODO BIEN" if not errores else f"{errores} FALLAS")
raise SystemExit(1 if errores else 0)
