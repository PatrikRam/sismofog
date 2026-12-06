"""Fixtures para probar las Lambdas con AWS simulado (moto), sin cuenta real."""

import importlib.util
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

REGION = "us-east-2"
LAMBDAS = Path(__file__).resolve().parent.parent
API_KEY = "clave-de-prueba"


def cargar_lambda(nombre):
    """Importa cloud/lambdas/<nombre>/handler.py con un nombre de módulo único."""
    ruta = LAMBDAS / nombre / "handler.py"
    spec = importlib.util.spec_from_file_location(f"lambda_{nombre}", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture
def aws(monkeypatch):
    """Crea tablas, tópico SNS y bucket falsos; devuelve sus nombres."""
    for var, valor in {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": REGION,
        "TABLA_EVENTOS": "sismofog-eventos",
        "TABLA_NODOS": "sismofog-nodos",
        "BUCKET_REPORTES": "sismofog-reportes-test",
        "API_KEY": API_KEY,
        "TZ_OFFSET_HORAS": "-5",
    }.items():
        monkeypatch.setenv(var, valor)

    with mock_aws():
        ddb = boto3.client("dynamodb", region_name=REGION)
        ddb.create_table(
            TableName="sismofog-eventos",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "evento_id", "AttributeType": "S"},
                {"AttributeName": "dia", "AttributeType": "S"},
                {"AttributeName": "inicio", "AttributeType": "S"},
            ],
            KeySchema=[{"AttributeName": "evento_id", "KeyType": "HASH"}],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "por_dia",
                    "KeySchema": [
                        {"AttributeName": "dia", "KeyType": "HASH"},
                        {"AttributeName": "inicio", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        )
        ddb.create_table(
            TableName="sismofog-nodos",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "nodo", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "nodo", "KeyType": "HASH"}],
        )
        arn = boto3.client("sns", region_name=REGION).create_topic(
            Name="sismofog-alertas"
        )["TopicArn"]
        monkeypatch.setenv("SNS_TOPIC_ARN", arn)
        boto3.client("s3", region_name=REGION).create_bucket(
            Bucket="sismofog-reportes-test",
            CreateBucketConfiguration={"LocationConstraint": REGION},
        )
        yield {"topic_arn": arn}


@pytest.fixture
def correos(aws):
    """Devuelve una función que lista los (asunto, mensaje) publicados en SNS."""
    from moto.core import DEFAULT_ACCOUNT_ID
    from moto.sns.models import sns_backends

    def _correos():
        topico = sns_backends[DEFAULT_ACCOUNT_ID][REGION].topics[aws["topic_arn"]]
        return [(n[2], n[1]) for n in topico.sent_notifications]

    return _correos


def peticion(ruta, cuerpo=None, api_key=API_KEY, query=None):
    """Arma un evento de API Gateway HTTP API (payload v2)."""
    import json

    metodo, path = ruta.split(" ", 1)
    evento = {
        "version": "2.0",
        "routeKey": ruta,
        "rawPath": path,
        "headers": {"content-type": "application/json"},
        "requestContext": {"http": {"method": metodo, "path": path}},
        "isBase64Encoded": False,
    }
    if api_key is not None:
        evento["headers"]["x-api-key"] = api_key
    if cuerpo is not None:
        evento["body"] = cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo)
    if query is not None:
        evento["queryStringParameters"] = query
    return evento
