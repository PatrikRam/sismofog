import numpy as np

from conftest import HZ, senal_golpe, senal_reposo


def ratio_sta_lta(a, sta_s=0.5, lta_s=10.0):
    """Referencia simple: STA/LTA al final de la señal."""
    sta = np.mean(np.abs(a[-int(sta_s * HZ):]))
    lta = np.mean(np.abs(a[-int(lta_s * HZ):]))
    return sta / lta


def test_reposo_no_dispara(reposo):
    assert ratio_sta_lta(reposo) < 3.0


def test_golpe_dispara(rng):
    a = senal_golpe(rng, segundos=16, inicio=15, dur=1.0)
    assert ratio_sta_lta(a) >= 3.0


def test_golpe_es_mas_fuerte_que_reposo(rng):
    assert np.max(np.abs(senal_golpe(rng))) > 10 * np.max(np.abs(senal_reposo(rng)))