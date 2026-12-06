import json
import unittest
import httpx
from cliente_local import ClienteLocal
from cliente_cloud import ClienteCloud, ErrorRespuestaCloud
from sincronizacion import Sincronizador, ResultadoCiclo
from threading import Event
from unittest.mock import Mock, call
from reintentos import ReintentoCancelado

class TestSincronizacion(unittest.TestCase):

    def setUp(self):
        self.pendientes = []
        self.almacenados_cloud = set()
        self.llamadas = []
        self.confirmados_local = set()

    def agregar_eventos(self, *identificadores):
        for evento_id in identificadores:
            self.pendientes.append({
                "evento_id": evento_id,
                "nodo": "fog-1",
                "inicio": "2026-12-05T20:00:00Z",
                "duracion_s": 3.1,
                "celulares": ["A", "C"],
                "pga_max": 0.42,
                "r_max": 5.6,
                "interrumpido": False
            })

    def responder_local(self, request):
        if request.method == "GET":
            self.assertEqual(
                request.url.path,
                "/eventos/pendientes"
            )

            limite = int(request.url.params["limite"])

            return httpx.Response(
                200,
                json=self.pendientes[:limite]
            )

        if request.method == "PATCH":
            evento_id = request.url.path.split("/")[2]

            existe = any(
                evento["evento_id"] == evento_id
                for evento in self.pendientes
            )

            if (
                not existe
                and evento_id not in self.confirmados_local
            ):
                return httpx.Response(404)

            self.confirmados_local.add(evento_id)

            self.pendientes = [
                evento
                for evento in self.pendientes
                if evento["evento_id"] != evento_id
            ]

            return httpx.Response(
                200,
                json={
                    "evento_id": evento_id,
                    "sincronizado": True
                }
            )

        return httpx.Response(404)

    def responder_cloud(self, request):
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.url.path, "/eventos")

        evento = json.loads(request.content)
        evento_id = evento["evento_id"]

        duplicado = evento_id in self.almacenados_cloud

        self.almacenados_cloud.add(evento_id)

        return httpx.Response(
            201,
            json={
                "evento_id": evento_id,
                "duplicado": duplicado
            }
        )

    def crear_sincronizador(
        self,
        handler_local=None,
        handler_cloud=None,
        limite=100,
        max_intentos=1,
        detener=None
    ):
        def local(request):
            self.llamadas.append(
                (request.method, request.url.path)
            )

            handler = handler_local or self.responder_local
            return handler(request)

        def cloud(request):
            self.llamadas.append(
                (request.method, request.url.path)
            )

            handler = handler_cloud or self.responder_cloud
            return handler(request)

        http_local = httpx.Client(
            base_url="http://127.0.0.1:8000",
            transport=httpx.MockTransport(local),
            timeout=15
        )

        http_cloud = httpx.Client(
            base_url="https://api.example.com",
            transport=httpx.MockTransport(cloud),
            timeout=15
        )

        self.addCleanup(http_local.close)
        self.addCleanup(http_cloud.close)

        if detener is None:
            detener = Mock(spec=Event)
            detener.is_set.return_value = False
            detener.wait.return_value = False

        self.detener = detener

        return Sincronizador(
            ClienteLocal(http_local),
            ClienteCloud(http_cloud, "clave-de-prueba"),
            limite=limite,
            max_intentos=max_intentos,
            detener=detener
        )

    def test_sin_eventos_pendientes(self):
        sincronizador = self.crear_sincronizador()

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(0, 0, 0)
        )

        self.assertEqual(
            self.llamadas,
            [("GET", "/eventos/pendientes")]
        )

    def test_lote_orden_y_duplicados(self):
        self.agregar_eventos(
            "evento-001",
            "evento-002",
            "evento-003"
        )

        self.almacenados_cloud.add("evento-002")

        sincronizador = self.crear_sincronizador(limite=2)

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(2, 2, 1)
        )

        self.assertEqual(
            self.llamadas,
            [
                ("GET", "/eventos/pendientes"),
                ("POST", "/eventos"),
                ("PATCH", "/eventos/evento-001/sincronizado"),
                ("POST", "/eventos"),
                ("PATCH", "/eventos/evento-002/sincronizado")
            ]
        )

        self.assertEqual(len(self.pendientes), 1)

        self.assertEqual(
            self.pendientes[0]["evento_id"],
            "evento-003"
        )

    def test_limite_invalido(self):
        for limite in [0, -1, 1001, "10", True]:
            with self.subTest(limite=limite):
                with self.assertRaises(ValueError):
                    self.crear_sincronizador(limite=limite)

        self.assertEqual(self.llamadas, [])

    def test_error_consulta_local(self):
        sincronizador = self.crear_sincronizador(
            handler_local=lambda request: httpx.Response(503)
        )

        with self.assertRaises(httpx.HTTPStatusError):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(
            self.llamadas,
            [("GET", "/eventos/pendientes")]
        )

        self.assertEqual(self.almacenados_cloud, set())

    def test_error_cloud_no_confirma(self):
        self.agregar_eventos("evento-001")

        sincronizador = self.crear_sincronizador(
            handler_cloud=lambda request: httpx.Response(500)
        )

        with self.assertRaises(httpx.HTTPStatusError):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(len(self.pendientes), 1)

        self.assertFalse(
            any(
                metodo == "PATCH"
                for metodo, ruta in self.llamadas
            )
        )

    def test_confirmacion_cloud_invalida(self):
        self.agregar_eventos("evento-001")

        sincronizador = self.crear_sincronizador(
            handler_cloud=lambda request: httpx.Response(
                201,
                json={
                    "evento_id": "otro-evento",
                    "duplicado": False
                }
            )
        )

        with self.assertRaises(ErrorRespuestaCloud):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(len(self.pendientes), 1)

        self.assertFalse(
            any(
                metodo == "PATCH"
                for metodo, ruta in self.llamadas
            )
        )

    def test_timeout_cloud_despues_de_guardar(self):
        self.agregar_eventos("evento-001")

        def respuesta_perdida(request):
            self.responder_cloud(request)

            raise httpx.ReadTimeout(
                "Respuesta Cloud perdida",
                request=request
            )

        sincronizador = self.crear_sincronizador(
            handler_cloud=respuesta_perdida
        )

        with self.assertRaises(httpx.ReadTimeout):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(len(self.pendientes), 1)
        self.assertEqual(
            self.almacenados_cloud,
            {"evento-001"}
        )

        sincronizador = self.crear_sincronizador()

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(1, 1, 1)
        )

        self.assertEqual(self.pendientes, [])
        self.assertEqual(len(self.almacenados_cloud), 1)

    def test_error_confirmacion_local(self):
        self.agregar_eventos("evento-001")

        def fallo_patch(request):
            if request.method == "PATCH":
                return httpx.Response(503)

            return self.responder_local(request)

        sincronizador = self.crear_sincronizador(
            handler_local=fallo_patch
        )

        with self.assertRaises(httpx.HTTPStatusError):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(len(self.pendientes), 1)
        self.assertIn(
            "evento-001", self.almacenados_cloud
        )

        sincronizador = self.crear_sincronizador()

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(1, 1, 1)
        )

        self.assertEqual(self.pendientes, [])
        self.assertEqual(len(self.almacenados_cloud), 1)

    def test_timeout_patch_despues_de_confirmar(self):
        self.agregar_eventos("evento-001")

        def respuesta_perdida(request):
            respuesta = self.responder_local(request)

            if request.method == "PATCH":
                raise httpx.ReadTimeout(
                    "Confirmacion local perdida",
                    request=request
                )

            return respuesta

        sincronizador = self.crear_sincronizador(
            handler_local=respuesta_perdida
        )

        with self.assertRaises(httpx.ReadTimeout):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(self.pendientes, [])
        self.assertEqual(len(self.almacenados_cloud), 1)

        sincronizador = self.crear_sincronizador()

        self.assertEqual(
            sincronizador.ejecutar_ciclo(),
            ResultadoCiclo(0, 0, 0)
        )

    def test_fallo_parcial_conserva_progreso(self):
        self.agregar_eventos(
            "evento-001",
            "evento-002"
        )

        def fallo_segundo_evento(request):
            evento = json.loads(request.content)

            if evento["evento_id"] == "evento-002":
                return httpx.Response(500)

            return self.responder_cloud(request)

        sincronizador = self.crear_sincronizador(
            handler_cloud=fallo_segundo_evento
        )

        with self.assertRaises(httpx.HTTPStatusError):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(len(self.pendientes), 1)

        self.assertEqual(
            self.pendientes[0]["evento_id"],
            "evento-002"
        )

        self.assertEqual(
            self.almacenados_cloud,
            {"evento-001"}
        )

        sincronizador = self.crear_sincronizador()

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(1, 1, 0)
        )

        self.assertEqual(self.pendientes, [])
        self.assertEqual(len(self.almacenados_cloud), 2)


    def test_reintento_consulta_local(self):
        self.agregar_eventos("evento-001")

        intentos = 0

        def fallo_temporal(request):
            nonlocal intentos

            if request.method == "GET":
                intentos += 1

                if intentos < 3:
                    return httpx.Response(503)

            return self.responder_local(request)

        sincronizador = self.crear_sincronizador(
            handler_local=fallo_temporal,
            max_intentos=3
        )

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(1, 1, 0, 0)
        )

        self.assertEqual(intentos, 3)
        self.assertEqual(self.pendientes, [])

        self.assertEqual(
            self.detener.wait.call_args_list,
            [call(5), call(10)]
        )

    def test_reintento_cloud_respuesta_perdida(self):
        self.agregar_eventos("evento-001")

        intentos = 0

        def fallo_temporal(request):
            nonlocal intentos

            intentos += 1
            respuesta = self.responder_cloud(request)

            if intentos == 1:
                raise httpx.ReadTimeout(
                    "Respuesta perdida",
                    request=request
                )

            return respuesta

        sincronizador = self.crear_sincronizador(
            handler_cloud=fallo_temporal,
            max_intentos=3
        )

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(1, 1, 1, 0)
        )

        self.assertEqual(intentos, 2)
        self.assertEqual(len(self.almacenados_cloud), 1)
        self.assertEqual(self.pendientes, [])

        self.detener.wait.assert_called_once_with(5)

    def test_reintento_patch_sin_reenviar_cloud(self):
        self.agregar_eventos("evento-001")

        intentos_patch = 0

        def fallo_temporal(request):
            nonlocal intentos_patch

            if request.method == "PATCH":
                intentos_patch += 1

                if intentos_patch == 1:
                    return httpx.Response(503)

            return self.responder_local(request)

        sincronizador = self.crear_sincronizador(
            handler_local=fallo_temporal,
            max_intentos=3
        )

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(1, 1, 0, 0)
        )

        self.assertEqual(intentos_patch, 2)

        self.assertEqual(
            self.llamadas.count(("POST", "/eventos")),
            1
        )

        self.assertEqual(self.pendientes, [])

    def test_reintento_patch_respuesta_perdida(self):
        self.agregar_eventos("evento-001")

        intentos_patch = 0

        def fallo_temporal(request):
            nonlocal intentos_patch

            respuesta = self.responder_local(request)

            if request.method == "PATCH":
                intentos_patch += 1

                if intentos_patch == 1:
                    raise httpx.ReadTimeout(
                        "Confirmacion local perdida",
                        request=request
                    )

            return respuesta

        sincronizador = self.crear_sincronizador(
            handler_local=fallo_temporal,
            max_intentos=3
        )

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(1, 1, 0, 0)
        )

        self.assertEqual(intentos_patch, 2)

        self.assertEqual(
            self.llamadas.count(("POST", "/eventos")),
            1
        )

        self.assertEqual(self.pendientes, [])

        self.assertEqual(
            self.confirmados_local,
            {"evento-001"}
        )

    def test_agotar_reintentos_cloud(self):
        self.agregar_eventos("evento-001")

        sincronizador = self.crear_sincronizador(
            handler_cloud=lambda request: httpx.Response(503),
            max_intentos=3
        )

        with self.assertRaises(httpx.HTTPStatusError):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(
            self.llamadas.count(("POST", "/eventos")),
            3
        )

        self.assertEqual(len(self.pendientes), 1)
        self.assertEqual(self.confirmados_local, set())

        self.assertEqual(
            self.detener.wait.call_args_list,
            [call(5), call(10)]
        )

    def test_eventos_rechazados_no_bloquean_lote(self):
        self.agregar_eventos(
            "evento-001",
            "evento-002",
            "evento-003"
        )

        def rechazar_eventos(request):
            evento = json.loads(request.content)

            if evento["evento_id"] == "evento-001":
                return httpx.Response(400)

            if evento["evento_id"] == "evento-002":
                return httpx.Response(422)

            return self.responder_cloud(request)

        sincronizador = self.crear_sincronizador(
            handler_cloud=rechazar_eventos,
            max_intentos=3
        )

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(3, 1, 0, 2)
        )

        self.assertEqual(
            [evento["evento_id"] for evento in self.pendientes],
            ["evento-001", "evento-002"]
        )

        self.assertEqual(
            self.almacenados_cloud,
            {"evento-003"}
        )

        self.detener.wait.assert_not_called()

    def test_evento_invalido_continua_lote(self):
        self.agregar_eventos(
            "a" * 129,
            "evento-002"
        )

        sincronizador = self.crear_sincronizador(
            max_intentos=3
        )

        resultado = sincronizador.ejecutar_ciclo()

        self.assertEqual(
            resultado,
            ResultadoCiclo(2, 1, 0, 1)
        )

        self.assertEqual(len(self.pendientes), 1)

        self.assertEqual(
            self.almacenados_cloud,
            {"evento-002"}
        )

        self.assertEqual(
            self.llamadas.count(("POST", "/eventos")),
            1
        )

        self.detener.wait.assert_not_called()

    def test_error_autenticacion_interrumpe_lote(self):
        self.agregar_eventos(
            "evento-001",
            "evento-002"
        )

        sincronizador = self.crear_sincronizador(
            handler_cloud=lambda request: httpx.Response(401),
            max_intentos=3
        )

        with self.assertRaises(httpx.HTTPStatusError):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(len(self.pendientes), 2)

        self.assertEqual(
            self.llamadas.count(("POST", "/eventos")),
            1
        )

        self.assertEqual(self.confirmados_local, set())
        self.detener.wait.assert_not_called()

    def test_confirmacion_invalida_no_reintenta(self):
        self.agregar_eventos("evento-001")

        sincronizador = self.crear_sincronizador(
            handler_cloud=lambda request: httpx.Response(
                201,
                json={
                    "evento_id": "otro-evento",
                    "duplicado": False
                }
            ),
            max_intentos=3
        )

        with self.assertRaises(ErrorRespuestaCloud):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(
            self.llamadas.count(("POST", "/eventos")),
            1
        )

        self.assertEqual(len(self.pendientes), 1)
        self.assertEqual(self.confirmados_local, set())

        self.detener.wait.assert_not_called()

    def test_cancelacion_durante_reintento(self):
        self.agregar_eventos("evento-001")

        detener = Mock(spec=Event)
        detener.is_set.return_value = False
        detener.wait.return_value = True

        sincronizador = self.crear_sincronizador(
            handler_cloud=lambda request: httpx.Response(503),
            max_intentos=3,
            detener=detener
        )

        with self.assertRaises(ReintentoCancelado):
            sincronizador.ejecutar_ciclo()

        self.assertEqual(
            self.llamadas.count(("POST", "/eventos")),
            1
        )

        self.assertEqual(len(self.pendientes), 1)
        self.assertEqual(self.confirmados_local, set())

        detener.wait.assert_called_once_with(5)

if __name__ == "__main__":
    unittest.main()