
# ============================================================
# GRAPH RAG - CONSULTAS COMPARATIVAS
# ============================================================

from typing import Any, Dict

from backend.services.rag import ask_question
from backend.services.llm import generate_answer


def consultar_comparacion(
    comparacion: Dict[str, Any],
    pregunta: str,
    top_k: int = 5,
) -> Dict[str, Any]:
    """
    Genera una respuesta comparativa utilizando
    las dos versiones vinculadas a una comparación
    almacenada en PostgreSQL.

    No modifica la comparación original.
    """

    if not isinstance(comparacion, dict):
        raise ValueError("Comparación no válida.")

    pregunta = str(pregunta or "").strip()

    if not pregunta:
        raise ValueError("La pregunta está vacía.")

    version_1 = str(
        comparacion.get("version_1") or ""
    ).strip()

    version_2 = str(
        comparacion.get("version_2") or ""
    ).strip()

    documento_1 = comparacion.get("documento_anterior")
    documento_2 = comparacion.get("documento_nuevo")

    if not version_1 or not version_2:
        raise ValueError(
            "La comparación no contiene ambas versiones."
        )

    if version_1 == version_2:
        raise ValueError(
            "Las versiones deben ser diferentes."
        )

    # ========================================================
    # 1. CONSULTAR LA VERSIÓN ANTERIOR
    # ========================================================

    resultado_v1 = ask_question(
        pregunta=pregunta,
        top_k=top_k,
        version_id=version_1,
    )

    # ========================================================
    # 2. CONSULTAR LA VERSIÓN NUEVA
    # ========================================================

    resultado_v2 = ask_question(
        pregunta=pregunta,
        top_k=top_k,
        version_id=version_2,
    )

    fuentes_v1 = resultado_v1.get("fuentes") or []
    fuentes_v2 = resultado_v2.get("fuentes") or []

    # Comprobar que ambas consultas recuperaron evidencia.
    if not fuentes_v1 or not fuentes_v2:
        raise ValueError(
            "No se recuperó evidencia suficiente de "
            "ambas versiones para realizar la comparación."
        )

    # ========================================================
    # 3. CONSTRUIR CONTEXTO DOCUMENTAL
    # ========================================================

    def construir_contexto(resultado, version):
        contexto = resultado.get("contexto_rag")

        if isinstance(contexto, str) and contexto.strip():
            return contexto.strip()

        # Compatibilidad con versiones anteriores de rag.py
        partes = []

        for fuente in resultado.get("fuentes") or []:
            texto = str(fuente.get("texto") or "").strip()

            if texto:
                partes.append(
                    f"[Versión {version} - "
                    f"Fragmento {fuente.get('chunk', '?')}]\n"
                    f"{texto}"
                )

        return "\n\n".join(partes)

    contexto_v1 = construir_contexto(
        resultado_v1,
        version_1,
    )

    contexto_v2 = construir_contexto(
        resultado_v2,
        version_2,
    )

    contexto_comparativo = (
        "VERSIÓN ANTERIOR\n"
        f"Documento: {documento_1}\n"
        f"Identificador: {version_1}\n\n"
        f"{contexto_v1}\n\n"
        "VERSIÓN NUEVA\n"
        f"Documento: {documento_2}\n"
        f"Identificador: {version_2}\n\n"
        f"{contexto_v2}"
    )

    # ========================================================
    # 4. GENERAR RESPUESTA COMPARATIVA
    # ========================================================

    pregunta_comparativa = (
        "Compara exclusivamente las dos versiones "
        "identificadas en el contexto. "
        "Responde la siguiente pregunta utilizando "
        "solo la evidencia documental recuperada. "
        "Distingue claramente la versión anterior "
        "de la versión nueva. "
        "No afirmes que una disposición fue eliminada "
        "o agregada en todo el documento únicamente "
        "porque no aparezca en los fragmentos recuperados. "
        "Si la evidencia resulta insuficiente, "
        "indícalo expresamente.\n\n"
        f"Pregunta: {pregunta}"
    )

    respuesta = generate_answer(
        pregunta=pregunta_comparativa,
        contexto=contexto_comparativo,
    )

    # ========================================================
    # 5. PREPARAR DATOS PARA EVALUACIÓN
    # ========================================================

    contextos_recuperados = []

    for etiqueta, fuentes in (
        ("anterior", fuentes_v1),
        ("nueva", fuentes_v2),
    ):
        for fuente in fuentes:
            texto = str(fuente.get("texto") or "").strip()

            if texto:
                contextos_recuperados.append(
                    f"[Versión {etiqueta} - "
                    f"Fragmento {fuente.get('chunk', '?')}]\n"
                    f"{texto}"
                )

    return {
        "comparacion_id": str(
            comparacion.get("id") or ""
        ),
        "version_1": version_1,
        "version_2": version_2,
        "pregunta": pregunta,
        "respuesta": respuesta,
        "contextos": contextos_recuperados,
        "contexto_generacion": contexto_comparativo,
        "fuentes_v1": fuentes_v1,
        "fuentes_v2": fuentes_v2,
        "grafo_v1": resultado_v1.get("grafo") or [],
        "grafo_v2": resultado_v2.get("grafo") or [],
        "respuesta_referencia": None,
        "estado_referencia": "PENDIENTE_REVISION",
    }
