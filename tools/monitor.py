"""Monitor de celulares: avisa cuando un sensor detecta movimiento.

Uso: python tools/monitor.py --host localhost --umbral 0.3
Ctrl+C para salir.
"""
import argparse
import json
import time

import paho.mqtt.client as mqtt

ultimo_aviso = {}
ultimo_dato = {}
vistos = set()


def magnitud(v):
    return (v["x"] ** 2 + v["y"] ** 2 + v["z"] ** 2) ** 0.5


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=1883)
    p.add_argument("--umbral", type=float, default=0.3,
                   help="magnitud (m/s2) que cuenta como movimiento")
    p.add_argument("--silencio", type=float, default=2.0,
                   help="segundos sin datos para avisar que un celular se cayo")
    a = p.parse_args()

    # Accelerometer (type 1) incluye gravedad: se estima y se resta.
    gravedad = {}

    def on_message(client, userdata, msg):
        try:
            d = json.loads(msg.payload)
            v = d["values"]
            tipo = d.get("type")
            celular = msg.topic.split("/")[1].replace("sismofog-phone-", "")
        except (ValueError, KeyError, IndexError):
            return

        ahora = time.time()
        ultimo_dato[celular] = ahora
        if celular not in vistos:
            vistos.add(celular)
            print(f"[+] Celular {celular} conectado (type {tipo})")

        if tipo == 1:
            g = gravedad.get(celular)
            if g is None:
                gravedad[celular] = dict(v)
                return
            for k in ("x", "y", "z"):
                g[k] = 0.98 * g[k] + 0.02 * v[k]
            v = {k: v[k] - g[k] for k in ("x", "y", "z")}

        m = magnitud(v)
        if m >= a.umbral and ahora - ultimo_aviso.get(celular, 0) > 1.0:
            ultimo_aviso[celular] = ahora
            print(f"\a[!] MOVIMIENTO en celular {celular} | magnitud {m:.2f} | "
                  f"{time.strftime('%H:%M:%S')}")

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="monitor-p4")
    c.on_message = on_message
    c.connect(a.host, a.port)
    c.subscribe("sensorcast/#")
    c.loop_start()
    print(f"Escuchando en {a.host}:{a.port} (umbral {a.umbral}). Ctrl+C para salir.")

    try:
        while True:
            time.sleep(1)
            ahora = time.time()
            for cel in list(vistos):
                if ahora - ultimo_dato[cel] > a.silencio:
                    print(f"[-] Celular {cel} SIN DATOS hace {a.silencio:.0f} s")
                    vistos.discard(cel)
    except KeyboardInterrupt:
        pass
    finally:
        c.loop_stop()


if __name__ == "__main__":
    main()