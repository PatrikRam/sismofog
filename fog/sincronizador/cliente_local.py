from urllib.parse import quote

import httpx


class ErrorRespuestaLocal(RuntimeError):
    pass

class ClienteLocal:

    def __init__(self, cliente_http: httpx.Client):
        self.cliente_http = cliente_http

    @staticmethod
    def _obtener_json(respuesta):
        respuesta.raise_for_status()

        if respuesta.status_code != 200:
            raise ErrorRespuestaLocal(
                "Codigo HTTP local inesperado"
            )

        try:
            return respuesta.json()

        except ValueError as error:
            raise ErrorRespuestaLocal(
                "La respuesta local no contiene JSON valido"
            ) from error

    @staticmethod
    def _id_valido(evento_id):
        return (
            isinstance(evento_id, str)
            and bool(evento_id.strip())
            and "/" not in evento_id
            and evento_id not in {".", ".."}
        )

    def consultar_pendientes(self, limite=100):

        if (
            type(limite) is not int
            or not 1 <= limite <= 1000
        ):
            raise ValueError(
                "El limite debe estar entre 1 y 1000"
            )

        respuesta = self.cliente_http.get(
            "/eventos/pendientes",
            params={"limite": limite}
        )

        eventos = self._obtener_json(respuesta)

        if not isinstance(eventos, list):
            raise ErrorRespuestaLocal(
                "Se esperaba una lista de eventos"
            )

        for evento in eventos:

            if not isinstance(evento, dict):
                raise ErrorRespuestaLocal(
                    "Evento recibido con formato invalido"
                )

            if not self._id_valido(evento.get("evento_id")):
                raise ErrorRespuestaLocal(
                    "Evento recibido sin identificador valido"
                )

        return eventos

    def marcar_sincronizado(self, evento_id):

        if not self._id_valido(evento_id):
            raise ValueError(
                "Identificador de evento invalido"
            )

        identificador = quote(evento_id, safe="")

        respuesta = self.cliente_http.patch(
            f"/eventos/{identificador}/sincronizado"
        )

        datos = self._obtener_json(respuesta)

        if (
            not isinstance(datos, dict)
            or datos.get("evento_id") != evento_id
            or datos.get("sincronizado") is not True
        ):
            raise ErrorRespuestaLocal(
                "Confirmacion local de sincronizacion invalida"
            )

        return True
