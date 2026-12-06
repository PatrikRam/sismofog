# Microservicio Sincronizador

## Descripción

El sincronizador es el microservicio responsable de comunicar
el nodo Fog de SismoFog con la infraestructura Cloud de AWS.

Consulta los eventos pendientes almacenados por eventos-local,
los envía a Cloud y confirma su sincronización local únicamente
después de recibir una respuesta válida.

Su funcionamiento es independiente de la detección y activación
de alarmas locales.

## Funcionalidades implementadas

- Consulta de eventos pendientes mediante HTTP.
- Procesamiento de eventos por lotes en orden FIFO.
- Comunicación Cloud mediante HTTPS y API Key.
- Confirmación local después del almacenamiento Cloud.
- Conservación de eventos ante fallos de comunicación.
- Recuperación mediante reintentos automáticos.
- Estrategia de espera exponencial (Exponential Backoff).
- Tratamiento de respuestas duplicadas mediante evento_id.
- Manejo individual de eventos rechazados dentro del lote.
- Heartbeat periódico e independiente de la sincronización.
- Ejecución concurrente mediante hilos.
- Cierre ordenado mediante SIGINT y SIGTERM.
- Contenerización mediante Docker.
- Integración con Docker Compose mediante el perfil cloud.

## Arquitectura

Eventos-local (FastAPI + SQLite)
        |
        | HTTP
        v
Sincronizador
        |
        | HTTPS
        v
AWS API Gateway

El sincronizador no accede directamente a SQLite ni necesita
exponer puertos propios.

## Endpoints utilizados

| Servicio | Método | Endpoint |
|---|---|---|
| Eventos-local | GET | /eventos/pendientes |
| Eventos-local | PATCH | /eventos/{evento_id}/sincronizado |
| Cloud | POST | /eventos |
| Cloud | POST | /heartbeat |

## Variables de entorno

| Variable | Valor predeterminado | Descripción |
|---|---|---|
| EVENTOS_LOCAL_URL | http://127.0.0.1:8000 | URL de la API local |
| CLOUD_URL | Vacío | URL HTTPS de AWS |
| API_KEY | Vacío | Credencial de acceso a Cloud |
| FOG_NODE_ID | fog-1 | Identificador del nodo |
| HTTP_TIMEOUT_SECONDS | 15 | Timeout HTTP |
| SYNC_INTERVAL_SECONDS | 5 | Espera entre ciclos |
| SYNC_BATCH_SIZE | 100 | Tamaño máximo del lote |
| HEARTBEAT_INTERVAL_SECONDS | 60 | Intervalo de heartbeat |

En Docker Compose, EVENTOS_LOCAL_URL utiliza
http://eventos-local:8000.

CLOUD_URL y API_KEY son obligatorias para iniciar el servicio.
Las credenciales reales no deben almacenarse en Git.

## Manejo de errores

Los errores transitorios de comunicación permiten hasta tres
intentos por operación, con esperas iniciales de 5 y 10 segundos.

Los eventos solo se marcan como sincronizados cuando Cloud
devuelve una confirmación válida.

Los eventos rechazados permanecen almacenados localmente.
El sincronizador continúa procesando los demás eventos del
lote cuando el rechazo corresponde a datos inválidos.

## Pruebas automatizadas

Ejecutar desde fog/sincronizador:

```bash
python -m unittest discover -s tests -v
```

| Módulo | Pruebas aprobadas |
|---|---:|
| Configuración | 12 |
| Cliente HTTP local | 16 |
| Cliente HTTP Cloud | 20 |
| Política de reintentos | 12 |
| Ciclo de sincronización | 20 |
| Heartbeat | 14 |
| Módulo principal | 11 |
| Total | 105 |

## Pruebas de integración

Se utilizó el microservicio eventos-local real, una base de
datos SQLite temporal y respuestas Cloud simuladas.

| Escenario | Resultado |
|---|---|
| Almacenamiento y sincronización exitosa | Aprobado |
| Fallo Cloud y recuperación posterior | Aprobado |
| Pérdida de respuesta e idempotencia | Aprobado |
| Heartbeat concurrente con la sincronización | Aprobado |

Se verificaron cinco eventos de prueba conservados en SQLite
y confirmados después de su entrega al Cloud simulado.

No quedaron eventos pendientes en la base temporal.

## Docker

El Dockerfile utiliza Python 3.12-slim y dispone de dos etapas:

- pruebas: incluye y ejecuta las pruebas automatizadas.
- runtime: contiene únicamente los módulos necesarios.

Ambas etapas ejecutan el código como usuario no root.

Construcción de la imagen de pruebas:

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

Las 105 pruebas fueron aprobadas dentro de Docker utilizando
Python 3.12.16.

También se verificó el rechazo del arranque sin credenciales
y el cierre ordenado del contenedor mediante SIGTERM.

## Integración con Docker Compose

El sincronizador se encuentra definido en el archivo
fog/docker-compose.dev.yml bajo el perfil cloud.

No se inicia durante el arranque normal de los microservicios Fog.

Para consultar los servicios habilitados, desde fog:

```bash
docker compose -f docker-compose.dev.yml config --services
```

Para consultar los servicios incluyendo el sincronizador:

```bash
docker compose -f docker-compose.dev.yml --profile cloud config --services
```

Estos comandos únicamente consultan la configuración.

La activación del sincronizador requiere una decisión explícita
y una configuración Cloud válida.

## Precauciones para la integración Cloud

Antes de iniciar el sincronizador con credenciales reales:

- Utilizar un entorno de datos independiente de las pruebas.
- Verificar que los volúmenes no contienen eventos ficticios.
- Revisar los eventos pendientes y su origen.
- Evitar generar datos ficticios en el entorno conectado a AWS.
- Comprobar que no existen sincronizadores anteriores activos.
- Mantener las credenciales fuera del repositorio.

No eliminar eventos ni marcarlos como sincronizados únicamente
para limpiar la cola.

## Alcance y validaciones pendientes

El heartbeat actual informa de la conectividad del sincronizador
con Cloud. No representa una comprobación directa de la salud
del detector.

Un lote compuesto completamente por eventos rechazados puede
bloquear el procesamiento de eventos posteriores.

Actualmente no se interpreta la cabecera HTTP Retry-After.

La comunicación real entre contenedores Fog, la integración
con AWS y la validación del flujo completo permanecen pendientes.
