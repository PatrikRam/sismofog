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


# ------------------------------------------------- detector caído (prueba 4b)
def _heartbeat(nodo, **extra):
    from conftest import peticion

    r = cargar_lambda("ingesta").handler(
        peticion("POST /heartbeat", {"nodo": nodo, **extra}), None
    )
    assert r["statusCode"] == 200


def test_vigia_avisa_detector_caido_aunque_llegue_heartbeat(nodos, correos):
    _heartbeat("fog-1", detector_activo=False)
    vigia = cargar_lambda("vigia")

    r = vigia.handler({}, None)

    assert r["detectores_caidos"] == ["fog-1"]
    item = nodos.get_item(Key={"nodo": "fog-1"})["Item"]
    assert item["estado"] == "activo"  # el nodo sigue conectado
    assert item["estado_detector"] == "caido"
    assert "SismoFog: detector caido en fog-1" in [a for a, _ in correos()]


def test_vigia_avisa_detector_caido_una_sola_vez(nodos, correos):
    _heartbeat("fog-1", detector_activo=False)
    vigia = cargar_lambda("vigia")
    vigia.handler({}, None)
    _heartbeat("fog-1", detector_activo=False)

    r = vigia.handler({}, None)

    assert r["detectores_caidos"] == []
    asuntos = [a for a, _ in correos()]
    assert asuntos.count("SismoFog: detector caido en fog-1") == 1


def test_vigia_avisa_detector_recuperado(nodos, correos):
    vigia = cargar_lambda("vigia")
    _heartbeat("fog-1", detector_activo=False)
    vigia.handler({}, None)
    _heartbeat("fog-1", detector_activo=True)

    r = vigia.handler({}, None)

    assert r["detectores_recuperados"] == ["fog-1"]
    item = nodos.get_item(Key={"nodo": "fog-1"})["Item"]
    assert item["estado_detector"] == "activo"
    assert "SismoFog: detector recuperado en fog-1" in [a for a, _ in correos()]


def test_vigia_sin_campo_detector_no_avisa_nada_del_detector(nodos, correos):
    _heartbeat("fog-1")
    r = cargar_lambda("vigia").handler({}, None)
    assert r["detectores_caidos"] == [] and r["detectores_recuperados"] == []
    assert all("detector" not in a for a, _ in correos())
