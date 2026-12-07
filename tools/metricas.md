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

`k6 run -e API_URL=... -e API_KEY=... tools/carga.js` (50 usuarios virtuales máx., 60 s)

| Dato | Valor |
|---|---|
| Usuarios virtuales máx. | 50 |
| Peticiones totales | 15 957 (265 por segundo) |
| Respuestas 201 (aceptadas) | 1 231 (7.7 %) |
| Respuestas 429 (limitadas) | 14 726 (92.3 %) |
| Latencia p95, todas las peticiones | 176 ms |
| Latencia p95, solo las aceptadas | 212 ms |

Límite configurado en API Gateway (Terraform de P1): 20 peticiones/s con ráfaga de 40.
Las peticiones aceptadas fueron ~20/s, igual al límite, y las Lambdas respondieron
sin errores. Los 429 son el throttling funcionando como protección de costo y backend,
no un fallo de la capa serverless. Para medir la escala de las Lambdas con 50 usuarios
habría que subir el límite durante la prueba y revisar la concurrencia de Lambda de la cuenta.
## 7. Escalabilidad del Fog (simulador)

Celulares virtuales con `tools/simulador.py` en modo sacudida (30 s, evento a los 15 s),
contra el detector real en Docker. El simulador y el detector corren en la misma laptop,
por lo que el CPU incluye parte de la carga del simulador y el retraso no incluye red Wi-Fi.

`python tools/simulador.py --modo sacudida --celulares N --duracion 30 --evento-en 15`

CPU medido con `docker stats` cada 2 s (se reporta el máximo). Retraso = tiempo entre el
primer disparo y la confirmación del consenso.

| Celulares | CPU máx. (%) | Retraso de alarma (ms) | Celulares en el evento |
|---|---|---|---|
| 3 | 5.68 | 70 | 3 de 3 |
| 10 | 22.73 | 60 | 10 de 10 |
| 30 | 31.40 | 3 | 30 de 30 |

Lecturas de CPU:
- 3 celulares: 0.15, 4.09, 3.99, 4.52, 5.04, 5.68, 5.44, 4.33, 4.62, 4.41
- 10 celulares: 0.10, 0.07, 0.12, 0.09, 3.24, 13.69, 17.51, 22.73
- 30 celulares: 0.08, 0.13, 2.41, 21.39, 31.40, 29.88, 31.33, 25.02, 29.66, 26.72

Conclusión: el CPU crece con el número de celulares (5.7 % → 22.7 % → 31.4 %) pero sin
acercarse a la saturación. El retraso varía entre 3 y 60-70 ms según qué dos celulares
cruzan primero el umbral; no sigue una tendencia con el número de celulares.