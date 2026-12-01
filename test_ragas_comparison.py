
import asyncio
import json
import os
import uuid

from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from backend.services.postgresql_service import PostgreSQLService
from backend.services.comparison_rag import consultar_comparacion
from backend.services.ragas_evaluator import evaluar_respuesta_ragas


load_dotenv()

# ============================================================
# CONFIGURACIÓN DE LA PRUEBA
# ============================================================

PREGUNTA = (
    "¿Qué diferencias existen en las obligaciones de "
    "los usuarios entre ambas versiones?"
)

# Referencia preliminar construida a partir de los fragmentos
# de la prueba. Debe contrastarse con ambos PDF originales.

RESPUESTA_REFERENCIA = """
En la versión de septiembre de 2025, el suscriptor
es responsable del contenido de entrada que no pertenece
a 2Ring y del uso y evaluación de los resultados generados
por AI Assistant, incluyendo su precisión, integridad,
idoneidad y legalidad.

En la versión de febrero de 2026 se mantienen estas
responsabilidades y se incorporan disposiciones específicas
para AI Assistant-Docs y AI Assistant-Data.

La versión nueva establece que el suscriptor no debe
incluir información sensible, confidencial o personal
en los prompts o consultas de AI Assistant-Docs.

Además, al habilitar AI Assistant-Data, el suscriptor
autoriza el uso y divulgación de sus datos del centro
de llamadas a afiliados y proveedores de servicios
de 2Ring, según sea necesario para procesar la consulta.
""".strip()


def buscar_comparacion():
    servicio = PostgreSQLService()

    try:
        comparaciones = servicio.listar_comparaciones(
            limite=200
        )

        for item in comparaciones:
            documento_1 = str(
                item.get("documento_anterior") or ""
            ).lower()

            documento_2 = str(
                item.get("documento_nuevo") or ""
            ).lower()

            if (
                "2ring" in documento_1
                and "20250926" in documento_1
                and "2ring" in documento_2
                and "20260218" in documento_2
            ):
                return servicio.obtener_comparacion(
                    uuid.UUID(str(item["id"]))
                )

        raise ValueError(
            "No se encontró la comparación de 2Ring "
            "en las últimas 200 comparaciones guardadas."
        )

    finally:
        servicio.close()


def confirmar_referencia():
    print("\n" + "=" * 55)
    print("RESPUESTA DE REFERENCIA PRELIMINAR")
    print("=" * 55)
    print(RESPUESTA_REFERENCIA)

    print(
        "\nRevisa esta referencia contra los dos PDF "
        "originales antes de continuar."
    )

    confirmacion = input(
        "\n¿Verificaste todas las afirmaciones "
        "contra ambos documentos? Escribe SI: "
    ).strip().upper()

    if confirmacion != "SI":
        raise SystemExit(
            "Evaluación cancelada: referencia no validada."
        )


async def main():
    print("\n" + "=" * 55)
    print("EVALUACIÓN RAGAS - COMPARACIÓN 2RING")
    print("=" * 55)

    # ========================================================
    # 1. RECUPERAR COMPARACIÓN DE POSTGRESQL
    # ========================================================

    comparacion = buscar_comparacion()

    comparacion_id = uuid.UUID(str(comparacion["id"]))

    print("\nComparación encontrada:")
    print("ID:", comparacion_id)

    print(
        "Versión anterior:",
        comparacion["documento_anterior"]
    )

    print(
        "Versión nueva:",
        comparacion["documento_nuevo"]
    )

    # ========================================================
    # 2. VALIDAR REFERENCIA DOCUMENTAL
    # ========================================================

    confirmar_referencia()

    # ========================================================
    # 3. GENERAR RESPUESTA COMPARATIVA
    # ========================================================

    print("\nEjecutando consulta Graph RAG...")

    registro = await asyncio.to_thread(
        consultar_comparacion,
        comparacion=comparacion,
        pregunta=PREGUNTA,
        top_k=5,
    )

    if not registro.get("contextos"):
        raise RuntimeError(
            "La consulta no recuperó fragmentos."
        )

    if not registro.get("respuesta"):
        raise RuntimeError(
            "La consulta no generó una respuesta."
        )

    registro["respuesta_referencia"] = (
        RESPUESTA_REFERENCIA
    )

    registro["estado_referencia"] = "REVISADA"

    print("\nRESPUESTA GENERADA:")
    print(registro["respuesta"])

    print(
        "\nFragmentos recuperados:",
        len(registro["contextos"])
    )

    # ========================================================
    # 4. CREAR REGISTRO DE EVALUACIÓN
    # ========================================================

    servicio = PostgreSQLService()

    try:
        evaluacion = servicio.crear_evaluacion_ragas(
            comparacion_id=comparacion_id,
            total_preguntas=1,
            modelo_generador=os.getenv(
                "OPENROUTER_MODEL",
                "deepseek/deepseek-v3.2",
            ),
            modelo_evaluador=os.getenv(
                "RAGAS_EVALUATOR_MODEL",
                "deepseek/deepseek-v3.2",
            ),
            version_ragas="0.4.4",
        )

        evaluacion_id = uuid.UUID(
            str(evaluacion["id"])
        )

    finally:
        servicio.close()

    print("\nEvaluación creada:", evaluacion_id)

    # ========================================================
    # 5. EJECUTAR MÉTRICAS RAGAS
    # ========================================================

    try:
        print("\nCalculando métricas RAGAS...")

        resultado = await evaluar_respuesta_ragas(
            registro
        )

    except Exception as error:
        servicio = PostgreSQLService()

        try:
            servicio.guardar_resultados_ragas(
                evaluacion_id=evaluacion_id,
                resultados={
                    "error": str(error),
                    "registro": registro,
                },
                estado="ERROR",
                observaciones=str(error),
            )

        finally:
            servicio.close()

        raise

    # ========================================================
    # 6. MOSTRAR RESULTADOS
    # ========================================================

    print("\n" + "=" * 55)
    print("RESULTADOS RAGAS")
    print("=" * 55)

    metricas = resultado.get("metricas") or {}
    errores = resultado.get("errores") or {}

    for nombre, valor in metricas.items():
        if valor is None:
            print(f"{nombre}: NO CALCULADA")
        else:
            cumplimiento = (
                "CUMPLE" if valor >= 0.70
                else "NO CUMPLE"
            )

            print(
                f"{nombre}: {valor:.4f} "
                f"({cumplimiento})"
            )

    if errores:
        print("\nERRORES DETECTADOS:")

        for nombre, mensaje in errores.items():
            print(f"{nombre}: {mensaje}")

    # ========================================================
    # 7. GUARDAR RESULTADOS EN POSTGRESQL
    # ========================================================

    resultado["preguntas_evaluadas"] = 1
    resultado["fecha_prueba"] = (
        datetime.now(timezone.utc).isoformat()
    )

    servicio = PostgreSQLService()

    try:
        guardado = servicio.guardar_resultados_ragas(
            evaluacion_id=evaluacion_id,
            resultados=resultado,
            estado=resultado["estado"],
            observaciones=(
                "Primera prueba de evaluación RAGAS "
                "sobre una comparación guardada."
            ),
        )

    finally:
        servicio.close()

    print("\nRESULTADO GUARDADO EN POSTGRESQL")

    print("Evaluación:", guardado["id"])
    print("Estado:", guardado["estado"])

    # Copia local para inspección y reproducibilidad.
    carpeta = Path("resultados_ragas")
    carpeta.mkdir(exist_ok=True)

    ruta = carpeta / f"ragas_{evaluacion_id}.json"

    ruta.write_text(
        json.dumps(
            resultado,
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )

    print("Archivo local:", ruta)


if __name__ == "__main__":
    asyncio.run(main())
