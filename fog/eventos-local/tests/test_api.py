import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from main import crear_app


class TestAPI(unittest.TestCase):

    def setUp(self):
        temporal = self.enterContext(TemporaryDirectory())
        ruta_db = Path(temporal) / "eventos.db"

        self.client = self.enterContext(
            TestClient(crear_app(ruta_db))
        )

        self.evento = {
            "evento_id": "evento-001",
            "nodo": "fog-1",
            "inicio": "2026-12-04T15:15:03Z",
            "duracion_s": 3.1,
            "celulares": ["A", "C"],
            "pga_max": 0.42,
            "r_max": 5.6
        }

    def test_health(self):
        respuesta = self.client.get("/health")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), {"status": "ok"})

    def test_recibir_evento(self):
        respuesta = self.client.post(
            "/eventos", json=self.evento
        )

        self.assertEqual(respuesta.status_code, 201)
        self.assertTrue(respuesta.json()["guardado"])

    def test_evento_duplicado(self):
        self.client.post("/eventos", json=self.evento)

        respuesta = self.client.post(
            "/eventos", json=self.evento
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()["guardado"])

        pendientes = self.client.get("/eventos/pendientes")
        self.assertEqual(len(pendientes.json()), 1)

    def test_evento_conflictivo(self):
        self.client.post("/eventos", json=self.evento)

        modificado = {**self.evento, "pga_max": 0.85}

        respuesta = self.client.post(
            "/eventos", json=modificado
        )

        self.assertEqual(respuesta.status_code, 409)

    def test_listar_eventos(self):
        self.client.post("/eventos", json=self.evento)

        respuesta = self.client.get("/eventos")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.json()), 1)

    def test_eventos_pendientes(self):
        self.client.post("/eventos", json=self.evento)

        respuesta = self.client.get("/eventos/pendientes")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.json()), 1)
        self.assertEqual(
            respuesta.json()[0]["evento_id"], "evento-001"
        )

    def test_marcar_sincronizado(self):
        self.client.post("/eventos", json=self.evento)

        respuesta = self.client.patch(
            "/eventos/evento-001/sincronizado"
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.json()["sincronizado"])

        pendientes = self.client.get("/eventos/pendientes")
        self.assertEqual(pendientes.json(), [])

        historial = self.client.get("/eventos")
        self.assertEqual(len(historial.json()), 1)
        self.assertIsNotNone(
            historial.json()[0]["sincronizado_en"]
        )

    def test_evento_inexistente(self):
        respuesta = self.client.patch(
            "/eventos/no-existe/sincronizado"
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_evento_invalido(self):
        invalido = {**self.evento, "duracion_s": -5}

        respuesta = self.client.post(
            "/eventos", json=invalido
        )
        self.assertEqual(respuesta.status_code, 422)

    def test_evento_interrumpido(self):
        evento = {
            **self.evento,
            "interrumpido": True
        }

        respuesta = self.client.post("/eventos", json=evento)
        self.assertEqual(respuesta.status_code, 201)

        pendientes = self.client.get("/eventos/pendientes").json()

        self.assertIs(pendientes[0]["interrumpido"], True)

    def test_evento_no_interrumpido(self):
        evento = {
            **self.evento,
            "interrumpido": False
        }

        respuesta = self.client.post("/eventos", json=evento)
        self.assertEqual(respuesta.status_code, 201)

        pendientes = self.client.get("/eventos/pendientes").json()

        self.assertIs(pendientes[0]["interrumpido"], False)

    def test_evento_sin_campo_interrumpido(self):
        respuesta = self.client.post("/eventos", json=self.evento)
        self.assertEqual(respuesta.status_code, 201)

        pendientes = self.client.get("/eventos/pendientes").json()

        self.assertNotIn("interrumpido", pendientes[0])

if __name__ == "__main__":
    unittest.main()