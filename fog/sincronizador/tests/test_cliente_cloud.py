import json
import unittest

import httpx
from cliente_cloud import ClienteCloud, ErrorRespuestaCloud


class TestClienteCloud(unittest.TestCase):

    def setUp(self):
        self.evento = {
            "evento_id": "evento-001",
            "nodo": "fog-1",
            "inicio": "2026-12-05T20:00:00Z",
            "duracion_s": 3.1,
            "celulares": ["A", "C"],
            "pga_max": 0.42,
            "r_max": 5.6,
            "interrumpido": False
        }

    def crear_cliente(
        self,
        handler,
        base_url="https://api.example.com",
        api_key="clave-de-prueba"
    ):
        cliente_http = httpx.Client(
            base_url=base_url,
            transport=httpx.MockTransport(handler),
            timeout=15,
            follow_redirects=True
        )

        self.addCleanup(cliente_http.close)

        return ClienteCloud(cliente_http, api_key)

    def test_enviar_evento_nuevo(self):
        def handler(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.url.path, "/eventos")

            self.assertEqual(
                request.headers["x-api-key"],
                "clave-de-prueba"
            )

            self.assertEqual(
                json.loads(request.content),
                self.evento
            )

            return httpx.Response(
                201,
                json={
                    "evento_id": "evento-001",
                    "duplicado": False
                }
            )

        cliente = self.crear_cliente(handler)

        resultado = cliente.enviar_evento(self.evento)

        self.assertEqual(
            resultado["evento_id"], "evento-001"
        )
        self.assertIs(resultado["duplicado"], False)

    def test_evento_duplicado(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(
                201,
                json={
                    "evento_id": "evento-001",
                    "duplicado": True
                }
            )
        )

        resultado = cliente.enviar_evento(self.evento)

        self.assertIs(resultado["duplicado"], True)

    def test_evento_invalido(self):
        cliente = self.crear_cliente(
            lambda request: self.fail(
                "No debe realizarse una solicitud HTTP"
            )
        )

        casos = [
            None,
            [],
            "evento",
            {},
            {"evento_id": ""},
            {"evento_id": 123},
            {"evento_id": "   "},
            {"evento_id": " evento-001 "},
            {"evento_id": "a" * 129}
        ]

        for evento in casos:
            with self.subTest(evento=evento), self.assertRaises(ValueError):
                cliente.enviar_evento(evento)

    def test_codigo_evento_inesperado(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(
                200,
                json={
                    "evento_id": "evento-001",
                    "duplicado": False
                }
            )
        )

        with self.assertRaises(ErrorRespuestaCloud):
            cliente.enviar_evento(self.evento)

    def test_json_invalido(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(
                201, text="respuesta invalida"
            )
        )

        with self.assertRaises(ErrorRespuestaCloud):
            cliente.enviar_evento(self.evento)

    def test_respuesta_no_es_objeto(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(
                201, json=[]
            )
        )

        with self.assertRaises(ErrorRespuestaCloud):
            cliente.enviar_evento(self.evento)

    def test_confirmacion_evento_invalida(self):
        casos = [
            {},
            {
                "evento_id": "otro-evento",
                "duplicado": False
            },
            {
                "evento_id": "evento-001"
            },
            {
                "evento_id": "evento-001",
                "duplicado": "false"
            },
            {
                "evento_id": "evento-001",
                "duplicado": 0
            }
        ]

        for datos in casos:
            with self.subTest(datos=datos):
                cliente = self.crear_cliente(
                    lambda request, datos=datos: httpx.Response(
                        201, json=datos
                    )
                )

                with self.assertRaises(ErrorRespuestaCloud):
                    cliente.enviar_evento(self.evento)

    def test_errores_http(self):
        for codigo in [400, 401, 403, 404, 429, 500, 503]:
            with self.subTest(codigo=codigo):
                cliente = self.crear_cliente(
                    lambda request, codigo=codigo: httpx.Response(codigo)
                )

                with self.assertRaises(
                    httpx.HTTPStatusError
                ) as error:
                    cliente.enviar_evento(self.evento)

                self.assertEqual(
                    error.exception.response.status_code,
                    codigo
                )

    def test_timeout_evento(self):
        def handler(request):
            raise httpx.ReadTimeout(
                "Tiempo de espera agotado",
                request=request
            )

        cliente = self.crear_cliente(handler)

        with self.assertRaises(httpx.ReadTimeout):
            cliente.enviar_evento(self.evento)

    def test_error_conexion(self):
        def handler(request):
            raise httpx.ConnectError(
                "Cloud no disponible",
                request=request
            )

        cliente = self.crear_cliente(handler)

        with self.assertRaises(httpx.ConnectError):
            cliente.enviar_evento(self.evento)

    def test_no_seguir_redireccion(self):
        solicitudes = []

        def handler(request):
            solicitudes.append(request)

            return httpx.Response(
                307,
                headers={
                    "Location": "https://otro.example.com"
                }
            )

        cliente = self.crear_cliente(handler)

        with self.assertRaises(httpx.HTTPStatusError):
            cliente.enviar_evento(self.evento)

        self.assertEqual(len(solicitudes), 1)

    def test_heartbeat_basico(self):
        def handler(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(
                request.url.path, "/heartbeat"
            )

            self.assertEqual(
                request.headers["x-api-key"],
                "clave-de-prueba"
            )

            self.assertEqual(
                json.loads(request.content),
                {"nodo": "fog-1"}
            )

            return httpx.Response(
                200,
                json={
                    "nodo": "fog-1",
                    "estado": "activo"
                }
            )

        cliente = self.crear_cliente(handler)

        self.assertEqual(
            cliente.enviar_heartbeat("fog-1"),
            {"nodo": "fog-1", "estado": "activo"}
        )

    def test_heartbeat_con_pendientes(self):
        for pendientes in [0, 5]:
            with self.subTest(pendientes=pendientes):

                def handler(request, pendientes=pendientes):
                    self.assertEqual(
                        json.loads(request.content),
                        {
                            "nodo": "fog-1",
                            "pendientes": pendientes
                        }
                    )

                    return httpx.Response(
                        200,
                        json={
                            "nodo": "fog-1",
                            "estado": "activo"
                        }
                    )

                cliente = self.crear_cliente(handler)

                resultado = cliente.enviar_heartbeat(
                    "fog-1", pendientes=pendientes
                )

                self.assertEqual(
                    resultado["estado"], "activo"
                )

    def test_nodo_invalido(self):
        cliente = self.crear_cliente(
            lambda request: self.fail(
                "No debe realizarse una solicitud HTTP"
            )
        )

        for nodo in ["", " ", None, 123, "a" * 129]:
            with self.subTest(nodo=nodo), self.assertRaises(ValueError):
                cliente.enviar_heartbeat(nodo)

    def test_pendientes_invalidos(self):
        cliente = self.crear_cliente(
            lambda request: self.fail(
                "No debe realizarse una solicitud HTTP"
            )
        )

        for pendientes in [-1, "5", 1.5, True]:
            with self.subTest(pendientes=pendientes), self.assertRaises(ValueError):
                cliente.enviar_heartbeat(
                    "fog-1", pendientes=pendientes
                )

    def test_confirmacion_heartbeat_invalida(self):
        casos = [
            {},
            {
                "nodo": "fog-2",
                "estado": "activo"
            },
            {
                "nodo": "fog-1",
                "estado": "inactivo"
            },
            {
                "nodo": "fog-1"
            }
        ]

        for datos in casos:
            with self.subTest(datos=datos):
                cliente = self.crear_cliente(
                    lambda request, datos=datos: httpx.Response(
                        200, json=datos
                    )
                )

                with self.assertRaises(ErrorRespuestaCloud):
                    cliente.enviar_heartbeat("fog-1")

    def test_codigo_heartbeat_inesperado(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(
                201,
                json={
                    "nodo": "fog-1",
                    "estado": "activo"
                }
            )
        )

        with self.assertRaises(ErrorRespuestaCloud):
            cliente.enviar_heartbeat("fog-1")

    def test_https_obligatorio(self):
        with self.assertRaises(ValueError):
            self.crear_cliente(
                lambda request: self.fail(
                    "No debe realizarse una solicitud HTTP"
                ),
                base_url="http://api.example.com"
            )

    def test_api_key_obligatoria(self):
        for api_key in ["", "   ", None]:
            with self.subTest(api_key=api_key), self.assertRaises(ValueError):
                self.crear_cliente(
                    lambda request: self.fail(
                        "No debe realizarse una solicitud HTTP"
                    ),
                    api_key=api_key
                )

    def test_timeout_heartbeat(self):
        def handler(request):
            raise httpx.ReadTimeout(
                "Tiempo de espera agotado",
                request=request
            )

        cliente = self.crear_cliente(handler)

        with self.assertRaises(httpx.ReadTimeout):
            cliente.enviar_heartbeat("fog-1")


    def verificar_payload_heartbeat(self, esperado, **argumentos):
        def handler(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.url.path, "/heartbeat")
            datos = json.loads(request.content)

            self.assertEqual(datos, esperado)

            if "detector_activo" in esperado:
                self.assertIs(
                    datos["detector_activo"],
                    esperado["detector_activo"]
                )

            return httpx.Response(
                200,
                json={
                    "nodo": "fog-1",
                    "estado": "activo"
                }
            )

        cliente = self.crear_cliente(handler)

        resultado = cliente.enviar_heartbeat(
            "fog-1",
            **argumentos
        )

        self.assertEqual(
            resultado,
            {"nodo": "fog-1", "estado": "activo"}
        )

    def test_heartbeat_detector_activo(self):
        self.verificar_payload_heartbeat(
            {"nodo": "fog-1", "detector_activo": True},
            detector_activo=True
        )

    def test_heartbeat_detector_inactivo(self):
        self.verificar_payload_heartbeat(
            {"nodo": "fog-1", "detector_activo": False},
            detector_activo=False
        )

    def test_heartbeat_detector_omitido(self):
        self.verificar_payload_heartbeat(
            {"nodo": "fog-1"},
            detector_activo=None
        )

    def test_heartbeat_detector_y_pendientes(self):
        self.verificar_payload_heartbeat(
            {
                "nodo": "fog-1",
                "pendientes": 5,
                "detector_activo": False
            },
            pendientes=5,
            detector_activo=False
        )

    def test_heartbeat_detector_tipo_invalido(self):
        cliente = self.crear_cliente(
            lambda request: self.fail(
                "No debe realizar una solicitud HTTP"
            )
        )

        for valor in ["true", "false", 0, 1, [], {}]:
            with (
                self.subTest(valor=valor),
                self.assertRaises(ValueError)
            ):
                cliente.enviar_heartbeat(
                    "fog-1",
                    detector_activo=valor
                )

if __name__ == "__main__":
    unittest.main()