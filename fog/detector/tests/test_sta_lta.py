import numpy as np
from config import STA_LTA_THRESHOLD
from models import AccelerationSample
from sta_lta import StaLtaDetector, StaLtaManager

HZ = 50
PASO_NS = 1_000_000_000 // HZ


def muestra(device, i, x, y, z):
    t = i * PASO_NS
    return AccelerationSample(
        device_id=device,
        timestamp_ns=t,
        x=x,
        y=y,
        z=z,
        source="test",
        source_timestamp=t // 1_000_000,
        received_monotonic_ns=t,
    )


def correr(det, rng, segundos, vibrar_desde=None, vibrar_dur=1.0, device="A"):
    """Alimenta al detector con ruido y, opcionalmente, una vibración."""
    resultados = []
    for i in range(int(segundos * HZ)):
        t = i / HZ
        x, y, z = (float(v) for v in rng.normal(0, 0.02, 3))
        if vibrar_desde is not None and vibrar_desde <= t < vibrar_desde + vibrar_dur:
            v = 0.8 * np.sin(2 * np.pi * 8 * (t - vibrar_desde))
            x += float(v)
            y += float(0.5 * v)
        resultados.append(det.process(muestra(device, i, x, y, z)))
    return resultados


def test_no_esta_listo_antes_de_10_segundos(rng):
    res = correr(StaLtaDetector("A"), rng, 5)
    assert not any(r.ready for r in res)


def test_esta_listo_despues_de_la_ventana_lta(rng):
    res = correr(StaLtaDetector("A"), rng, 12)
    assert res[-1].ready


def test_reposo_no_dispara(rng):
    res = correr(StaLtaDetector("A"), rng, 30)
    assert not any(r.triggered for r in res)
    assert max(r.ratio for r in res) < STA_LTA_THRESHOLD


def test_vibracion_dispara(rng):
    res = correr(StaLtaDetector("A"), rng, 15, vibrar_desde=12)
    assert any(r.triggered for r in res)
    assert max(r.ratio for r in res) >= STA_LTA_THRESHOLD


def test_vibracion_termina(rng):
    res = correr(StaLtaDetector("A"), rng, 25, vibrar_desde=12)
    assert any(r.triggered for r in res)
    assert any(r.ended for r in res)
    assert not res[-1].active


def test_hueco_de_datos_interrumpe(rng):
    det = StaLtaDetector("A")
    correr(det, rng, 12)
    # Salto de 2 s sin datos (el máximo permitido es 0.5 s)
    r = det.process(muestra("A", 12 * HZ + 100, 0.0, 0.0, 0.0))
    assert r.interrupted
    assert not r.ready


def test_muestra_de_otro_celular_da_error():
    det = StaLtaDetector("A")
    try:
        det.process(muestra("B", 0, 0.0, 0.0, 0.0))
    except ValueError:
        return
    raise AssertionError("Debió lanzar ValueError")


def test_manager_separa_celulares(rng):
    mgr = StaLtaManager()
    res_a = correr(mgr, rng, 15, vibrar_desde=12, device="A")
    res_b = correr(mgr, rng, 15, device="B")
    assert any(r.triggered for r in res_a)
    assert not any(r.triggered for r in res_b)
    assert set(mgr.detectors) == {"A", "B"}