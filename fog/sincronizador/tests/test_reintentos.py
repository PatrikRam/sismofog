import unittest
from threading import Event
from unittest.mock import Mock, call
import httpx
from cliente_local import ErrorRespuestaLocal
from cliente_cloud import ErrorRespuestaCloud

from reintentos import (
    ReintentoCancelado,
    es_error_transitorio,
    ejecutar_con_reintentos
)

class TestReintentos(unittest.TestCase):

    def setUp(self):
        self.detener = Mock(spec=Event)
        self.detener.is_set.return_value = False
        self.detener.wait.return_value = False

    @staticmethod
    def crear_error_http(codigo):
        request = httpx.Request(
            "POST",
            "https://api.example.com/eventos"
        )

        respuesta = httpx.Response(
            codigo,
            request=request
        )

        return httpx.HTTPStatusError(
            "Error HTTP de prueba",
            request=request,
            response=respuesta
        )

    def test_errores_transitorios(self):
        errores = [
            httpx.ConnectError("Sin conexion"),
            httpx.ReadTimeout("Timeout"),
            httpx.WriteTimeout("Timeout de escritura"),
            httpx.RemoteProtocolError("Conexion interrumpida")
        ]

        errores.extend(
            self.crear_error_http(codigo)
            for codigo in [408, 429, 500, 502, 503, 504, 599]
        )

        for error in errores:
            with self.subTest(error=error):
                self.assertTrue(
                    es_error_transitorio(error)
                )

    def test_errores_no_transitorios(self):
        errores = [
            ValueError("Datos invalidos"),
            ErrorRespuestaLocal("Respuesta invalida"),
            ErrorRespuestaCloud("Respuesta invalida"),
            RuntimeError("Error inesperado")
        ]

        errores.extend(
            self.crear_error_http(codigo)
            for codigo in [307, 400, 401, 403, 404, 409, 422]
        )

        for error in errores:
            with self.subTest(error=error):
                self.assertFalse(
                    es_error_transitorio(error)
                )

    def test_exito_primer_intento(self):
        operacion = Mock(return_value="correcto")

        resultado = ejecutar_con_reintentos(
            operacion,
            detener=self.detener
        )

        self.assertEqual(resultado, "correcto")
        operacion.assert_called_once_with()
        self.detener.wait.assert_not_called()

    def test_recuperacion_despues_de_fallos(self):
        operacion = Mock(
            side_effect=[
                httpx.ConnectError("Sin conexion"),
                self.crear_error_http(503),
                "correcto"
            ]
        )

        resultado = ejecutar_con_reintentos(
            operacion,
            detener=self.detener
        )

        self.assertEqual(resultado, "correcto")
        self.assertEqual(operacion.call_count, 3)

        self.assertEqual(
            self.detener.wait.call_args_list,
            [call(5), call(10)]
        )

    def test_agotar_intentos(self):
        operacion = Mock(
            side_effect=httpx.ReadTimeout("Timeout")
        )

        with self.assertRaises(httpx.ReadTimeout):
            ejecutar_con_reintentos(
                operacion,
                detener=self.detener
            )

        self.assertEqual(operacion.call_count, 3)

        self.assertEqual(
            self.detener.wait.call_args_list,
            [call(5), call(10)]
        )

    def test_error_permanente_no_reintenta(self):
        operacion = Mock(
            side_effect=self.crear_error_http(401)
        )

        with self.assertRaises(httpx.HTTPStatusError):
            ejecutar_con_reintentos(
                operacion,
                detener=self.detener
            )

        operacion.assert_called_once_with()
        self.detener.wait.assert_not_called()

    def test_limite_maximo_de_espera(self):
        operacion = Mock(
            side_effect=[
                httpx.ConnectError("Fallo 1"),
                httpx.ConnectError("Fallo 2"),
                httpx.ConnectError("Fallo 3"),
                httpx.ConnectError("Fallo 4"),
                httpx.ConnectError("Fallo 5"),
                httpx.ConnectError("Fallo 6"),
                "correcto"
            ]
        )

        resultado = ejecutar_con_reintentos(
            operacion,
            max_intentos=7,
            espera_inicial=5,
            espera_maxima=60,
            detener=self.detener
        )

        self.assertEqual(resultado, "correcto")

        self.assertEqual(
            self.detener.wait.call_args_list,
            [
                call(5),
                call(10),
                call(20),
                call(40),
                call(60),
                call(60)
            ]
        )

    def test_cancelacion_antes_de_ejecutar(self):
        self.detener.is_set.return_value = True
        operacion = Mock()

        with self.assertRaises(ReintentoCancelado):
            ejecutar_con_reintentos(
                operacion,
                detener=self.detener
            )

        operacion.assert_not_called()
        self.detener.wait.assert_not_called()

    def test_cancelacion_durante_espera(self):
        self.detener.wait.return_value = True

        operacion = Mock(
            side_effect=httpx.ConnectError("Sin conexion")
        )

        with self.assertRaises(ReintentoCancelado):
            ejecutar_con_reintentos(
                operacion,
                detener=self.detener
            )

        operacion.assert_called_once_with()
        self.detener.wait.assert_called_once_with(5)

    def test_maximo_intentos_invalido(self):
        operacion = Mock()

        for valor in [0, -1, True, 1.5, "3"]:
            with self.subTest(valor=valor):
                with self.assertRaises(ValueError):
                    ejecutar_con_reintentos(
                        operacion,
                        max_intentos=valor
                    )

        operacion.assert_not_called()

    def test_configuracion_espera_invalida(self):
        operacion = Mock()

        casos = [
            (0, 60),
            (-5, 60),
            (10, 5),
            (float("nan"), 60),
            (5, float("inf"))
        ]

        for inicial, maxima in casos:
            with self.subTest(
                inicial=inicial,
                maxima=maxima
            ):
                with self.assertRaises(ValueError):
                    ejecutar_con_reintentos(
                        operacion,
                        espera_inicial=inicial,
                        espera_maxima=maxima
                    )

        operacion.assert_not_called()

    def test_logs_no_exponen_datos_del_error(self):
        operacion = Mock(
            side_effect=[
                httpx.ConnectError(
                    "clave-secreta-de-prueba"
                ),
                "correcto"
            ]
        )

        with self.assertLogs(
            "reintentos",
            level="WARNING"
        ) as registros:

            resultado = ejecutar_con_reintentos(
                operacion,
                detener=self.detener
            )

        self.assertEqual(resultado, "correcto")

        contenido = "\n".join(registros.output)

        self.assertIn("ConnectError", contenido)

        self.assertNotIn(
            "clave-secreta-de-prueba",
            contenido
        )

if __name__ == "__main__":
    unittest.main()