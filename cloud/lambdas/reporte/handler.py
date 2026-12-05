"""λ reporte: genera el reporte HTML diario y lo guarda en S3.

Disparador: EventBridge Scheduler, todos los días a las 23:55 (America/Lima).
También se puede invocar a mano con {"dia": "AAAA-MM-DD"} para regenerar un día.

Variables de entorno:
    TABLA_EVENTOS   tabla DynamoDB de eventos
    INDICE_DIA      (opcional) nombre del GSI por día; por defecto "por_dia"
    BUCKET_REPORTES bucket S3 donde se guarda <dia>.html
    TZ_OFFSET_HORAS (opcional) -5 = Perú
"""

import json
import logging
import os
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from functools import cache
from html import escape

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)


@cache
def _dynamodb():
    return boto3.resource("dynamodb")


@cache
def _s3():
    return boto3.client("s3")


def _zona():
    return timezone(timedelta(hours=float(os.environ.get("TZ_OFFSET_HORAS", "-5"))))


def eventos_del_dia(dia):
    tabla = _dynamodb().Table(os.environ["TABLA_EVENTOS"])
    args = {
        "IndexName": os.environ.get("INDICE_DIA", "por_dia"),
        "KeyConditionExpression": Key("dia").eq(dia),
    }
    eventos = []
    while True:
        pagina = tabla.query(**args)
        eventos.extend(pagina.get("Items", []))
        if "LastEvaluatedKey" not in pagina:
            break
        args["ExclusiveStartKey"] = pagina["LastEvaluatedKey"]
    return sorted(eventos, key=lambda e: e["inicio"])


def resumir(eventos):
    """Calcula las cifras del reporte a partir de la lista de eventos."""
    por_celular = Counter(c for e in eventos for c in e.get("celulares", []))
    por_nodo = Counter(e["nodo"] for e in eventos)
    return {
        "total": len(eventos),
        "pga_max": max((float(e["pga_max"]) for e in eventos), default=0.0),
        "r_max": max((float(e["r_max"]) for e in eventos), default=0.0),
        "por_celular": dict(sorted(por_celular.items())),
        "por_nodo": dict(sorted(por_nodo.items())),
    }


def _hora_local(iso):
    fecha = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return fecha.astimezone(_zona()).strftime("%H:%M:%S")


def construir_html(dia, eventos, generado):
    r = resumir(eventos)
    filas = "\n".join(
        "<tr>"
        f"<td>{escape(_hora_local(e['inicio']))}</td>"
        f"<td>{escape(e['nodo'])}</td>"
        f"<td>{escape(', '.join(e.get('celulares', [])))}</td>"
        f"<td>{float(e['pga_max']):.3f}</td>"
        f"<td>{float(e['r_max']):.2f}</td>"
        f"<td>{escape(str(e.get('duracion_s', '—')))}</td>"
        f"<td><code>{escape(e['evento_id'])}</code></td>"
        "</tr>"
        for e in eventos
    ) or '<tr><td colspan="7">Sin eventos confirmados este día.</td></tr>'
    celulares = ", ".join(
        f"{escape(c)}: {n}" for c, n in r["por_celular"].items()
    ) or "—"
    nodos = ", ".join(f"{escape(n)}: {k}" for n, k in r["por_nodo"].items()) or "—"

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>SismoFog · Reporte {escape(dia)}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #1f2933; }}
  h1 {{ margin-bottom: .2rem; }}
  .sub {{ color: #616e7c; margin-top: 0; }}
  .cifras {{ display: flex; gap: 1rem; flex-wrap: wrap; margin: 1.5rem 0; }}
  .cifra {{ border: 1px solid #d9e2ec; border-radius: 8px; padding: .8rem 1.2rem; }}
  .cifra b {{ display: block; font-size: 1.6rem; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ border-bottom: 1px solid #e4e7eb; padding: .45rem .6rem; text-align: left; }}
  th {{ background: #f5f7fa; }}
</style>
</head>
<body>
<h1>SismoFog · Reporte diario</h1>
<p class="sub">Día {escape(dia)} (hora de Perú) · generado {escape(generado)}</p>
<div class="cifras">
  <div class="cifra"><b>{r['total']}</b>eventos confirmados</div>
  <div class="cifra"><b>{r['pga_max']:.3f} m/s²</b>aceleración máxima</div>
  <div class="cifra"><b>{r['r_max']:.2f}</b>STA/LTA máximo</div>
</div>
<p><b>Participación por celular:</b> {celulares}</p>
<p><b>Eventos por nodo Fog:</b> {nodos}</p>
<table>
<thead><tr><th>Hora</th><th>Nodo</th><th>Celulares</th><th>PGA (m/s²)</th>
<th>R máx.</th><th>Duración (s)</th><th>ID</th></tr></thead>
<tbody>
{filas}
</tbody>
</table>
</body>
</html>
"""


def handler(event, context):
    ahora = datetime.now(_zona())
    dia = (event or {}).get("dia") or ahora.date().isoformat()
    date.fromisoformat(dia)  # lanza ValueError si el formato es incorrecto

    eventos = eventos_del_dia(dia)
    html = construir_html(dia, eventos, ahora.strftime("%Y-%m-%d %H:%M"))
    clave = f"{dia}.html"
    _s3().put_object(
        Bucket=os.environ["BUCKET_REPORTES"],
        Key=clave,
        Body=html.encode("utf-8"),
        ContentType="text/html; charset=utf-8",
    )
    resumen = {"dia": dia, "clave": clave, **resumir(eventos)}
    logger.info(json.dumps({"accion": "reporte_generado", **resumen}))
    return resumen
