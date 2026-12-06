"""Repite N veces golpe y sacudida y cuenta los eventos confirmados.

Uso: python tools/repetir.py --veces 10
Requiere el detector corriendo con docker compose.
"""
import argparse
import subprocess
import sys
import time

COMPOSE = ["docker", "compose", "-f", "fog/docker-compose.dev.yml"]


def contar_confirmados():
    salida = subprocess.run(
        COMPOSE + ["logs", "detector"], check=False, capture_output=True, text=True
    ).stdout
    return salida.count("CONSENSUS CONFIRMED")


def correr(modo):
    subprocess.run(
        [sys.executable, "tools/simulador.py", "--modo", modo,
         "--duracion", "25", "--evento-en", "13"],
        check=True,
    )
    time.sleep(3)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--veces", type=int, default=10)
    a = p.parse_args()

    resultados = {}
    for modo in ("golpe", "sacudida"):
        antes = contar_confirmados()
        for i in range(a.veces):
            print(f"{modo} {i + 1}/{a.veces}")
            correr(modo)
        resultados[modo] = contar_confirmados() - antes

    print()
    print(f"Golpe: {resultados['golpe']} / {a.veces} falsos positivos (esperado 0)")
    print(f"Sacudida: {resultados['sacudida']} / {a.veces} detectados (esperado >= 9)")


if __name__ == "__main__":
    main()