"""Quita la gravedad de las muestras del acelerómetro.

Los celulares sin giroscopio no ofrecen el sensor Linear Acceleration, solo
Accelerometer, que incluye la gravedad (~9.8 m/s²). Sobre esa magnitud casi
constante el STA/LTA no ve las vibraciones, así que se estima la gravedad con
un filtro pasa-bajos por eje (promedio exponencial) y se resta: lo que queda
es la aceleración lineal.
"""

from dataclasses import replace

from config import GRAVITY_TIME_CONSTANT_SECONDS, SENSORCAST_SOURCE_ACCELEROMETER
from models import AccelerationSample

# Si entre dos muestras pasa más que esto, se reinicia la estimación.
MAX_GAP_NS = 2_000_000_000


class FiltroGravedad:
    """Estimación de gravedad independiente para un dispositivo."""

    def __init__(self, constante_tiempo_s: float = GRAVITY_TIME_CONSTANT_SECONDS):
        self.constante_tiempo_ns = constante_tiempo_s * 1_000_000_000
        self.gravedad: tuple[float, float, float] | None = None
        self.ultimo_ns: int | None = None

    def process(self, sample: AccelerationSample) -> AccelerationSample:
        actual = (sample.x, sample.y, sample.z)
        # Hora de la medición en el celular (ms): no depende de cómo MQTT
        # agrupe los mensajes al llegar.
        t = sample.source_timestamp * 1_000_000

        if (
            self.gravedad is None
            or self.ultimo_ns is None
            or not 0 <= t - self.ultimo_ns <= MAX_GAP_NS
        ):
            # Primera muestra (o hueco): se asume en reposo.
            self.gravedad = actual
        else:
            dt = t - self.ultimo_ns
            alfa = self.constante_tiempo_ns / (self.constante_tiempo_ns + dt)
            self.gravedad = tuple(
                alfa * g + (1 - alfa) * a
                for g, a in zip(self.gravedad, actual, strict=True)
            )

        self.ultimo_ns = t
        gx, gy, gz = self.gravedad

        return replace(sample, x=sample.x - gx, y=sample.y - gy, z=sample.z - gz)


class GravedadManager:
    """Aplica el filtro solo a las muestras que traen gravedad."""

    def __init__(self):
        self.filtros: dict[str, FiltroGravedad] = {}

    def process(self, sample: AccelerationSample) -> AccelerationSample:
        if sample.source != SENSORCAST_SOURCE_ACCELEROMETER:
            return sample

        filtro = self.filtros.get(sample.device_id)
        if filtro is None:
            filtro = self.filtros[sample.device_id] = FiltroGravedad()

        return filtro.process(sample)

    def remove_device(self, device_id: str):
        self.filtros.pop(device_id, None)

    def reset(self):
        self.filtros.clear()
