import logging
from dataclasses import dataclass
from threading import Event

import httpx
from cliente_cloud import ClienteCloud
from cliente_local import ClienteLocal
from reintentos import ejecutar_con_reintentos

logger = logging.getLogger(__name__)

class EventoRechazado(RuntimeError):
    pass

@dataclass(frozen=True)
class ResultadoCiclo:
    consultados: int
    sincronizados: int
    duplicados: int
    rechazados: int = 0

class Sincronizador:

    def __init__(
        self,
        cliente_local: ClienteLocal,
        cliente_cloud: ClienteCloud,
        limite=100,
        *,
        detener=None,
        max_intentos=3
    ):
        if type(limite) is not int or not 1 <= limite <= 1000:
            raise ValueError(
                "El limite debe estar entre 1 y 1000"
            )

        if type(max_intentos) is not int or max_intentos < 1:
            raise ValueError(
                "max_intentos debe ser un entero positivo"
            )

        self.cliente_local = cliente_local
        self.cliente_cloud = cliente_cloud
        self.limite = limite
        self.max_intentos = max_intentos

        self.detener = (
            detener if detener is not None else Event()
        )

    def _reintentar(self, operacion):
        return ejecutar_con_reintentos(
            operacion,
            max_intentos=self.max_intentos,
            detener=self.detener
        )

    def sincronizar_evento(self, evento):

        try:
            confirmacion = self._reintentar(
                lambda: self.cliente_cloud.enviar_evento(
                    evento
                )
            )

        except httpx.HTTPStatusError as error:
            codigo = error.response.status_code

            if codigo in {400, 422}:
                raise EventoRechazado(
                    f"HTTP {codigo}"
                ) from error

            raise

        except ValueError as error:
            raise EventoRechazado(
                "Datos del evento invalidos"
            ) from error

        self._reintentar(
            lambda: self.cliente_local.marcar_sincronizado(
                evento["evento_id"]
            )
        )

        return confirmacion["duplicado"]

    def ejecutar_ciclo(self):

        eventos = self._reintentar(
            lambda: self.cliente_local.consultar_pendientes(
                limite=self.limite
            )
        )

        sincronizados = 0
        duplicados = 0
        rechazados = 0

        for evento in eventos:

            try:
                duplicado = self.sincronizar_evento(evento)

            except EventoRechazado as error:
                rechazados += 1

                logger.error(
                    "Evento %r rechazado: %s. "
                    "Se conserva pendiente",
                    evento["evento_id"],
                    error
                )

                continue

            sincronizados += 1

            if duplicado:
                duplicados += 1

        return ResultadoCiclo(
            consultados=len(eventos),
            sincronizados=sincronizados,
            duplicados=duplicados,
            rechazados=rechazados
        )