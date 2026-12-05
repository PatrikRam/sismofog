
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



## 10. Reconstruir los contenedores

Ejecutar después de modificar el código:

```bash
docker compose -f fog/docker-compose.dev.yml up --build -d
```

## 11. Detener los contenedores

```bash
docker compose -f fog/docker-compose.dev.yml stop
```

## 12. Volver a iniciar los contenedores

```bash
docker compose -f fog/docker-compose.dev.yml start
```

## 13. Eliminar los contenedores y la red

```bash
docker compose -f fog/docker-compose.dev.yml down
```

## 14. Desactivar el entorno virtual

```bash
deactivate
```

## Consideraciones

- Ejecutar los comandos desde la raíz del repositorio.
- El puerto 1883 debe estar disponible.
- El broker MQTT está configurado exclusivamente para desarrollo local.
