# Infraestructura AWS (Persona 1)

Toda la capa Cloud de SismoFog en Terraform, región **us-east-2** (la SCP de la
organización bloquea las demás regiones).

```
infra/
├── bootstrap/     # se aplica UNA vez a mano: bucket del estado, OIDC, rol de GitHub, presupuesto
├── terraform/     # capa serverless: la aplica cd.yml en cada merge a main
└── destroy.sh     # destrucción limpia (+ verificación de que no queda nada)
```

## Qué crea `infra/terraform`

| Recurso | Detalle |
|---|---|
| API Gateway HTTP API | `POST /eventos`, `POST /heartbeat` → λ ingesta · `GET /eventos` → λ consulta. Throttling 20 rps / ráfaga 40. Access logs. |
| 4 Lambdas (Python 3.12, arm64, 128 MB) | `ingesta`, `consulta`, `reporte`, `vigia`, empaquetadas con `archive_file` desde `cloud/lambdas/<nombre>/` |
| DynamoDB on-demand | `sismofog-eventos` (PK `evento_id`, GSI `por_dia`: `dia` + `inicio`) · `sismofog-nodos` (PK `nodo`) |
| SNS | Tópico `sismofog-alertas` + suscripción de correo |
| EventBridge Scheduler | `reporte` diario 23:55 America/Lima · `vigia` cada 2 min |
| S3 | `sismofog-reportes-<cuenta>` (privado, reportes expiran a los 90 días) |
| IAM | Un rol por Lambda con mínimo privilegio (tabla del README de `cloud/lambdas`) + rol del Scheduler |
| CloudWatch | Log groups con retención 7 días + alarma de errores por Lambda → SNS |

La API key (header `x-api-key`) la valida la Lambda: Terraform la genera
aleatoria y la pasa como variable `API_KEY` a `ingesta` y `consulta`.

## Primera vez (una sola persona con acceso a la cuenta)

```bash
cd infra/bootstrap
cp terraform.tfvars.example terraform.tfvars   # poner el correo de alertas
terraform init && terraform apply
```

Esto crea el bucket `sismofog-tfstate-<cuenta>`, el proveedor OIDC de GitHub, el
rol `sismofog-github-actions` (solo lo puede asumir `main` de `PatrikRam/sismofog`)
y el presupuesto mensual de 5 USD (avisos al 20 %, 80 % real y 100 % previsto;
cuenta el gasto **antes** de aplicar créditos, si no nunca avisaría). El correo
queda en `s3://sismofog-tfstate-<cuenta>/config/terraform.tfvars`, que el
pipeline descarga: no hacen falta GitHub Secrets.

AWS manda dos correos de confirmación (SNS y presupuesto): hay que aceptarlos.

## Despliegue

Automático con `.github/workflows/cd.yml` al fusionar en `main`:
OIDC → `terraform apply` → smoke test (`POST /eventos` = 201, sin clave = 401,
`GET /eventos` = 200) → imagen del detector a GHCR (`ghcr.io/patrikram/sismofog-detector:<sha>`).

A mano (necesita el código de las Lambdas en `cloud/lambdas/`):

```bash
cd infra/terraform
terraform init -backend-config="bucket=sismofog-tfstate-<cuenta>" -backend-config="region=us-east-2"
aws s3 cp s3://sismofog-tfstate-<cuenta>/config/terraform.tfvars .
terraform apply
```

## Datos para el `.env` del nodo Fog (Persona 2)

```bash
terraform output -raw api_url   # URL base, p. ej. https://abc123.execute-api.us-east-2.amazonaws.com
terraform output -raw api_key   # valor del header x-api-key
```

## Destrucción limpia

```bash
./infra/destroy.sh          # borra la capa serverless y comprueba que no quede nada
./infra/destroy.sh --todo   # además borra rol OIDC, presupuesto y bucket del estado
```

O desde GitHub: Actions → CD → *Run workflow* → `destroy` (solo la capa serverless).
Todo está configurado para borrarse sin pasos manuales: buckets con
`force_destroy`, tablas sin protección de borrado y log groups administrados por
Terraform (no quedan huérfanos).

## Costo estimado

Uso del prototipo: 1 heartbeat/min (≈ 43 200/mes), vigía cada 2 min (≈ 21 600/mes),
decenas de eventos.

| Servicio | Uso/mes | Costo aprox. |
|---|---|---|
| Lambda | ≈ 65 000 invocaciones, 128 MB | 0 (capa siempre gratuita: 1 M invocaciones) |
| API Gateway HTTP | ≈ 43 000 peticiones | ≈ 0.05 USD |
| DynamoDB on-demand | ≈ 43 000 escrituras + 21 600 scans pequeños | ≈ 0.06 USD |
| EventBridge Scheduler | ≈ 22 000 invocaciones | 0 (14 M gratis) |
| SNS correo | < 100 correos | 0 (1 000 gratis) |
| CloudWatch | logs < 100 MB, 4 alarmas | 0 (5 GB y 10 alarmas gratis) |
| S3 | 30 reportes HTML + estado | < 0.01 USD |
| **Total** | | **≈ 0.10–0.20 USD/mes** |

Una prueba de carga con k6 (p. ej. 50 VU × 5 min ≈ 100 000 peticiones) suma unos
0.10–0.25 USD. No hay nada que cobre por hora.
