from config import CONSENSUS_MIN_DEVICES, CONSENSUS_WINDOW_NS
from consenso import ConsensusDetector
from sta_lta import StaLtaResult

SEG = 1_000_000_000


def resultado(device, t_s, triggered=False, ended=False, ratio=1.0,
              magnitude=0.05, ready=True, interrupted=False):
    t = int(t_s * SEG)
    return StaLtaResult(
        device_id=device,
        timestamp_ns=t,
        magnitude=magnitude,
        sta=0.0,
        lta=0.0,
        ratio=ratio,
        ready=ready,
        active=triggered,
        triggered=triggered,
        ended=ended,
        received_monotonic_ns=t,
        interrupted=interrupted,
    )


def disparo(device, t_s, ratio=4.5, magnitude=0.4):
    return resultado(device, t_s, triggered=True, ratio=ratio, magnitude=magnitude)


def test_config_es_2_celulares_en_1_segundo():
    assert CONSENSUS_MIN_DEVICES == 2
    assert CONSENSUS_WINDOW_NS == SEG


def test_un_solo_celular_no_confirma():
    c = ConsensusDetector()
    r = c.process(disparo("A", 10.0))
    assert not r.confirmed
    assert not r.active


def test_dos_celulares_dentro_de_la_ventana_confirman():
    c = ConsensusDetector()
    c.process(disparo("A", 10.0))
    r = c.process(disparo("C", 10.26))
    assert r.confirmed
    assert r.active
    assert r.devices == ("A", "C")


def test_dos_celulares_fuera_de_la_ventana_no_confirman():
    c = ConsensusDetector()
    c.process(disparo("A", 10.0))
    r = c.process(disparo("B", 11.5))
    assert not r.confirmed


def test_el_mismo_celular_dos_veces_no_confirma():
    c = ConsensusDetector()
    c.process(disparo("A", 10.0))
    r = c.process(disparo("A", 10.3))
    assert not r.confirmed


def test_celular_no_listo_se_ignora():
    c = ConsensusDetector()
    c.process(disparo("A", 10.0))
    r = c.process(resultado("B", 10.2, triggered=True, ready=False))
    assert not r.confirmed


def test_con_4_celulares_se_suman_al_evento():
    c = ConsensusDetector()
    c.process(disparo("A", 10.0))
    r = c.process(disparo("B", 10.1))
    assert r.confirmed
    r = c.process(disparo("D", 10.3))
    assert r.active
    assert "D" in r.devices


def test_el_evento_termina_cuando_todos_terminan():
    c = ConsensusDetector()
    c.process(disparo("A", 10.0, ratio=4.8, magnitude=0.30))
    c.process(disparo("C", 10.26, ratio=5.6, magnitude=0.42))

    r = c.process(resultado("A", 13.0, ended=True))
    assert not r.ended

    r = c.process(resultado("C", 13.3, ended=True))
    assert r.ended
    assert r.devices == ("A", "C")
    assert r.pga_max == 0.42
    assert r.r_max == 5.6
    assert r.duration_seconds > 3.0


def test_celular_interrumpido_cierra_el_evento():
    c = ConsensusDetector()
    c.process(disparo("A", 10.0))
    c.process(disparo("B", 10.2))
    c.process(resultado("A", 11.0, interrupted=True))
    r = c.process(resultado("B", 11.5, interrupted=True))
    assert r.ended
    assert r.interrupted


def test_despues_de_terminar_puede_haber_otro_evento():
    c = ConsensusDetector()
    c.process(disparo("A", 10.0))
    c.process(disparo("B", 10.2))
    c.process(resultado("A", 12.0, ended=True))
    c.process(resultado("B", 12.0, ended=True))
    c.process(disparo("A", 20.0))
    r = c.process(disparo("B", 20.2))
    assert r.confirmed