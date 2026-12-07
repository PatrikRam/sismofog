# Microservicio Sincronizador

## Descripción

El sincronizador es el microservicio responsable de comunicar el nodo Fog de SismoFog con la infraestructura Cloud de AWS.

Consulta los eventos pendientes almacenados por eventos-local, los envía a Cloud y confirma su sincronización local únicamente después de recibir una respuesta válida.

Su funcionamiento es independiente de la detección y activación de alarmas locales. También envía un heartbeat periódico que, cuando se configura la consulta de salud del detector, informa de su disponibilidad operativa.

## Funcionalidades implementadas

- Consulta de eventos pendientes mediante HTTP.
- Procesamiento de eventos por lotes en orden FIFO.
- Comunicación Cloud mediante HTTPS y API Key.
- Confirmación local después del almacenamiento Cloud.
- Conservación de eventos ante fallos de comunicación.
- Recuperación mediante reintentos automáticos.
- Estrategia de espera exponencial (Exponential Backoff).
- Tratamiento de respuestas duplicadas mediante `evento_id`.
- Manejo individual de eventos rechazados dentro del lote.
- Heartbeat periódico e independiente de la sincronización.
- Consulta del estado operativo del detector mediante HTTP interno.
- Envío del campo booleano `detector_activo` en el heartbeat cuando la consulta está configurada.
- Continuidad del heartbeat durante la caída del detector y recuperación automática del estado reportado.
- Ejecución concurrente mediante hilos.
- Cierre ordenado mediante SIGINT y SIGTERM.
- Contenerización mediante Docker.
- Integración con Docker Compose mediante el perfil `cloud`.

## Arquitectura

```text
Detector (MQTT)               Eventos-local (FastAPI + SQLite)
       |                                  |
       | HTTP /health                     | HTTP API local
       +----------> Sincronizador <-------+
                          |
                          | HTTPS /eventos y /heartbeat
                          v
                    AWS API Gateway
```

El sincronizador no accede directamente a SQLite ni necesita exponer puertos propios. En Docker Compose, la consulta de salud se realiza por la red interna, sin publicar el puerto 8081 del detector hacia el host.

## Endpoints utilizados

| Servicio | Método | Endpoint |
|---|---|---|
| Eventos-local | GET | `/eventos/pendientes` |
| Eventos-local | PATCH | `/eventos/{evento_id}/sincronizado` |
| Detector | GET | `/health` |
| Cloud | POST | `/eventos` |
| Cloud | POST | `/heartbeat` |

## Variables de entorno

| Variable | Valor predeterminado | Descripción |
|---|---|---|
| `EVENTOS_LOCAL_URL` | `http://127.0.0.1:8000` | URL de la API local |
| `CLOUD_URL` | Vacío | URL HTTPS de AWS |
| `API_KEY` | Vacío | Credencial de acceso a Cloud |
| `FOG_NODE_ID` | `fog-1` | Identificador del nodo |
| `HTTP_TIMEOUT_SECONDS` | `15` | Timeout HTTP general |
| `SYNC_INTERVAL_SECONDS` | `5` | Espera entre ciclos |
| `SYNC_BATCH_SIZE` | `100` | Tamaño máximo del lote |
| `HEARTBEAT_INTERVAL_SECONDS` | `60` | Intervalo de heartbeat en segundos |
| `DETECTOR_URL` | Vacío | URL HTTP/HTTPS del detector; habilita la consulta de salud |
| `DETECTOR_TIMEOUT_SECONDS` | `3` | Tiempo de espera de la consulta de salud en segundos |

En Docker Compose, `EVENTOS_LOCAL_URL` utiliza `http://eventos-local:8000` y `DETECTOR_URL` utiliza `http://detector:8081`.

`CLOUD_URL` y `API_KEY` son obligatorias para iniciar el servicio. Las credenciales reales no deben almacenarse en Git.

## Heartbeat y salud del detector

El heartbeat funciona en un hilo independiente del ciclo de sincronización. Su intervalo predeterminado es de 60 segundos.

Cuando se configura `DETECTOR_URL`, el sincronizador consulta `GET /health` antes de cada intento de envío de heartbeat:

| Respuesta del detector | Estado informado |
|---|---|
| HTTP 200 con `{"detector_activo": true}` | `true` |
| HTTP 503, estado falso o respuesta inválida | `false` |
| Error de conexión o timeout | `false` |

Ejemplo de heartbeat con detector operativo:

```json
{"nodo": "fog-1", "detector_activo": true}
```

Ejemplo cuando no se confirma la disponibilidad del detector:

```json
{"nodo": "fog-1", "detector_activo": false}
```

Un valor `false` indica que no se pudo confirmar que el detector esté operativo; no necesariamente significa que el proceso esté detenido. Por ejemplo, puede permanecer en ejecución mientras su conexión MQTT no está disponible.

Si `DETECTOR_URL` está vacía, se conserva el heartbeat básico sin el campo `detector_activo`. La omisión del campo no equivale a enviar `false` ni elimina un estado previamente almacenado por Cloud.

La consulta interna de salud no utiliza la API Key de AWS. La caída del detector no impide que el sincronizador siga enviando heartbeats. La comprobación tampoco garantiza que los celulares estén enviando mediciones válidas ni certifica la detección de sismos.

## Manejo de errores

Los errores transitorios de comunicación permiten hasta tres intentos por operación, con esperas iniciales de 5 y 10 segundos.

Los eventos solo se marcan como sincronizados cuando Cloud devuelve una confirmación válida.

Los eventos rechazados permanecen almacenados localmente. El sincronizador continúa procesando los demás eventos del lote cuando el rechazo corresponde a datos inválidos.

Si no se puede consultar la salud del detector, el sincronizador informa `detector_activo: false` y continúa con el heartbeat. Cada reintento de envío vuelve a consultar el estado del detector cuando está configurado.

## Pruebas automatizadas

Ejecutar desde `fog/sincronizador`:

```bash
python -m unittest discover -s tests -v
```

| Módulo | Pruebas aprobadas |
|---|---:|
| Configuración | 15 |
| Cliente HTTP local | 16 |
| Cliente HTTP Cloud | 25 |
| Cliente de salud del detector | 8 |
| Política de reintentos | 12 |
| Ciclo de sincronización | 20 |
| Heartbeat | 17 |
| Módulo principal | 13 |
| **Total** | **126** |

La suite completa aprobó en Windows y dentro de Docker con Python 3.12.16. Las pruebas de servicios Cloud emplearon respuestas simuladas.

## Pruebas de integración

### Sincronización de eventos

En la primera integración se utilizó el microservicio eventos-local real, una base de datos SQLite temporal y respuestas Cloud simuladas.

| Escenario | Resultado |
|---|---|
| Almacenamiento y sincronización exitosa | Aprobado |
| Fallo Cloud y recuperación posterior | Aprobado |
| Pérdida de respuesta e idempotencia | Aprobado |
| Heartbeat concurrente con la sincronización | Aprobado |

Se verificaron cinco eventos de prueba conservados en SQLite y confirmados después de su entrega al Cloud simulado. No quedaron eventos pendientes en esa base temporal.

En una prueba posterior se verificó también la comunicación HTTP real entre contenedores para almacenar y sincronizar un evento de prueba frente a Cloud simulado.

### Salud del detector y resiliencia en Docker

Se utilizó el proyecto Compose independiente `sismofog-salud-local`, con Mosquitto, detector, eventos-local y sincronizador reales. Las respuestas Cloud se simularon mediante `httpx.MockTransport`, conservando las comunicaciones HTTP y MQTT internas reales. La red de prueba fue interna, sin puertos publicados, con volúmenes propios y credenciales ficticias.

| Escenario | Resultado |
|---|---|
| Detector operativo | HTTP 200 y estado `true` |
| Detector detenido | Estado `false`; heartbeat continúa |
| Detector reiniciado | Recuperación a `true` sin reiniciar sincronizador |
| Mosquitto detenido | HTTP 503 y estado `false`, detector en ejecución |
| Mosquitto recuperado | HTTP 200 y estado `true` sin reiniciar detector |
| Reconexión MQTT de eventos-local | `listo: true` |
| Cierre del sincronizador | Código de salida 0 |

Para observar los cambios durante las pruebas se utilizó un intervalo de heartbeat de 5 segundos; la configuración normal conserva 60 segundos.

Los escenarios funcionales previstos fueron aprobados sin conexión a AWS real. Durante el cierre final, detector terminó con código 137 y Docker no registró `OOMKilled`; la causa exacta sigue pendiente de revisión. Sincronizador, eventos-local y Mosquitto terminaron con código 0.

### Integración con AWS real (Fase 3)

Se completaron las pruebas de integración entre los servicios Fog
y la infraestructura desplegada en AWS.

Se validaron la autenticación, los heartbeats, la persistencia
en DynamoDB, las notificaciones SNS, la recuperación ante
pérdida de conectividad, la idempotencia y la supervisión
del nodo y del detector mediante la Lambda vigía.

Los procedimientos, resultados, evidencias y limitaciones
se encuentran en el documento
[Pruebas de integración Fog–AWS](../PRUEBAS_INTEGRACION_AWS.md).

## Docker

El Dockerfile utiliza Python 3.12-slim y dispone de una etapa base compartida y dos etapas de destino:

- `pruebas`: incluye y ejecuta las pruebas automatizadas.
- `runtime`: contiene únicamente los módulos necesarios para ejecutar el servicio, sin archivos de pruebas.

Ambas etapas de destino ejecutan el código como usuario no root (UID y GID 10001).

Construcción de la imagen de pruebas, desde `fog/sincronizador`:

```bash
docker build --target pruebas -t sismofog-sincronizador:pruebas .
```

Ejecución de pruebas sin acceso a la red:

```bash
docker run --rm --network none sismofog-sincronizador:pruebas python -m unittest discover -s tests -v
```

Construcción de la imagen runtime:

```bash
docker build --target runtime -t sismofog-sincronizador:runtime .
```

Las 126 pruebas fueron aprobadas durante la construcción de la etapa de pruebas con Python 3.12.16. La imagen runtime actualizada se verificó sin acceso a la red, incluyendo las importaciones, el usuario no privilegiado y la ausencia de archivos de pruebas.

En la validación anterior se comprobó el rechazo del arranque sin credenciales. En la integración actual se verificó nuevamente el cierre del sincronizador mediante SIGTERM.

## Integración con Docker Compose

El sincronizador se encuentra definido en `fog/docker-compose.dev.yml` bajo el perfil `cloud`.

No se inicia durante el arranque normal de los microservicios Fog.

Para consultar los servicios habilitados, desde `fog`:

```bash
docker compose -f docker-compose.dev.yml config --services
```

Para consultar los servicios incluyendo el sincronizador:

```bash
docker compose -f docker-compose.dev.yml --profile cloud config --services
```

Estos comandos únicamente consultan la configuración.

La activación del sincronizador requiere una decisión explícita y una configuración Cloud válida. La dependencia de arranque de eventos-local se conserva; el sincronizador no depende del arranque del detector, de modo que puede informar de su indisponibilidad.

## Integración continua (CI)

El workflow `.github/workflows/ci.yml` se adaptó para instalar las dependencias declaradas por los servicios Fog, comprobar la calidad de código con Ruff, ejecutar las suites de detector, eventos-local, sincronizador y Cloud por separado, y construir las imágenes Docker de los tres servicios Fog, incluida la etapa de pruebas del sincronizador.

Se conservaron el trigger `pull_request` y las validaciones de Terraform existentes.

Las comprobaciones locales acumulan 262 pruebas aprobadas por servicio (26 detector, 69 eventos-local, 126 sincronizador y 41 Cloud con Moto). Se verificaron la sintaxis YAML, las dependencias, Ruff global y las construcciones Docker. No representan una única ejecución del workflow. Posteriormente, se verificó la ejecución satisfactoria de los tres jobs de GitHub Actions mediante el pull request de integración de la fase 2.

## Precauciones para la integración Cloud

Antes de iniciar el sincronizador con credenciales reales:

- Utilizar un entorno de datos independiente de las pruebas.
- Verificar que los volúmenes no contienen eventos ficticios.
- Revisar los eventos pendientes y su origen.
- Evitar generar datos ficticios en el entorno conectado a AWS.
- Comprobar que no existen sincronizadores anteriores activos.
- Confirmar con los responsables la versión desplegada de las Lambdas y la autorización de las pruebas.
- Mantener las credenciales fuera del repositorio.

No eliminar eventos ni marcarlos como sincronizados únicamente para limpiar la cola.

## Alcance y validaciones pendientes

El heartbeat informa de la conectividad del sincronizador con Cloud y, si se configura `DETECTOR_URL`, del estado operativo comprobado del detector. No informa actualmente un conteo exacto de eventos pendientes.

Un lote compuesto completamente por eventos rechazados puede bloquear el procesamiento de eventos posteriores.

Actualmente no se interpreta la cabecera HTTP `Retry-After`.

La comunicación interna y los escenarios de caída y recuperación se validaron inicialmente en Docker con Cloud simulado.
Posteriormente, durante la fase 3, se completaron satisfactoriamente las pruebas de integración con AWS real, incluidas la persistencia, la sincronización offline, la idempotencia y las alertas de la vigía.

Permanece pendiente la determinación de la causa del código de salida 137 observado anteriormente en el detector, así como la validación del flujo completo con los tres celulares físicos y la alarma local, correspondiente a la fase 4.