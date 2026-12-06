"""λ vigía: revisa la salud de cada nodo Fog y avisa por SNS.

Disparador: EventBridge Scheduler, cada 2 minutos.

Detecta dos fallas distintas:
    1. Nodo caído: no llega heartbeat hace más de MINUTOS_SIN_HEARTBEAT
       (se cayó la laptop, el sincronizador o internet).
    2. Detector caído: el heartbeat sí llega, pero informa detector_activo=false
       (solo se detuvo el contenedor del detector). También avisa cuando se recupera.
Cada aviso se envía una sola vez por cambio de estado.

Variables de entorno:
    TABLA_NODOS           tabla DynamoDB de nodos Fog (clave: nodo)
    SNS_TOPIC_ARN         tópico SNS de alertas por correo
    MINUTOS_SIN_HEARTBEAT (opcional) umbral para marcar caído; por defecto 3
    TZ_OFFSET_HORAS       (opcional) -5 = Perú
"""

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from functools import cache

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)


@cache
def _dynamodb():
    return boto3.resource("dynamodb")


@cache
def _sns():
    return boto3.client("sns")


def _zona():
    return timezone(timedelta(hours=float(os.environ.get("TZ_OFFSET_HORAS", "-5"))))


def _todos_los_nodos(tabla):
    nodos, args = [], {}
    while True:
        pagina = tabla.scan(**args)
        nodos.extend(pagina.get("Items", []))
        if "LastEvaluatedKey" not in pagina:
            return nodos
        args["ExclusiveStartKey"] = pagina["LastEvaluatedKey"]


def _actualizar_si(tabla, nodo, expresion, condicion, valores):
    """Update condicional. Devuelve False si otra ejecución ya hizo el cambio."""
    try:
        tabla.update_item(
            Key={"nodo": nodo},
            UpdateExpression=expresion,
            ConditionExpression=condicion,
            ExpressionAttributeValues=valores,
        )
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def _avisar(asunto, mensaje):
    _sns().publish(
        TopicArn=os.environ["SNS_TOPIC_ARN"], Subject=asunto[:100], Message=mensaje
    )


def _revisar_nodo(tabla, item, ahora, umbral_s):
    """Devuelve True si el nodo se acaba de marcar como caído."""
    nodo = item["nodo"]
    ultimo = int(item.get("ultimo_heartbeat_epoch", 0))
    silencio = ahora - ultimo
    if silencio <= umbral_s:
        return False
    if not _actualizar_si(
        tabla, nodo, "SET estado = :c", "estado <> :c", {":c": "caido"}
    ):
        return False

    hora_ultimo = datetime.fromtimestamp(ultimo, _zona())
    _avisar(
        f"SismoFog: nodo {nodo} sin conexion",
        f"El nodo {nodo} no envía heartbeat desde las "
        f"{hora_ultimo:%Y-%m-%d %H:%M:%S} ({silencio // 60} min).\n"
        "Revisa la laptop, el sincronizador o la conexión a internet. "
        "Los eventos se siguen guardando en su cola local y se subirán al reconectar.",
    )
    logger.info(json.dumps({"accion": "nodo_caido", "nodo": nodo, "silencio_s": silencio}))
    return True


def _revisar_detector(tabla, item):
    """Avisa si el detector cambió de estado. Devuelve 'caido', 'recuperado' o None."""
    nodo = item["nodo"]
    activo = item.get("detector_activo")
    estado = item.get("estado_detector", "activo")

    if activo is False and estado != "caido":
        cambiado = _actualizar_si(
            tabla,
            nodo,
            "SET estado_detector = :c",
            "detector_activo = :f AND "
            "(attribute_not_exists(estado_detector) OR estado_detector <> :c)",
            {":c": "caido", ":f": False},
        )
        if not cambiado:
            return None
        _avisar(
            f"SismoFog: detector caido en {nodo}",
            f"El nodo {nodo} sigue conectado, pero informa que su detector no "
            "está funcionando: no se detectarán vibraciones hasta que se recupere.\n"
            "Revisa el contenedor detector (docker compose ps / logs).",
        )
        logger.info(json.dumps({"accion": "detector_caido", "nodo": nodo}))
        return "caido"

    if activo is True and estado == "caido":
        cambiado = _actualizar_si(
            tabla,
            nodo,
            "SET estado_detector = :a",
            "detector_activo = :t AND estado_detector = :c",
            {":a": "activo", ":t": True, ":c": "caido"},
        )
        if not cambiado:
            return None
        _avisar(
            f"SismoFog: detector recuperado en {nodo}",
            f"El detector del nodo {nodo} volvió a funcionar.",
        )
        logger.info(json.dumps({"accion": "detector_recuperado", "nodo": nodo}))
        return "recuperado"

    return None


def handler(event, context):
    tabla = _dynamodb().Table(os.environ["TABLA_NODOS"])
    umbral_s = float(os.environ.get("MINUTOS_SIN_HEARTBEAT", "3")) * 60
    ahora = int(time.time())

    caidos, detectores_caidos, detectores_recuperados = [], [], []
    for item in _todos_los_nodos(tabla):
        if item.get("estado") == "caido":
            continue  # ya se avisó; el próximo heartbeat lo reactiva
        if _revisar_nodo(tabla, item, ahora, umbral_s):
            caidos.append(item["nodo"])
            continue  # sin heartbeat, el estado del detector no es confiable
        cambio = _revisar_detector(tabla, item)
        if cambio == "caido":
            detectores_caidos.append(item["nodo"])
        elif cambio == "recuperado":
            detectores_recuperados.append(item["nodo"])

    return {
        "revisados_en": ahora,
        "nuevos_caidos": caidos,
        "detectores_caidos": detectores_caidos,
        "detectores_recuperados": detectores_recuperados,
    }
