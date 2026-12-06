import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from main import crear_app


class TestFlujoLocal(unittest.TestCase):

    def setUp(self):
        temporal = self.enterContext(TemporaryDirectory())
        self.ruta_db = Path(temporal) / "eventos.db"

        self.evento = {
            "evento_id": "flujo-001",
            "nodo": "fog-1",
            "inicio": "2026-12-04T20:00:00Z",
            "duracion_s": 3.1,
            "celulares": ["A", "C"],
            "pga_max": 0.42,
            "r_max": 5.6
        }

    def test_panel_disponible(self):
        with TestClient(crear_app(self.ruta_db)) as client:
            respuesta = client.get("/")

            self.assertEqual(respuesta.status_code, 200)
            self.assertIn(
                "text/html",
                respuesta.headers["content-type"]
            )
            self.assertIn("SismoFog", respuesta.text)
            self.assertIn("panel-alerta", respuesta.text)
            self.assertIn("historial", respuesta.text)

    def test_flujo_completo_local(self):
        with TestClient(crear_app(self.ruta_db)) as client:

            alerta = {
                "evento_id": self.evento["evento_id"],
                "celulares": self.evento["celulares"]
            }

            respuesta = client.post("/alertas", json=alerta)

            self.assertEqual(respuesta.status_code, 200)
            self.assertTrue(respuesta.json()["activada"])

            estado = client.get("/alertas").json()
            self.assertTrue(estado["activa"])

            # La alarma no genera un registro en SQLite.
            self.assertEqual(client.get("/eventos").json(), [])

            # Almacenar el resumen del evento.
            respuesta = client.post("/eventos", json=self.evento)
            self.assertEqual(respuesta.status_code, 201)

            pendientes = client.get("/eventos/pendientes").json()

            self.assertEqual(len(pendientes), 1)
            self.assertEqual(
                pendientes[0]["evento_id"], "flujo-001"
            )

            # Simular la confirmación del sincronizador.
            respuesta = client.patch(
                "/eventos/flujo-001/sincronizado"
            )

            self.assertEqual(respuesta.status_code, 200)

            pendientes = client.get("/eventos/pendientes").json()
            self.assertEqual(pendientes, [])

            historial = client.get("/eventos").json()

            self.assertEqual(len(historial), 1)
            self.assertIsNotNone(historial[0]["sincronizado_en"])

    def test_persistencia_tras_reinicio(self):
        with TestClient(crear_app(self.ruta_db)) as client:
            respuesta = client.post("/eventos", json=self.evento)
            self.assertEqual(respuesta.status_code, 201)

        # Crear una nueva instancia de la aplicación.
        with TestClient(crear_app(self.ruta_db)) as client:
            pendientes = client.get("/eventos/pendientes").json()

            self.assertEqual(len(pendientes), 1)
            self.assertEqual(
                pendientes[0]["evento_id"], "flujo-001"
            )


if __name__ == "__main__":
    unittest.main()
