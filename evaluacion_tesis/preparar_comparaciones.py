
import json
from pathlib import Path

from backend.services.postgresql_service import PostgreSQLService


CARPETA = Path(__file__).resolve().parent
ARCHIVO_SALIDA = CARPETA / "preguntas_referencia.json"


def main():
    servicio = PostgreSQLService()

    try:
        comparaciones = servicio.listar_comparaciones(
            limite=200
        )
    finally:
        servicio.close()

    if len(comparaciones) < 10:
        print(
            f"Solo se encontraron {len(comparaciones)} "
            "comparaciones. Se necesitan 10."
        )
        return

    print("\nCOMPARACIONES DISPONIBLES")
    print("=" * 65)

    for numero, comparacion in enumerate(
        comparaciones, start=1
    ):
        print(
            f"\n{numero}. "
            f"{comparacion.get('documento_anterior')}"
            "\n   -> "
            f"{comparacion.get('documento_nuevo')}"
            "\n   ID: "
            f"{comparacion.get('id')}"
        )

    seleccion = input(
        "\nEscribe los números de las 10 comparaciones "
        "separados por comas:\n> "
    )

    try:
        indices = [
            int(valor.strip()) - 1
            for valor in seleccion.split(",")
        ]
    except ValueError:
        print("ERROR: introduce únicamente números.")
        return

    if (
        len(indices) != 10
        or len(set(indices)) != 10
        or any(
            indice < 0 or indice >= len(comparaciones)
            for indice in indices
        )
    ):
        print(
            "ERROR: debes seleccionar exactamente "
            "10 comparaciones diferentes."
        )
        return

    seleccionadas = [
        comparaciones[indice]
        for indice in indices
    ]

    registros = []

    for numero, comparacion in enumerate(
        seleccionadas, start=1
    ):
        preguntas = []

        for indice in range(1, 11):
            preguntas.append({
                "numero": indice,
                "pregunta": "",
                "respuesta_referencia": "",
                "estado_referencia": "PENDIENTE_REVISION",
            })

        registros.append({
            "numero_comparacion": numero,
            "comparacion_id": str(comparacion["id"]),
            "documento_anterior": (
                comparacion.get("documento_anterior")
            ),
            "documento_nuevo": (
                comparacion.get("documento_nuevo")
            ),
            "preguntas": preguntas,
        })

    if ARCHIVO_SALIDA.exists():
        print(
            "\nATENCIÓN: ya existe "
            "preguntas_referencia.json."
        )
        print("No se sobrescribirá para evitar perder datos.")
        return

    with open(
        ARCHIVO_SALIDA,
        "w",
        encoding="utf-8"
    ) as archivo:
        json.dump(
            registros,
            archivo,
            ensure_ascii=False,
            indent=2
        )

    print("\nPREPARACIÓN COMPLETADA")
    print("=" * 65)
    print("Comparaciones seleccionadas:", len(registros))
    print("Preguntas preparadas:", len(registros) * 10)
    print("Archivo:", ARCHIVO_SALIDA)
    print(
        "\nLas preguntas y respuestas están vacías. "
        "Deben completarse y verificarse antes "
        "de ejecutar RAGAS."
    )


if __name__ == "__main__":
    main()
