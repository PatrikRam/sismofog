"""Borra de DynamoDB los eventos de una prueba de carga (por defecto, nodo "k6").

Solo borra eventos cuyo campo "nodo" coincide EXACTAMENTE con el indicado.
Por defecto NO borra nada: solo cuenta. Para borrar hay que agregar --borrar.

Uso (por ejemplo en AWS CloudShell, que ya tiene python3, boto3 y credenciales):
    python3 borrar_eventos_prueba.py                      # cuenta los de k6
    python3 borrar_eventos_prueba.py --borrar             # los borra
    python3 borrar_eventos_prueba.py --nodo carga --tabla sismofog-eventos --borrar
"""

import argparse

import boto3
from boto3.dynamodb.conditions import Attr


def ids_del_nodo(tabla, nodo):
    """Devuelve los evento_id cuyo nodo es exactamente `nodo`."""
    ids, args = [], {
        "FilterExpression": Attr("nodo").eq(nodo),
        "ProjectionExpression": "evento_id",
    }
    while True:
        pagina = tabla.scan(**args)
        ids.extend(item["evento_id"] for item in pagina.get("Items", []))
        if "LastEvaluatedKey" not in pagina:
            return ids
        args["ExclusiveStartKey"] = pagina["LastEvaluatedKey"]


def borrar(tabla, ids):
    with tabla.batch_writer() as lote:
        for evento_id in ids:
            lote.delete_item(Key={"evento_id": evento_id})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tabla", default="sismofog-eventos")
    p.add_argument("--nodo", default="k6")
    p.add_argument("--region", default="us-east-2")
    p.add_argument("--borrar", action="store_true", help="borra de verdad")
    a = p.parse_args(argv)

    if a.nodo.startswith("fog"):
        p.error("este script es solo para nodos de prueba, no para nodos fog-*")

    tabla = boto3.resource("dynamodb", region_name=a.region).Table(a.tabla)
    ids = ids_del_nodo(tabla, a.nodo)
    print(f"{len(ids)} eventos con nodo = {a.nodo!r} en la tabla {a.tabla}")
    if not a.borrar:
        print("No se borró nada. Agrega --borrar para eliminarlos.")
        return len(ids)
    borrar(tabla, ids)
    print(f"Borrados {len(ids)} eventos. Restantes: {len(ids_del_nodo(tabla, a.nodo))}")
    return len(ids)


if __name__ == "__main__":
    main()
