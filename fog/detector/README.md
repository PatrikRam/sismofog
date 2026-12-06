
# SismoFog - Detector Fog

Microservicio encargado de detectar vibraciones mediante el algoritmo STA/LTA y un mecanismo de consenso entre dispositivos IoT.

## 1. Requisitos

- Git.
- Docker Desktop con Docker Compose.
- Python 3.12 o 3.13 (desarrollo local).

## 2. Clonar el repositorio

```bash
git clone https://github.com/PatrikRam/sismofog.git
cd sismofog
```

## 3. Configurar el entorno virtual

Necesario únicamente para el simulador local y las pruebas fuera de Docker.

### Windows

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r fog/detector/requirements.txt
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r fog/detector/requirements.txt
```

## 4. Ejecutar los microservicios

Iniciar Docker Desktop y ejecutar desde la raíz del repositorio:

```bash
docker compose -f fog/docker-compose.dev.yml up --build -d
```

## 5. Verificar los contenedores

```bash
docker compose -f fog/docker-compose.dev.yml ps
```


### 5.1. Verificar el estado operativo del detector

El detector dispone de un endpoint HTTP interno de salud:

- Método: GET.
- Endpoint: `/health`.
- Puerto interno: 8081.
- Formato de respuesta: JSON.

| Código HTTP | Respuesta | Significado |
|---|---|---|
| 200 | `{"detector_activo": true}` | Detector operativo y conectado a MQTT. |
| 503 | `{"detector_activo": false}` | Detector sin disponibilidad operativa confirmada. |

Para consultar el estado desde el propio contenedor:

```bash
docker compose -f fog/docker-compose.dev.yml exec -T detector python -c "import http.client; c=http.client.HTTPConnection('127.0.0.1',8081,timeout=5); c.request('GET','/health'); r=c.getresponse(); print(r.status,r.read().decode()); c.close()"
```

El endpoint comprueba la conexión MQTT y la actividad reciente
del ciclo principal del detector, con un límite de vigencia de
10 segundos.

El sincronizador consulta este endpoint mediante la dirección
`http://detector:8081` dentro de la red Docker e incorpora el
resultado en el heartbeat enviado a Cloud.

El puerto 8081 no se publica hacia el equipo anfitrión ni
hacia Internet.

Si el detector se detiene o pierde su conexión MQTT, el
sincronizador puede continuar enviando heartbeats con
`detector_activo: false`.

Se verificaron mediante Docker la disponibilidad del endpoint,
la caída y recuperación del detector y la reconexión automática
después de una interrupción de Mosquitto.

Esta comprobación no certifica la precisión del algoritmo de
detección ni la disponibilidad de los dispositivos IoT.


## 6. Visualizar los logs

### Todos los servicios

```bash
docker compose -f fog/docker-compose.dev.yml logs -f
```

### Detector

```bash
docker compose -f fog/docker-compose.dev.yml logs -f detector
```

### Mosquitto

```bash
docker compose -f fog/docker-compose.dev.yml logs -f mosquitto
```


## 7. Probar la comunicación MQTT

### Mensaje válido

```powershell
'{"deviceId":"A","payload":[{"name":"accelerometer","time":1796433684137650700,"values":{"x":0.12,"y":0.08,"z":0.01}}]}' | docker compose -f fog/docker-compose.dev.yml exec -T mosquitto mosquitto_pub -h localhost -t "sismo/A/acc" -s
```

### Mensaje inválido

```bash
docker compose -f fog/docker-compose.dev.yml exec mosquitto mosquitto_pub -h localhost -t "sismo/A/acc" -m "mensaje-invalido"
```

### Verificar los resultados

```bash
docker compose -f fog/docker-compose.dev.yml logs --tail 20 detector
```


## 8. Ejecutar el simulador de dispositivos IoT

Con los contenedores ejecutándose y el entorno virtual activado:

### Reiniciar el detector antes de cada escenario

```bash
docker compose -f fog/docker-compose.dev.yml restart detector
```

Esperar a que el detector se conecte al broker MQTT antes de ejecutar cada escenario.

### Reposo

```bash
python tools/simulators/simulador_local.py --modo reposo --duracion 20
```

### Golpe aislado

```bash
python tools/simulators/simulador_local.py --modo golpe --duracion 20
```

### Vibración compartida

```bash
python tools/simulators/simulador_local.py --modo sacudida --duracion 20
```

### Visualizar los logs del detector

```bash
docker compose -f fog/docker-compose.dev.yml logs -f detector
```


### Visualizar las detecciones y consensos

```powershell
docker compose -f fog/docker-compose.dev.yml logs detector | Select-String "Vibration detected|Vibration ended|CONSENSUS CONFIRMED|CONSENSUS ENDED"
```

### Visualizar únicamente los consensos

```powershell
docker compose -f fog/docker-compose.dev.yml logs detector | Select-String "CONSENSUS"
```


## 9. Verificar la publicación de eventos MQTT

### Suscribirse a los eventos

```bash
docker compose -f fog/docker-compose.dev.yml exec mosquitto mosquitto_sub -h localhost -t "sismo/eventos/#" -q 1 -v
```

### Generar eventos desde el simulador

En otra terminal, con el entorno virtual activado:

```bash
python tools/simulators/simulador_local.py --modo sacudida --duracion 20
```

### Visualizar los eventos generados

```powershell
docker compose -f fog/docker-compose.dev.yml logs detector | Select-String "EVENT QUEUED"
```

### Visualizar las confirmaciones de publicación MQTT

```powershell
docker compose -f fog/docker-compose.dev.yml logs detector | Select-String "MQTT publication acknowledged"
```

### Visualizar los consensos y eventos

```powershell
docker compose -f fog/docker-compose.dev.yml logs detector | Select-String "CONSENSUS|EVENT QUEUED"
```


## 10. Conectar dispositivos IoT reales

### Habilitar el acceso MQTT desde la red local

Identificar la dirección IPv4 del equipo:

```powershell
ipconfig
```

Configurar la dirección IP correspondiente:

```powershell
$env:MQTT_BIND_ADDRESS = "192.1XX.X.X"
docker compose -f fog/docker-compose.dev.yml up --build -d
```

### Configurar SensorCast

| Parámetro | Valor |
|---|---|
| Broker MQTT | Dirección IP del nodo Fog |
| Puerto | 1883 |
| Client ID | `sismofog-phone-A`, `sismofog-phone-B` o `sismofog-phone-C` |
| Sensor | Linear Acceleration |
| Frecuencia nominal | 50 Hz (20 ms) |
| Formato | JSON |
| Autenticación | Desactivada |
| TLS | Desactivado |

Los celulares deben estar conectados a la misma red local que el nodo Fog.

### Verificar la recepción MQTT

```bash
docker compose -f fog/docker-compose.dev.yml exec mosquitto mosquitto_sub -h localhost -t "sensorcast/+/+" -v
```

### Verificar las muestras y el estado de los dispositivos

```powershell
docker compose -f fog/docker-compose.dev.yml logs -f detector | Select-String "DEVICE|SAMPLE|INTERRUPTED"
```

### Restaurar el acceso exclusivamente local

Detener la transmisión de SensorCast antes de ejecutar:

```powershell
Remove-Item Env:MQTT_BIND_ADDRESS -ErrorAction SilentlyContinue
docker compose -f fog/docker-compose.dev.yml up -d
```

## 11. Verificar el código

Con el entorno virtual activado:

```bash
ruff format fog/detector
ruff check fog/detector
python -m compileall fog/detector
docker compose -f fog/docker-compose.dev.yml config --quiet
```

## 11. Reconstruir los contenedores

Ejecutar después de modificar el código:

```bash
docker compose -f fog/docker-compose.dev.yml up --build -d
```

## 12. Detener los contenedores

```bash
docker compose -f fog/docker-compose.dev.yml stop
```

## 13. Volver a iniciar los contenedores

```bash
docker compose -f fog/docker-compose.dev.yml start
```

## 14. Eliminar los contenedores y la red

```bash
docker compose -f fog/docker-compose.dev.yml down
```

## 15. Desactivar el entorno virtual

```bash
deactivate
```

## Consideraciones

- Ejecutar los comandos desde la raíz del repositorio.
- El puerto 1883 debe estar disponible.
- El broker MQTT utiliza localhost de manera predeterminada.
- Habilitar el acceso MQTT únicamente en redes locales de confianza.
- No exponer el broker MQTT a Internet.
- Detener la transmisión de los celulares antes de ejecutar el simulador.
- La frecuencia nominal es de 50 Hz, con una cobertura mínima del 80 % para STA/LTA.
