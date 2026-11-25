import hmac
from datetime import timedelta
from functools import wraps
from flask import session
import io
import os
import qrcode
from dotenv import load_dotenv
from flask import Flask, request, redirect, url_for, send_file, render_template
from standardwebhooks import Webhook
from markupsafe import escape
from score import decidir_revision, registrar_resultado
from folios import siguiente_num_ref
from tienda import cambiar_cantidad, lineas, normalizar, CATALOGO

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("Falta SECRET_KEY en el .env")
app.permanent_session_lifetime = timedelta(hours=12)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
verificador = Webhook(os.getenv("PEY_WEBHOOK_SECRET"))
procesados = {}
carritos = {}  # num_ref (texto) -> datos del carrito; se vacía al reiniciar
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:5000")


def crear_carrito(cliente_id):
    num_ref = siguiente_num_ref()
    carritos[num_ref] = {
        "total": 0,
        "estado": "abierto",
        "cliente_id": cliente_id,
        "productos": {},  # código -> cantidad
    }
    return num_ref


def es_mio(num_ref):
    # Los números son consecutivos: solo quien creó el carrito puede usarlo
    return num_ref in session.get("mis_carritos", []) and num_ref in carritos


def datos_publicos(num_ref):
    # Nunca incluir aquí el cliente, el score ni si toca revisión
    carrito = carritos[num_ref]
    return {
        "num_ref": num_ref,
        "estado": carrito["estado"],
        "total": carrito["total"],
        "productos": lineas(carrito),
    }


@app.route("/")
def inicio():
    abiertos = [(n, carritos[n]) for n in session.get("mis_carritos", []) if n in carritos]
    return render_template("inicio.html", abiertos=abiertos)


@app.route("/carrito/nuevo", methods=["POST"])
def carrito_nuevo():
    num_ref = crear_carrito("cliente_demo")
    session["mis_carritos"] = session.get("mis_carritos", [])[-9:] + [num_ref]
    session.permanent = True
    return datos_publicos(num_ref), 201


@app.route("/carrito/<num_ref>")
def ver_carrito(num_ref):
    if not es_mio(num_ref):
        return redirect(url_for("inicio"))
    return render_template("carrito.html", num_ref=num_ref, carrito=carritos[num_ref])


@app.route("/carrito/<num_ref>/datos")
def carrito_datos(num_ref):
    # El simulador corre en la compu y solo necesita leer el total
    local = request.host.split(":")[0] in ("localhost", "127.0.0.1")
    if num_ref not in carritos or not (local or es_mio(num_ref)):
        return {"error": "Carrito no encontrado"}, 404
    return datos_publicos(num_ref)


@app.route("/carrito/<num_ref>/<any(agregar, quitar):accion>", methods=["POST"])
def carrito_cambiar(num_ref, accion):
    if not es_mio(num_ref):
        return {"error": "Carrito no encontrado"}, 404
    carrito = carritos[num_ref]
    if carrito["estado"] != "abierto":
        return {"error": "Este carrito ya no se puede editar"}, 409
    codigo = normalizar((request.get_json(silent=True) or {}).get("codigo", ""))
    # El precio sale del catálogo del servidor, nunca del celular
    if not cambiar_cantidad(carrito, codigo, 1 if accion == "agregar" else -1):
        return {"error": "Producto no registrado"}, 404
    return {**datos_publicos(num_ref), "agregado": CATALOGO[codigo]["nombre"]}


@app.route("/carrito/<num_ref>/pagar", methods=["POST"])
def carrito_pagar(num_ref):
    if not es_mio(num_ref):
        return {"error": "Carrito no encontrado"}, 404
    carrito = carritos[num_ref]
    if carrito["estado"] != "abierto" or not carrito["productos"]:
        return {"error": "Este carrito no se puede pagar"}, 409
    # A partir de aquí no se edita; el cobro con pey se conecta en el siguiente paso
    carrito["estado"] = "esperando_pago"
    return datos_publicos(num_ref)


@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        verificador.verify(request.get_data(), dict(request.headers))
    except Exception:
        return "firma invalida", 401
    print("firma valida")
    datos = request.get_json()
    if datos["type"] != "codi.qr.payment_received":
        return "ignorado", 200
    if datos["transactionId"] in procesados:
        return "duplicado", 200
    carrito = carritos.get(datos["numRef"])
    if carrito is None:
        return "carrito desconocido", 200

    # Un pago nuevo para un carrito que ya no espera pago se revisa
    if carrito["estado"] != "esperando_pago":
        carrito["estado"] = "en_revision"
        return "pago repetido", 200

    if round(datos["amount"], 2) != round(carrito["total"], 2):
        carrito["estado"] = "en_revision"
        return "monto distinto", 200

    carrito["estado"] = "pagado"
    # Se decide una sola vez; el guardia no ve el score
    carrito["revisar"] = decidir_revision(carrito["cliente_id"])
    procesados[datos["transactionId"]] = True
    return "ok", 200


@app.route("/qr-salida/<num_ref>")
def qr_salida(num_ref):
    carrito = carritos.get(num_ref)
    if carrito is None:
        return "carrito desconocido", 404
    if not (es_mio(num_ref) or session.get("es_guardia")):
        return "sin acceso", 403
    if carrito["estado"] != "pagado":
        return "carrito no pagado", 403
    imagen = qrcode.make(f"{BASE_URL}/guardia/{num_ref}")
    buffer = io.BytesIO()
    imagen.save(buffer, format="PNG")
    buffer.seek(0)
    return send_file(buffer, mimetype="image/png")

PAGINA_BLOQUEADA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Acceso restringido</title></head>
<body style="font-family:Arial,sans-serif;text-align:center;padding:40px">
<h1>Acceso solo para el guardia</h1>
</body></html>"""


def solo_guardia(funcion):
    @wraps(funcion)
    def envoltura(*args, **kwargs):
        if not session.get("es_guardia"):
            return PAGINA_BLOQUEADA, 401
        return funcion(*args, **kwargs)
    return envoltura


@app.route("/acceso-guardia")
def acceso_guardia():
    token = request.args.get("token", "")
    esperado = os.getenv("GUARDIA_TOKEN", "")
    # Sin token configurado, nadie entra (evita que un token vacío coincida)
    if esperado and hmac.compare_digest(token.encode(), esperado.encode()):
        session["es_guardia"] = True
        session.permanent = True
        return "Listo. Este celular ya es del guardia. Ya puedes escanear QRs."
    return "Token incorrecto", 401

# Colores y textos del semáforo según el estado del carrito
SEMAFORO = {
    "pagado": {
        "color": "#2e9e4f",
        "titulo": "VERDE",
        "mensaje": "Pagado. Puede salir.",
    },
    "esperando_pago": {
        "color": "#e0b000",
        "titulo": "REVISAR",
        "mensaje": "Todavía no se confirma el pago.",
    },
    "en_revision": {
        "color": "#d83a3a",
        "titulo": "REVISAR",
        "mensaje": "Hay una diferencia en el pago. Revisar el carrito.",
    },
}

PAGINA_GUARDIA = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Semáforo de salida</title>
  <style>
    body {{
      margin: 0;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      background: {color};
      color: white;
      font-family: Arial, sans-serif;
      text-align: center;
      padding: 20px;
      box-sizing: border-box;
    }}
    h1 {{ font-size: 4rem; margin: 0 0 10px 0; }}
    p  {{ font-size: 1.5rem; margin: 6px 0; }}
    .ref {{ opacity: 0.85; font-size: 1.1rem; margin-top: 24px; }}
    form {{ margin-top: 30px; display: flex; flex-direction: column; gap: 14px; width: 100%; max-width: 320px; }}
    button {{
      font-size: 1.4rem;
      padding: 16px;
      border: none;
      border-radius: 12px;
      background: white;
      color: #222;
      font-weight: bold;
    }}
  </style>
</head>
<body>
  <h1>{titulo}</h1>
  <p>{mensaje}</p>
  <p class="ref">Carrito {num_ref} · Total ${total:.2f}</p>
  {extra}
</body>
</html>"""

TEXTO_RESULTADO = {
    "todo_bien": "Todo bien",
    "hubo_problema": "Hubo problema",
    "error_sin_mala_fe": "Error sin mala fe",
}


def html_botones(num_ref):
    # El formulario manda un POST a /guardia/<num_ref>/marcar
    destino = url_for("marcar", num_ref=num_ref)
    return f"""
  <form method="post" action="{destino}">
    <button type="submit" name="resultado" value="todo_bien">Todo bien</button>
    <button type="submit" name="resultado" value="hubo_problema">Hubo problema</button>
    <button type="submit" name="resultado" value="error_sin_mala_fe">Error sin mala fe</button>
  </form>"""


@app.route("/guardia/<num_ref>")
@solo_guardia
def guardia(num_ref):
    carrito = carritos.get(num_ref)

    if carrito is None:
        html = PAGINA_GUARDIA.format(
            color="#d83a3a",
            titulo="REVISAR",
            mensaje="Carrito no encontrado.",
            num_ref=escape(num_ref),
            total=0,
            extra="",
        )
        return html, 404

    estado = carrito.get("estado", "")
    datos = dict(SEMAFORO.get(estado, SEMAFORO["en_revision"]))  # copia, para no alterar el original

    extra = ""
    if estado in ("pagado", "en_revision"):
        ya_marcado = carrito.get("resultado_guardia")
        if ya_marcado == "hubo_problema":
            # El problema marcado por el guardia manda sobre el estado del pago
            datos["color"] = "#c25e00"
            datos["titulo"] = "PROBLEMA"
            datos["mensaje"] = "El guardia registró un problema en este carrito."
        elif ya_marcado:
            extra = f'<p class="ref">Ya marcado: {TEXTO_RESULTADO[ya_marcado]}</p>'
        elif estado == "en_revision":
            extra = html_botones(num_ref)
        elif carrito.get("revisar", True):
            # Pagado, pero a esta compra le toca revisión
            datos["color"] = "#1f6fd1"
            datos["titulo"] = "REVISAR"
            datos["mensaje"] = "Pagado. Comparar el carrito con lo que lleva."
            extra = html_botones(num_ref)
        # Pagado y sin revisión: se queda en VERDE, sin botones

    # Si hay botones, el guardia necesita ver qué debe llevar el cliente
    if "<form" in extra:
        filas = "".join(
            f"<p>{p['cantidad']} x {escape(p['nombre'])}</p>" for p in lineas(carrito)
        )
        extra = filas + extra

    html = PAGINA_GUARDIA.format(
        color=datos["color"],
        titulo=datos["titulo"],
        mensaje=datos["mensaje"],
        num_ref=escape(num_ref),
        total=float(carrito.get("total", 0)),
        extra=extra,
    )
    return html


@app.route("/guardia/<num_ref>/marcar", methods=["POST"])
@solo_guardia
def marcar(num_ref):
    carrito = carritos.get(num_ref)
    if carrito is None:
        return "Carrito no encontrado", 404

    # Solo se puede marcar un carrito pagado o en revisión
    if carrito.get("estado") not in ("pagado", "en_revision"):
        return "Este carrito todavía no se puede marcar", 403

    # Un carrito pagado que no salió a revisión no se marca
    if carrito["estado"] == "pagado" and not carrito.get("revisar", True):
        return "A este carrito no le toca revisión", 403

    # Si ya se marcó, no se vuelve a marcar (evita doble clic o reenvío)
    if carrito.get("resultado_guardia"):
        return redirect(url_for("guardia", num_ref=num_ref))

    resultado = request.form.get("resultado")
    if resultado not in TEXTO_RESULTADO:
        return "Resultado inválido", 400

    registrar_resultado(carrito["cliente_id"], num_ref, resultado)
    carrito["resultado_guardia"] = resultado
    return redirect(url_for("guardia", num_ref=num_ref))
