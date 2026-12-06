import math
import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Configuracion:
    eventos_local_url: str
    http_timeout_seconds: float
    sync_interval_seconds: float
    sync_batch_size: int
    cloud_url: str
    api_key: str = field(repr=False)
    fog_node_id: str
    heartbeat_interval_seconds: float
    detector_url: str = ""
    detector_timeout_seconds: float = 3.0

def leer_numero_positivo(nombre, predeterminado):
    valor = float(os.getenv(nombre, str(predeterminado)))

    if not math.isfinite(valor) or valor <= 0:
        raise ValueError(
            f"{nombre} debe ser un numero positivo y finito"
        )

    return valor

def validar_url(valor, nombre, esquemas):
    valor = valor.strip().rstrip("/")
    url = urlsplit(valor)

    if (
        url.scheme not in esquemas
        or not url.hostname
        or any(caracter.isspace() for caracter in valor)
    ):
        raise ValueError(f"{nombre} contiene una URL invalida")

    if (
        url.username is not None
        or url.password is not None
        or "?" in valor
        or "#" in valor
    ):
        raise ValueError(
            f"{nombre} contiene elementos no permitidos"
        )

    puerto = url.port

    if puerto is not None and not 1 <= puerto <= 65535:
        raise ValueError(f"{nombre} contiene un puerto invalido")

    return valor

def cargar_configuracion(*, exigir_cloud=False):
    eventos_local_url = validar_url(
        os.getenv(
            "EVENTOS_LOCAL_URL",
            "http://127.0.0.1:8000"
        ),
        "EVENTOS_LOCAL_URL",
        {"http", "https"}
    )

    http_timeout_seconds = leer_numero_positivo(
        "HTTP_TIMEOUT_SECONDS", 15
    )

    sync_interval_seconds = leer_numero_positivo(
        "SYNC_INTERVAL_SECONDS", 5
    )

    sync_batch_size = int(
        os.getenv("SYNC_BATCH_SIZE", "100")
    )

    if not 1 <= sync_batch_size <= 1000:
        raise ValueError(
            "SYNC_BATCH_SIZE debe estar entre 1 y 1000"
        )

    cloud_url = os.getenv("CLOUD_URL", "").strip()
    api_key = os.getenv("API_KEY", "").strip()

    if cloud_url:
        cloud_url = validar_url(
            cloud_url,
            "CLOUD_URL",
            {"https"}
        )

    if bool(cloud_url) != bool(api_key):
        raise ValueError(
            "CLOUD_URL y API_KEY deben configurarse juntas"
        )

    if exigir_cloud and not cloud_url:
        raise ValueError(
            "Se requieren CLOUD_URL y API_KEY"
        )

    fog_node_id = os.getenv(
        "FOG_NODE_ID", "fog-1"
    ).strip()

    if not fog_node_id or len(fog_node_id) > 128:
        raise ValueError(
            "FOG_NODE_ID debe tener entre 1 y 128 caracteres"
        )

    heartbeat_interval_seconds = leer_numero_positivo(
        "HEARTBEAT_INTERVAL_SECONDS", 60
    )

    detector_url = os.getenv("DETECTOR_URL", "").strip()

    if detector_url:
        detector_url = validar_url(
            detector_url,
            "DETECTOR_URL",
            {"http", "https"}
        )

    detector_timeout_seconds = leer_numero_positivo(
        "DETECTOR_TIMEOUT_SECONDS", 3
    )

    return Configuracion(
        eventos_local_url=eventos_local_url,
        http_timeout_seconds=http_timeout_seconds,
        sync_interval_seconds=sync_interval_seconds,
        sync_batch_size=sync_batch_size,
        cloud_url=cloud_url,
        api_key=api_key,
        fog_node_id=fog_node_id,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
        detector_url=detector_url,
        detector_timeout_seconds=detector_timeout_seconds
    )