"""λ ingesta: recibe eventos confirmados y heartbeats del nodo Fog.

Rutas (API Gateway HTTP API, payload v2):
    POST /eventos    -> guarda el evento (idempotente por evento_id) y avisa por SNS
    POST /heartbeat  -> actualiza el último latido del nodo Fog y el estado del
                        detector (detector_activo), que revisa la λ vigía

Variables de entorno:
    TABLA_EVENTOS   tabla DynamoDB de eventos (clave: evento_id)
    TABLA_NODOS     tabla DynamoDB de nodos Fog (clave: nodo)
    SNS_TOPIC_ARN   tópico SNS de alertas por correo
    API_KEY         (opcional) si existe, se exige en el header x-api-key
    TZ_OFFSET_HORAS (opcional) zona horaria para "dia" y correos; -5 = Perú
    ALERTAS_EVENTOS (opcional) "false" = guarda eventos sin enviar correo; por
                    defecto "true"
    NODOS_SIN_ALERTA (opcional) nodos separados por coma cuyos eventos se guardan
                    sin correo (pruebas de carga); por defecto "k6"
"""

import base64
import hmac
import json
import logging
import os
import time
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from functools import cache

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MAX_ID = 128


# ---------------------------------------------------------------- clientes AWS
@cache
def _dynamodb():
    return boto3.resource("dynamodb")


@cache
def _sns():
    return boto3.client("sns")


def _tabla_eventos():
    return _dynamodb().Table(os.environ["TABLA_EVENTOS"])


def _tabla_nodos():
    return _dynamodb().Table(os.environ["TABLA_NODOS"])


def _zona():
    return timezone(timedelta(hours=float(os.environ.get("TZ_OFFSET_HORAS", "-5"))))


# ------------------------------------------------------------------ utilidades
class ErrorValidacion(Exception):
    pass


def _respuesta(status, cuerpo):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(cuerpo, ensure_ascii=False),
    }


def _api_key_valida(event):
    esperada = os.environ.get("API_KEY")
    if not esperada:
        return True
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    recibida = headers.get("x-api-key", "")
    return hmac.compare_digest(recibida.encode(), esperada.encode())


def _leer_json(event):
    cuerpo = event.get("body") or ""
    if event.get("isBase64Encoded"):
        cuerpo = base64.b64decode(cuerpo).decode("utf-8")
    try:
        datos = json.loads(cuerpo)
    except (json.JSONDecodeError, TypeError) as e:
        raise ErrorValidacion("el cuerpo no es JSON válido") from e
    if not isinstance(datos, dict):
        raise ErrorValidacion("el cuerpo debe ser un objeto JSON")
    return datos


def parsear_fecha(texto):
    """Convierte ISO 8601 (con 'Z' o con offset) a datetime con zona."""
    if not isinstance(texto, str):
        raise ErrorValidacion("'inicio' debe ser texto ISO 8601")
    try:
        fecha = datetime.fromisoformat(texto)
    except ValueError as e:
        raise ErrorValidacion("'inicio' no es una fecha ISO 8601 válida") from e
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=UTC)
    return fecha


def _texto(datos, campo):
    valor = datos.get(campo)
    if not isinstance(valor, str) or not valor.strip() or len(valor) > MAX_ID:
        raise ErrorValidacion(f"'{campo}' debe ser texto no vacío (máx. {MAX_ID})")
    return valor.strip()


def _numero(datos, campo, obligatorio=True):
    valor = datos.get(campo)
    if valor is None and not obligatorio:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor < 0:
        raise ErrorValidacion(f"'{campo}' debe ser un número >= 0")
    return Decimal(str(valor))


def validar_evento(datos):
    """Valida el JSON del nodo Fog y devuelve el ítem listo para DynamoDB."""
    celulares = datos.get("celulares")
    if (
        not isinstance(celulares, list)
        or not celulares
        or not all(isinstance(c, str) and c for c in celulares)
    ):
        raise ErrorValidacion("'celulares' debe ser una lista de textos no vacía")

    inicio = parsear_fecha(datos.get("inicio"))
    item = {
        "evento_id": _texto(datos, "evento_id"),
        "nodo": _texto(datos, "nodo"),
        "inicio": inicio.astimezone(UTC).isoformat(timespec="milliseconds")
        .replace("+00:00", "Z"),
        "dia": inicio.astimezone(_zona()).date().isoformat(),
        "celulares": sorted(set(celulares)),
        "pga_max": _numero(datos, "pga_max"),
        "r_max": _numero(datos, "r_max"),
    }
    duracion = _numero(datos, "duracion_s", obligatorio=False)
    if duracion is not None:
        item["duracion_s"] = duracion
    interrumpido = datos.get("interrumpido")
    if interrumpido is not None:
        if not isinstance(interrumpido, bool):
            raise ErrorValidacion("'interrumpido' debe ser true o false")
        item["interrumpido"] = interrumpido
    return item


# --------------------------------------------------------------------- eventos
def _mensaje_alerta(item, recibido):
    hora_local = parsear_fecha(item["inicio"]).astimezone(_zona())
    lineas = [
        f"Vibración confirmada en {item['nodo']} ({', '.join(item['celulares'])})",
        f"Aceleración máxima (PGA): {item['pga_max']} m/s²",
        f"STA/LTA máximo: {item['r_max']}",
        f"Hora del evento: {hora_local:%Y-%m-%d %H:%M:%S}",
        f"ID: {item['evento_id']}",
    ]
    retraso = (recibido - parsear_fecha(item["inicio"])).total_seconds()
    if retraso > 60:
        lineas.append(
            f"Nota: recibido {retraso / 60:.1f} min después del evento "
            "(el nodo Fog estuvo sin conexión)."
        )
    return "\n".join(lineas)


def debe_alertar(nodo):
    """False para pruebas de carga: el evento se guarda, pero sin correo."""
    if os.environ.get("ALERTAS_EVENTOS", "true").strip().lower() == "false":
        return False
    silenciados = os.environ.get("NODOS_SIN_ALERTA", "k6")
    return nodo not in {n.strip() for n in silenciados.split(",") if n.strip()}


def _notificar_evento(item, recibido):
    """Publica en SNS y marca el evento como notificado."""
    _sns().publish(
        TopicArn=os.environ["SNS_TOPIC_ARN"],
        Subject=f"SismoFog: vibracion confirmada en {item['nodo']}"[:100],
        Message=_mensaje_alerta(item, recibido),
    )
    _tabla_eventos().update_item(
        Key={"evento_id": item["evento_id"]},
        UpdateExpression="SET notificado = :t",
        ExpressionAttributeValues={":t": True},
    )


def guardar_evento(datos):
    item = validar_evento(datos)
    recibido = datetime.now(UTC)
    item["recibido"] = recibido.isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )
    item["notificado"] = False
    tabla = _tabla_eventos()

    try:
        tabla.put_item(Item=item, ConditionExpression="attribute_not_exists(evento_id)")
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        # Reintento del uploader o evento finalizado: no se duplica.
        existente = tabla.get_item(Key={"evento_id": item["evento_id"]})["Item"]
        if "duracion_s" in item and "duracion_s" not in existente:
            tabla.update_item(
                Key={"evento_id": item["evento_id"]},
                UpdateExpression="SET duracion_s = :d, interrumpido = :i",
                ExpressionAttributeValues={
                    ":d": item["duracion_s"],
                    ":i": item.get("interrumpido", False),
                },
            )
        if not existente.get("notificado") and debe_alertar(existente["nodo"]):
            _notificar_evento(existente, recibido)
        logger.info(json.dumps({"accion": "duplicado", "evento_id": item["evento_id"]}))
        return _respuesta(201, {"evento_id": item["evento_id"], "duplicado": True})

    alertado = debe_alertar(item["nodo"])
    if alertado:
        _notificar_evento(item, recibido)
    logger.info(
        json.dumps(
            {
                "accion": "evento_guardado",
                "evento_id": item["evento_id"],
                "nodo": item["nodo"],
                "correo": alertado,
                "retraso_s": round((recibido - parsear_fecha(item["inicio"]))
                                   .total_seconds(), 3),
            }
        )
    )
    return _respuesta(201, {"evento_id": item["evento_id"], "duplicado": False})


# ------------------------------------------------------------------- heartbeat
def registrar_heartbeat(datos):
    nodo = _texto(datos, "nodo")
    ahora = datetime.now(UTC)
    valores = {
        ":e": int(time.time()),
        ":h": ahora.isoformat(timespec="seconds").replace("+00:00", "Z"),
        ":a": "activo",
    }
    expresion = "SET ultimo_heartbeat_epoch = :e, ultimo_heartbeat = :h, estado = :a"
    pendientes = datos.get("pendientes")
    if pendientes is not None:
        if isinstance(pendientes, bool) or not isinstance(pendientes, int) or (
            pendientes < 0
        ):
            raise ErrorValidacion("'pendientes' debe ser un entero >= 0")
        expresion += ", pendientes = :p"
        valores[":p"] = pendientes
    detector_activo = datos.get("detector_activo")
    if detector_activo is not None:
        if not isinstance(detector_activo, bool):
            raise ErrorValidacion("'detector_activo' debe ser true o false")
        # La λ vigía compara este valor con estado_detector y avisa por SNS.
        expresion += ", detector_activo = :d"
        valores[":d"] = detector_activo

    anterior = _tabla_nodos().update_item(
        Key={"nodo": nodo},
        UpdateExpression=expresion,
        ExpressionAttributeValues=valores,
        ReturnValues="ALL_OLD",
    ).get("Attributes", {})

    if anterior.get("estado") == "caido":
        _sns().publish(
            TopicArn=os.environ["SNS_TOPIC_ARN"],
            Subject=f"SismoFog: nodo {nodo} reconectado"[:100],
            Message=(
                f"El nodo {nodo} volvió a enviar heartbeat a las "
                f"{ahora.astimezone(_zona()):%Y-%m-%d %H:%M:%S}."
            ),
        )
        logger.info(json.dumps({"accion": "nodo_reconectado", "nodo": nodo}))

    return _respuesta(200, {"nodo": nodo, "estado": "activo"})


# --------------------------------------------------------------------- handler
RUTAS = {
    "POST /eventos": guardar_evento,
    "POST /heartbeat": registrar_heartbeat,
}


def handler(event, context):
    ruta = event.get("routeKey")
    if ruta not in RUTAS:
        metodo = event.get("requestContext", {}).get("http", {}).get("method", "")
        ruta = f"{metodo} {event.get('rawPath', '')}"
    accion = RUTAS.get(ruta)
    if accion is None:
        return _respuesta(404, {"error": f"ruta no soportada: {ruta}"})
    if not _api_key_valida(event):
        return _respuesta(401, {"error": "API key inválida o ausente"})
    try:
        return accion(_leer_json(event))
    except ErrorValidacion as e:
        return _respuesta(400, {"error": str(e)})
