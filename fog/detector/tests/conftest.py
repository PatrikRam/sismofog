"""Generadores de señales sintéticas para probar el detector."""
import sys
from pathlib import Path

import numpy as np
import pytest

# El detector importa "from config import ..." sin prefijo
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

HZ = 50


@pytest.fixture
def rng():
    return np.random.default_rng(42)


def _ruido(rng, segundos):
    n = int(segundos * HZ)
    return rng.normal(0, 0.02, n)


def senal_reposo(rng, segundos=30):
    """Solo ruido de fondo."""
    return _ruido(rng, segundos)


def senal_golpe(rng, segundos=30, inicio=15, dur=1.0):
    """Ruido de fondo y una vibración corta y fuerte."""
    a = _ruido(rng, segundos)
    i0, i1 = int(inicio * HZ), int((inicio + dur) * HZ)
    t = np.arange(i1 - i0) / HZ
    a[i0:i1] += 0.8 * np.sin(2 * np.pi * 8 * t)
    return a


@pytest.fixture
def reposo(rng):
    return senal_reposo(rng)


@pytest.fixture
def golpe(rng):
    return senal_golpe(rng)