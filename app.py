import base64
import hmac
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import session
import io
import os
import qrcode
import secrets
from dotenv import load_dotenv
from flask import Flask, request, redirect, url_for, send_file, render_template
from standardwebhooks import Webhook
from markupsafe import escape
from score import decidir_revision, registrar_resultado
from folios import siguiente_num_ref
import almacen
import tienda
from tienda import cambiar_cantidad, lineas, normalizar, CATALOGO, actualizar_abierto
from pey import ErrorPey, crear_enlace, actualizar_enlace, consultar_enlace, crear_qr, consultar_pagos_qr

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("Falta SECRET_KEY en el .env")
# La sesión del cliente (sus carritos e historial) dura 30 días sin usarse
app.permanent_session_lifetime = timedelta(days=30)
# El permiso del personal caduca antes: 12 horas sin usarse
GUARDIA_DURACION = 12 * 3600
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
verificador = Webhook(os.getenv("PEY_WEBHOOK_SECRET"))
# carritos: num_ref (texto) -> datos del carrito
# procesados: transactionId de los pagos ya contados
carritos, procesados = almacen.cargar()
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:5000").rstrip("/")
# Freno de seguridad mientras se prueba con dinero real
MONTO_MAXIMO = float(os.getenv("MONTO_MAXIMO", "1.00"))
# Solo para pruebas sin dinero: agrega el botón "Pago de práctica"
MODO_PRACTICA = os.getenv("MODO_PRACTICA") == "1"
ESPERA_MAXIMA = 15 * 60  # segundos en "processing" antes de mandar a revisión
CADA_CUANTO = 5  # segundos mínimos entre consultas a pey desde la pantalla
CADA_CUANTO_QR = 10  # con QR, el webhook suele llegar; la consulta es solo respaldo
EN_ESPERA = ("esperando_pago", "confirmando_pago")
QR_DURACION = 600  # segundos que vive el QR de cobro
candado = threading.Lock()  # el aviso y la pantalla pueden llegar a la vez


@app.before_request
def caducar_guardia():
    if not session.get("es_guardia"):
        return
    if time.time() >= session.get("guardia_hasta", 0):
        session.pop("es_guardia")
        session.pop("guardia_hasta", None)
    else:
        session["guardia_hasta"] = time.time() + GUARDIA_DURACION


@app.after_request
def guardar_cambios(respuesta):
    # Antes de contestar, se guarda en disco lo que haya cambiado
    almacen.guardar(carritos, procesados, candado)
    return respuesta


def crear_carrito(cliente_id):
    num_ref = siguiente_num_ref()
    with candado:
        carritos[num_ref] = {
            "total": 0,
            "estado": "abierto",
            "cliente_id": cliente_id,
            "productos": {},  # código -> cantidad
        }
    return num_ref


def mi_cliente():
    """Identificador al azar de este navegador, para que cada quien tenga su score."""
    if "cliente_id" not in session:
        session["cliente_id"] = "cliente_" + secrets.token_hex(8)
    return session["cliente_id"]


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
        "qr_vencido": qr_vencido(carrito),
    }


def qr_vencido(carrito):
    """True si el cliente sigue esperando pagar y su QR de caja ya venció."""
    qr = carrito.get("qr")
    return bool(
        carrito["estado"] == "esperando_pago"
        and carrito.get("metodo") == "qr"
        and qr
        and time.time() >= qr["vence"]
    )


def marcar_pagado(carrito, metodo):
    carrito["estado"] = "pagado"
    carrito["pagado_con"] = metodo
    carrito["pagado_en"] = time.time()
    # Se decide una sola vez; el guardia no ve el score
    carrito["revisar"] = decidir_revision(carrito["cliente_id"])
    # Código secreto del QR de salida: no se puede adivinar ni armar a mano
    carrito["token_salida"] = secrets.token_urlsafe(16)


def revisar_enlace(num_ref):
    """Pregunta a pey cómo va el enlace y actualiza el carrito.

    Es el ÚNICO lugar donde un pago por enlace puede marcar "pagado".
    """
    carrito = carritos[num_ref]
    enlace_id = carrito.get("enlace_id")
    if not enlace_id:
        return
    with candado:
        carrito["ultima_consulta"] = time.time()
    enlace = consultar_enlace(enlace_id)  # puede lanzar ErrorPey
    status = str(enlace.get("status", "")).lower()  # pey lo manda como "PAID"
    print(f"enlace del carrito {num_ref}: {status}, monto {enlace.get('amount')}")
    # Solo montos, nunca el metadata (trae datos bancarios)
    for pago in enlace.get("transactions") or []:
        print(f"  cobrado {pago.get('amount')} desglose {pago.get('amountBreakdown')}")

    with candado:
        # Lo que ya resolvió el guardia no lo cambia una consulta del enlace
        if carrito.get("verificado_por_guardia"):
            return
        estado = carrito["estado"]
        # Ya se pagó por otro camino y además llega el pago del enlace
        if estado == "pagado" and carrito.get("pagado_con") != "enlace" and status == "paid":
            carrito["estado"] = "en_revision"
            return
        if estado not in ("abierto",) + EN_ESPERA:
            return

        if status == "paid":
            monto = enlace.get("amount")
            coincide = (
                monto is not None
                and round(monto, 2) == round(carrito["total"], 2)
                # Mismos productos que cuando se tocó Pagar
                and carrito["productos"] == carrito.get("cobrado")
            )
            if coincide:
                marcar_pagado(carrito, "enlace")
            else:
                carrito["estado"] = "en_revision"
        elif status == "processing":
            desde = carrito.setdefault("procesando_desde", time.time())
            vencido = time.time() - desde > ESPERA_MAXIMA
            carrito["estado"] = "en_revision" if vencido else "confirmando_pago"
        elif status == "partial":
            carrito["estado"] = "en_revision"
        elif status == "pending" and estado == "confirmando_pago":
            carrito["estado"] = "esperando_pago"
            carrito.pop("procesando_desde", None)
        # Cualquier otro status nunca se trata como pagado


def ids_qr(carrito):
    """Todos los QR que ha tenido el carrito (si se generó uno nuevo, el viejo también cuenta)."""
    ids = list(carrito.get("qr_ids", []))
    qr = carrito.get("qr")
    if qr and qr.get("id") and qr["id"] not in ids:
        ids.append(qr["id"])
    return ids


def revisar_qr(num_ref):
    """Respaldo del webhook: le pregunta a pey si alguno de los QR del carrito ya se pagó.

    Solo actúa si el carrito sigue esperando el pago. Si el webhook ya lo
    resolvió (pagado, en revisión, anulado), la consulta no cambia nada.
    """
    carrito = carritos[num_ref]
    with candado:
        carrito["ultima_consulta"] = time.time()
    for qr_id in ids_qr(carrito):
        for pago in consultar_pagos_qr(qr_id):  # puede lanzar ErrorPey
            if str(pago.get("status", "")).upper() != "PAID":
                continue
            print(f"consulta QR del carrito {num_ref}: pagado {pago.get('amount')}, qr {qr_id}")
            with candado:
                if carrito["estado"] != "esperando_pago" or carrito.get("verificado_por_guardia"):
                    return
                if pago.get("id"):
                    procesados[pago["id"]] = True
                carrito["pagado_por_consulta"] = True
                resultado = aplicar_pago_qr(carrito, pago.get("amount"))
            print(f"  resultado: {resultado}")
            return


def intentar_revisar_qr(num_ref):
    try:
        revisar_qr(num_ref)
        return True
    except ErrorPey as e:
        print("No se pudo consultar el QR:", e)
        return False


def intentar_revisar(num_ref):
    """Como revisar_enlace, pero si pey falla solo lo anota. True si respondió."""
    try:
        revisar_enlace(num_ref)
        return True
    except ErrorPey as e:
        print("No se pudo consultar el enlace:", e)
        return False


@app.route("/")
def inicio():
    abiertos = [(n, carritos[n]) for n in session.get("mis_carritos", []) if n in carritos]
    return render_template("inicio.html", abiertos=abiertos, practica=MODO_PRACTICA)


def catalogo_demo():
    """Productos de la demo, con el código a 13 dígitos para dibujar las barras."""
    return [
        {"codigo": c, "barras": c.zfill(13), "nombre": d["nombre"], "precio": d["precio"]}
        for c, d in CATALOGO.items()
    ]


@app.route("/privacidad")
def privacidad():
    return render_template("privacidad.html")


@app.route("/catalogo")
def catalogo():
    """Códigos de barras para probar el escáner sin productos físicos. Solo en la demo."""
    if not MODO_PRACTICA:
        return redirect(url_for("inicio"))
    return render_template("catalogo.html", productos=catalogo_demo())


@app.route("/carrito/nuevo", methods=["POST"])
def carrito_nuevo():
    num_ref = crear_carrito(mi_cliente())
    session["mis_carritos"] = session.get("mis_carritos", [])[-9:] + [num_ref]
    session.permanent = True
    return datos_publicos(num_ref), 201


@app.route("/carrito/<num_ref>")
def ver_carrito(num_ref):
    if not es_mio(num_ref):
        return redirect(url_for("inicio"))
    return render_template(
        "carrito.html", num_ref=num_ref, carrito=carritos[num_ref], practica=MODO_PRACTICA,
        vencido=qr_vencido(carritos[num_ref]),
        catalogo=catalogo_demo() if MODO_PRACTICA else [],
        monto_maximo=MONTO_MAXIMO,
    )


METODOS = {
    "qr": "CoDi (QR de autocobro)",
    "enlace": "CoDi (enlace de pago)",
    "practica": "Pago de práctica (sin dinero)",
    "verificado": "Verificado por la tienda",
}
CDMX = timezone(timedelta(hours=-6))  # la Ciudad de México ya no cambia de horario


@app.route("/ticket/<num_ref>")
def ticket(num_ref):
    """Ticket digital. Solo el dueño del carrito, y solo si ya se pagó."""
    if not es_mio(num_ref):
        return redirect(url_for("inicio"))
    carrito = carritos[num_ref]
    if carrito["estado"] != "pagado":
        return redirect(url_for("ver_carrito", num_ref=num_ref))
    cuando = carrito.get("pagado_en")
    fecha = (
        datetime.fromtimestamp(cuando, CDMX).strftime("%d/%m/%Y %H:%M") if cuando else "-"
    )
    return render_template(
        "ticket.html",
        num_ref=num_ref,
        carrito=carrito,
        lineas=lineas(carrito),
        fecha=fecha,
        metodo=METODOS.get(carrito.get("pagado_con"), "Pagado"),
    )


@app.route("/carrito/<num_ref>/datos")
def carrito_datos(num_ref):
    # El simulador corre en la compu y solo necesita leer el total
    local = request.host.split(":")[0] in ("localhost", "127.0.0.1")
    if num_ref not in carritos or not (local or es_mio(num_ref)):
        return {"error": "Carrito no encontrado"}, 404
    # Respaldo por si el aviso se atrasa o no llega
    carrito = carritos[num_ref]
    hace = time.time() - carrito.get("ultima_consulta", 0)
    if carrito["estado"] in EN_ESPERA:
        if carrito.get("metodo") == "qr":
            if hace >= CADA_CUANTO_QR:
                intentar_revisar_qr(num_ref)
        elif hace >= CADA_CUANTO:
            intentar_revisar(num_ref)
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
    with candado:
        cambiado = cambiar_cantidad(carrito, codigo, 1 if accion == "agregar" else -1)
    if not cambiado:
        return {"error": "Producto no registrado"}, 404
    return {**datos_publicos(num_ref), "agregado": CATALOGO[codigo]["nombre"]}


@app.route("/carrito/<num_ref>/pagar", methods=["POST"])
def carrito_pagar(num_ref):
    if not es_mio(num_ref):
        return {"error": "Carrito no encontrado"}, 404
    carrito = carritos[num_ref]
    with candado:
        if carrito["estado"] != "abierto" or not carrito["productos"]:
            return {"error": "Este carrito no se puede pagar"}, 409
        if carrito["total"] > MONTO_MAXIMO:
            return {"error": f"En pruebas el máximo es ${MONTO_MAXIMO:.2f}"}, 400
        # A partir de aquí no se edita (y un doble toque ya no pasa)
        carrito["estado"] = "esperando_pago"
        carrito["metodo"] = "enlace"

    try:
        if carrito.get("enlace_id"):
            # Un solo enlace por carrito: se actualiza el monto del mismo
            actualizar_enlace(carrito["enlace_id"], carrito["total"])
        else:
            enlace_id, enlace_url = crear_enlace(num_ref, carrito["total"], BASE_URL)
            with candado:
                carrito["enlace_id"], carrito["enlace_url"] = enlace_id, enlace_url
    except ErrorPey as e:
        print("No se pudo preparar el enlace:", e)
        with candado:
            if carrito["estado"] == "esperando_pago":
                carrito["estado"] = "abierto"
        if e.status == 409:  # el enlace ya no está pending
            intentar_revisar(num_ref)
        return {"error": "No se pudo iniciar el pago. Intenta otra vez."}, 502

    with candado:
        carrito["cobrado"] = dict(carrito["productos"])
    return {**datos_publicos(num_ref), "url_pago": carrito["enlace_url"]}


@app.route("/carrito/<num_ref>/pagar-qr", methods=["POST"])
def carrito_pagar_qr(num_ref):
    if not es_mio(num_ref):
        return {"error": "Carrito no encontrado"}, 404
    carrito = carritos[num_ref]
    with candado:
        if carrito["estado"] != "abierto" or not carrito["productos"]:
            return {"error": "Este carrito no se puede pagar"}, 409
        if carrito["total"] > MONTO_MAXIMO:
            return {"error": f"En pruebas el máximo es ${MONTO_MAXIMO:.2f}"}, 400
        carrito["estado"] = "esperando_pago"
        carrito["metodo"] = "qr"
        carrito["cobrado"] = dict(carrito["productos"])

    qr = carrito.get("qr")
    # Se reutiliza el QR si no ha vencido y el total es el mismo
    if not (qr and qr["total"] == carrito["total"] and time.time() < qr["vence"]):
        try:
            qr_id, texto = crear_qr(num_ref, carrito["total"], QR_DURACION)
        except ErrorPey as e:
            print("No se pudo crear el QR:", e)
            with candado:
                if carrito["estado"] == "esperando_pago":
                    carrito["estado"] = "abierto"
            return {"error": "No se pudo crear el QR. Intenta otra vez."}, 502
        print(f"QR del carrito {num_ref}: id {qr_id}")
        with candado:
            carrito.setdefault("qr_ids", []).append(qr_id)
            carrito["qr"] = {
                "id": qr_id,
                "texto": texto,
                "total": carrito["total"],
                "vence": time.time() + QR_DURACION,
            }
    return datos_publicos(num_ref)


@app.route("/carrito/<num_ref>/qr-nuevo", methods=["POST"])
def carrito_qr_nuevo(num_ref):
    """Reemplaza un QR de caja vencido, con los mismos productos y total."""
    if not es_mio(num_ref):
        return {"error": "Carrito no encontrado"}, 404
    carrito = carritos[num_ref]
    if not qr_vencido(carrito):
        return {"error": "Todavía no se puede generar otro QR"}, 409
    # Antes de cobrar otra vez, se revisa si el QR viejo ya se pagó
    if not intentar_revisar_qr(num_ref):
        return {"error": "No pudimos revisar si ya pagaste. Intenta otra vez en unos segundos."}, 503
    if carrito["estado"] != "esperando_pago":
        return {**datos_publicos(num_ref), "ya_pagado": True}
    with candado:
        if not qr_vencido(carrito):
            return {"error": "Todavía no se puede generar otro QR"}, 409
        anterior = carrito["qr"]
        # Mientras se crea, se aparta el vencido: un doble toque ya no pasa
        carrito["qr"] = None
    try:
        qr_id, texto = crear_qr(num_ref, carrito["total"], QR_DURACION)
    except ErrorPey as e:
        print("No se pudo crear el QR:", e)
        with candado:
            carrito["qr"] = anterior
        return {"error": "No se pudo crear el QR. Intenta otra vez."}, 502
    print(f"QR nuevo del carrito {num_ref}: id {qr_id}")
    with candado:
        carrito.setdefault("qr_ids", []).append(qr_id)
        carrito["qr"] = {
            "id": qr_id,
            "texto": texto,
            "total": carrito["total"],
            "vence": time.time() + QR_DURACION,
        }
    return datos_publicos(num_ref)


@app.route("/carrito/<num_ref>/pago-practica", methods=["POST"])
def carrito_pago_practica(num_ref):
    """Marca el carrito como pagado SIN dinero. Solo existe con MODO_PRACTICA=1."""
    if not MODO_PRACTICA or not es_mio(num_ref):
        return {"error": "No disponible"}, 404
    carrito = carritos[num_ref]
    with candado:
        if carrito["estado"] != "abierto" or not carrito["productos"]:
            return {"error": "Este carrito no se puede pagar"}, 409
        carrito["metodo"] = "practica"
        marcar_pagado(carrito, "practica")
    return datos_publicos(num_ref)


@app.route("/pago/exito/<num_ref>")
def pago_exito(num_ref):
    # Llegar aquí NO prueba el pago: se le pregunta a pey
    if not es_mio(num_ref):
        return redirect(url_for("inicio"))
    intentar_revisar(num_ref)
    return redirect(url_for("ver_carrito", num_ref=num_ref))


@app.route("/pago/cancelado/<num_ref>")
def pago_cancelado(num_ref):
    if not es_mio(num_ref):
        return redirect(url_for("inicio"))
    carrito = carritos[num_ref]
    # Solo se reabre si pey confirma que el enlace sigue sin pagarse
    if carrito["estado"] == "esperando_pago" and intentar_revisar(num_ref):
        with candado:
            if carrito["estado"] == "esperando_pago":
                carrito["estado"] = "abierto"
    return redirect(url_for("ver_carrito", num_ref=num_ref))


def aviso_enlace(datos):
    num_ref = str(datos.get("clientReferenceId", ""))
    carrito = carritos.get(num_ref)
    if carrito is None:
        return "carrito desconocido", 200
    if carrito.get("enlace_id") != datos.get("paymentLinkId"):
        return "enlace desconocido", 200
    # El aviso solo despierta la consulta: el status que manda no se usa
    if not intentar_revisar(num_ref):
        return "no se pudo confirmar", 503
    return f"carrito {carrito['estado']}", 200


def aviso_qr(datos):
    transaccion = datos["transactionId"]
    carrito = carritos.get(str(datos["numRef"]))
    if carrito is None:
        return "carrito desconocido", 200
    # Solo montos e ids, nunca el metadata (trae datos bancarios)
    print(f"pago QR del carrito {datos['numRef']}: monto {datos['amount']}, "
          f"codiQrId {datos.get('codiQrId')}")

    with candado:
        # Dentro del candado: dos avisos iguales no pasan a la vez
        if transaccion in procesados:
            return "duplicado", 200
        # Se anota siempre: un reintento no debe deshacer lo que resolvió el guardia
        procesados[transaccion] = True

        if carrito["estado"] == "anulado":
            carrito["pago_tras_anular"] = True
            return "carrito anulado", 200

        # La consulta a pey ya confirmó este pago antes de que llegara el aviso
        if (carrito["estado"] == "pagado" and carrito.get("pagado_por_consulta")
                and not carrito.get("aviso_tras_consulta")):
            carrito["aviso_tras_consulta"] = True
            return "ya confirmado por consulta", 200

        # Un pago nuevo para un carrito que ya no espera pago se revisa
        if carrito["estado"] != "esperando_pago":
            carrito["estado"] = "en_revision"
            return "pago repetido", 200

        return aplicar_pago_qr(carrito, datos["amount"]), 200


def aplicar_pago_qr(carrito, monto):
    """Regla única para un pago de QR (llamar dentro del candado, con el carrito esperando pago)."""
    if monto is None or round(monto, 2) != round(carrito["total"], 2):
        carrito["estado"] = "en_revision"
        return "monto distinto"
    # Mismos productos que cuando se tocó Pagar (pan y agua cuestan igual)
    if carrito["productos"] != carrito.get("cobrado"):
        carrito["estado"] = "en_revision"
        return "productos distintos"
    marcar_pagado(carrito, "qr")
    return "ok"


@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        verificador.verify(request.get_data(), dict(request.headers))
    except Exception:
        return "firma invalida", 401
    print("firma valida")
    datos = request.get_json()
    if datos.get("type") == "payment_link.status_updated":
        return aviso_enlace(datos)
    if datos.get("type") != "codi.qr.payment_received":
        return "ignorado", 200
    return aviso_qr(datos)


@app.route("/qr-salida/<num_ref>")
def qr_salida(num_ref):
    carrito = carritos.get(num_ref)
    if carrito is None:
        return "carrito desconocido", 404
    if not (es_mio(num_ref) or session.get("es_guardia")):
        return "sin acceso", 403
    if carrito["estado"] != "pagado" or not carrito.get("token_salida"):
        return "carrito no pagado", 403
    if carrito.get("qr_usado_en"):
        return "QR ya usado", 410
    # El QR lleva un código secreto de un solo uso, no el número del carrito
    imagen = qrcode.make(f"{BASE_URL}/salida/{carrito['token_salida']}")
    buffer = io.BytesIO()
    imagen.save(buffer, format="PNG")
    buffer.seek(0)
    respuesta = send_file(buffer, mimetype="image/png")
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta

PAGINA_BLOQUEADA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Acceso restringido</title></head>
<body style="font-family:Arial,sans-serif;text-align:center;padding:40px">
<h1>Acceso solo para el personal de la tienda</h1>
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
        session["guardia_hasta"] = time.time() + GUARDIA_DURACION
        session.permanent = True
        return redirect(url_for("guardia_inicio"))
    return "Token incorrecto", 401

@app.route("/guardia")
@solo_guardia
def guardia_inicio():
    return render_template("guardia_inicio.html")


# ---------- Catálogo de la tienda (carga por CSV) ----------

PLANTILLA_CSV = "codigo,nombre,precio\n7501234567890,Galletas de avena,18.50\n7509876543210,Refresco 600 ml,17.00\n"


@app.route("/guardia/catalogo")
@solo_guardia
def catalogo_tienda():
    return render_template(
        "guardia_catalogo.html",
        total=len(CATALOGO),
        ejemplo=tienda.usa_ejemplo,
        monto_maximo=MONTO_MAXIMO,
        sobre_maximo=sum(1 for d in CATALOGO.values() if d["precio"] > MONTO_MAXIMO),
        errores=session.pop("errores_catalogo", None),
        aviso=session.pop("aviso_catalogo", None),
    )


@app.route("/guardia/catalogo/plantilla.csv")
@solo_guardia
def catalogo_plantilla():
    return PLANTILLA_CSV, 200, {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": "attachment; filename=catalogo_plantilla.csv",
    }


@app.route("/guardia/catalogo/subir", methods=["POST"])
@solo_guardia
def catalogo_subir():
    archivo = request.files.get("archivo")
    if archivo is None or not archivo.filename:
        session["errores_catalogo"] = ["Elige un archivo CSV."]
        return redirect(url_for("catalogo_tienda"))
    # Se lee un byte de más para detectar archivos demasiado grandes sin cargarlos completos
    contenido = archivo.stream.read(tienda.MAX_BYTES + 1)
    productos, errores = tienda.leer_csv(contenido)
    if errores:
        session["errores_catalogo"] = errores  # es todo o nada: no se guarda nada
        return redirect(url_for("catalogo_tienda"))
    tienda.guardar_catalogo(productos)
    with candado:
        for carrito in carritos.values():
            if carrito["estado"] == "abierto":
                actualizar_abierto(carrito)
    session["aviso_catalogo"] = f"Catálogo guardado: {len(productos)} productos."
    return redirect(url_for("catalogo_tienda"))


@app.route("/guardia/catalogo/restaurar", methods=["POST"])
@solo_guardia
def catalogo_restaurar():
    tienda.restaurar_ejemplo()
    with candado:
        for carrito in carritos.values():
            if carrito["estado"] == "abierto":
                actualizar_abierto(carrito)
    session["aviso_catalogo"] = "Se restauraron los productos de ejemplo."
    return redirect(url_for("catalogo_tienda"))


@app.route("/cobro")
@solo_guardia
def cobro_buscar():
    num_ref = request.args.get("num", "").strip()
    if num_ref.isdigit():
        return redirect(url_for("cobro", num_ref=num_ref))
    return redirect(url_for("guardia_inicio"))


@app.route("/cobro/<num_ref>")
@solo_guardia
def cobro(num_ref):
    """Pantalla aparte (compu o caja) que muestra el QR de cobro."""
    carrito = carritos.get(num_ref)
    if carrito is None:
        return render_template("cobro.html", num_ref=num_ref, carrito=None), 404
    imagen = None
    qr = carrito.get("qr")
    vigente = (
        carrito["estado"] == "esperando_pago"
        and carrito.get("metodo") == "qr"
        and qr is not None
        and qr["total"] == carrito["total"]
        and time.time() < qr["vence"]
    )
    if vigente:
        buffer = io.BytesIO()
        qrcode.make(qr["texto"]).save(buffer, format="PNG")
        imagen = base64.b64encode(buffer.getvalue()).decode()
    return render_template("cobro.html", num_ref=num_ref, carrito=carrito, imagen=imagen)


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
    "confirmando_pago": {
        "color": "#e0b000",
        "titulo": "REVISAR",
        "mensaje": "El pago se está confirmando.",
    },
    "abierto": {
        "color": "#e0b000",
        "titulo": "REVISAR",
        "mensaje": "Este carrito todavía no se paga.",
    },
    "en_revision": {
        "color": "#d83a3a",
        "titulo": "REVISAR",
        "mensaje": "Problema con el pago. Confirma en pey o en el banco si llegó el dinero.",
    },
    "anulado": {
        "color": "#d83a3a",
        "titulo": "ANULADO",
        "mensaje": "Compra anulada. Si llegó dinero, hay que devolverlo.",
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
  <p><a href="/guardia" style="color:white;font-size:1.3rem">Escanear otro QR</a></p>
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


def html_botones_pago(num_ref, ya_salio):
    # Salidas de un carrito en revisión; se pide confirmar por si es un toque sin querer
    destino = url_for("resolver", num_ref=num_ref)
    anular = "" if ya_salio else """
    <button type="submit" name="accion" value="anular"
      onclick="return confirm('¿Anular la compra? No se puede deshacer.')">Anular compra</button>"""
    nota = "<p>El cliente ya salió con este carrito.</p>" if ya_salio else ""
    return f"""{nota}
  <form method="post" action="{destino}">
    <button type="submit" name="accion" value="verificado"
      onclick="return confirm('¿Ya comprobaste que llegó el dinero completo?')">Pago verificado</button>{anular}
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

    # Si sigue esperando el pago, se le pregunta a pey: quizá el cliente ya cerró su página
    if carrito["estado"] in EN_ESPERA:
        if carrito.get("metodo") == "qr":
            intentar_revisar_qr(num_ref)
        else:
            intentar_revisar(num_ref)

    estado = carrito.get("estado", "")
    datos = dict(SEMAFORO.get(estado, SEMAFORO["en_revision"]))  # copia, para no alterar el original

    extra = ""
    if estado == "en_revision":
        extra = html_botones_pago(num_ref, bool(carrito.get("qr_usado_en")))
    elif estado == "anulado" and carrito.get("pago_tras_anular"):
        datos["mensaje"] = "Llegó un pago después de anular. Hay que devolverlo."
    elif estado == "pagado":
        ya_marcado = carrito.get("resultado_guardia")
        if ya_marcado == "hubo_problema":
            # El problema marcado por el guardia manda sobre el estado del pago
            datos["color"] = "#c25e00"
            datos["titulo"] = "PROBLEMA"
            datos["mensaje"] = "El guardia registró un problema en este carrito."
        elif ya_marcado:
            extra = f'<p class="ref">Ya marcado: {TEXTO_RESULTADO[ya_marcado]}</p>'
        elif carrito.get("revisar", True):
            # Pagado, pero a esta compra le toca revisión
            datos["color"] = "#1f6fd1"
            datos["titulo"] = "REVISAR"
            datos["mensaje"] = "Pagado. Comparar el carrito con lo que lleva."
            extra = html_botones(num_ref)
        # Pagado y sin revisión: se queda en VERDE, sin botones

    # Si hay botones, el guardia necesita ver qué debe llevar el cliente
    filas = "".join(
        f"<p>{p['cantidad']} x {escape(p['nombre'])}</p>" for p in lineas(carrito)
    )
    if "<form" in extra:
        extra = filas + extra
    elif filas:
        # Sin revisión la lista va plegada: el guardia la abre si su criterio lo pide
        extra += (
            '<details style="margin-top:20px"><summary style="font-size:1.3rem;'
            'text-decoration:underline;cursor:pointer">Ver productos</summary>'
            f"{filas}</details>"
        )

    if carrito.get("pagado_con") == "practica":
        # El guardia siempre sabe que aquí no hubo dinero
        datos["mensaje"] += " (Pago de práctica, sin dinero)"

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

    # La revisión de productos es solo para carritos pagados
    if carrito.get("estado") != "pagado":
        return "Este carrito todavía no se puede marcar", 403

    # Un carrito pagado que no salió a revisión no se marca
    if not carrito.get("revisar", True):
        return "A este carrito no le toca revisión", 403

    # Si ya se marcó, no se vuelve a marcar (evita doble clic o reenvío)
    if carrito.get("resultado_guardia"):
        return redirect(url_for("guardia", num_ref=num_ref))

    resultado = request.form.get("resultado")
    if resultado not in TEXTO_RESULTADO:
        return "Resultado inválido", 400

    registrar_resultado(carrito["cliente_id"], num_ref, resultado)
    with candado:
        carrito["resultado_guardia"] = resultado
    return redirect(url_for("guardia", num_ref=num_ref))


@app.route("/guardia/<num_ref>/resolver", methods=["POST"])
@solo_guardia
def resolver(num_ref):
    """El guardia decide qué pasa con un carrito en revisión. No toca el score."""
    carrito = carritos.get(num_ref)
    if carrito is None:
        return "Carrito no encontrado", 404
    accion = request.form.get("accion")
    if accion not in ("verificado", "anular"):
        return "Acción inválida", 400

    with candado:
        # Si ya se resolvió (doble toque o reenvío), solo se muestra cómo quedó
        if carrito["estado"] == "en_revision":
            if accion == "verificado":
                carrito["verificado_por_guardia"] = True
                if carrito.get("token_salida"):
                    # Ya había estado pagado: conserva su QR (usado o no)
                    carrito["estado"] = "pagado"
                else:
                    marcar_pagado(carrito, "verificado")
            elif carrito.get("qr_usado_en"):
                return "El cliente ya salió: no se puede anular", 409
            else:
                carrito["estado"] = "anulado"
    return redirect(url_for("guardia", num_ref=num_ref))


def carrito_por_token(token):
    """Busca el carrito dueño de un código de salida. Devuelve (num_ref, carrito)."""
    for num_ref, carrito in carritos.items():
        guardado = carrito.get("token_salida")
        if guardado and hmac.compare_digest(guardado.encode(), token.encode()):
            return num_ref, carrito
    return None, None


@app.route("/salida/<token>")
@solo_guardia
def salida(token):
    """Aquí llega el guardia al escanear el QR de salida. Solo funciona una vez."""
    num_ref, carrito = carrito_por_token(token)
    if carrito is None:
        html = PAGINA_GUARDIA.format(
            color="#d83a3a",
            titulo="NO VÁLIDO",
            mensaje="Este QR no corresponde a ningún carrito.",
            num_ref="-",
            total=0,
            extra="",
        )
        return html, 404

    usado = None
    with candado:  # dos escaneos a la vez: solo el primero gasta el QR
        if carrito.get("qr_usado_en"):
            usado = carrito["qr_usado_en"]
        elif carrito["estado"] == "pagado":
            carrito["qr_usado_en"] = time.time()

    if usado is None:
        # Primer escaneo (o carrito en revisión, que no gasta el QR): al semáforo
        return redirect(url_for("guardia", num_ref=num_ref))

    hora = datetime.fromtimestamp(usado, CDMX).strftime("%H:%M:%S")
    html = PAGINA_GUARDIA.format(
        color="#d83a3a",
        titulo="YA USADO",
        mensaje=f"Este QR ya se escaneó a las {hora}.",
        num_ref=escape(num_ref),
        total=float(carrito.get("total", 0)),
        extra=f'<p><a href="{url_for("guardia", num_ref=num_ref)}" '
              f'style="color:white;font-size:1.1rem">Ver el carrito</a></p>',
    )
    return html, 410
