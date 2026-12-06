from collections import deque
from threading import Lock
from time import monotonic


class Alarma:

    def __init__(self, duracion=10):
        self.duracion = duracion
        self.evento_id = None
        self.celulares = []
        self.expiracion = 0
        self.lock = Lock()
        self.recientes = deque(maxlen=256)

    def activar(self, evento_id, celulares):
        with self.lock:
            if evento_id in self.recientes:
                return False

            self.evento_id = evento_id
            self.celulares = list(celulares)
            self.expiracion = monotonic() + self.duracion
            self.recientes.append(evento_id)

            return True

    def estado(self):
        with self.lock:
            activa = monotonic() < self.expiracion

            return {
                "activa": activa,
                "evento_id": self.evento_id if activa else None,
                "celulares": self.celulares.copy() if activa else []
            }
