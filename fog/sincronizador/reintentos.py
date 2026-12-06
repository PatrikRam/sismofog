import logging
import math
from threading import Event

import httpx

logger = logging.getLogger(__name__)

class ReintentoCancelado(RuntimeError):
    pass

def es_error_transitorio(error):

    if isinstance(
        error,
        (
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.RemoteProtocolError
        )
    ):
        return True

    if isinstance(error, httpx.HTTPStatusError):
        codigo = error.response.status_code

        return (
            codigo in {408, 429}
            or 500 <= codigo <= 599
        )

    return False

def ejecutar_con_reintentos(
    operacion,
    *,
    max_intentos=3,
    espera_inicial=5,
    espera_maxima=60,
    detener=None
):

    if type(max_intentos) is not int or max_intentos < 1:
        raise ValueError(
            "max_intentos debe ser un entero positivo"
        )

    if (
        not math.isfinite(espera_inicial)
        or not math.isfinite(espera_maxima)
        or espera_inicial <= 0
        or espera_maxima < espera_inicial
    ):
        raise ValueError(
            "Configuracion de espera invalida"
        )

    if detener is None:
        detener = Event()

    espera = espera_inicial

    for intento in range(1, max_intentos + 1):

        if detener.is_set():
            raise ReintentoCancelado(
                "Operacion cancelada"
            )

        try:
            return operacion()

        except Exception as error:

            if not es_error_transitorio(error):
                raise

            if intento == max_intentos:
                raise

            logger.warning(
                "Fallo transitorio: %s. "
                "Intento %s/%s. "
                "Reintento en %s segundos",
                type(error).__name__,
                intento,
                max_intentos,
                espera
            )

            if detener.wait(espera):
                raise ReintentoCancelado(
                    "Reintento cancelado"
                ) from error

            espera = min(
                espera * 2,
                espera_maxima
            )