import logging
import signal
from threading import Event, Thread
import httpx
from config import cargar_configuracion
from cliente_local import ClienteLocal, ErrorRespuestaLocal
from cliente_cloud import ClienteCloud, ErrorRespuestaCloud
from sincronizacion import Sincronizador
from heartbeat import Heartbeat
from reintentos import ReintentoCancelado

logger = logging.getLogger(__name__)

def ejecutar_ciclos(sincronizador, intervalo, detener):

    logger.info("Servicio de sincronizacion iniciado")

    try:
        while not detener.is_set():

            try:
                resultado = sincronizador.ejecutar_ciclo()

                if resultado.consultados > 0:
                    logger.info(
                        "Ciclo completado: consultados=%s, "
                        "sincronizados=%s, duplicados=%s, "
                        "rechazados=%s",
                        resultado.consultados,
                        resultado.sincronizados,
                        resultado.duplicados,
                        resultado.rechazados
                    )

            except ReintentoCancelado:
                break

            except httpx.HTTPStatusError as error:
                logger.warning(
                    "Ciclo de sincronizacion fallido: HTTP %s",
                    error.response.status_code
                )

            except (
                httpx.HTTPError,
                ErrorRespuestaLocal,
                ErrorRespuestaCloud
            ) as error:
                logger.warning(
                    "Ciclo de sincronizacion fallido: %s",
                    type(error).__name__
                )

            if detener.wait(intervalo):
                break

    finally:
        logger.info("Servicio de sincronizacion detenido")

def ejecutar_servicio(config, detener):

    with (
        httpx.Client(
            base_url=config.eventos_local_url,
            timeout=config.http_timeout_seconds,
            follow_redirects=False
        ) as http_local,

        httpx.Client(
            base_url=config.cloud_url,
            timeout=config.http_timeout_seconds,
            follow_redirects=False
        ) as http_cloud_eventos,

        httpx.Client(
            base_url=config.cloud_url,
            timeout=config.http_timeout_seconds,
            follow_redirects=False
        ) as http_cloud_heartbeat
    ):

        cliente_local = ClienteLocal(http_local)

        cliente_cloud_eventos = ClienteCloud(
            http_cloud_eventos,
            config.api_key
        )

        cliente_cloud_heartbeat = ClienteCloud(
            http_cloud_heartbeat,
            config.api_key
        )

        sincronizador = Sincronizador(
            cliente_local,
            cliente_cloud_eventos,
            limite=config.sync_batch_size,
            detener=detener
        )

        heartbeat = Heartbeat(
            cliente_cloud_heartbeat,
            config.fog_node_id,
            intervalo=config.heartbeat_interval_seconds,
            detener=detener
        )

        fallos_heartbeat = []

        def ejecutar_heartbeat():
            try:
                heartbeat.ejecutar()

                if not detener.is_set():
                    raise RuntimeError(
                        "Heartbeat finalizado inesperadamente"
                    )

            except Exception as error:
                fallos_heartbeat.append(type(error).__name__)

                logger.error(
                    "Fallo inesperado del heartbeat: %s",
                    type(error).__name__
                )

                detener.set()

        hilo_heartbeat = Thread(
            target=ejecutar_heartbeat,
            name="heartbeat"
        )

        hilo_heartbeat.start()

        try:
            ejecutar_ciclos(
                sincronizador,
                config.sync_interval_seconds,
                detener
            )

        finally:
            detener.set()
            hilo_heartbeat.join()

        if fallos_heartbeat:
            raise RuntimeError(
                "El servicio de heartbeat fallo"
            )

def main():

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s: %(message)s"
        )
    )

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    try:
        config = cargar_configuracion(
            exigir_cloud=True
        )

    except ValueError:
        logger.error(
            "Configuracion invalida o incompleta. "
            "Revise las variables de entorno"
        )

        return 1

    detener = Event()

    def solicitar_detencion(signum, frame):
        detener.set()

    signal.signal(
        signal.SIGINT,
        solicitar_detencion
    )

    signal.signal(
        signal.SIGTERM,
        solicitar_detencion
    )

    logger.info(
        "Sincronizador iniciado para nodo %r",
        config.fog_node_id
    )

    try:
        ejecutar_servicio(config, detener)

    except Exception as error:
        logger.error(
            "Fallo inesperado del sincronizador: %s",
            type(error).__name__
        )

        return 1

    finally:
        logger.info("Sincronizador detenido")

    return 0

if __name__ == "__main__":
    raise SystemExit(main())