## Adaptación e integración MQTT

El microservicio eventos-local recibe los eventos generados por el detector mediante Mosquitto, permitiendo el procesamiento local de alertas y el almacenamiento persistente de eventos.

### Funcionalidades implementadas

- Suscripción al tópico `sismo/eventos/confirmado` para la activación de alarmas locales.
- Suscripción al tópico `sismo/eventos/finalizado` para almacenar el resumen del evento en SQLite.
- Comunicación MQTT con QoS 1.
- Confirmación manual de mensajes (ACK).
- Sesiones MQTT persistentes.
- Reconexión automática con intervalos progresivos.
- Validación de mensajes y descarte de confirmaciones antiguas.
- Prevención de registros duplicados mediante evento_id.
- Endpoint `/mqtt/estado` para consultar la disponibilidad de las suscripciones.
- Integración mediante Docker Compose.
- Volúmenes persistentes independientes para Mosquitto y SQLite.

### Pruebas realizadas

| Prueba | Resultado |
|---|---|
| Pruebas automatizadas de SQLite | 8 aprobadas |
| Pruebas automatizadas de API REST | 12 aprobadas |
| Pruebas automatizadas de alarma | 9 aprobadas |
| Pruebas automatizadas de flujo local | 3 aprobadas |
| Pruebas automatizadas de MQTT | 37 aprobadas |
| Comunicación MQTT real | Correcta |
| Prevención de duplicados mediante MQTT | Correcta |
| Recuperación tras desconectar el suscriptor | Correcta |
| Recuperación tras recrear Mosquitto | Correcta |
| Recuperación ante bloqueo temporal de SQLite | Correcta |

**Total: 69 pruebas automatizadas aprobadas.**

Las pruebas de recuperación comprobaron que los eventos pendientes pueden recuperarse automáticamente en los escenarios evaluados, sin necesidad de publicarlos nuevamente y sin generar registros duplicados.

El microservicio dispone de una API REST y almacenamiento local para su posterior integración con el sincronizador hacia AWS.