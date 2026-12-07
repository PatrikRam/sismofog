import json

import boto3
import pytest
from conftest import cargar_lambda, peticion

EVENTO = {
    "evento_id": "fog-1-20261130T151503200Z",
    "nodo": "fog-1",
    "inicio": "2026-11-30T15:15:03.200Z",
    "duracion_s": 3.1,
    "celulares": ["A", "C"],
    "pga_max": 0.42,
    "r_max": 5.6,
}


@pytest.fixture
def ingesta(aws):
    return cargar_lambda("ingesta")


def _item(evento_id):
    tabla = boto3.resource("dynamodb").Table("sismofog-eventos")
    return tabla.get_item(Key={"evento_id": evento_id}).get("Item")


def test_evento_valido_se_guarda_y_envia_correo(ingesta, correos):
    r = ingesta.handler(peticion("POST /eventos", EVENTO), None)

    assert r["statusCode"] == 201
    item = _item(EVENTO["evento_id"])
    assert item["nodo"] == "fog-1"
    assert item["dia"] == "2026-11-30"  # 10:15 en Perú
    assert float(item["pga_max"]) == 0.42
    assert item["notificado"] is True
    enviados = correos()
    assert len(enviados) == 1
    asunto, mensaje = enviados[0]
    assert asunto == "SismoFog: vibracion confirmada en fog-1"
    assert "(A, C)" in mensaje and "0.42" in mensaje and "10:15:03" in mensaje


def test_evento_repetido_no_se_duplica_ni_reenvia_correo(ingesta, correos):
    """Store-and-forward: el uploader puede reenviar el mismo evento."""
    ingesta.handler(peticion("POST /eventos", EVENTO), None)
    r = ingesta.handler(peticion("POST /eventos", EVENTO), None)

    assert r["statusCode"] == 201
    assert json.loads(r["body"])["duplicado"] is True
    assert len(correos()) == 1
    tabla = boto3.resource("dynamodb").Table("sismofog-eventos")
    assert tabla.scan()["Count"] == 1


def test_evento_finalizado_completa_la_duracion(ingesta):
    inicial = {k: v for k, v in EVENTO.items() if k != "duracion_s"}
    ingesta.handler(peticion("POST /eventos", inicial), None)
    assert "duracion_s" not in _item(EVENTO["evento_id"])

    finalizado = {**EVENTO, "interrumpido": True}
    ingesta.handler(peticion("POST /eventos", finalizado), None)
    item = _item(EVENTO["evento_id"])
    assert float(item["duracion_s"]) == 3.1
    assert item["interrumpido"] is True


def test_evento_atrasado_avisa_el_retraso(ingesta, correos):
    ingesta.handler(peticion("POST /eventos", EVENTO), None)
    assert "sin conexión" in correos()[0][1]


@pytest.mark.parametrize(
    "cambio",
    [
        {"evento_id": ""},
        {"nodo": None},
        {"inicio": "ayer"},
        {"celulares": []},
        {"celulares": "A,C"},
        {"pga_max": -1},
        {"r_max": "5.6"},
        {"pga_max": True},
        {"interrumpido": "no"},
    ],
)
def test_evento_invalido_responde_400(ingesta, cambio):
    r = ingesta.handler(peticion("POST /eventos", {**EVENTO, **cambio}), None)
    assert r["statusCode"] == 400
    assert _item(EVENTO["evento_id"]) is None


def test_json_mal_formado_responde_400(ingesta):
    r = ingesta.handler(peticion("POST /eventos", "{no es json"), None)
    assert r["statusCode"] == 400


@pytest.mark.parametrize("clave", [None, "otra-clave"])
def test_sin_api_key_valida_responde_401(ingesta, clave):
    r = ingesta.handler(peticion("POST /eventos", EVENTO, api_key=clave), None)
    assert r["statusCode"] == 401
    assert _item(EVENTO["evento_id"]) is None


def test_ruta_desconocida_responde_404(ingesta):
    r = ingesta.handler(peticion("DELETE /eventos"), None)
    assert r["statusCode"] == 404


def test_heartbeat_registra_nodo(ingesta):
    r = ingesta.handler(
        peticion("POST /heartbeat", {"nodo": "fog-1", "pendientes": 2}), None
    )
    assert r["statusCode"] == 200
    nodo = boto3.resource("dynamodb").Table("sismofog-nodos").get_item(
        Key={"nodo": "fog-1"}
    )["Item"]
    assert nodo["estado"] == "activo"
    assert nodo["pendientes"] == 2
    assert int(nodo["ultimo_heartbeat_epoch"]) > 0


def test_heartbeat_de_nodo_caido_avisa_reconexion(ingesta, correos):
    tabla = boto3.resource("dynamodb").Table("sismofog-nodos")
    tabla.put_item(Item={"nodo": "fog-1", "estado": "caido",
                         "ultimo_heartbeat_epoch": 0})

    ingesta.handler(peticion("POST /heartbeat", {"nodo": "fog-1"}), None)

    assert tabla.get_item(Key={"nodo": "fog-1"})["Item"]["estado"] == "activo"
    assert correos()[0][0] == "SismoFog: nodo fog-1 reconectado"


def test_heartbeat_guarda_estado_del_detector(ingesta):
    r = ingesta.handler(
        peticion("POST /heartbeat", {"nodo": "fog-1", "detector_activo": False}), None
    )
    assert json.loads(r["body"]) == {"nodo": "fog-1", "estado": "activo"}
    nodo = boto3.resource("dynamodb").Table("sismofog-nodos").get_item(
        Key={"nodo": "fog-1"}
    )["Item"]
    assert nodo["detector_activo"] is False


@pytest.mark.parametrize(
    "cuerpo",
    [
        {},
        {"nodo": ""},
        {"nodo": "fog-1", "detector_activo": "si"},
        {"nodo": "fog-1", "pendientes": -1},
        {"nodo": "fog-1", "pendientes": "3"},
    ],
)
def test_heartbeat_invalido_responde_400(ingesta, cuerpo):
    r = ingesta.handler(peticion("POST /heartbeat", cuerpo), None)
    assert r["statusCode"] == 400


# ------------------------------------------- sin correo en pruebas de carga
def _evento_k6(n):
    return {**EVENTO, "evento_id": f"k6-1-{n}", "nodo": "k6"}


def test_eventos_de_k6_se_guardan_sin_correo(ingesta, correos):
    for n in range(5):
        r = ingesta.handler(peticion("POST /eventos", _evento_k6(n)), None)
        assert r["statusCode"] == 201
    ingesta.handler(peticion("POST /eventos", _evento_k6(0)), None)  # repetido

    assert _item("k6-1-0")["nodo"] == "k6"
    assert correos() == []


def test_evento_real_sigue_enviando_correo(ingesta, correos):
    ingesta.handler(peticion("POST /eventos", _evento_k6(1)), None)
    ingesta.handler(peticion("POST /eventos", EVENTO), None)
    assert [a for a, _ in correos()] == ["SismoFog: vibracion confirmada en fog-1"]


def test_nodos_sin_alerta_configurables(ingesta, correos, monkeypatch):
    monkeypatch.setenv("NODOS_SIN_ALERTA", "carga, fog-1")
    ingesta.handler(peticion("POST /eventos", EVENTO), None)
    assert correos() == []


def test_alertas_eventos_false_apaga_todos_los_correos(ingesta, correos, monkeypatch):
    monkeypatch.setenv("ALERTAS_EVENTOS", "false")
    r = ingesta.handler(peticion("POST /eventos", EVENTO), None)
    assert r["statusCode"] == 201
    assert _item(EVENTO["evento_id"]) is not None
    assert correos() == []
