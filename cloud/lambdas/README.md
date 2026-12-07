# Capa Serverless · Lambdas (Persona 3)

Cuatro funciones AWS Lambda en **Python 3.12**. Cada carpeta se empaqueta sola
(`archive_file` de Terraform) y su handler es **`handler.handler`**.
No tienen dependencias externas: solo `boto3`, que ya viene en el runtime de Lambda.

| Lambda | Disparador | Qué hace |
|---|---|---|
| `ingesta/` | API Gateway `POST /eventos` y `POST /heartbeat` | Valida y guarda el evento (sin duplicar por `evento_id`), envía el correo por SNS. Registra el heartbeat del nodo Fog y avisa cuando vuelve a conectarse. |
| `consulta/` | API Gateway `GET /eventos?dia=AAAA-MM-DD[&nodo=fog-1]` | Devuelve el historial del día (por defecto, hoy en hora de Perú). |
| `reporte/` | EventBridge Scheduler, diario 23:55 `America/Lima` | Genera `s3://<bucket>/<AAAA-MM-DD>.html` con el resumen del día. |
| `vigia/` | EventBridge Scheduler, `rate(2 minutes)` | Avisa por SNS (una vez por cambio) si un nodo no envía heartbeat en más de 3 min, o si el heartbeat llega con `detector_activo: false`; también avisa cuando el detector se recupera. |

## Contrato con Josué (Terraform)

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
| `NODOS_SIN_ALERTA` (opcional, por defecto `k6`) | ✔ | | | |
| `ALERTAS_EVENTOS` (opcional, por defecto `true`) | ✔ | | | |

> **Correos en pruebas de carga:** los eventos de los nodos listados en
> `NODOS_SIN_ALERTA` (por defecto `k6`, el que usa `tools/carga.js`) se guardan
> normalmente, pero **no envían correo**. Con `ALERTAS_EVENTOS=false` no se envía
> correo de ningún evento (las alertas de nodo/detector caído de la vigía siguen
> activas). No hace falta cambiar el Terraform para que k6 no llene el correo.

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

## Contrato con Angela y Evelyn (nodo Fog → AWS)

URL base: `terraform output api_url` (Josué). Todas las peticiones usan HTTPS,
`Content-Type: application/json` y el header **`x-api-key: <clave>`**.

### 1. `POST /eventos`

```json
{
  "evento_id": "fog-1-3f2a9c...",
  "nodo": "fog-1",
  "inicio": "2026-11-30T15:15:03.200Z",
  "celulares": ["A", "C"],
  "pga_max": 0.42,
  "r_max": 5.6,
  "duracion_s": 3.1,
  "interrumpido": false
}
```

| Campo | Tipo | Obligatorio | Regla |
|---|---|:-:|---|
| `evento_id` | texto | sí | 1–128 caracteres; es la clave de idempotencia |
| `nodo` | texto | sí | 1–128 caracteres |
| `inicio` | texto | sí | ISO 8601 con zona (`Z` o `±hh:mm`) |
| `celulares` | lista de textos | sí | al menos 1 |
| `pga_max`, `r_max` | número | sí | ≥ 0 |
| `duracion_s` | número | no | ≥ 0; llega en el evento *finalizado* |
| `interrumpido` | booleano | no | `true`/`false`; llega en el evento *finalizado* |

Los campos que no estén en la tabla se ignoran.

**Respuestas**

| Caso | Código | Cuerpo |
|---|---|---|
| Evento nuevo guardado | `201` | `{"evento_id": "...", "duplicado": false}` |
| Evento repetido (mismo `evento_id`) | `201` | `{"evento_id": "...", "duplicado": true}` |

Con `201`, en ambos casos, el evento se puede **borrar de la cola SQLite**.
Un repetido no se duplica ni reenvía el correo. Si el repetido trae
`duracion_s`/`interrumpido` y el guardado no los tenía, se completan.

### 2. `POST /heartbeat` (cada minuto)

```json
{"nodo": "fog-1", "pendientes": 0, "detector_activo": true}
```

| Campo | Tipo | Obligatorio | Regla |
|---|---|:-:|---|
| `nodo` | texto | sí | 1–128 caracteres |
| `pendientes` | entero | no | ≥ 0; eventos en la cola offline |
| `detector_activo` | booleano | no (recomendado) | estado del contenedor detector |

Respuesta: **`200`** `{"nodo": "fog-1", "estado": "activo"}`.

**Qué hace la λ vigía con esto (cada 2 min):**
- **Nodo caído:** si no llega *ningún* heartbeat en más de 3 min (laptop, sincronizador
  o internet caídos) → correo *"nodo fog-1 sin conexion"*. Al volver el heartbeat →
  correo *"nodo fog-1 reconectado"*.
- **Detector caído:** si el heartbeat llega con `detector_activo: false` → correo
  *"detector caido en fog-1"*. Cuando vuelve a llegar `true` → *"detector recuperado"*.
  Si el campo no se envía, no se evalúa el detector.

Cómo decidir `detector_activo` lo define el nodo Fog (por ejemplo: `false` si el
sincronizador lleva más de 30 s sin ver mensajes o estado del detector). Así, la
prueba 4b de `tools/metricas.md` (detener solo el contenedor detector) se detecta
aunque el sincronizador siga enviando heartbeats.

### 3. Errores

| Código | Quién lo genera | Cuerpo | ¿Reintentar? |
|---|---|---|---|
| `400` | Lambda: JSON inválido o campo incorrecto | `{"error": "<motivo>"}` | **No**: el dato está mal; registrar y apartar |
| `401` | Lambda: falta o no coincide `x-api-key` | `{"error": "API key inválida o ausente"}` | **No**: revisar `.env` |
| `404` | API Gateway: ruta inexistente | `{"message": "Not Found"}` | No |
| `429` | API Gateway: límite de peticiones (throttling) | `{"message": "Too Many Requests"}` | **Sí**, con espera |
| `500` / `503` | Lambda con error o no disponible | `{"message": "Internal Server Error"}` / `"Service Unavailable"` | **Sí**, con espera |
| sin respuesta | red caída / timeout | — | **Sí**: mantener en la cola |

## Pruebas

```bash
pip install pytest boto3 "moto[dynamodb,sns]"
pytest cloud -q
```

Usan AWS simulado con `moto`, así que no hace falta una cuenta ni credenciales.
Cubren: validación, idempotencia, correo SNS, evento atrasado (offline), heartbeat,
reconexión, consulta por día y nodo, reporte HTML en S3, nodo caído y detector caído.
