from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Response
from pydantic import AwareDatetime, BaseModel, Field

from outbox import Outbox
from panel import router as panel_router
from alarma import Alarma


class Evento(BaseModel):
    evento_id: str = Field(min_length=1, pattern=r"\S")
    nodo: str = Field(min_length=1)
    inicio: AwareDatetime
    duracion_s: float = Field(ge=0, allow_inf_nan=False)
    celulares: list[str] = Field(min_length=2)
    pga_max: float = Field(ge=0, allow_inf_nan=False)
    r_max: float = Field(ge=0, allow_inf_nan=False)

class Alerta(BaseModel):
    evento_id: str = Field(min_length=1, pattern=r"\S")
    celulares: list[str] = Field(min_length=2)

def crear_app(ruta_db=None):

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.outbox = Outbox(ruta_db)
        app.state.alarma = Alarma(duracion=10)
        yield

    app = FastAPI(
        title="SismoFog - Eventos locales",
        version="1.0.0",
        lifespan=lifespan
    )

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/eventos", status_code=201)
    def recibir_evento(evento: Evento, response: Response):
        datos = evento.model_dump(mode="json")

        try:
            guardado = app.state.outbox.guardar(datos)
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
        celulares = list(dict.fromkeys(
            celular.strip()
            for celular in alerta.celulares
            if celular.strip()
        ))

        if len(celulares) < 2:
            raise HTTPException(
                status_code=422,
                detail="Se requieren dos celulares distintos"
            )

        activada = app.state.alarma.activar(
            alerta.evento_id,
            celulares
        )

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
