import time

import boto3
import pytest
from conftest import cargar_lambda


@pytest.fixture
def nodos(aws):
    tabla = boto3.resource("dynamodb").Table("sismofog-nodos")
    ahora = int(time.time())
    tabla.put_item(Item={"nodo": "fog-1", "estado": "activo",
                         "ultimo_heartbeat_epoch": ahora - 30})
    tabla.put_item(Item={"nodo": "fog-2", "estado": "activo",
                         "ultimo_heartbeat_epoch": ahora - 4 * 60})
    tabla.put_item(Item={"nodo": "fog-3", "estado": "caido",
                         "ultimo_heartbeat_epoch": ahora - 60 * 60})
    return tabla


def test_vigia_marca_caido_solo_al_nodo_sin_heartbeat(nodos, correos):
    vigia = cargar_lambda("vigia")
    r = vigia.handler({}, None)

    assert r["nuevos_caidos"] == ["fog-2"]
    assert nodos.get_item(Key={"nodo": "fog-2"})["Item"]["estado"] == "caido"
    assert nodos.get_item(Key={"nodo": "fog-1"})["Item"]["estado"] == "activo"
    asunto, mensaje = correos()[0]
    assert asunto == "SismoFog: nodo fog-2 sin conexion"
    assert "4 min" in mensaje
    assert len(correos()) == 1


def test_vigia_no_repite_el_aviso(nodos, correos):
    vigia = cargar_lambda("vigia")
    vigia.handler({}, None)
    r = vigia.handler({}, None)
    assert r["nuevos_caidos"] == []
    assert len(correos()) == 1


def test_vigia_respeta_umbral_configurable(nodos, monkeypatch):
    monkeypatch.setenv("MINUTOS_SIN_HEARTBEAT", "10")
    vigia = cargar_lambda("vigia")
    assert vigia.handler({}, None)["nuevos_caidos"] == []


def test_flujo_completo_caida_y_reconexion(nodos, correos):
    """Caso 3 de la propuesta: el nodo se cae, vigía avisa y luego reconecta."""
    from conftest import peticion

    cargar_lambda("vigia").handler({}, None)
    cargar_lambda("ingesta").handler(
        peticion("POST /heartbeat", {"nodo": "fog-2"}), None
    )

    assert nodos.get_item(Key={"nodo": "fog-2"})["Item"]["estado"] == "activo"
    assert [a for a, _ in correos()] == [
        "SismoFog: nodo fog-2 sin conexion",
        "SismoFog: nodo fog-2 reconectado",
    ]
