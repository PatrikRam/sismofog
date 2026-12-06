import unittest

import httpx
from cliente_detector import ClienteDetector


class TestClienteDetector(unittest.TestCase):

    def consultar(self, handler):
        with httpx.Client(
            base_url="http://detector:8081",
            transport=httpx.MockTransport(handler),
            timeout=3
        ) as cliente:
            return ClienteDetector(cliente).consultar_estado()

    def test_detector_activo(self):
        def handler(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.path, "/health")

            return httpx.Response(
                200,
                json={"detector_activo": True}
            )

        self.assertIs(self.consultar(handler), True)

    def test_detector_inactivo(self):
        resultado = self.consultar(
            lambda request: httpx.Response(
                503,
                json={"detector_activo": False}
            )
        )

        self.assertIs(resultado, False)

    def test_estado_falso(self):
        resultado = self.consultar(
            lambda request: httpx.Response(
                200,
                json={"detector_activo": False}
            )
        )

        self.assertIs(resultado, False)

    def test_detector_no_disponible(self):
        def handler(request):
            raise httpx.ConnectError(
                "Detector no disponible",
                request=request
            )

        self.assertIs(self.consultar(handler), False)

    def test_timeout(self):
        def handler(request):
            raise httpx.ReadTimeout(
                "Tiempo agotado",
                request=request
            )

        self.assertIs(self.consultar(handler), False)

    def test_json_invalido(self):
        resultado = self.consultar(
            lambda request: httpx.Response(
                200, text="Respuesta invalida"
            )
        )

        self.assertIs(resultado, False)

    def test_respuesta_inesperada(self):
        resultado = self.consultar(
            lambda request: httpx.Response(404)
        )

        self.assertIs(resultado, False)

    def test_estado_invalido(self):
        casos = [
            {},
            [],
            {"detector_activo": "true"},
            {"detector_activo": 1},
            {"detector_activo": None}
        ]

        for datos in casos:
            with self.subTest(datos=datos):
                resultado = self.consultar(
                    lambda request, datos=datos: httpx.Response(
                        200, json=datos
                    )
                )

                self.assertIs(resultado, False)

if __name__ == "__main__":
    unittest.main()