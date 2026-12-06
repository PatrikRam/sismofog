import os
import unittest
from threading import Event
from unittest.mock import Mock, call, patch
import httpx
from config import Configuracion
from cliente_local import ErrorRespuestaLocal
from cliente_cloud import ErrorRespuestaCloud
from sincronizacion import Sincronizador, ResultadoCiclo
from reintentos import ReintentoCancelado
from main import ejecutar_ciclos, ejecutar_servicio, main

class TestCiclos(unittest.TestCase):

    def setUp(self):
        self.sincronizador = Mock(spec=Sincronizador)

        self.sincronizador.ejecutar_ciclo.return_value = (
            ResultadoCiclo(1, 1, 0, 0)
        )

        self.detener = Mock(spec=Event)
        self.detener.is_set.return_value = False
        self.detener.wait.return_value = True

    def test_ciclo_exitoso(self):
        with self.assertLogs("main", level="INFO") as logs:
            ejecutar_ciclos(
                self.sincronizador,
                5,
                self.detener
            )

        self.sincronizador.ejecutar_ciclo.assert_called_once()
        self.detener.wait.assert_called_once_with(5)

        self.assertIn(
            "sincronizados=1",
            "\n".join(logs.output)
        )

    def test_recuperacion_despues_de_errores(self):
        request = httpx.Request(
            "GET",
            "http://localhost:8000/eventos/pendientes"
        )

        error_http = httpx.HTTPStatusError(
            "Error de prueba",
            request=request,
            response=httpx.Response(503, request=request)
        )

        self.sincronizador.ejecutar_ciclo.side_effect = [
            error_http,
            httpx.ConnectError("Sin conexion"),
            ErrorRespuestaLocal("Respuesta local invalida"),
            ErrorRespuestaCloud("Respuesta Cloud invalida"),
            ResultadoCiclo(1, 1, 0, 0)
        ]

        self.detener.wait.side_effect = [
            False, False, False, False, True
        ]

        ejecutar_ciclos(
            self.sincronizador,
            5,
            self.detener
        )

        self.assertEqual(
            self.sincronizador.ejecutar_ciclo.call_count,
            5
        )

        self.assertEqual(
            self.detener.wait.call_args_list,
            [call(5)] * 5
        )

    def test_cancelacion_del_ciclo(self):
        self.sincronizador.ejecutar_ciclo.side_effect = (
            ReintentoCancelado("Operacion cancelada")
        )

        ejecutar_ciclos(
            self.sincronizador,
            5,
            self.detener
        )

        self.sincronizador.ejecutar_ciclo.assert_called_once()
        self.detener.wait.assert_not_called()

    def test_servicio_detenido_antes_de_iniciar(self):
        self.detener.is_set.return_value = True

        ejecutar_ciclos(
            self.sincronizador,
            5,
            self.detener
        )

        self.sincronizador.ejecutar_ciclo.assert_not_called()
        self.detener.wait.assert_not_called()

    def test_fallo_inesperado_se_propaga(self):
        self.sincronizador.ejecutar_ciclo.side_effect = (
            RuntimeError("Fallo inesperado")
        )

        with self.assertRaises(RuntimeError):
            ejecutar_ciclos(
                self.sincronizador,
                5,
                self.detener
            )

        self.detener.wait.assert_not_called()


class TestServicio(unittest.TestCase):

    def setUp(self):
        self.detener = Event()

        self.config = Configuracion(
            eventos_local_url="http://127.0.0.1:8000",
            http_timeout_seconds=15,
            sync_interval_seconds=5,
            sync_batch_size=100,
            cloud_url="https://api.example.com",
            api_key="clave-de-prueba",
            fog_node_id="fog-1",
            heartbeat_interval_seconds=60
        )

    def crear_clientes(
        self,
        handler_local=None,
        handler_heartbeat=None
    ):
        def responder_local(request):
            return httpx.Response(200, json=[])

        def responder_eventos(request):
            self.fail("No se esperaba enviar eventos")

        def responder_heartbeat(request):
            return httpx.Response(
                200,
                json={
                    "nodo": "fog-1",
                    "estado": "activo"
                }
            )

        clientes = [
            httpx.Client(
                base_url=self.config.eventos_local_url,
                transport=httpx.MockTransport(
                    handler_local or responder_local
                )
            ),
            httpx.Client(
                base_url=self.config.cloud_url,
                transport=httpx.MockTransport(
                    responder_eventos
                )
            ),
            httpx.Client(
                base_url=self.config.cloud_url,
                transport=httpx.MockTransport(
                    handler_heartbeat or responder_heartbeat
                )
            )
        ]

        for cliente in clientes:
            self.addCleanup(cliente.close)

        return clientes

    def test_heartbeat_independiente_de_sincronizacion(self):
        consulta_iniciada = Event()
        heartbeat_recibido = Event()

        def responder_local(request):
            self.assertEqual(
                request.url.path,
                "/eventos/pendientes"
            )

            consulta_iniciada.set()

            try:
                self.assertTrue(
                    heartbeat_recibido.wait(3),
                    "El heartbeat no se ejecuto independientemente"
                )

                return httpx.Response(200, json=[])

            finally:
                self.detener.set()

        def responder_heartbeat(request):
            self.assertTrue(
                consulta_iniciada.wait(3),
                "La sincronizacion no inicio"
            )

            self.assertEqual(request.method, "POST")

            self.assertEqual(
                request.url.path,
                "/heartbeat"
            )

            self.assertEqual(
                request.headers["x-api-key"],
                "clave-de-prueba"
            )

            heartbeat_recibido.set()

            return httpx.Response(
                200,
                json={
                    "nodo": "fog-1",
                    "estado": "activo"
                }
            )

        clientes = self.crear_clientes(
            handler_local=responder_local,
            handler_heartbeat=responder_heartbeat
        )

        with patch(
            "main.httpx.Client",
            side_effect=clientes
        ) as constructor:
            ejecutar_servicio(
                self.config,
                self.detener
            )

        self.assertEqual(constructor.call_count, 3)
        self.assertTrue(heartbeat_recibido.is_set())
        self.assertTrue(self.detener.is_set())

        self.assertTrue(
            all(cliente.is_closed for cliente in clientes)
        )

    def test_heartbeat_finalizado_inesperadamente(self):
        clientes = self.crear_clientes()

        with (
            patch(
                "main.httpx.Client",
                side_effect=clientes
            ),
            patch(
                "main.Heartbeat.ejecutar",
                return_value=None
            )
        ):
            with self.assertRaises(RuntimeError):
                ejecutar_servicio(
                    self.config,
                    self.detener
                )

        self.assertTrue(self.detener.is_set())

        self.assertTrue(
            all(cliente.is_closed for cliente in clientes)
        )

    def test_cierre_ante_fallo_de_sincronizacion(self):
        clientes = self.crear_clientes()

        with (
            patch(
                "main.httpx.Client",
                side_effect=clientes
            ),
            patch(
                "main.ejecutar_ciclos",
                side_effect=RuntimeError(
                    "Fallo inesperado de sincronizacion"
                )
            )
        ):
            with self.assertRaises(RuntimeError):
                ejecutar_servicio(
                    self.config,
                    self.detener
                )

        self.assertTrue(self.detener.is_set())

        self.assertTrue(
            all(cliente.is_closed for cliente in clientes)
        )


class TestMain(unittest.TestCase):

    def test_configuracion_incompleta(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("main.ejecutar_servicio") as servicio
        ):
            resultado = main()

        self.assertEqual(resultado, 1)
        servicio.assert_not_called()

    def test_arranque_con_configuracion_valida(self):
        variables = {
            "CLOUD_URL": "https://api.example.com",
            "API_KEY": "clave-de-prueba"
        }

        with (
            patch.dict(os.environ, variables, clear=True),
            patch("main.signal.signal") as senales,
            patch("main.ejecutar_servicio") as servicio
        ):
            resultado = main()

        self.assertEqual(resultado, 0)
        servicio.assert_called_once()

        config, detener = servicio.call_args.args

        self.assertEqual(config.fog_node_id, "fog-1")

        self.assertEqual(
            config.cloud_url,
            "https://api.example.com"
        )

        self.assertEqual(senales.call_count, 2)
        self.assertIsInstance(detener, Event)

    def test_fallo_del_servicio(self):
        variables = {
            "CLOUD_URL": "https://api.example.com",
            "API_KEY": "clave-de-prueba"
        }

        with (
            patch.dict(os.environ, variables, clear=True),
            patch("main.signal.signal"),
            patch(
                "main.ejecutar_servicio",
                side_effect=RuntimeError(
                    "Fallo inesperado"
                )
            )
        ):
            resultado = main()

        self.assertEqual(resultado, 1)

if __name__ == "__main__":
    unittest.main()