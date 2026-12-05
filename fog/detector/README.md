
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

## 4. Desactivar el entorno virtual

Al finalizar el trabajo, ejecutar:

```bash
deactivate
```

## 5. Estado del desarrollo

- [x] Preparación del entorno de desarrollo.
- [ ] Configuración de Mosquitto y MQTT.
- [ ] Simulador de dispositivos IoT.
- [ ] Recepción y validación de mediciones.
- [ ] Implementación del algoritmo STA/LTA.
- [ ] Implementación del mecanismo de consenso.
- [ ] Generación de eventos.
- [ ] Integración del detector.
- [ ] Pruebas y calibración.

## 6. Consideraciones

- Ejecutar los comandos desde la raíz del repositorio.
- El desarrollo local no requiere Docker.
- Todas las dependencias Python se encuentran en un único archivo `requirements.txt`.
- El entorno virtual `.venv` no debe subirse al repositorio.
- El sistema es un prototipo académico y no sustituye un sistema oficial de alerta sísmica.
