import json
from http.client import HTTPConnection

import pytest
from salud import EstadoDetector, servidor_salud


def test_estado_inicial():
    estado = EstadoDetector()
    assert estado.esta_activo() is False


def test_progreso_y_recuperacion():
    tiempo = [100.0]

    estado = EstadoDetector(
        tiempo_maximo=10.0,
        reloj=lambda: tiempo[0]
    )

    estado.marcar_operativo()
    assert estado.esta_activo() is True

    tiempo[0] = 110.0
    assert estado.esta_activo() is True

    tiempo[0] = 110.1
    assert estado.esta_activo() is False

    estado.marcar_operativo()
    assert estado.esta_activo() is True

    estado.marcar_no_operativo()
    assert estado.esta_activo() is False


@pytest.mark.parametrize("valor", [0, -1])
def test_umbral_invalido(valor):
    with pytest.raises(ValueError):
        EstadoDetector(tiempo_maximo=valor)


def test_servidor_salud():
    tiempo = [100.0]

    estado = EstadoDetector(
        tiempo_maximo=10.0,
        reloj=lambda: tiempo[0]
    )

    with servidor_salud(
        estado,
        host="127.0.0.1",
        puerto=0
    ) as servidor:

        puerto = servidor.server_address[1]

        def consultar(ruta="/health"):
            conexion = HTTPConnection(
                "127.0.0.1",
                puerto,
                timeout=5
            )

            try:
                conexion.request("GET", ruta)
                respuesta = conexion.getresponse()

                return respuesta.status, respuesta.read()
            finally:
                conexion.close()

        def verificar(codigo, activo):
            status, contenido = consultar()

            assert status == codigo
            assert json.loads(contenido) == {
                "detector_activo": activo
            }

        verificar(503, False)

        estado.marcar_operativo()
        verificar(200, True)

        tiempo[0] = 110.1
        verificar(503, False)

        estado.marcar_operativo()
        verificar(200, True)

        estado.marcar_no_operativo()
        verificar(503, False)

        status, _ = consultar("/inexistente")
        assert status == 404

    assert servidor.socket.fileno() == -1
