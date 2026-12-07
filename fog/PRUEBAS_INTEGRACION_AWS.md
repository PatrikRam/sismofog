# Pruebas de integración Fog–AWS — Fase 3

## 1. Objetivo y alcance

Validar la comunicación del nodo Fog de SismoFog con la infraestructura desplegada en AWS, utilizando los servicios reales de Fog y Cloud. Se comprobó la autenticación, el envío de heartbeats, la persistencia de eventos, las notificaciones, la sincronización tras una pérdida de conectividad, la idempotencia y la supervisión del nodo y del detector.

Las pruebas se realizaron con eventos sintéticos y fallos controlados. No constituyen una validación de detección de sismos reales ni una certificación de un sistema de alerta sísmica. La prueba del flujo completo con tres celulares físicos y la alarma local corresponde a la fase 4.

## 2. Entorno de pruebas

- Nodo: `fog-1`.
- Entorno Fog: Docker Compose, proyecto independiente `sismofog-cloud`, archivo `fog/docker-compose.dev.yml` y perfil `cloud` para el sincronizador.
- Servicios Fog: Mosquitto, detector, eventos-local (FastAPI y SQLite) y sincronizador.
- Servicios Cloud: Amazon API Gateway, AWS Lambda, Amazon DynamoDB y Amazon SNS. La Lambda vigía supervisa la disponibilidad del nodo y del detector.
- Comunicación: HTTP interno entre servicios Fog y HTTPS con API Key hacia AWS.
- Intervalo normal de heartbeat: 60 segundos. Tiempo de espera de la consulta de salud del detector: 3 segundos.
- Equipos: dos computadoras Windows. Se trasladaron las pruebas finales a un segundo equipo por problemas de rendimiento en el primero.

Se utilizaron volúmenes independientes de las pruebas con Cloud simulado. Antes de habilitar el sincronizador se comprobó la disponibilidad de los servicios locales y se revisó la cola de eventos pendientes. No se incluyen credenciales ni la URL privada del despliegue en este documento.

## 3. Conectividad y autenticación

| Comprobación | Resultado observado |
|---|---|
| `GET /eventos?dia=2000-01-01` sin API Key | HTTP 401 |
| Misma consulta con API Key válida | HTTP 200 |
| `POST /eventos` con cuerpo vacío (`{}`) | HTTP 400 |
| `POST /heartbeat` con cuerpo vacío (`{}`) | HTTP 400 |
| Consulta interna `GET /health` del detector | HTTP 200 y `{"detector_activo": true}` |

La API respondió a las solicitudes autenticadas y rechazó solicitudes sin clave o con datos incompletos. En el segundo equipo se observó inicialmente un HTTP 404 que dejó de reproducirse tras revisar y normalizar la URL y repetir la consulta. No se estableció de manera concluyente la causa original del 404.

## 4. Heartbeat y supervisión del detector

El sincronizador ejecuta el heartbeat de manera independiente del ciclo de sincronización. Consulta el endpoint interno `/health` del detector e informa su disponibilidad mediante el campo `detector_activo`.

En AWS se comprobó que el registro de `fog-1` recibía el estado `activo`, el valor `detector_activo: true` y la actualización de `ultimo_heartbeat`.

Tras preparar el segundo equipo, los logs del 7 de diciembre registraron heartbeats confirmados a las 06:12:47, 06:13:47, 06:14:47, 06:15:47 y 06:16:47 UTC, con intervalos de aproximadamente 60 segundos y sin advertencias en ese fragmento de logs.

## 5. Persistencia local y sincronización con DynamoDB

Se introdujo un evento sintético mediante `POST /eventos` en la API local. El propósito fue comprobar el recorrido del resumen del evento desde SQLite hasta AWS, sin depender de sensores físicos.

| Dato del evento de prueba | Valor |
|---|---|
| Identificador | `fog-1-PRUEBA-fase3-e53c779feb044503920c7e9420beb122` |
| Nodo | `fog-1` |
| Duración | 2.5 s |
| Celulares simulados | `PRUEBA-A`, `PRUEBA-B` |
| `pga_max` | 0.5 |
| `r_max` | 3.5 |
| `interrumpido` | `false` |
| Respuesta de la API local | HTTP 201, `guardado: true` |

Se verificó el siguiente recorrido:

1. Eventos-local almacenó el resumen en SQLite.
2. El sincronizador consultó la cola y envió el evento a Cloud.
3. AWS confirmó su recepción y persistencia.
4. El sincronizador marcó el evento como sincronizado mediante la API local.
5. La consulta de pendientes devolvió `[]`.
6. La consulta autenticada `GET /eventos?dia=2026-12-06&nodo=fog-1` devolvió una única coincidencia del identificador, con los datos esperados y `notificado: true`.

El evento se creó el 7 de diciembre a las 01:13:57 UTC, fue registrado por Cloud a las 01:15:45 UTC y quedó confirmado localmente a las 01:15:46 UTC. La diferencia entre creación y confirmación local fue de aproximadamente 110 segundos; incluye esperas y reintentos, por lo que no representa una medición aislada de latencia de red.

La consulta utilizó el día 6 de diciembre porque el agrupamiento diario de eventos se realiza según la fecha de Perú (UTC−5).

## 6. Notificaciones mediante Amazon SNS

Se comprobó la recepción de un correo de vibración confirmada asociado al primer evento sintético. La notificación correspondía al nodo y al identificador del evento probado.

La recepción de las notificaciones de caída y recuperación del nodo y del detector fue confirmada por el integrante responsable de AWS. Para las verificaciones finales se dispone de su confirmación reportada, sin incorporar capturas nuevas de los correos en este documento.

El atributo `notificado: true` de un registro Cloud no sustituye por sí solo la comprobación de recepción del correo por el destinatario.

## 7. Resiliencia ante pérdida de conectividad

Se desconectó temporalmente el acceso a Internet del equipo Fog y se introdujo un segundo evento sintético con identificador `fog-1-PRUEBA-offline-521d83e1cffc48bfad88aafa2bf92b40`.

| Etapa | Resultado |
|---|---|
| Registro local sin Internet | HTTP 201; evento conservado en SQLite |
| Consulta de pendientes durante la desconexión | Evento presente |
| Comunicación con AWS durante la desconexión | Errores de conexión y reintentos |
| Restablecimiento de Internet | Heartbeat y sincronización recuperados automáticamente |
| Consulta posterior de pendientes | `[]` |
| Consulta del evento en Cloud | Una coincidencia; datos esperados |

El segundo evento se creó aproximadamente a las 01:36:09 UTC del 7 de diciembre y quedó confirmado localmente a las 01:37:00 UTC. El ciclo de sincronización registró un evento consultado y sincronizado, sin duplicados ni rechazos.

No fue necesario reiniciar el sincronizador. La prueba demuestra la conservación y entrega posterior del resumen registrado localmente ante una pérdida temporal de conectividad. No demuestra por sí sola el funcionamiento de los sensores o de la alarma física sin Internet.

## 8. Idempotencia

Se reenviaron a la API Cloud los datos originales del primer evento, conservando el mismo `evento_id`.

- La respuesta fue HTTP 201 con `duplicado: true`.
- La consulta posterior devolvió una única coincidencia para ese identificador.
- El timestamp original de recepción permaneció sin cambios.
- El responsable de AWS confirmó que no recibió un nuevo correo correspondiente a ese evento duplicado.

La prueba valida el tratamiento idempotente de la API Cloud para el reenvío del mismo evento. El tratamiento de respuestas duplicadas por el sincronizador también fue probado anteriormente con Cloud simulado, según el README del microservicio.

## 9. Pruebas de la Lambda vigía

La configuración utilizada contempla un umbral de ausencia de heartbeat de tres minutos y ejecuciones de la vigía cada dos minutos. La detección no tiene por qué producirse exactamente al cumplirse el umbral, debido a la periodicidad de la supervisión.

### 9.1. Caída y recuperación del detector

Se detuvo exclusivamente el detector, manteniendo operativos los demás servicios Fog. El sincronizador siguió enviando heartbeats e informó que no podía confirmar la disponibilidad del detector.

Durante la caída se observó en DynamoDB `estado: activo`, `detector_activo: false` y `estado_detector: caido`. Esto permitió distinguir la indisponibilidad del detector de la pérdida de conectividad del nodo completo.

Tras el reinicio del detector y la posterior reanudación de las pruebas en el segundo equipo, se verificó el endpoint interno de salud (HTTP 200 y `detector_activo: true`). El responsable de AWS confirmó la recuperación del estado del detector y las notificaciones correspondientes.

### 9.2. Caída y recuperación del nodo Fog

Se detuvo exclusivamente el sincronizador para interrumpir los heartbeats, sin necesidad de detener el detector ni la persistencia local.

| Acción | Registro del 7 de diciembre (UTC) |
|---|---|
| Último heartbeat antes de la interrupción | 06:16:47.838 |
| Cierre ordenado del sincronizador | 06:16:53.085 |
| Inicio del sincronizador | 06:24:44.225 |
| Primer heartbeat confirmado tras el inicio | 06:24:44.929 |
| Siguiente heartbeat confirmado | 06:25:44.854 |

El intervalo entre el último heartbeat previo a la interrupción y el primero posterior fue de aproximadamente 7 minutos y 57 segundos. El primer heartbeat se confirmó aproximadamente 0.7 segundos después del mensaje de inicio del servicio; esta diferencia no mide el tiempo total de recuperación de la Lambda vigía.

El responsable de AWS confirmó la transición a `estado: caido`, la recuperación a `estado: activo`, la actualización del heartbeat y las notificaciones. Los logs locales respaldan la interrupción y reanudación de heartbeats; la confirmación de los cambios en AWS procede del integrante responsable de esa infraestructura.

## 10. Incidencias y limitaciones

- En el primer equipo se observaron errores transitorios de conexión y `ReadTimeout` durante consultas al detector. Un timeout implica que su disponibilidad no pudo confirmarse, no necesariamente que el proceso estuviera detenido.
- Se observaron alertas de indisponibilidad del detector antes de la detención controlada. No se estableció la causa exacta; el rendimiento del primer equipo es una hipótesis, no un diagnóstico definitivo.
- El rendimiento del primer equipo dificultó continuar las pruebas, por lo que se retomaron en un segundo equipo. En los logs revisados de este último se observaron heartbeats regulares y recuperación sin advertencias.
- El cierre previo del detector con código 137 durante las pruebas con Cloud simulado continúa sin una causa determinada; es una incidencia distinta de las validaciones satisfactorias de esta fase.
- Se mantienen las limitaciones descritas en el README del sincronizador: no se informa actualmente el conteo exacto de pendientes en el heartbeat, un lote completamente rechazado puede bloquear eventos posteriores y no se interpreta `Retry-After`.
- No se realizó una prueba de rendimiento bajo carga ni se certificó la detección sísmica. Las pruebas físicas y de alarma local quedan para la fase 4.

## 11. Resultados y evidencias

| Escenario | Resultado |
|---|---|
| Autenticación y validación de solicitudes | Aprobado |
| Heartbeat real en AWS | Aprobado |
| Persistencia local y Cloud | Aprobado |
| Notificación de evento sintético | Aprobado |
| Conservación offline y entrega posterior | Aprobado |
| Idempotencia Cloud | Aprobado |
| Caída y recuperación del detector | Aprobado; validación Cloud confirmada por su responsable |
| Caída y recuperación del nodo | Aprobado; validación Cloud confirmada por su responsable |
| Flujo físico con tres celulares | Realizado |

Evidencias utilizadas: respuestas HTTP de las API, consultas de pendientes y eventos, logs del sincronizador, registros de DynamoDB y notificaciones SNS observadas o confirmadas por el responsable de AWS. Los logs finales del segundo equipo se guardaron fuera del repositorio como `evidencia_sincronizador_fase3.txt`. No se adjuntan capturas ni archivos de logs sin revisar su contenido y retirar datos sensibles.

## 12. Cierre y conclusiones

Tras las pruebas del segundo equipo se detuvieron los cuatro servicios Fog y se comprobó su estado `Exited`. Se eliminaron las variables temporales de entorno de PowerShell y el contenedor del sincronizador que podía conservar la API Key. Los demás contenedores, imágenes y volúmenes se conservaron. La rotación de la clave queda bajo responsabilidad del integrante encargado de AWS y debe confirmarse por separado.

Las pruebas funcionales previstas para la integración Fog–AWS fueron satisfactorias. El sistema conservó eventos durante una interrupción de Internet, los sincronizó después de recuperar la conectividad, evitó duplicar el evento reenviado e informó la disponibilidad del nodo y del detector. La validación física de extremo a extremo sigue pendiente.
