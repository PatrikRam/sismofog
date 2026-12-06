# Métricas SismoFog

Fecha de las pruebas: 06/12/2026
Equipo: 3 celulares + laptop Fog + AWS us-east-2

## 1. Falso positivo
Golpear junto a un solo celular, 10 veces. Esperado: 0 eventos.

**Con simulador** (celulares virtuales, `tools/repetir.py`, 10 corridas): 0 / 10 falsos positivos

**Con celulares físicos:**

| Intento | Celulares disparados | ¿Evento confirmado? |
|---|---|---|
| 1 | | |
| 2 | | |
| 3 | | |
| 4 | | |
| 5 | | |
| 6 | | |
| 7 | | |
| 8 | | |
| 9 | | |
| 10 | | |

Resultado físico: ___ / 10 falsos positivos

## 2. Detección
Sacudir la mesa, 10 veces. Esperado: 9 o más detectados.

**Con simulador** (celulares virtuales, `tools/repetir.py`, 10 corridas): 10 / 10 detectados

**Con celulares físicos:**

| Intento | Celulares disparados | ¿Evento confirmado? |
|---|---|---|
| 1 | | |
| 2 | | |
| 3 | | |
| 4 | | |
| 5 | | |
| 6 | | |
| 7 | | |
| 8 | | |
| 9 | | |
| 10 | | |

Resultado físico: ___ / 10 detectados

## 3. Latencia local vs cloud

| Intento | Alarma local (ms) | Evento en DynamoDB (ms) |
|---|---|---|
| 1 | | |
| 2 | | |
| 3 | | |

Promedio local: ___ ms | Promedio cloud: ___ ms

## 4. Operación offline
Cortar internet, provocar 3 eventos, reconectar.

| Dato | Valor |
|---|---|
| Eventos provocados | 3 |
| Eventos en DynamoDB tras reconectar | |
| Duplicados | |
| Correo "nodo sin conexión" recibido | Sí / No |

## 4b. Nodo Fog caído
Detener el contenedor detector 4 min. ¿La λ vigía avisó por correo? Sí / No (tiempo: ___ min)

## 5. Reducción de datos (10 minutos en reposo)

| Dato | Valor |
|---|---|
| Mensajes MQTT recibidos | |
| Peticiones HTTP a AWS | |
| Reducción | ___ % |

## 6. Escalabilidad serverless (k6)

`k6 run -e API_URL=... -e API_KEY=... tools/carga.js`

| Dato | Valor |
|---|---|
| Usuarios virtuales máx. | 50 |
| Peticiones totales | |
| Tasa de error | |
| Latencia p95 (ms) | |

## 7. Escalabilidad del Fog (simulador)

`python tools/simulador.py --modo sacudida --celulares N --host IP_LAPTOP`

| Celulares | CPU del detector (%) | Retraso de alarma (ms) |
|---|---|---|
| 3 | | |
| 10 | | |
| 30 | | |

## Conclusiones
-