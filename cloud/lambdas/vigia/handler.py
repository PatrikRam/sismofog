"""λ vigía: detecta nodos Fog caídos (sin heartbeat) y avisa por SNS.

Disparador: EventBridge Scheduler, cada 2 minutos.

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


def _marcar_caido(tabla, nodo):
    """Marca el nodo como caído. Devuelve False si otra ejecución ya lo hizo."""
    try:
        tabla.update_item(
            Key={"nodo": nodo},
            UpdateExpression="SET estado = :c",
            ConditionExpression="estado <> :c",
            ExpressionAttributeValues={":c": "caido"},
        )
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def handler(event, context):
    tabla = _dynamodb().Table(os.environ["TABLA_NODOS"])
    umbral_s = float(os.environ.get("MINUTOS_SIN_HEARTBEAT", "3")) * 60
    ahora = int(time.time())

    caidos = []
    for item in _todos_los_nodos(tabla):
        if item.get("estado") == "caido":
            continue
        ultimo = int(item.get("ultimo_heartbeat_epoch", 0))
        silencio = ahora - ultimo
        if silencio <= umbral_s or not _marcar_caido(tabla, item["nodo"]):
            continue

        hora_ultimo = datetime.fromtimestamp(ultimo, _zona())
        _sns().publish(
            TopicArn=os.environ["SNS_TOPIC_ARN"],
            Subject=f"SismoFog: nodo {item['nodo']} sin conexion"[:100],
            Message=(
                f"El nodo {item['nodo']} no envía heartbeat desde las "
                f"{hora_ultimo:%Y-%m-%d %H:%M:%S} ({silencio // 60} min).\n"
                "Revisa la laptop, el contenedor detector o la conexión a internet. "
                "Los eventos se siguen guardando en su cola local y se subirán "
                "al reconectar."
            ),
        )
        caidos.append(item["nodo"])
        logger.info(
            json.dumps({"accion": "nodo_caido", "nodo": item["nodo"],
                        "silencio_s": silencio})
        )

    return {"revisados_en": ahora, "nuevos_caidos": caidos}
