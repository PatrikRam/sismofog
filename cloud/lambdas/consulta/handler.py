"""λ consulta: historial de eventos para un panel web.

Ruta (API Gateway HTTP API, payload v2):
    GET /eventos?dia=AAAA-MM-DD[&nodo=fog-1]   (sin 'dia' = hoy, hora de Perú)

Variables de entorno:
    TABLA_EVENTOS   tabla DynamoDB de eventos
    INDICE_DIA      (opcional) nombre del GSI por día; por defecto "por_dia"
    API_KEY         (opcional) si existe, se exige en el header x-api-key
    TZ_OFFSET_HORAS (opcional) -5 = Perú

Solo necesita permiso de lectura (dynamodb:Query) sobre la tabla y su índice.
"""

import hmac
import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from functools import cache

import boto3
from boto3.dynamodb.conditions import Attr, Key


@cache
def _dynamodb():
    return boto3.resource("dynamodb")


def _zona():
    return timezone(timedelta(hours=float(os.environ.get("TZ_OFFSET_HORAS", "-5"))))


def _json_default(valor):
    if isinstance(valor, Decimal):
        return int(valor) if valor == valor.to_integral_value() else float(valor)
    raise TypeError(f"tipo no serializable: {type(valor).__name__}")


def _respuesta(status, cuerpo):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(cuerpo, ensure_ascii=False, default=_json_default),
    }


def _api_key_valida(event):
    esperada = os.environ.get("API_KEY")
    if not esperada:
        return True
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    recibida = headers.get("x-api-key", "")
    return hmac.compare_digest(recibida.encode(), esperada.encode())


def eventos_del_dia(dia, nodo=None):
    """Devuelve los eventos de un día (AAAA-MM-DD), ordenados por inicio."""
    tabla = _dynamodb().Table(os.environ["TABLA_EVENTOS"])
    args = {
        "IndexName": os.environ.get("INDICE_DIA", "por_dia"),
        "KeyConditionExpression": Key("dia").eq(dia),
    }
    if nodo:
        args["FilterExpression"] = Attr("nodo").eq(nodo)

    eventos = []
    while True:
        pagina = tabla.query(**args)
        eventos.extend(pagina.get("Items", []))
        if "LastEvaluatedKey" not in pagina:
            break
        args["ExclusiveStartKey"] = pagina["LastEvaluatedKey"]
    return sorted(eventos, key=lambda e: e["inicio"])


def handler(event, context):
    if not _api_key_valida(event):
        return _respuesta(401, {"error": "API key inválida o ausente"})

    params = event.get("queryStringParameters") or {}
    dia = params.get("dia") or datetime.now(_zona()).date().isoformat()
    try:
        date.fromisoformat(dia)
    except ValueError:
        return _respuesta(400, {"error": "'dia' debe tener formato AAAA-MM-DD"})

    eventos = eventos_del_dia(dia, params.get("nodo"))
    return _respuesta(200, {"dia": dia, "total": len(eventos), "eventos": eventos})
