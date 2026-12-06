import unittest
from threading import Event
from unittest.mock import Mock, call, patch
import httpx
from cliente_cloud import ClienteCloud, ErrorRespuestaCloud
from heartbeat import Heartbeat
from reintentos import ReintentoCancelado

class TestHeartbeat(unittest.TestCase):

    def setUp(self):
        self.cliente = Mock(spec=ClienteCloud)

        self.cliente.enviar_heartbeat.return_value = {
            "nodo": "fog-1",
            "estado": "activo"
        }

        self.detener = Mock(spec=Event)
        self.detener.is_set.return_value = False
        self.detener.wait.return_value = False

    def crear_heartbeat(self, intervalo=60, max_intentos=3):
        return Heartbeat(
            self.cliente,
            "fog-1",
            intervalo=intervalo,
            detener=self.detener,
            max_intentos=max_intentos
        )

    @staticmethod
    def crear_error_http(codigo):
        request = httpx.Request(
            "POST",
            "https://api.example.com/heartbeat"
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

    def test_envio_exitoso(self):
        heartbeat = self.crear_heartbeat()

        resultado = heartbeat.enviar_una_vez()

        self.assertEqual(
            resultado,
            {"nodo": "fog-1", "estado": "activo"}
        )

        self.cliente.enviar_heartbeat.assert_called_once_with(
            "fog-1"
        )

        self.detener.wait.assert_not_called()

    def test_nodo_invalido(self):
        valores = [
            "",
            " ",
            None,
            123,
            " fog-1 ",
            "a" * 129
        ]

        for nodo in valores:
            with self.subTest(nodo=nodo):
                with self.assertRaises(ValueError):
                    Heartbeat(self.cliente, nodo)

    def test_intervalo_invalido(self):
        valores = [
            0,
            -1,
            float("nan"),
            float("inf")
        ]

        for intervalo in valores:
            with self.subTest(intervalo=intervalo):
                with self.assertRaises(ValueError):
                    self.crear_heartbeat(
                        intervalo=intervalo
                    )

    def test_maximo_intentos_invalido(self):
        for valor in [0, -1, True, 1.5, "3"]:
            with self.subTest(valor=valor):
                with self.assertRaises(ValueError):
                    self.crear_heartbeat(
                        max_intentos=valor
                    )

    def test_recuperacion_automatica(self):
        self.cliente.enviar_heartbeat.side_effect = [
            httpx.ConnectError("Sin conexion"),
            self.crear_error_http(503),
            {"nodo": "fog-1", "estado": "activo"}
        ]

        heartbeat = self.crear_heartbeat()

        resultado = heartbeat.enviar_una_vez()

        self.assertEqual(resultado["estado"], "activo")

        self.assertEqual(
            self.cliente.enviar_heartbeat.call_count,
            3
        )

        self.assertEqual(
            self.detener.wait.call_args_list,
            [call(5), call(10)]
        )

    def test_agotar_reintentos(self):
        self.cliente.enviar_heartbeat.side_effect = (
            httpx.ReadTimeout("Timeout")
        )

        heartbeat = self.crear_heartbeat()

        with self.assertRaises(httpx.ReadTimeout):
            heartbeat.enviar_una_vez()

        self.assertEqual(
            self.cliente.enviar_heartbeat.call_count,
            3
        )

        self.assertEqual(
            self.detener.wait.call_args_list,
            [call(5), call(10)]
        )

    def test_error_autenticacion_no_reintenta(self):
        self.cliente.enviar_heartbeat.side_effect = (
            self.crear_error_http(401)
        )

        heartbeat = self.crear_heartbeat()

        with self.assertRaises(httpx.HTTPStatusError):
            heartbeat.enviar_una_vez()

        self.cliente.enviar_heartbeat.assert_called_once_with(
            "fog-1"
        )

        self.detener.wait.assert_not_called()

    def test_cancelacion_durante_reintento(self):
        self.cliente.enviar_heartbeat.side_effect = (
            httpx.ConnectError("Sin conexion")
        )

        self.detener.wait.return_value = True

        heartbeat = self.crear_heartbeat()

        with self.assertRaises(ReintentoCancelado):
            heartbeat.enviar_una_vez()

        self.cliente.enviar_heartbeat.assert_called_once_with(
            "fog-1"
        )

        self.detener.wait.assert_called_once_with(5)

    def test_envio_inmediato_y_espera_restante(self):
        self.detener.wait.return_value = True

        heartbeat = self.crear_heartbeat()

        with patch(
            "heartbeat.monotonic",
            side_effect=[100, 102]
        ):
            heartbeat.ejecutar()

        self.cliente.enviar_heartbeat.assert_called_once_with(
            "fog-1"
        )

        self.detener.wait.assert_called_once_with(58)

    def test_operacion_supera_intervalo(self):
        self.detener.wait.return_value = True

        heartbeat = self.crear_heartbeat()

        with patch(
            "heartbeat.monotonic",
            side_effect=[100, 170]
        ):
            heartbeat.ejecutar()

        self.detener.wait.assert_called_once_with(0)

    def test_continuar_despues_de_error_http(self):
        self.cliente.enviar_heartbeat.side_effect = [
            self.crear_error_http(401),
            {"nodo": "fog-1", "estado": "activo"}
        ]

        self.detener.wait.side_effect = [False, True]

        heartbeat = self.crear_heartbeat()

        with patch(
            "heartbeat.monotonic",
            side_effect=[100, 101, 160, 161]
        ):
            heartbeat.ejecutar()

        self.assertEqual(
            self.cliente.enviar_heartbeat.call_count,
            2
        )

        self.assertEqual(
            self.detener.wait.call_args_list,
            [call(59), call(59)]
        )

    def test_continuar_despues_de_respuesta_invalida(self):
        self.cliente.enviar_heartbeat.side_effect = [
            ErrorRespuestaCloud("Respuesta invalida"),
            {"nodo": "fog-1", "estado": "activo"}
        ]

        self.detener.wait.side_effect = [False, True]

        heartbeat = self.crear_heartbeat()

        with patch(
            "heartbeat.monotonic",
            side_effect=[100, 101, 160, 161]
        ):
            heartbeat.ejecutar()

        self.assertEqual(
            self.cliente.enviar_heartbeat.call_count,
            2
        )

    def test_servicio_detenido_antes_de_iniciar(self):
        self.detener.is_set.return_value = True

        heartbeat = self.crear_heartbeat()

        heartbeat.ejecutar()

        self.cliente.enviar_heartbeat.assert_not_called()
        self.detener.wait.assert_not_called()

    def test_cierre_durante_reintento(self):
        self.cliente.enviar_heartbeat.side_effect = (
            httpx.ConnectError("Sin conexion")
        )

        self.detener.wait.return_value = True

        heartbeat = self.crear_heartbeat()

        with patch(
            "heartbeat.monotonic",
            return_value=100
        ):
            heartbeat.ejecutar()

        self.cliente.enviar_heartbeat.assert_called_once_with(
            "fog-1"
        )

        self.detener.wait.assert_called_once_with(5)

if __name__ == "__main__":
    unittest.main()