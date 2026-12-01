import csv
import json
from pathlib import Path
from collections import Counter

from backend.services.postgresql_service import PostgreSQLService
from backend.services.neo4j_service import Neo4jService
from backend.services.document_verifier import evidencia_existe


BASE = Path(__file__).resolve().parent
ARCHIVO = BASE / "preguntas_referencia.json"
SALIDA = BASE / "auditoria_referencias.csv"


def convertir_texto(secciones):
    """Recupera el texto de las secciones almacenadas."""

    if isinstance(secciones, str):
        return secciones

    if not isinstance(secciones, list):
        return ""

    partes = []

    for seccion in secciones:

        if isinstance(seccion, str):
            partes.append(seccion)

        elif isinstance(seccion, dict):

            texto = (
                seccion.get("texto")
                or seccion.get("contenido")
                or seccion.get("text")
                or ""
            )

            if texto:
                partes.append(str(texto))

    return "\n".join(partes)


def validar_cita(cita, documento):

    cita = str(cita or "").strip()

    if not cita:
        return "SIN_EVIDENCIA"

    if not documento:
        return "DOCUMENTO_NO_DISPONIBLE"

    try:
        if evidencia_existe(cita, documento):
            return "LOCALIZADA"

        return "NO_LOCALIZADA"

    except Exception as error:
        print("[ADVERTENCIA]", error)
        return "ERROR_VALIDACION"


def main():

    if not ARCHIVO.exists():
        print("ERROR: No existe:", ARCHIVO)
        return

    registros = json.loads(
        ARCHIVO.read_text(encoding="utf-8-sig")
    )

    postgres = PostgreSQLService()
    neo4j = Neo4jService()

    filas = []
    cache_versiones = {}

    total_preguntas = 0
    completas = 0

    contador_v1 = Counter()
    contador_v2 = Counter()

    for registro in registros:

        plataforma = (
            registro.get("plataforma")
            or registro.get("nombre")
            or "Sin nombre"
        )

        comparacion_id = registro.get("comparacion_id")

        print(
            "\n[AUDITORIA] Plataforma:",
            plataforma,
            "| Comparacion:",
            comparacion_id
        )

        try:
            comparacion = postgres.obtener_comparacion(
                comparacion_id
            )

            if not comparacion:
                raise ValueError(
                    "Comparacion no encontrada"
                )

            textos = {}

            for clave in ("version_1", "version_2"):

                version_id = comparacion.get(clave)

                if not version_id:
                    raise ValueError(
                        f"Sin identificador {clave}"
                    )

                if version_id not in cache_versiones:

                    version = neo4j.get_version(version_id)

                    if not version:
                        raise ValueError(
                            f"Version no encontrada: {version_id}"
                        )

                    texto = convertir_texto(
                        version.get("secciones") or []
                    )

                    cache_versiones[version_id] = texto

                textos[clave] = cache_versiones[version_id]

        except Exception as error:

            print(
                "[ERROR DOCUMENTAL]",
                plataforma,
                str(error)
            )

            textos = {
                "version_1": "",
                "version_2": ""
            }

        preguntas = registro.get("preguntas") or []

        for numero, pregunta in enumerate(
            preguntas, start=1
        ):

            total_preguntas += 1

            consulta = str(
                pregunta.get("pregunta") or ""
            ).strip()

            referencia = str(
                pregunta.get("respuesta_referencia")
                or ""
            ).strip()

            evidencia_v1 = str(
                pregunta.get("evidencia_version1")
                or ""
            ).strip()

            evidencia_v2 = str(
                pregunta.get("evidencia_version2")
                or ""
            ).strip()

            esta_completa = bool(
                consulta and referencia
            )

            if esta_completa:
                completas += 1

            validacion_v1 = validar_cita(
                evidencia_v1,
                textos["version_1"]
            )

            validacion_v2 = validar_cita(
                evidencia_v2,
                textos["version_2"]
            )

            contador_v1[validacion_v1] += 1
            contador_v2[validacion_v2] += 1

            filas.append({
                "plataforma": plataforma,
                "comparacion_id": comparacion_id,
                "numero": numero,
                "pregunta": consulta,
                "respuesta_referencia": referencia,
                "evidencia_v1": evidencia_v1,
                "evidencia_v2": evidencia_v2,
                "validacion_v1": validacion_v1,
                "validacion_v2": validacion_v2,
                "pregunta_completa": (
                    "SI" if esta_completa else "NO"
                ),
                "estado_referencia": pregunta.get(
                    "estado_referencia",
                    "PENDIENTE_REVISION"
                ),
                "revision_humana": "PENDIENTE",
                "observaciones": ""
            })

    columnas = [
        "plataforma",
        "comparacion_id",
        "numero",
        "pregunta",
        "respuesta_referencia",
        "evidencia_v1",
        "evidencia_v2",
        "validacion_v1",
        "validacion_v2",
        "pregunta_completa",
        "estado_referencia",
        "revision_humana",
        "observaciones"
    ]

    with SALIDA.open(
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as archivo_csv:

        escritor = csv.DictWriter(
            archivo_csv,
            fieldnames=columnas
        )

        escritor.writeheader()
        escritor.writerows(filas)

    print("\n" + "=" * 55)
    print("RESULTADOS DE AUDITORIA")
    print("=" * 55)

    print("Total preguntas:", total_preguntas)
    print("Preguntas completas:", completas)

    print("\nEVIDENCIAS VERSION 1")

    for estado, cantidad in sorted(
        contador_v1.items()
    ):
        print(f"{estado}: {cantidad}")

    print("\nEVIDENCIAS VERSION 2")

    for estado, cantidad in sorted(
        contador_v2.items()
    ):
        print(f"{estado}: {cantidad}")

    print("\nArchivo CSV:", SALIDA)

    print(
        "\nIMPORTANTE: Una cita localizada no "
        "significa que la respuesta de referencia "
        "sea correcta. Requiere revision humana."
    )

    print("=" * 55)


if __name__ == "__main__":
    main()
