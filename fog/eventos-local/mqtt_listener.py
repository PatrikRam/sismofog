import json
import logging
from enum import Enum
from threading import Event, Thread
from time import monotonic

import config
import paho.mqtt.client as mqtt

logger = logging.getLogger(__name__)

class ResultadoMQTT(Enum):

    PROCESADO = "procesado"
    DESCARTADO = "descartado"
    REINTENTAR = "reintentar"

class MQTTListener:
    def __init__(self, al_confirmar, al_finalizar):
        self.al_confirmar = al_confirmar
        self.al_finalizar = al_finalizar
        self._detener = Event()
        self._reconectar = Event()
        self._listo = Event()
        self._hilo = None

        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=config.MQTT_CLIENT_ID,
            protocol=mqtt.MQTTv311,
            clean_session=False,
            manual_ack=True
        )

        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.client.on_subscribe = self.on_subscribe

    def esta_listo(self):

        return (
            self._listo.is_set()
            and not self._reconectar.is_set()
            and not self._detener.is_set()
        )

    def iniciar(self):

        if self._hilo is not None and self._hilo.is_alive():
            return

        self._detener.clear()
        self._listo.clear()

        self._hilo = Thread(
            target=self._ejecutar,
            name="sismofog-mqtt",
            daemon=True
        )

        self._hilo.start()

        logger.info("Suscriptor MQTT iniciado")


    def detener(self):

        self._detener.set()
        self._listo.clear()

        if self._hilo is not None:

            self._hilo.join()
            self._hilo = None

        logger.info("Suscriptor MQTT detenido")


    def _ejecutar(self):

        espera = config.MQTT_RECONNECT_MIN_DELAY

        while not self._detener.is_set():

            self._reconectar.clear()
            inicio = monotonic()

            try:

                resultado = self.client.connect(
                    host=config.MQTT_HOST,
                    port=config.MQTT_PORT,
                    keepalive=config.MQTT_KEEPALIVE
                )

                if resultado == mqtt.MQTT_ERR_SUCCESS:

                    while (
                        not self._detener.is_set()
                        and not self._reconectar.is_set()
                    ):

                        resultado = self.client.loop(
                            timeout=1.0
                        )

                        if resultado != mqtt.MQTT_ERR_SUCCESS:
                            break

                else:

                    logger.warning(
                        "No se pudo iniciar conexion MQTT: %s",
                        resultado
                    )

            except OSError as error:

                logger.warning(
                    "Broker MQTT no disponible: %s",
                    error
                )

            except Exception:

                logger.exception(
                    "Fallo interno en el ciclo MQTT"
                )

            finally:

                self._listo.clear()
                self.client.disconnect()

            if self._detener.is_set():
                break

            # Restablecer la espera tras un periodo estable.
            if (
                monotonic() - inicio >= 60
                and not self._reconectar.is_set()
            ):

                espera = config.MQTT_RECONNECT_MIN_DELAY

            logger.info(
                "Reconexion MQTT en %s segundos",
                espera
            )

            if self._detener.wait(espera):
                break

            espera = min(
                espera * 2,
                config.MQTT_RECONNECT_MAX_DELAY
            )

    def on_connect(
        self, client, userdata, flags,
        reason_code, properties
    ):

        self._listo.clear()
        if reason_code.is_failure:
            logger.error(
                "Conexion MQTT rechazada: %s",
                reason_code
            )
            return

        logger.info("Conexion establecida con Mosquitto")

        resultado, _ = client.subscribe([
            (
                config.MQTT_EVENT_CONFIRMED_TOPIC,
                config.MQTT_EVENT_QOS
            ),
            (
                config.MQTT_EVENT_FINISHED_TOPIC,
                config.MQTT_EVENT_QOS
            )
        ])

        if resultado != mqtt.MQTT_ERR_SUCCESS:
            logger.error(
                "No se pudieron solicitar las suscripciones"
            )
            self._reconectar.set()



    def on_subscribe(
        self, client, userdata, mid,
        reason_code_list, properties
    ):

        if (
            len(reason_code_list) != 2
            or any(
                code.is_failure
                or code.value != config.MQTT_EVENT_QOS
                for code in reason_code_list
            )
        ):

            self._listo.clear()

            logger.error(
                "Suscripciones MQTT rechazadas "
                "o QoS incorrecto"
            )

            self._reconectar.set()

        else:

            self._listo.set()

            logger.info(
                "Suscripciones MQTT confirmadas con QoS 1"
            )

    def on_disconnect(
        self, client, userdata, disconnect_flags,
        reason_code, properties
    ):

        self._listo.clear()
        if reason_code.is_failure:
            logger.warning(
                "Conexion MQTT perdida: %s",
                reason_code
            )
        else:
            logger.info("Cliente MQTT desconectado")


    def on_message(self, client, userdata, message):

        if self._reconectar.is_set():
            return

        resultado = self.procesar_resultado(
            message.topic,
            message.payload,
            message.retain
        )

        if resultado == ResultadoMQTT.REINTENTAR:

            logger.warning(
                "Mensaje no confirmado. "
                "Se solicitara una reconexion."
            )

            self._reconectar.set()
            return

        if message.qos > 0:

            respuesta = client.ack(
                message.mid,
                message.qos
            )

            if respuesta != mqtt.MQTT_ERR_SUCCESS:

                logger.warning(
                    "No se pudo enviar ACK MQTT: %s",
                    respuesta
                )

                self._reconectar.set()



    def procesar_mensaje(
        self, topic, payload, retenido=False
    ):

        resultado = self.procesar_resultado(
            topic,
            payload,
            retenido
        )

        return resultado == ResultadoMQTT.PROCESADO


    def procesar_resultado(
        self, topic, payload, retenido=False
    ):

        if retenido:

            logger.warning(
                "Mensaje retenido ignorado"
            )

            return ResultadoMQTT.DESCARTADO

        try:

            datos = json.loads(
                payload.decode("utf-8")
            )

            if not isinstance(datos, dict):
                raise TypeError(
                    "El mensaje debe ser un objeto JSON"
                )

        except (ValueError, UnicodeDecodeError, TypeError):

            logger.warning(
                "Mensaje MQTT invalido"
            )

            return ResultadoMQTT.DESCARTADO

        try:

            if topic == config.MQTT_EVENT_CONFIRMED_TOPIC:

                self.al_confirmar(datos)

            elif topic == config.MQTT_EVENT_FINISHED_TOPIC:

                self.al_finalizar(datos)

            else:

                logger.warning(
                    "Topic MQTT no reconocido: %s",
                    topic
                )

                return ResultadoMQTT.DESCARTADO

        except ValueError as error:

            logger.warning(
                "Evento MQTT rechazado: %s",
                error
            )

            return ResultadoMQTT.DESCARTADO

        except Exception:

            logger.exception(
                "Fallo interno al procesar evento MQTT"
            )

            return ResultadoMQTT.REINTENTAR

        logger.info(
            "Evento MQTT procesado: %s | %s",
            topic,
            datos.get("evento_id")
        )

        return ResultadoMQTT.PROCESADO

