#!/usr/bin/env python3
"""Celulares virtuales. Uso: python simulador.py --modo sacudida --celulares 3"""
import argparse
import json
import math
import random
import threading
import time

import paho.mqtt.client as mqtt

HZ = 50


def acel(t, vibrando):
    x, y, z = (random.gauss(0, 0.02) for _ in range(3))
    if vibrando:
        v = 0.8 * math.sin(2 * math.pi * 8 * t)
        x, y = x + v, y + 0.5 * v
    return x, y, z


def celular(nombre, a, inicio_vibra):
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{nombre}")
    if a.user:
        c.username_pw_set(a.user, a.password)
    c.connect(a.host, a.port)
    c.loop_start()
    t0 = time.time()
    for i in range(int(a.duracion * HZ)):
        t = i / HZ
        vib = inicio_vibra is not None and inicio_vibra <= t < inicio_vibra + a.dur_evento
        x, y, z = acel(t, vib)
        msg = {
            "sensor": "LinearAcceleration",
            "type": 10,
            "timestamp": int(time.time() * 1000),
            "accuracy": 3,
            "values": {"x": x, "y": y, "z": z},
        }
        c.publish(f"sensorcast/sismofog-phone-{nombre}/LinearAcceleration", json.dumps(msg))
        time.sleep(max(0, t0 + (i + 1) / HZ - time.time()))
    c.loop_stop()
    c.disconnect()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--modo", choices=["reposo", "golpe", "sacudida"], default="reposo")
    p.add_argument("--celulares", type=int, default=3)
    p.add_argument("--duracion", type=float, default=30)
    p.add_argument("--evento-en", type=float, default=15)
    p.add_argument("--dur-evento", type=float, default=3)
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=1883)
    p.add_argument("--user")
    p.add_argument("--password")
    a = p.parse_args()

    hilos = []
    for i in range(a.celulares):
        nombre = chr(65 + i) if i < 26 else f"c{i}"
        if a.modo == "reposo":
            inicio = None
        elif a.modo == "golpe":
            inicio = a.evento_en if i == 0 else None
        else:
            inicio = a.evento_en + random.uniform(0, 0.3)
        h = threading.Thread(target=celular, args=(nombre, a, inicio))
        h.start()
        hilos.append(h)
    for h in hilos:
        h.join()


if __name__ == "__main__":
    main()