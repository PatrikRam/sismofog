
# SismoFog - Detector Fog

Módulo encargado de recibir, procesar y analizar las mediciones de aceleración provenientes de dispositivos IoT para detectar vibraciones mediante el algoritmo STA/LTA y un mecanismo de consenso.

## 1. Requisitos previos

- Git
- Python 3.12 o 3.13
- Eclipse Mosquitto (MQTT)

## 2. Instalación y configuración del entorno

### 2.1. Clonar el repositorio

```bash
git clone https://github.com/PatrikRam/sismofog.git
cd sismofog
```

### 2.2. Crear el entorno virtual

```powershell
python -m venv .venv
```

### 2.3. Activar el entorno virtual

Windows (PowerShell):

```powershell
.\.venv\Scripts\Activate.ps1
```

Linux / macOS:

```bash
source .venv/bin/activate
```

### 2.4. Instalar las dependencias

Desde la raíz del repositorio, ejecutar:

```bash
python -m pip install --upgrade pip
pip install -r fog/detector/requirements.txt
```

### 2.5. Verificar la instalación

```bash
python --version
pip list
pip check
```

El resultado esperado de `pip check` es:

```text
No broken requirements found.
```

## 3. Dependencias

| Dependencia | Descripción |
|---|---|
| paho-mqtt | Comunicación mediante el protocolo MQTT. |
| numpy | Procesamiento numérico de señales de aceleración. |
| pytest | Ejecución de pruebas automatizadas. |
| ruff | Análisis estático y calidad del código Python. |


## 4. Configuración del broker MQTT

### 4.1. Instalar Eclipse Mosquitto

Descargar e instalar Eclipse Mosquitto desde:

https://mosquitto.org/download/

Versión utilizada durante el desarrollo: 2.0.22.

Ruta de instalación en Windows:

`C:\Program Files\mosquitto`

Verificar la instalación:

```powershell
& "C:\Program Files\mosquitto\mosquitto.exe" -h
```

### 4.2. Configuración del broker

El archivo de configuración se encuentra en:

`fog/mosquitto/mosquitto.conf`

Configuración para desarrollo local:

- Host: 127.0.0.1
- Puerto: 1883
- Autenticación: anónima
- Persistencia: desactivada
- Protocolo: MQTT

### 4.3. Verificar el servicio de Windows

Comprobar si Mosquitto se está ejecutando como servicio:

```powershell
Get-Service -Name mosquitto
```

Si el servicio está en estado Running, detenerlo desde PowerShell como administrador antes de iniciar el broker manualmente:

```powershell
Stop-Service -Name mosquitto
```

Verificar que el puerto 1883 esté disponible:

```powershell
netstat -ano | findstr :1883
```

### 4.4. Ejecutar el broker MQTT

Desde la raíz del repositorio, abrir una terminal y ejecutar:

```powershell
& "C:\Program Files\mosquitto\mosquitto.exe" -c "fog/mosquitto/mosquitto.conf" -v
```

Mantener esta terminal abierta durante las pruebas.

### 4.5. Topics MQTT

| Dispositivo | Topic |
|---|---|
| Celular A | sismo/A/acc |
| Celular B | sismo/B/acc |
| Celular C | sismo/C/acc |
| Detector | sismo/+/acc |

El detector utiliza el comodín + para recibir las mediciones de todos los dispositivos.

### 4.6. Probar la suscripción

Abrir una segunda terminal:

```powershell
& "C:\Program Files\mosquitto\mosquitto_sub.exe" -h 127.0.0.1 -p 1883 -t "sismo/+/acc" -v
```

### 4.7. Probar la publicación

Abrir una tercera terminal:

```powershell
& "C:\Program Files\mosquitto\mosquitto_pub.exe" -h 127.0.0.1 -p 1883 -t "sismo/A/acc" -m "Prueba celular A"

& "C:\Program Files\mosquitto\mosquitto_pub.exe" -h 127.0.0.1 -p 1883 -t "sismo/B/acc" -m "Prueba celular B"

& "C:\Program Files\mosquitto\mosquitto_pub.exe" -h 127.0.0.1 -p 1883 -t "sismo/C/acc" -m "Prueba celular C"
```

Resultado esperado en la terminal del suscriptor:

```text
sismo/A/acc Prueba celular A
sismo/B/acc Prueba celular B
sismo/C/acc Prueba celular C
```

### 4.8. Probar la publicación de datos JSON

Generar una medición de aceleración:

```powershell
$json = @{
    deviceId = "A"
    payload = @(
        @{
            name = "accelerometer"
            time = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() * 1000000
            values = @{
                x = 0.12
                y = 0.08
                z = 0.01
            }
        }
    )
} | ConvertTo-Json -Depth 5 -Compress
```

Publicar el mensaje:

```powershell
$json | & "C:\Program Files\mosquitto\mosquitto_pub.exe" -h 127.0.0.1 -p 1883 -t "sismo/A/acc" -s
```

Formato JSON esperado:

```json
{
    "deviceId": "A",
    "payload": [
        {
            "name": "accelerometer",
            "time": 1796430400575000000,
            "values": {
                "x": 0.12,
                "y": 0.08,
                "z": 0.01
            }
        }
    ]
}
```

La marca de tiempo se expresa en nanosegundos desde la época Unix.

El formato es provisional hasta validar las mediciones de los dispositivos reales.

### 4.9. Detener el broker

Presionar Ctrl + C en la terminal donde se ejecuta Mosquitto.

### 4.10. Consideraciones de seguridad

La configuración actual está destinada exclusivamente al desarrollo local.

- Solo acepta conexiones desde 127.0.0.1.
- No requiere usuario ni contraseña.
- No requiere Docker.
- No requiere conexión a Internet durante las pruebas MQTT locales.
- La comunicación con dispositivos físicos requerirá configurar el acceso desde la red local y la autenticación.


## 5. Desactivar el entorno virtual

Al finalizar el trabajo, ejecutar:

```bash
deactivate
```

## 6. Estado del desarrollo

- [x] Preparación del entorno de desarrollo.
- [x] Configuración de Mosquitto y MQTT.
- [ ] Simulador de dispositivos IoT.
- [ ] Recepción y validación de mediciones.
- [ ] Implementación del algoritmo STA/LTA.
- [ ] Implementación del mecanismo de consenso.
- [ ] Generación de eventos.
- [ ] Integración del detector.
- [ ] Pruebas y calibración.

## 7. Consideraciones

- Ejecutar los comandos desde la raíz del repositorio.
- El desarrollo local no requiere Docker.
- Todas las dependencias Python se encuentran en un único archivo `requirements.txt`.
- El entorno virtual `.venv` no debe subirse al repositorio.
- El sistema es un prototipo académico y no sustituye un sistema oficial de alerta sísmica.
