import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


class Outbox:

    def __init__(self, ruta_db=None):
        self.ruta_db = (
            Path(ruta_db) if ruta_db is not None
            else Path(__file__).resolve().parent / "data" / "eventos.db"
        )

        self.ruta_db.parent.mkdir(parents=True, exist_ok=True)

        with closing(sqlite3.connect(self.ruta_db)) as conexion, conexion:
            conexion.execute("""
                CREATE TABLE IF NOT EXISTS eventos (
                    orden INTEGER PRIMARY KEY AUTOINCREMENT,
                    evento_id TEXT NOT NULL UNIQUE,
                    contenido TEXT NOT NULL,
                    sincronizado_en TEXT
                )
            """)

    def guardar(self, evento):
        evento_id = evento.get("evento_id")

        if not isinstance(evento_id, str) or not evento_id.strip():
            raise ValueError("evento_id debe ser un texto no vacío")

        contenido = json.dumps(
            evento,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True
        )

        with closing(sqlite3.connect(self.ruta_db)) as conexion, conexion:
            cursor = conexion.execute("""
                INSERT INTO eventos (evento_id, contenido)
                VALUES (?, ?)
                ON CONFLICT(evento_id) DO NOTHING
            """, (evento_id, contenido))

            if cursor.rowcount == 1:
                return True

            anterior = conexion.execute("""
                SELECT contenido FROM eventos
                WHERE evento_id = ?
            """, (evento_id,)).fetchone()[0]

            if anterior != contenido:
                raise ValueError("El evento_id ya existe con otros datos")

            return False

    def pendientes(self, limite=100):
        with closing(sqlite3.connect(self.ruta_db)) as conexion:
            filas = conexion.execute("""
                SELECT contenido FROM eventos
                WHERE sincronizado_en IS NULL
                ORDER BY orden ASC
                LIMIT ?
            """, (limite,)).fetchall()

        return [json.loads(fila[0]) for fila in filas]

    def listar(self, limite=100):
        with closing(sqlite3.connect(self.ruta_db)) as conexion:
            filas = conexion.execute("""
                SELECT contenido, sincronizado_en FROM eventos
                ORDER BY orden DESC
                LIMIT ?
            """, (limite,)).fetchall()

        return [
            {
                "evento": json.loads(contenido),
                "sincronizado_en": fecha
            }
            for contenido, fecha in filas
        ]

    def marcar_sincronizado(self, evento_id):
        fecha = datetime.now(timezone.utc).isoformat()

        with closing(sqlite3.connect(self.ruta_db)) as conexion, conexion:
            cursor = conexion.execute("""
                UPDATE eventos
                SET sincronizado_en = COALESCE(sincronizado_en, ?)
                WHERE evento_id = ?
            """, (fecha, evento_id))

            return cursor.rowcount == 1
