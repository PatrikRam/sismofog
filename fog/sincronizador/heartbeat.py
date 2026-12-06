import logging
import math
from threading import Event
from time import monotonic

import httpx
from cliente_cloud import ClienteCloud, ErrorRespuestaCloud
from cliente_detector import ClienteDetector
from reintentos import ReintentoCancelado, ejecutar_con_reintentos

logger = logging.getLogger(__name__)

class Heartbeat:

    def __init__(
        self,
        cliente_cloud: ClienteCloud,
        nodo: str,
        intervalo=60,
        *,
        detener=None,
        max_intentos=3,
        cliente_detector: ClienteDetector | None = None
    ):
        if (
            not isinstance(nodo, str)
            or not nodo.strip()
            or nodo != nodo.strip()
            or len(nodo) > 128
        ):
            raise ValueError(
                "Identificador de nodo invalido"
            )

        if not math.isfinite(intervalo) or intervalo <= 0:
            raise ValueError(
                "El intervalo debe ser positivo y finito"
            )

        if type(max_intentos) is not int or max_intentos < 1:
            raise ValueError(
                "max_intentos debe ser un entero positivo"
            )

        self.cliente_cloud = cliente_cloud
        self.cliente_detector = cliente_detector
        self.nodo = nodo
        self.intervalo = intervalo
        self.max_intentos = max_intentos

        self.detener = (
            detener if detener is not None else Event()
        )

    def _enviar_intento(self):
        if self.cliente_detector is None:
            return self.cliente_cloud.enviar_heartbeat(
                self.nodo
            )

        detector_activo = self.cliente_detector.consultar_estado()

        return self.cliente_cloud.enviar_heartbeat(
            self.nodo,
            detector_activo=detector_activo
        )

    def enviar_una_vez(self):
        confirmacion = ejecutar_con_reintentos(
            self._enviar_intento,
            max_intentos=self.max_intentos,
            detener=self.detener
        )

        logger.info(
            "Heartbeat confirmado para nodo %r",
            self.nodo
        )

        return confirmacion

    def ejecutar(self):

        logger.info("Servicio de heartbeat iniciado")

        try:
            while not self.detener.is_set():

                inicio = monotonic()

                try:
                    self.enviar_una_vez()

                except ReintentoCancelado:
                    break

                except httpx.HTTPStatusError as error:
                    logger.warning(
                        "Heartbeat fallido: HTTP %s",
                        error.response.status_code
                    )

                except (
                    httpx.HTTPError,
                    ErrorRespuestaCloud
                ) as error:
                    logger.warning(
                        "Heartbeat fallido: %s",
                        type(error).__name__
                    )

                transcurrido = monotonic() - inicio

                espera = max(
                    0,
                    self.intervalo - transcurrido
                )

                if self.detener.wait(espera):
                    break

        finally:
            logger.info("Servicio de heartbeat detenido")