import unittest
import httpx
from cliente_local import ClienteLocal, ErrorRespuestaLocal

class TestClienteLocal(unittest.TestCase):

    def crear_cliente(self, handler):
        transporte = httpx.MockTransport(handler)

        cliente_http = httpx.Client(
            base_url="http://127.0.0.1:8000",
            transport=transporte,
            timeout=15
        )

        self.addCleanup(cliente_http.close)

        return ClienteLocal(cliente_http)

    def test_consultar_pendientes(self):
        eventos = [
            {"evento_id": "evento-001", "nodo": "fog-1"},
            {"evento_id": "evento-002", "nodo": "fog-1"}
        ]

        def handler(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(
                request.url.path,
                "/eventos/pendientes"
            )
            self.assertEqual(
                request.url.params["limite"], "50"
            )

            return httpx.Response(200, json=eventos)

        cliente = self.crear_cliente(handler)

        self.assertEqual(
            cliente.consultar_pendientes(limite=50),
            eventos
        )

    def test_sin_eventos_pendientes(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(200, json=[])
        )

        self.assertEqual(
            cliente.consultar_pendientes(), []
        )

    def test_limite_invalido(self):
        cliente = self.crear_cliente(
            lambda request: self.fail(
                "No debe realizarse una solicitud HTTP"
            )
        )

        for limite in [0, -1, 1001, "10", 1.5, True]:
            with self.subTest(limite=limite):
                with self.assertRaises(ValueError):
                    cliente.consultar_pendientes(limite)

    def test_respuesta_no_es_lista(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(
                200, json={"eventos": []}
            )
        )

        with self.assertRaises(ErrorRespuestaLocal):
            cliente.consultar_pendientes()

    def test_evento_invalido(self):
        casos = [
            "evento-invalido",
            {},
            {"evento_id": ""},
            {"evento_id": "   "},
            {"evento_id": 123},
            {"evento_id": "evento/001"},
            {"evento_id": ".."}
        ]

        for evento in casos:
            with self.subTest(evento=evento):
                cliente = self.crear_cliente(
                    lambda request: httpx.Response(
                        200, json=[evento]
                    )
                )

                with self.assertRaises(ErrorRespuestaLocal):
                    cliente.consultar_pendientes()

    def test_json_invalido(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(
                200, text="respuesta no valida"
            )
        )

        with self.assertRaises(ErrorRespuestaLocal):
            cliente.consultar_pendientes()

    def test_codigo_exitoso_inesperado(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(201, json=[])
        )

        with self.assertRaises(ErrorRespuestaLocal):
            cliente.consultar_pendientes()

    def test_error_http(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(500)
        )

        with self.assertRaises(httpx.HTTPStatusError):
            cliente.consultar_pendientes()

    def test_error_conexion(self):
        def handler(request):
            raise httpx.ConnectError(
                "Servicio no disponible",
                request=request
            )

        cliente = self.crear_cliente(handler)

        with self.assertRaises(httpx.ConnectError):
            cliente.consultar_pendientes()

    def test_timeout_consulta(self):
        def handler(request):
            raise httpx.ReadTimeout(
                "Tiempo de espera agotado",
                request=request
            )

        cliente = self.crear_cliente(handler)

        with self.assertRaises(httpx.ReadTimeout):
            cliente.consultar_pendientes()

    def test_marcar_sincronizado(self):
        def handler(request):
            self.assertEqual(request.method, "PATCH")

            self.assertEqual(
                request.url.path,
                "/eventos/evento-001/sincronizado"
            )

            return httpx.Response(
                200,
                json={
                    "evento_id": "evento-001",
                    "sincronizado": True
                }
            )

        cliente = self.crear_cliente(handler)

        self.assertTrue(
            cliente.marcar_sincronizado("evento-001")
        )

    def test_codificar_identificador(self):
        evento_id = "evento 001?#"

        def handler(request):
            self.assertEqual(
                request.url.raw_path,
                b"/eventos/evento%20001%3F%23/sincronizado"
            )

            return httpx.Response(
                200,
                json={
                    "evento_id": evento_id,
                    "sincronizado": True
                }
            )

        cliente = self.crear_cliente(handler)

        self.assertTrue(
            cliente.marcar_sincronizado(evento_id)
        )

    def test_identificador_invalido(self):
        cliente = self.crear_cliente(
            lambda request: self.fail(
                "No debe realizarse una solicitud HTTP"
            )
        )

        for evento_id in ["", " ", None, 123, "/", ".", ".."]:
            with self.subTest(evento_id=evento_id):
                with self.assertRaises(ValueError):
                    cliente.marcar_sincronizado(evento_id)

    def test_confirmacion_invalida(self):
        casos = [
            [],
            {},
            {
                "evento_id": "otro-evento",
                "sincronizado": True
            },
            {
                "evento_id": "evento-001",
                "sincronizado": False
            },
            {
                "evento_id": "evento-001",
                "sincronizado": "true"
            },
            {
                "evento_id": "evento-001",
                "sincronizado": 1
            }
        ]

        for datos in casos:
            with self.subTest(datos=datos):
                cliente = self.crear_cliente(
                    lambda request: httpx.Response(
                        200, json=datos
                    )
                )

                with self.assertRaises(ErrorRespuestaLocal):
                    cliente.marcar_sincronizado("evento-001")

    def test_evento_no_encontrado(self):
        cliente = self.crear_cliente(
            lambda request: httpx.Response(404)
        )

        with self.assertRaises(httpx.HTTPStatusError) as error:
            cliente.marcar_sincronizado("evento-inexistente")

        self.assertEqual(
            error.exception.response.status_code, 404
        )

    def test_timeout_confirmacion(self):
        def handler(request):
            raise httpx.ReadTimeout(
                "Tiempo de espera agotado",
                request=request
            )

        cliente = self.crear_cliente(handler)

        with self.assertRaises(httpx.ReadTimeout):
            cliente.marcar_sincronizado("evento-001")

if __name__ == "__main__":
    unittest.main()