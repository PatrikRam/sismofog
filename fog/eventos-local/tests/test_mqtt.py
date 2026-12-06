import json
import unittest
import sqlite3

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import config

from main import crear_app
from mqtt_listener import MQTTListener, ResultadoMQTT
from datetime import datetime, timedelta
import paho.mqtt.client as mqtt

class TestMQTT(unittest.TestCase):

    def setUp(self):

        temporal = self.enterContext(
            TemporaryDirectory()
        )

        self.ruta_db = Path(temporal) / "eventos.db"

        self.enterContext(
            patch("config.MQTT_ENABLED", False)
        )

        self.reloj = self.enterContext(
            patch("alarma.monotonic", return_value=100)
        )

        self.app = crear_app(self.ruta_db)

        self.client = self.enterContext(
            TestClient(self.app)
        )

        self.listener = self.app.state.mqtt_listener

        self.confirmado = {
            "evento_id": "fog-1-mqtt-prueba-001",
            "nodo": "fog-1",
            "inicio": "2026-12-05T17:00:45.536Z",
            "celulares": ["B", "C"],
            "pga_max": 2.478198,
            "r_max": 3.978
        }

        self.finalizado = {
            **self.confirmado,
            "celulares": ["A", "B", "C"],
            "pga_max": 3.293607,
            "r_max": 13.832,
            "duracion_s": 3.26,
            "interrumpido": False
        }

        self.fecha_actual = self.enterContext(
            patch(
                "main.ahora_utc",
                return_value=datetime.fromisoformat(
                    self.confirmado["inicio"]
                )
            )
        )

    def enviar(self, topic, datos, retenido=False):

        payload = json.dumps(datos).encode("utf-8")

        return self.listener.procesar_mensaje(
            topic,
            payload,
            retenido
        )

    def test_evento_confirmado_activa_alarma(self):

        resultado = self.enviar(
            config.MQTT_EVENT_CONFIRMED_TOPIC,
            self.confirmado
        )

        self.assertTrue(resultado)

        estado = self.client.get("/alertas").json()

        self.assertTrue(estado["activa"])
        self.assertEqual(
            estado["evento_id"],
            self.confirmado["evento_id"]
        )
        self.assertEqual(
            estado["celulares"], ["B", "C"]
        )

        self.assertEqual(
            self.client.get("/eventos").json(), []
        )

    def test_evento_finalizado_se_almacena(self):

        resultado = self.enviar(
            config.MQTT_EVENT_FINISHED_TOPIC,
            self.finalizado
        )

        self.assertTrue(resultado)

        pendientes = self.client.get(
            "/eventos/pendientes"
        ).json()

        self.assertEqual(len(pendientes), 1)
        self.assertEqual(
            pendientes[0]["evento_id"],
            self.finalizado["evento_id"]
        )
        self.assertEqual(
            pendientes[0]["celulares"], ["A", "B", "C"]
        )
        self.assertEqual(
            pendientes[0]["duracion_s"], 3.26
        )
        self.assertIs(
            pendientes[0]["interrumpido"], False
        )

        estado = self.client.get("/alertas").json()
        self.assertFalse(estado["activa"])

    def test_flujo_confirmado_y_finalizado(self):

        self.assertTrue(
            self.enviar(
                config.MQTT_EVENT_CONFIRMED_TOPIC,
                self.confirmado
            )
        )

        self.assertTrue(
            self.client.get("/alertas").json()["activa"]
        )

        self.assertTrue(
            self.enviar(
                config.MQTT_EVENT_FINISHED_TOPIC,
                self.finalizado
            )
        )

        pendientes = self.client.get(
            "/eventos/pendientes"
        ).json()

        self.assertEqual(len(pendientes), 1)

        self.assertEqual(
            pendientes[0]["evento_id"],
            self.confirmado["evento_id"]
        )

        self.assertEqual(
            pendientes[0]["celulares"], ["A", "B", "C"]
        )

    def test_confirmado_duplicado(self):

        self.enviar(
            config.MQTT_EVENT_CONFIRMED_TOPIC,
            self.confirmado
        )

        self.reloj.return_value = 105

        self.enviar(
            config.MQTT_EVENT_CONFIRMED_TOPIC,
            self.confirmado
        )

        self.reloj.return_value = 110

        estado = self.client.get("/alertas").json()

        self.assertFalse(estado["activa"])

    def test_finalizado_duplicado(self):

        for _ in range(2):

            self.assertTrue(
                self.enviar(
                    config.MQTT_EVENT_FINISHED_TOPIC,
                    self.finalizado
                )
            )

        historial = self.client.get("/eventos").json()

        self.assertEqual(len(historial), 1)

    def test_finalizado_conflictivo(self):

        self.enviar(
            config.MQTT_EVENT_FINISHED_TOPIC,
            self.finalizado
        )

        modificado = {
            **self.finalizado,
            "duracion_s": 99.0
        }

        resultado = self.enviar(
            config.MQTT_EVENT_FINISHED_TOPIC,
            modificado
        )

        self.assertFalse(resultado)

        pendientes = self.client.get(
            "/eventos/pendientes"
        ).json()

        self.assertEqual(len(pendientes), 1)
        self.assertEqual(
            pendientes[0]["duracion_s"], 3.26
        )

    def test_confirmado_con_sensores_invalidos(self):

        invalido = {
            **self.confirmado,
            "celulares": ["A", "A"]
        }

        resultado = self.enviar(
            config.MQTT_EVENT_CONFIRMED_TOPIC,
            invalido
        )

        self.assertFalse(resultado)

        estado = self.client.get("/alertas").json()

        self.assertFalse(estado["activa"])

    def test_finalizado_con_datos_incompletos(self):

        incompleto = self.finalizado.copy()

        del incompleto["duracion_s"]

        resultado = self.enviar(
            config.MQTT_EVENT_FINISHED_TOPIC,
            incompleto
        )

        self.assertFalse(resultado)

        self.assertEqual(
            self.client.get("/eventos").json(), []
        )

    def test_payload_invalido(self):

        mensajes = [
            b"JSON incorrecto",
            b"[]",
            b"null",
            b"\xff"
        ]

        for payload in mensajes:

            with self.subTest(payload=payload):

                resultado = (
                    self.listener.procesar_mensaje(
                        config.MQTT_EVENT_CONFIRMED_TOPIC,
                        payload
                    )
                )

                self.assertFalse(resultado)

        self.assertFalse(
            self.client.get("/alertas").json()["activa"]
        )

    def test_mensajes_retenidos(self):

        self.assertFalse(
            self.enviar(
                config.MQTT_EVENT_CONFIRMED_TOPIC,
                self.confirmado,
                retenido=True
            )
        )

        self.assertFalse(
            self.enviar(
                config.MQTT_EVENT_FINISHED_TOPIC,
                self.finalizado,
                retenido=True
            )
        )

        self.assertFalse(
            self.client.get("/alertas").json()["activa"]
        )

        self.assertEqual(
            self.client.get("/eventos").json(), []
        )

    def test_topic_desconocido(self):

        resultado = self.enviar(
            "sismo/eventos/desconocido",
            self.confirmado
        )

        self.assertFalse(resultado)

    def test_suscripciones_al_reconectar(self):

        cliente = Mock()

        cliente.subscribe.return_value = (0, 1)

        razon = SimpleNamespace(is_failure=False)

        topics = [
            (
                config.MQTT_EVENT_CONFIRMED_TOPIC,
                config.MQTT_EVENT_QOS
            ),
            (
                config.MQTT_EVENT_FINISHED_TOPIC,
                config.MQTT_EVENT_QOS
            )
        ]

        for _ in range(2):

            self.listener.on_connect(
                cliente,
                None,
                None,
                razon,
                None
            )

        self.assertEqual(
            cliente.subscribe.call_count, 2
        )

        cliente.subscribe.assert_called_with(topics)


    def test_resultado_procesado(self):

        payload = json.dumps(
            self.finalizado
        ).encode("utf-8")

        resultado = self.listener.procesar_resultado(
            config.MQTT_EVENT_FINISHED_TOPIC,
            payload
        )

        self.assertEqual(
            resultado,
            ResultadoMQTT.PROCESADO
        )


    def test_resultado_descartado(self):

        resultado = self.listener.procesar_resultado(
            config.MQTT_EVENT_FINISHED_TOPIC,
            b"JSON incorrecto"
        )

        self.assertEqual(
            resultado,
            ResultadoMQTT.DESCARTADO
        )


    def test_resultado_reintentar_por_fallo_sqlite(self):

        payload = json.dumps(
            self.finalizado
        ).encode("utf-8")

        with patch.object(
            self.app.state.outbox,
            "guardar",
            side_effect=sqlite3.OperationalError(
                "database is locked"
            )
        ):

            with self.assertLogs(
                "mqtt_listener",
                level="ERROR"
            ):

                resultado = (
                    self.listener.procesar_resultado(
                        config.MQTT_EVENT_FINISHED_TOPIC,
                        payload
                    )
                )

        self.assertEqual(
            resultado,
            ResultadoMQTT.REINTENTAR
        )

        self.assertEqual(
            self.client.get("/eventos").json(),
            []
        )


    def test_recuperar_evento_despues_de_fallo(self):

        payload = json.dumps(
            self.finalizado
        ).encode("utf-8")

        with patch.object(
            self.app.state.outbox,
            "guardar",
            side_effect=sqlite3.OperationalError(
                "database is locked"
            )
        ):

            with self.assertLogs(
                "mqtt_listener",
                level="ERROR"
            ):

                resultado = (
                    self.listener.procesar_resultado(
                        config.MQTT_EVENT_FINISHED_TOPIC,
                        payload
                    )
                )

            self.assertEqual(
                resultado,
                ResultadoMQTT.REINTENTAR
            )

        # Simular que SQLite vuelve a estar disponible.

        resultado = self.listener.procesar_resultado(
            config.MQTT_EVENT_FINISHED_TOPIC,
            payload
        )

        self.assertEqual(
            resultado,
            ResultadoMQTT.PROCESADO
        )

        # Simular una entrega duplicada.

        resultado = self.listener.procesar_resultado(
            config.MQTT_EVENT_FINISHED_TOPIC,
            payload
        )

        self.assertEqual(
            resultado,
            ResultadoMQTT.PROCESADO
        )

        pendientes = self.client.get(
            "/eventos/pendientes"
        ).json()

        self.assertEqual(len(pendientes), 1)

        self.assertEqual(
            pendientes[0]["evento_id"],
            self.finalizado["evento_id"]
        )


    def test_confirmado_con_campos_incompletos(self):

        for campo in (
            "nodo", "inicio", "pga_max", "r_max"
        ):

            with self.subTest(campo=campo):

                datos = self.confirmado.copy()
                del datos[campo]

                self.assertFalse(
                    self.enviar(
                        config.MQTT_EVENT_CONFIRMED_TOPIC,
                        datos
                    )
                )

        self.assertFalse(
            self.client.get("/alertas").json()["activa"]
        )


    def test_finalizado_con_celulares_duplicados(self):

        datos = {
            **self.finalizado,
            "celulares": ["A", "A"]
        }

        self.assertFalse(
            self.enviar(
                config.MQTT_EVENT_FINISHED_TOPIC,
                datos
            )
        )

        self.assertEqual(
            self.client.get("/eventos").json(), []
        )


    def test_finalizado_con_interrumpido_invalido(self):

        for valor in (None, "false", 0):

            with self.subTest(valor=valor):

                datos = {
                    **self.finalizado,
                    "interrumpido": valor
                }

                self.assertFalse(
                    self.enviar(
                        config.MQTT_EVENT_FINISHED_TOPIC,
                        datos
                    )
                )

        datos = self.finalizado.copy()
        del datos["interrumpido"]

        self.assertFalse(
            self.enviar(
                config.MQTT_EVENT_FINISHED_TOPIC,
                datos
            )
        )

        self.assertEqual(
            self.client.get("/eventos").json(), []
        )


    def test_confirmado_antiguo(self):

        self.fecha_actual.return_value += timedelta(
            seconds=60
        )

        self.assertFalse(
            self.enviar(
                config.MQTT_EVENT_CONFIRMED_TOPIC,
                self.confirmado
            )
        )

        self.assertFalse(
            self.client.get("/alertas").json()["activa"]
        )


    def test_confirmado_con_fecha_futura(self):

        self.fecha_actual.return_value -= timedelta(
            seconds=5
        )

        self.assertFalse(
            self.enviar(
                config.MQTT_EVENT_CONFIRMED_TOPIC,
                self.confirmado
            )
        )

        self.assertFalse(
            self.client.get("/alertas").json()["activa"]
        )


    def test_finalizado_antiguo_se_almacena(self):

        self.fecha_actual.return_value += timedelta(
            hours=24
        )

        self.assertTrue(
            self.enviar(
                config.MQTT_EVENT_FINISHED_TOPIC,
                self.finalizado
            )
        )

        pendientes = self.client.get(
            "/eventos/pendientes"
        ).json()

        self.assertEqual(len(pendientes), 1)

        self.assertFalse(
            self.client.get("/alertas").json()["activa"]
        )


    def test_metricas_mqtt_invalidas(self):

        escenarios = [
            (
                config.MQTT_EVENT_CONFIRMED_TOPIC,
                self.confirmado
            ),
            (
                config.MQTT_EVENT_FINISHED_TOPIC,
                self.finalizado
            )
        ]

        for topic, evento in escenarios:

            for valor in (-1, "3.5", True):

                with self.subTest(
                    topic=topic, valor=valor
                ):

                    datos = {
                        **evento,
                        "pga_max": valor
                    }

                    self.assertFalse(
                        self.enviar(topic, datos)
                    )

        self.assertEqual(
            self.client.get("/eventos").json(), []
        )

        self.assertFalse(
            self.client.get("/alertas").json()["activa"]
        )


    def test_fecha_sin_zona_horaria(self):

        escenarios = [
            (
                config.MQTT_EVENT_CONFIRMED_TOPIC,
                self.confirmado
            ),
            (
                config.MQTT_EVENT_FINISHED_TOPIC,
                self.finalizado
            )
        ]

        for topic, evento in escenarios:

            datos = {
                **evento,
                "inicio": "2026-12-05T17:00:45"
            }

            self.assertFalse(
                self.enviar(topic, datos)
            )

        self.assertEqual(
            self.client.get("/eventos").json(), []
        )

        self.assertFalse(
            self.client.get("/alertas").json()["activa"]
        )


    def crear_mensaje_mqtt(self, datos, qos=1):

        return SimpleNamespace(
            topic=config.MQTT_EVENT_FINISHED_TOPIC,
            payload=json.dumps(datos).encode("utf-8"),
            retain=False,
            qos=qos,
            mid=25
        )


    def test_ack_despues_de_guardar(self):

        cliente = Mock()

        def confirmar(mid, qos):

            # Comprobar que SQLite ya contiene el evento
            # cuando se solicita el ACK.
            pendientes = self.app.state.outbox.pendientes()

            self.assertEqual(len(pendientes), 1)

            self.assertEqual(
                pendientes[0]["evento_id"],
                self.finalizado["evento_id"]
            )

            return mqtt.MQTT_ERR_SUCCESS

        cliente.ack.side_effect = confirmar

        mensaje = self.crear_mensaje_mqtt(
            self.finalizado
        )

        self.listener.on_message(
            cliente, None, mensaje
        )

        cliente.ack.assert_called_once_with(25, 1)

        self.assertFalse(
            self.listener._reconectar.is_set()
        )


    def test_ack_mensaje_descartado(self):

        cliente = Mock()
        cliente.ack.return_value = mqtt.MQTT_ERR_SUCCESS

        mensaje = self.crear_mensaje_mqtt(
            {"evento_id": "incompleto"}
        )

        self.listener.on_message(
            cliente, None, mensaje
        )

        cliente.ack.assert_called_once_with(25, 1)

        self.assertEqual(
            self.client.get("/eventos").json(), []
        )


    def test_sin_ack_ante_fallo_sqlite(self):

        cliente = Mock()

        mensaje = self.crear_mensaje_mqtt(
            self.finalizado
        )

        with patch.object(
            self.app.state.outbox,
            "guardar",
            side_effect=sqlite3.OperationalError(
                "database is locked"
            )
        ):

            with self.assertLogs(
                "mqtt_listener",
                level="WARNING"
            ):

                self.listener.on_message(
                    cliente, None, mensaje
                )

        cliente.ack.assert_not_called()

        self.assertTrue(
            self.listener._reconectar.is_set()
        )

        self.assertEqual(
            self.client.get("/eventos").json(), []
        )


    def test_reconexion_ante_fallo_ack(self):

        cliente = Mock()

        cliente.ack.return_value = (
            mqtt.MQTT_ERR_NO_CONN
        )

        mensaje = self.crear_mensaje_mqtt(
            self.finalizado
        )

        self.listener.on_message(
            cliente, None, mensaje
        )

        self.assertTrue(
            self.listener._reconectar.is_set()
        )

        pendientes = self.client.get(
            "/eventos/pendientes"
        ).json()

        self.assertEqual(len(pendientes), 1)


    def test_mensaje_qos_cero_sin_ack(self):

        cliente = Mock()

        mensaje = self.crear_mensaje_mqtt(
            self.finalizado,
            qos=0
        )

        self.listener.on_message(
            cliente, None, mensaje
        )

        cliente.ack.assert_not_called()

        pendientes = self.client.get(
            "/eventos/pendientes"
        ).json()

        self.assertEqual(len(pendientes), 1)


    def test_ciclo_reconexion_y_recuperacion(self):

        cliente = Mock()

        cliente.connect.return_value = (
            mqtt.MQTT_ERR_SUCCESS
        )

        cliente.ack.return_value = (
            mqtt.MQTT_ERR_SUCCESS
        )

        mensaje = self.crear_mensaje_mqtt(
            self.finalizado
        )

        intentos = 0

        def ciclo_red(timeout):

            nonlocal intentos
            intentos += 1

            if intentos == 1:

                with patch.object(
                    self.app.state.outbox,
                    "guardar",
                    side_effect=sqlite3.OperationalError(
                        "database is locked"
                    )
                ):

                    self.listener.on_message(
                        cliente, None, mensaje
                    )

                cliente.ack.assert_not_called()

            else:

                self.listener.on_message(
                    cliente, None, mensaje
                )

                self.listener._detener.set()

            return mqtt.MQTT_ERR_SUCCESS

        cliente.loop.side_effect = ciclo_red

        with (
            patch.object(
                self.listener,
                "client",
                cliente
            ),
            patch.object(
                self.listener._detener,
                "wait",
                return_value=False
            ),
            self.assertLogs(
                "mqtt_listener",
                level="WARNING"
            )
        ):

            self.listener._ejecutar()

        self.assertEqual(
            cliente.connect.call_count, 2
        )

        cliente.ack.assert_called_once_with(25, 1)

        pendientes = self.client.get(
            "/eventos/pendientes"
        ).json()

        self.assertEqual(len(pendientes), 1)


    def test_estado_mqtt_deshabilitado(self):

        respuesta = self.client.get("/mqtt/estado")

        self.assertEqual(respuesta.status_code, 200)

        self.assertEqual(
            respuesta.json(),
            {
                "habilitado": False,
                "listo": False,
                "estado": "deshabilitado"
            }
        )


    def test_estado_listo_tras_suscripcion(self):

        self.assertFalse(
            self.listener.esta_listo()
        )

        codigo = SimpleNamespace(
            is_failure=False,
            value=1
        )

        self.listener.on_subscribe(
            Mock(), None, 1,
            [codigo, codigo], None
        )

        self.assertTrue(
            self.listener.esta_listo()
        )


    def test_estado_suscripcion_rechazada(self):

        codigo = SimpleNamespace(
            is_failure=False,
            value=0
        )

        self.listener.on_subscribe(
            Mock(), None, 1,
            [codigo, codigo], None
        )

        self.assertFalse(
            self.listener.esta_listo()
        )

        self.assertTrue(
            self.listener._reconectar.is_set()
        )


    def test_estado_tras_desconexion(self):

        codigo = SimpleNamespace(
            is_failure=False,
            value=1
        )

        self.listener.on_subscribe(
            Mock(), None, 1,
            [codigo, codigo], None
        )

        self.assertTrue(
            self.listener.esta_listo()
        )

        razon = SimpleNamespace(
            is_failure=True
        )

        self.listener.on_disconnect(
            Mock(), None, None,
            razon, None
        )

        self.assertFalse(
            self.listener.esta_listo()
        )


    def test_estado_durante_reconexion(self):

        self.listener._listo.set()

        self.assertTrue(
            self.listener.esta_listo()
        )

        self.listener._reconectar.set()

        self.assertFalse(
            self.listener.esta_listo()
        )

class TestCicloVidaMQTT(unittest.TestCase):

    def test_inicio_y_detencion_mqtt(self):

        with TemporaryDirectory() as temporal:

            ruta_db = Path(temporal) / "eventos.db"

            with (
                patch("config.MQTT_ENABLED", True),
                patch.object(
                    MQTTListener, "iniciar"
                ) as iniciar,
                patch.object(
                    MQTTListener, "detener"
                ) as detener
            ):

                with TestClient(
                    crear_app(ruta_db)
                ) as client:

                    iniciar.assert_called_once()

                    respuesta = client.get("/health")

                    self.assertEqual(
                        respuesta.status_code, 200
                    )

                detener.assert_called_once()

    def test_endpoint_mqtt_habilitado(self):

        with TemporaryDirectory() as temporal:

            ruta_db = Path(temporal) / "eventos.db"

            with (
                patch("config.MQTT_ENABLED", True),
                patch.object(MQTTListener, "iniciar"),
                patch.object(MQTTListener, "detener")
            ):

                app = crear_app(ruta_db)

                with TestClient(app) as client:

                    self.assertEqual(
                        client.get("/mqtt/estado").json(),
                        {
                            "habilitado": True,
                            "listo": False,
                            "estado": "no_disponible"
                        }
                    )

                    codigo = SimpleNamespace(
                        is_failure=False,
                        value=1
                    )

                    app.state.mqtt_listener.on_subscribe(
                        Mock(), None, 1,
                        [codigo, codigo], None
                    )

                    self.assertEqual(
                        client.get("/mqtt/estado").json(),
                        {
                            "habilitado": True,
                            "listo": True,
                            "estado": "listo"
                        }
                    )

                    self.assertEqual(
                        client.get("/health").json(),
                        {"status": "ok"}
                    )


if __name__ == "__main__":
    unittest.main()
