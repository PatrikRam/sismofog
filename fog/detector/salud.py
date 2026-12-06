import json
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread


class EstadoDetector:
    def __init__(self, tiempo_maximo=10.0, reloj=time.monotonic):
        if tiempo_maximo <= 0:
            raise ValueError("El tiempo maximo debe ser positivo")

        self._tiempo_maximo = tiempo_maximo
        self._reloj = reloj
        self._lock = Lock()

        self._operativo = False
        self._ultimo_progreso = None

    def marcar_operativo(self):
        with self._lock:
            self._operativo = True
            self._ultimo_progreso = self._reloj()

    def marcar_no_operativo(self):
        with self._lock:
            self._operativo = False
            self._ultimo_progreso = None

    def esta_activo(self):
        with self._lock:
            if not self._operativo:
                return False

            if self._ultimo_progreso is None:
                return False

            tiempo_transcurrido = (
                self._reloj() - self._ultimo_progreso
            )

            return tiempo_transcurrido <= self._tiempo_maximo

@contextmanager
def servidor_salud(estado, host="0.0.0.0", puerto=8081):

    class ManejadorSalud(BaseHTTPRequestHandler):

        def do_GET(self):
            if self.path != "/health":
                self.send_error(404)
                return

            activo = estado.esta_activo()

            contenido = json.dumps({
                "detector_activo": activo
            }).encode("utf-8")

            self.send_response(200 if activo else 503)
            self.send_header(
                "Content-Type", "application/json"
            )
            self.send_header(
                "Content-Length", str(len(contenido))
            )
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

            self.wfile.write(contenido)

        def log_message(self, formato, *args):
            pass

    with ThreadingHTTPServer(
        (host, puerto),
        ManejadorSalud
    ) as servidor:

        hilo = Thread(
            target=servidor.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="servidor-salud",
            daemon=True
        )

        hilo.start()

        try:
            yield servidor
        finally:
            servidor.shutdown()
            hilo.join()
