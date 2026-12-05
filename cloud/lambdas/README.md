# Capa Serverless · Lambdas (Persona 3)

Cuatro funciones AWS Lambda en **Python 3.12**. Cada carpeta se empaqueta sola
(`archive_file` de Terraform) y su handler es **`handler.handler`**.
No tienen dependencias externas: solo `boto3`, que ya viene en el runtime de Lambda.

| Lambda | Disparador | Qué hace |
|---|---|---|
| `ingesta/` | API Gateway `POST /eventos` y `POST /heartbeat` | Valida y guarda el evento (sin duplicar por `evento_id`), envía el correo por SNS. Registra el heartbeat del nodo Fog y avisa cuando vuelve a conectarse. |
| `consulta/` | API Gateway `GET /eventos?dia=AAAA-MM-DD[&nodo=fog-1]` | Devuelve el historial del día (por defecto, hoy en hora de Perú). |
| `reporte/` | EventBridge Scheduler, diario 23:55 `America/Lima` | Genera `s3://<bucket>/<AAAA-MM-DD>.html` con el resumen del día. |
| `vigia/` | EventBridge Scheduler, `rate(2 minutes)` | Si un nodo no envía heartbeat en más de 3 min, lo marca `caido` y avisa por SNS (una sola vez). |

## Contrato con la Persona 1 (Terraform)

### Tablas DynamoDB (on-demand)

**Eventos** (ejemplo de nombre: `sismofog-eventos`)
- Clave de partición: `evento_id` (S)
- **GSI `por_dia`**: partición `dia` (S), orden `inicio` (S), proyección `ALL`.
  La usan `consulta` y `reporte`. `dia` es la fecha del evento en hora de Perú.

**Nodos** (ejemplo de nombre: `sismofog-nodos`)
- Clave de partición: `nodo` (S)

### Variables de entorno

| Variable | ingesta | consulta | reporte | vigia |
|---|:-:|:-:|:-:|:-:|
| `TABLA_EVENTOS` | ✔ | ✔ | ✔ | |
| `TABLA_NODOS` | ✔ | | | ✔ |
| `SNS_TOPIC_ARN` | ✔ | | | ✔ |
| `BUCKET_REPORTES` | | | ✔ | |
| `API_KEY` | ✔ | ✔ | | |
| `INDICE_DIA` (opcional, por defecto `por_dia`) | | ✔ | ✔ | |
| `MINUTOS_SIN_HEARTBEAT` (opcional, por defecto `3`) | | | | ✔ |
| `TZ_OFFSET_HORAS` (opcional, por defecto `-5`) | ✔ | ✔ | ✔ | ✔ |

> **Sobre la API key:** las HTTP API de API Gateway no tienen API keys nativas
> (solo las REST API). Por eso `ingesta` y `consulta` validan el header
> `x-api-key` contra la variable `API_KEY`. En Terraform se puede pasar como
> `variable` sensible (`TF_VAR_api_key` en GitHub Secrets), sin escribirla en el repo.
> Si `API_KEY` no está definida, no se exige clave (útil solo para pruebas).

### Permisos IAM mínimos por Lambda

| Lambda | Permisos |
|---|---|
| `ingesta` | `dynamodb:PutItem`, `GetItem`, `UpdateItem` sobre Eventos · `dynamodb:UpdateItem` sobre Nodos · `sns:Publish` sobre el tópico |
| `consulta` | `dynamodb:Query` sobre `<tabla Eventos>/index/por_dia` |
| `reporte` | `dynamodb:Query` sobre `<tabla Eventos>/index/por_dia` · `s3:PutObject` sobre `<bucket>/*` |
| `vigia` | `dynamodb:Scan`, `UpdateItem` sobre Nodos · `sns:Publish` sobre el tópico |

Todas necesitan además `AWSLambdaBasicExecutionRole` para los logs en CloudWatch.

### Rutas de API Gateway (HTTP API, payload format 2.0)

```
POST /eventos    -> ingesta
POST /heartbeat  -> ingesta
GET  /eventos    -> consulta
```

## Contrato con la Persona 2 (nodo Fog)

**`POST /eventos`**, header `x-api-key: <clave>`:

```json
{
  "evento_id": "fog-1-20261130T151503200Z",
  "nodo": "fog-1",
  "inicio": "2026-11-30T15:15:03.200Z",
  "duracion_s": 3.1,
  "celulares": ["A", "C"],
  "pga_max": 0.42,
  "r_max": 5.6
}
```

- `duracion_s` es opcional. Si el evento se envía primero sin duración y después
  con el mismo `evento_id` y con `duracion_s`, se completa el registro sin duplicarlo
  ni reenviar el correo.
- Respuestas: **`201`** guardado (también si ya existía: `"duplicado": true`, así el
  uploader lo puede borrar de su cola SQLite) · `400` JSON inválido · `401` API key incorrecta.

**`POST /heartbeat`**, cada minuto: `{"nodo": "fog-1", "pendientes": 0}`.
`pendientes` (tamaño de la cola offline) es opcional. Responde `200`.

## Pruebas

```bash
pip install pytest boto3 "moto[dynamodb,sns]"
pytest cloud -q
```

Usan AWS simulado con `moto`, así que no hace falta una cuenta ni credenciales.
Cubren: validación, idempotencia, correo SNS, evento atrasado (offline), heartbeat,
reconexión, consulta por día y nodo, reporte HTML en S3 y detección de nodo caído.
