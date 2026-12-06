from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Response
from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    StrictBool,
    field_validator
)

from outbox import Outbox
from panel import router as panel_router
from alarma import Alarma

import config
from mqtt_listener import MQTTListener
from datetime import datetime, timezone

class Evento(BaseModel):
    evento_id: str = Field(min_length=1, pattern=r"\S")
    nodo: str = Field(min_length=1)
    inicio: AwareDatetime
    duracion_s: float = Field(ge=0, allow_inf_nan=False)
    celulares: list[str] = Field(min_length=2)
    pga_max: float = Field(ge=0, allow_inf_nan=False)
    r_max: float = Field(ge=0, allow_inf_nan=False)
    interrumpido: bool | None = None

class Alerta(BaseModel):
    evento_id: str = Field(min_length=1, pattern=r"\S")
    celulares: list[str] = Field(min_length=2)


def validar_celulares_mqtt(celulares):

    normalizados = [
        celular.strip()
        for celular in celulares
    ]

    if any(not celular for celular in normalizados):
        raise ValueError(
            "Los identificadores no pueden estar vacios"
        )

    if len(set(normalizados)) != len(normalizados):
        raise ValueError(
            "No se permiten celulares duplicados"
        )

    if len(normalizados) < 2:
        raise ValueError(
            "Se requieren dos celulares distintos"
        )

    return normalizados


class EventoConfirmadoMQTT(Alerta):

    nodo: str = Field(min_length=1, pattern=r"\S")
    inicio: AwareDatetime

    pga_max: float = Field(
        ge=0, allow_inf_nan=False, strict=True
    )

    r_max: float = Field(
        ge=0, allow_inf_nan=False, strict=True
    )

    @field_validator("celulares")
    @classmethod
    def validar_celulares(cls, celulares):

        return validar_celulares_mqtt(celulares)


class EventoFinalizadoMQTT(Evento):

    nodo: str = Field(min_length=1, pattern=r"\S")

    duracion_s: float = Field(
        ge=0, allow_inf_nan=False, strict=True
    )

    pga_max: float = Field(
        ge=0, allow_inf_nan=False, strict=True
    )

    r_max: float = Field(
        ge=0, allow_inf_nan=False, strict=True
    )

    interrumpido: StrictBool

    @field_validator("celulares")
    @classmethod
    def validar_celulares(cls, celulares):

        return validar_celulares_mqtt(celulares)


def ahora_utc():

    return datetime.now(timezone.utc)


def validar_vigencia_alerta(alerta):

    antiguedad = (
        ahora_utc() - alerta.inicio
    ).total_seconds()

    if antiguedad > config.MQTT_ALERT_MAX_AGE_SECONDS:

        raise ValueError(
            "Evento confirmado demasiado antiguo"
        )

    if antiguedad < -config.MQTT_ALERT_FUTURE_TOLERANCE_SECONDS:

        raise ValueError(
            "Evento confirmado con fecha futura"
        )


def activar_alerta_local(alarma, alerta: Alerta):

    celulares = list(dict.fromkeys(
        celular.strip()
        for celular in alerta.celulares
        if celular.strip()
    ))

    if len(celulares) < 2:
        raise ValueError(
            "Se requieren dos celulares distintos"
        )

    return alarma.activar(
        alerta.evento_id,
        celulares
    )

def guardar_evento_local(outbox, evento: Evento):

    datos = evento.model_dump(
        mode="json",
        exclude_none=True
    )

    return outbox.guardar(datos)


def crear_app(ruta_db=None):

    @asynccontextmanager
    async def lifespan(app: FastAPI):

        app.state.outbox = Outbox(ruta_db)
        app.state.alarma = Alarma(duracion=10)


        def al_confirmar(datos):

            alerta = EventoConfirmadoMQTT.model_validate(
                datos
            )

            validar_vigencia_alerta(alerta)

            activar_alerta_local(
                app.state.alarma,
                alerta
            )

        def al_finalizar(datos):

            evento = EventoFinalizadoMQTT.model_validate(
                datos
            )

            guardar_evento_local(
                app.state.outbox,
                evento
            )

        listener = MQTTListener(
            al_confirmar=al_confirmar,
            al_finalizar=al_finalizar
        )

        app.state.mqtt_listener = listener

        mqtt_habilitado = config.MQTT_ENABLED
        app.state.mqtt_habilitado = mqtt_habilitado

        try:
            if mqtt_habilitado:
                listener.iniciar()

            yield

        finally:
            if mqtt_habilitado:
                listener.detener()

    app = FastAPI(
        title="SismoFog - Eventos locales",
        version="1.0.0",
        lifespan=lifespan
    )


    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/mqtt/estado")
    def estado_mqtt():

        habilitado = app.state.mqtt_habilitado

        listo = (
            habilitado
            and app.state.mqtt_listener.esta_listo()
        )

        if not habilitado:
            estado = "deshabilitado"

        elif listo:
            estado = "listo"

        else:
            estado = "no_disponible"

        return {
            "habilitado": habilitado,
            "listo": listo,
            "estado": estado
        }

    @app.post("/eventos", status_code=201)
    def recibir_evento(evento: Evento, response: Response):

        try:
            guardado = guardar_evento_local(
                app.state.outbox,
                evento
            )

        except ValueError as error:
            raise HTTPException(
                status_code=409,
                detail=str(error)
            ) from error

        if not guardado:
            response.status_code = 200

        return {
            "evento_id": evento.evento_id,
            "guardado": guardado
        }


    @app.get("/eventos")
    def listar_eventos(
        limite: int = Query(default=100, ge=1, le=1000)
    ):
        return app.state.outbox.listar(limite)

    @app.get("/eventos/pendientes")
    def eventos_pendientes(
        limite: int = Query(default=100, ge=1, le=1000)
    ):
        return app.state.outbox.pendientes(limite)

    @app.patch("/eventos/{evento_id}/sincronizado")
    def sincronizar_evento(evento_id: str):
        actualizado = app.state.outbox.marcar_sincronizado(
            evento_id
        )

        if not actualizado:
            raise HTTPException(
                status_code=404,
                detail="Evento no encontrado"
            )

        return {
            "evento_id": evento_id,
            "sincronizado": True
        }


    @app.post("/alertas")
    def recibir_alerta(alerta: Alerta):

        try:
            activada = activar_alerta_local(
                app.state.alarma,
                alerta
            )

        except ValueError as error:
            raise HTTPException(
                status_code=422,
                detail=str(error)
            ) from error

        return {
            "evento_id": alerta.evento_id,
            "activada": activada
        }

    @app.get("/alertas")
    def consultar_alerta():
        return app.state.alarma.estado()


    app.include_router(panel_router)
    
    return app


app = crear_app()
