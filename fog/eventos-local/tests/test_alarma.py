import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from alarma import Alarma
from main import crear_app


class TestAlarma(unittest.TestCase):

    def setUp(self):
        self.reloj = self.enterContext(
            patch("alarma.monotonic", return_value=100)
        )

        self.alarma = Alarma(duracion=10)

    def test_estado_inicial(self):
        estado = self.alarma.estado()

        self.assertFalse(estado["activa"])
        self.assertIsNone(estado["evento_id"])
        self.assertEqual(estado["celulares"], [])

    def test_activar_alarma(self):
        resultado = self.alarma.activar(
            "alerta-001", ["A", "C"]
        )

        self.assertTrue(resultado)

        estado = self.alarma.estado()

        self.assertTrue(estado["activa"])
        self.assertEqual(estado["evento_id"], "alerta-001")
        self.assertEqual(estado["celulares"], ["A", "C"])

    def test_desactivacion_automatica(self):
        self.alarma.activar("alerta-001", ["A", "C"])

        self.reloj.return_value = 109
        self.assertTrue(self.alarma.estado()["activa"])

        self.reloj.return_value = 110
        self.assertFalse(self.alarma.estado()["activa"])

    def test_evitar_alertas_duplicadas(self):
        self.alarma.activar("alerta-001", ["A", "C"])

        self.reloj.return_value = 105

        resultado = self.alarma.activar(
            "alerta-001", ["A", "C"]
        )

        self.assertFalse(resultado)

        self.reloj.return_value = 110
        self.assertFalse(self.alarma.estado()["activa"])

        resultado = self.alarma.activar(
            "alerta-002", ["A", "B"]
        )

        self.assertTrue(resultado)


class TestAPIAlarma(unittest.TestCase):

    def setUp(self):
        temporal = self.enterContext(TemporaryDirectory())
        ruta_db = Path(temporal) / "eventos.db"

        self.reloj = self.enterContext(
            patch("alarma.monotonic", return_value=100)
        )

        self.client = self.enterContext(
            TestClient(crear_app(ruta_db))
        )

        self.alerta = {
            "evento_id": "alerta-001",
            "celulares": ["A", "C"]
        }

    def test_consultar_alerta_inicial(self):
        respuesta = self.client.get("/alertas")

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()["activa"])

    def test_recibir_alerta(self):
        respuesta = self.client.post(
            "/alertas", json=self.alerta
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.json()["activada"])

        estado = self.client.get("/alertas").json()

        self.assertTrue(estado["activa"])
        self.assertEqual(estado["celulares"], ["A", "C"])

        historial = self.client.get("/eventos").json()
        self.assertEqual(historial, [])

    def test_alerta_duplicada(self):
        self.client.post("/alertas", json=self.alerta)

        respuesta = self.client.post(
            "/alertas", json=self.alerta
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()["activada"])

    def test_sensores_invalidos(self):
        for celulares in (["A"], ["A", "A"], ["A", " "]):

            with self.subTest(celulares=celulares):
                alerta = {
                    **self.alerta,
                    "celulares": celulares
                }

                respuesta = self.client.post(
                    "/alertas", json=alerta
                )

                self.assertEqual(respuesta.status_code, 422)

    def test_desactivacion_desde_api(self):
        self.client.post("/alertas", json=self.alerta)

        self.reloj.return_value = 110

        respuesta = self.client.get("/alertas")

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()["activa"])
        self.assertIsNone(respuesta.json()["evento_id"])
        self.assertEqual(respuesta.json()["celulares"], [])


if __name__ == "__main__":
    unittest.main()
