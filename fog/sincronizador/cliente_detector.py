import logging

import httpx

logger = logging.getLogger(__name__)

class ClienteDetector:

    def __init__(self, cliente: httpx.Client):
        self.cliente = cliente

    def consultar_estado(self):
        try:
            respuesta = self.cliente.get("/health")

            if respuesta.status_code == 503:
                return False

            if respuesta.status_code != 200:
                logger.warning(
                    "Respuesta inesperada del detector: HTTP %s",
                    respuesta.status_code
                )
                return False

            datos = respuesta.json()

        except (httpx.HTTPError, ValueError) as error:
            logger.warning(
                "No se pudo consultar la salud del detector: %s",
                type(error).__name__
            )
            return False

        return (
            isinstance(datos, dict)
            and datos.get("detector_activo") is True
        )