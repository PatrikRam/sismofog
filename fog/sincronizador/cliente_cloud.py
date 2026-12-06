import httpx


class ErrorRespuestaCloud(RuntimeError):
    pass

class ClienteCloud:

    def __init__(
        self,
        cliente_http: httpx.Client,
        api_key: str
    ):
        if cliente_http.base_url.scheme != "https":
            raise ValueError(
                "El cliente Cloud requiere HTTPS"
            )

        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError(
                "La API Key es obligatoria"
            )

        self.cliente_http = cliente_http
        self._api_key = api_key

    @staticmethod
    def _obtener_json(respuesta, codigo_esperado):
        respuesta.raise_for_status()

        if respuesta.status_code != codigo_esperado:
            raise ErrorRespuestaCloud(
                "Codigo HTTP Cloud inesperado"
            )

        try:
            datos = respuesta.json()

        except ValueError as error:
            raise ErrorRespuestaCloud(
                "La respuesta Cloud no contiene JSON valido"
            ) from error

        if not isinstance(datos, dict):
            raise ErrorRespuestaCloud(
                "La respuesta Cloud debe ser un objeto JSON"
            )

        return datos

    @staticmethod
    def _texto_valido(valor):
        return (
            isinstance(valor, str)
            and bool(valor.strip())
            and valor == valor.strip()
            and len(valor) <= 128
        )

    def _post(self, ruta, datos):
        return self.cliente_http.post(
            ruta,
            json=datos,
            headers={"x-api-key": self._api_key},
            follow_redirects=False
        )

    def enviar_evento(self, evento):
        if not isinstance(evento, dict):
            # Se conserva ValueError por el contrato de validacion.
            raise ValueError(  # noqa: TRY004
                "El evento debe ser un diccionario"
            )

        evento_id = evento.get("evento_id")

        if not self._texto_valido(evento_id):
            raise ValueError(
                "Identificador de evento invalido"
            )

        respuesta = self._post(
            "/eventos",
            evento
        )

        datos = self._obtener_json(
            respuesta,
            codigo_esperado=201
        )

        if (
            datos.get("evento_id") != evento_id
            or type(datos.get("duplicado")) is not bool
        ):
            raise ErrorRespuestaCloud(
                "Confirmacion Cloud del evento invalida"
            )

        return datos

    def enviar_heartbeat(
        self,
        nodo,
        pendientes=None,
        detector_activo=None
    ):
        if not self._texto_valido(nodo):
            raise ValueError(
                "Identificador de nodo invalido"
            )

        datos = {"nodo": nodo}

        if pendientes is not None:
            if (
                type(pendientes) is not int
                or pendientes < 0
            ):
                raise ValueError(
                    "Pendientes debe ser un entero no negativo"
                )

            datos["pendientes"] = pendientes

        if detector_activo is not None:
            if not isinstance(detector_activo, bool):
                # Mantiene el contrato de validacion del cliente.
                raise ValueError(
                    "Detector activo debe ser un booleano"
                )

            datos["detector_activo"] = detector_activo

        respuesta = self._post(
            "/heartbeat",
            datos
        )

        confirmacion = self._obtener_json(
            respuesta,
            codigo_esperado=200
        )

        if (
            confirmacion.get("nodo") != nodo
            or confirmacion.get("estado") != "activo"
        ):
            raise ErrorRespuestaCloud(
                "Confirmacion Cloud del heartbeat invalida"
            )

        return confirmacion