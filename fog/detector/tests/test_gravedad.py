"""El detector debe funcionar con el sensor Accelerometer (con gravedad)."""

import json

from conftest import HZ, senal_golpe, senal_reposo
from gravedad import FiltroGravedad, GravedadManager
from models import AccelerationSample
from receptor import parse_sensorcast_message
from sta_lta import StaLtaDetector

G = 9.81
T0_MS = 1_796_600_000_000


def _muestra(i, x, y, z, source="sensorcast-acc", device="A"):
    ms = T0_MS + i * 1000 // HZ
    return AccelerationSample(
        device_id=device,
        timestamp_ns=ms * 1_000_000,
        x=x,
        y=y,
        z=z,
        source=source,
        source_timestamp=ms,
        received_monotonic_ns=ms * 1_000_000,
    )


def _disparos(senal, con_gravedad):
    """Corre STA/LTA sobre la señal (en el eje x) y cuenta disparos."""
    filtro = FiltroGravedad()
    det = StaLtaDetector("A")
    disparos = 0
    for i, a in enumerate(senal):
        s = _muestra(i, a, 0.0, G if con_gravedad else 0.0)
        if con_gravedad:
            s = filtro.process(s)
        disparos += det.process(s).triggered
    return disparos


def test_receptor_acepta_accelerometer_y_lo_marca():
    topic = "sensorcast/sismofog-phone-A/Accelerometer"
    data = {
        "sensor": "Accelerometer",
        "type": 1,
        "timestamp": T0_MS,
        "accuracy": 3,
        "values": {"x": 0.1, "y": -0.4, "z": 9.81},
    }
    [s] = parse_sensorcast_message(topic, json.loads(json.dumps(data)), 1, 1)
    assert s.source == "sensorcast-acc"
    assert s.device_id == "A"


def test_receptor_linear_acceleration_sigue_igual():
    topic = "sensorcast/sismofog-phone-B/Linear Acceleration"
    data = {
        "sensor": "Linear Acceleration",
        "type": 10,
        "timestamp": T0_MS,
        "values": {"x": 0, "y": 0, "z": 0.1},
    }
    [s] = parse_sensorcast_message(topic, data, 1, 1)
    assert s.source == "sensorcast"


def test_receptor_ignora_otros_sensores():
    topic = "sensorcast/sismofog-phone-A/Light"
    data = {
        "sensor": "Light",
        "type": 5,
        "timestamp": T0_MS,
        "values": {"x": 1, "y": 0, "z": 0},
    }
    assert parse_sensorcast_message(topic, data, 1, 1) == []


def test_filtro_quita_la_gravedad_en_reposo():
    filtro = FiltroGravedad()
    ultima = None
    for i in range(10 * HZ):
        ultima = filtro.process(_muestra(i, 0.3, -0.2, G))
    assert ultima.magnitude < 1e-6


def test_manager_no_toca_linear_acceleration():
    m = GravedadManager()
    s = _muestra(0, 0.0, 0.0, 0.5, source="sensorcast")
    assert m.process(s) is s


def test_golpe_se_detecta_con_gravedad(rng):
    assert _disparos(senal_golpe(rng), con_gravedad=True) >= 1


def test_reposo_no_dispara_con_gravedad(rng):
    assert _disparos(senal_reposo(rng), con_gravedad=True) == 0


def test_sin_filtro_la_gravedad_oculta_el_golpe(rng):
    """Justifica el filtro: sin restar la gravedad el golpe no se ve."""
    det = StaLtaDetector("A")
    disparos = 0
    for i, a in enumerate(senal_golpe(rng)):
        disparos += det.process(_muestra(i, a, 0.0, G)).triggered
    assert disparos == 0
