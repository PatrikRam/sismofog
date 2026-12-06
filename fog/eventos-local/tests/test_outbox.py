import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from outbox import Outbox


class TestOutbox(unittest.TestCase):

    def setUp(self):
        self.temporal = TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)

        self.ruta_db = Path(self.temporal.name) / "eventos.db"
        self.outbox = Outbox(self.ruta_db)

        self.evento = {
            "evento_id": "evento-001",
            "nodo": "fog-1",
            "inicio": "2026-12-04T15:15:03Z",
            "duracion_s": 3.1,
            "celulares": ["A", "C"],
            "pga_max": 0.42,
            "r_max": 5.6
        }

    def test_crear_base_datos(self):
        self.assertTrue(self.ruta_db.exists())

    def test_guardar_evento(self):
        self.assertTrue(self.outbox.guardar(self.evento))
        self.assertEqual(self.outbox.pendientes(), [self.evento])

    def test_evitar_duplicados(self):
        self.outbox.guardar(self.evento)

        self.assertFalse(self.outbox.guardar(self.evento))
        self.assertEqual(len(self.outbox.pendientes()), 1)

    def test_rechazar_id_con_datos_diferentes(self):
        self.outbox.guardar(self.evento)

        modificado = {**self.evento, "pga_max": 0.85}

        with self.assertRaises(ValueError):
            self.outbox.guardar(modificado)

    def test_orden_eventos_pendientes(self):
        segundo = {**self.evento, "evento_id": "evento-002"}

        self.outbox.guardar(self.evento)
        self.outbox.guardar(segundo)

        self.assertEqual(
            self.outbox.pendientes(),
            [self.evento, segundo]
        )

    def test_marcar_sincronizado(self):
        self.outbox.guardar(self.evento)

        self.assertTrue(
            self.outbox.marcar_sincronizado("evento-001")
        )
        self.assertEqual(self.outbox.pendientes(), [])

    def test_conservar_historial(self):
        self.outbox.guardar(self.evento)
        self.outbox.marcar_sincronizado("evento-001")

        historial = self.outbox.listar()

        self.assertEqual(len(historial), 1)
        self.assertEqual(historial[0]["evento"], self.evento)
        self.assertIsNotNone(historial[0]["sincronizado_en"])

    def test_persistencia(self):
        self.outbox.guardar(self.evento)

        nueva_instancia = Outbox(self.ruta_db)

        self.assertEqual(
            nueva_instancia.pendientes(),
            [self.evento]
        )


if __name__ == "__main__":
    unittest.main()
