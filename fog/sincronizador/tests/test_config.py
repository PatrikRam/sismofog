import os
import unittest
from unittest.mock import patch

from config import cargar_configuracion


class TestConfiguracion(unittest.TestCase):

    def test_valores_predeterminados(self):
        with patch.dict(os.environ, {}, clear=True):
            config = cargar_configuracion()

            self.assertEqual(
                config.eventos_local_url,
                "http://127.0.0.1:8000"
            )
            self.assertEqual(config.http_timeout_seconds, 15)
            self.assertEqual(config.sync_interval_seconds, 5)
            self.assertEqual(config.sync_batch_size, 100)
            self.assertEqual(config.cloud_url, "")
            self.assertEqual(config.api_key, "")
            self.assertEqual(config.fog_node_id, "fog-1")
            self.assertEqual(
                config.heartbeat_interval_seconds, 60
            )
            self.assertEqual(config.detector_url, "")
            self.assertEqual(config.detector_timeout_seconds, 3)

    def test_variables_personalizadas(self):
        variables = {
            "EVENTOS_LOCAL_URL": "http://eventos-local:8000/",
            "HTTP_TIMEOUT_SECONDS": "20",
            "SYNC_INTERVAL_SECONDS": "10",
            "SYNC_BATCH_SIZE": "50",
            "CLOUD_URL": "https://api.example.com/",
            "API_KEY": "clave-de-prueba",
            "FOG_NODE_ID": "fog-2",
            "HEARTBEAT_INTERVAL_SECONDS": "30",
            "DETECTOR_URL": "http://detector:8081/",
            "DETECTOR_TIMEOUT_SECONDS": "2.5"
        }

        with patch.dict(os.environ, variables, clear=True):
            config = cargar_configuracion(exigir_cloud=True)

            self.assertEqual(
                config.eventos_local_url,
                "http://eventos-local:8000"
            )
            self.assertEqual(config.http_timeout_seconds, 20)
            self.assertEqual(config.sync_interval_seconds, 10)
            self.assertEqual(config.sync_batch_size, 50)
            self.assertEqual(
                config.cloud_url,
                "https://api.example.com"
            )
            self.assertEqual(
                config.api_key, "clave-de-prueba"
            )
            self.assertEqual(config.fog_node_id, "fog-2")
            self.assertEqual(
                config.heartbeat_interval_seconds, 30
            )
            self.assertEqual(
                config.detector_url,
                "http://detector:8081"
            )
            self.assertEqual(
                config.detector_timeout_seconds, 2.5
            )

    def test_url_local_invalida(self):
        valores = [
            "",
            "direccion-invalida",
            "ftp://localhost",
            "http://localhost:99999",
            "http://usuario:clave@localhost",
            "http://localhost?parametro=1",
            "http://localhost#fragmento"
        ]

        for valor in valores:
            with self.subTest(valor=valor), patch.dict(
                os.environ,
                {"EVENTOS_LOCAL_URL": valor},
                clear=True
            ), self.assertRaises(ValueError):
                cargar_configuracion()

    def test_timeout_invalido(self):
        for valor in ["0", "-1", "abc", "nan", "inf"]:
            with self.subTest(valor=valor), patch.dict(
                os.environ,
                {"HTTP_TIMEOUT_SECONDS": valor},
                clear=True
            ), self.assertRaises(ValueError):
                cargar_configuracion()

    def test_intervalo_sync_invalido(self):
        for valor in ["0", "-1", "abc", "nan", "inf"]:
            with self.subTest(valor=valor), patch.dict(
                os.environ,
                {"SYNC_INTERVAL_SECONDS": valor},
                clear=True
            ), self.assertRaises(ValueError):
                cargar_configuracion()

    def test_lote_invalido(self):
        for valor in ["0", "-1", "1001", "abc", "2.5"]:
            with self.subTest(valor=valor), patch.dict(
                os.environ,
                {"SYNC_BATCH_SIZE": valor},
                clear=True
            ), self.assertRaises(ValueError):
                cargar_configuracion()

    def test_url_cloud_invalida(self):
        valores = [
            "http://api.example.com",
            "direccion-invalida",
            "https://api.example.com:99999",
            "https://api.example.com?clave=123"
        ]

        for valor in valores:
            with self.subTest(valor=valor), patch.dict(
                os.environ,
                {
                    "CLOUD_URL": valor,
                    "API_KEY": "clave-de-prueba"
                },
                clear=True
            ), self.assertRaises(ValueError):
                cargar_configuracion()

    def test_configuracion_cloud_incompleta(self):
        casos = [
            {"CLOUD_URL": "https://api.example.com"},
            {"API_KEY": "clave-de-prueba"}
        ]

        for variables in casos:
            with self.subTest(variables=variables), patch.dict(
                os.environ, variables, clear=True
            ), self.assertRaises(ValueError):
                cargar_configuracion()

    def test_configuracion_cloud_obligatoria(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            cargar_configuracion(exigir_cloud=True)

    def test_api_key_oculta(self):
        variables = {
            "CLOUD_URL": "https://api.example.com",
            "API_KEY": "clave-secreta-de-prueba"
        }

        with patch.dict(os.environ, variables, clear=True):
            config = cargar_configuracion()

            self.assertNotIn(
                "clave-secreta-de-prueba",
                repr(config)
            )
            self.assertNotIn(
                "clave-secreta-de-prueba",
                str(config)
            )

    def test_nodo_invalido(self):
        for valor in ["", "   ", "a" * 129]:
            with self.subTest(valor=valor), patch.dict(
                os.environ,
                {"FOG_NODE_ID": valor},
                clear=True
            ), self.assertRaises(ValueError):
                cargar_configuracion()

    def test_intervalo_heartbeat_invalido(self):
        for valor in ["0", "-1", "abc", "nan", "inf"]:
            with self.subTest(valor=valor), patch.dict(
                os.environ,
                {"HEARTBEAT_INTERVAL_SECONDS": valor},
                clear=True
            ), self.assertRaises(ValueError):
                cargar_configuracion()

    def test_detector_url_vacia(self):
        with patch.dict(
            os.environ,
            {"DETECTOR_URL": "   "},
            clear=True
        ):
            config = cargar_configuracion()

            self.assertEqual(config.detector_url, "")

    def test_detector_url_invalida(self):
        valores = [
            "direccion-invalida",
            "ftp://detector",
            "http://detector:99999",
            "http://usuario:clave@detector",
            "http://detector?parametro=1",
            "http://detector#fragmento"
        ]

        for valor in valores:
            with (
                self.subTest(valor=valor),
                patch.dict(
                    os.environ,
                    {"DETECTOR_URL": valor},
                    clear=True
                ),
                self.assertRaises(ValueError)
            ):
                cargar_configuracion()

    def test_detector_timeout_invalido(self):
        for valor in ["0", "-1", "abc", "nan", "inf"]:
            with (
                self.subTest(valor=valor),
                patch.dict(
                    os.environ,
                    {"DETECTOR_TIMEOUT_SECONDS": valor},
                    clear=True
                ),
                self.assertRaises(ValueError)
            ):
                cargar_configuracion()


if __name__ == "__main__":
    unittest.main()