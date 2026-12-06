import json

import boto3
import pytest
from conftest import cargar_lambda, peticion


def _evento(evento_id, inicio, nodo="fog-1", celulares=("A", "B"), pga=0.3, r=4.0):
    return {
        "evento_id": evento_id,
        "nodo": nodo,
        "inicio": inicio,
        "celulares": list(celulares),
        "pga_max": pga,
        "r_max": r,
    }


@pytest.fixture
def con_eventos(aws):
    """Carga eventos a través de la λ ingesta, como en producción."""
    ingesta = cargar_lambda("ingesta")
    for e in [
        _evento("e2", "2026-11-30T20:00:00.000Z", celulares=("B", "C"), pga=0.9, r=6),
        _evento("e1", "2026-11-30T15:15:03.200Z", celulares=("A", "C"), pga=0.42),
        _evento("e3", "2026-11-30T16:00:00.000Z", nodo="fog-2"),
        # 01:00 UTC del 1/12 = 20:00 del 30/11 en Perú
        _evento("e4", "2026-12-01T01:00:00.000Z"),
        _evento("otro-dia", "2026-11-29T15:00:00.000Z"),
    ]:
        assert ingesta.handler(peticion("POST /eventos", e), None)["statusCode"] == 201


# ---------------------------------------------------------------- λ consulta
def test_consulta_devuelve_eventos_del_dia_ordenados(con_eventos):
    consulta = cargar_lambda("consulta")
    r = consulta.handler(peticion("GET /eventos", query={"dia": "2026-11-30"}), None)

    assert r["statusCode"] == 200
    cuerpo = json.loads(r["body"])
    assert cuerpo["total"] == 4
    assert [e["evento_id"] for e in cuerpo["eventos"]] == ["e1", "e3", "e2", "e4"]
    assert cuerpo["eventos"][0]["pga_max"] == 0.42


def test_consulta_filtra_por_nodo(con_eventos):
    consulta = cargar_lambda("consulta")
    q = {"dia": "2026-11-30", "nodo": "fog-2"}
    cuerpo = json.loads(consulta.handler(peticion("GET /eventos", query=q), None)["body"])
    assert [e["evento_id"] for e in cuerpo["eventos"]] == ["e3"]


def test_consulta_dia_invalido_responde_400(aws):
    consulta = cargar_lambda("consulta")
    r = consulta.handler(peticion("GET /eventos", query={"dia": "30/11"}), None)
    assert r["statusCode"] == 400


def test_consulta_sin_api_key_responde_401(aws):
    consulta = cargar_lambda("consulta")
    r = consulta.handler(peticion("GET /eventos", api_key=None), None)
    assert r["statusCode"] == 401


def test_consulta_dia_sin_eventos(aws):
    consulta = cargar_lambda("consulta")
    r = consulta.handler(peticion("GET /eventos", query={"dia": "2026-01-01"}), None)
    assert json.loads(r["body"]) == {"dia": "2026-01-01", "total": 0, "eventos": []}


# ----------------------------------------------------------------- λ reporte
def test_reporte_guarda_html_del_dia_en_s3(con_eventos):
    reporte = cargar_lambda("reporte")
    resumen = reporte.handler({"dia": "2026-11-30"}, None)

    assert resumen["total"] == 4
    assert resumen["pga_max"] == 0.9
    assert resumen["por_celular"] == {"A": 3, "B": 3, "C": 2}
    assert resumen["por_nodo"] == {"fog-1": 3, "fog-2": 1}

    obj = boto3.client("s3").get_object(
        Bucket="sismofog-reportes-test", Key="2026-11-30.html"
    )
    assert obj["ContentType"] == "text/html; charset=utf-8"
    html = obj["Body"].read().decode("utf-8")
    assert "<b>4</b>eventos confirmados" in html
    assert "10:15:03" in html  # hora de Perú
    assert "otro-dia" not in html


def test_reporte_de_dia_sin_eventos(aws):
    reporte = cargar_lambda("reporte")
    resumen = reporte.handler({"dia": "2026-01-01"}, None)
    assert resumen["total"] == 0
    html = boto3.client("s3").get_object(
        Bucket="sismofog-reportes-test", Key="2026-01-01.html"
    )["Body"].read().decode("utf-8")
    assert "Sin eventos confirmados" in html


def test_reporte_escapa_html(aws):
    reporte = cargar_lambda("reporte")
    evento = _evento("<script>", "2026-11-30T15:00:00Z", nodo="<b>x</b>")
    html = reporte.construir_html("2026-11-30", [evento], "ahora")
    assert "<script>" not in html and "&lt;script&gt;" in html
