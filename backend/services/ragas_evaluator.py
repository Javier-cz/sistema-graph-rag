import time

import math
import os
from typing import Any, Dict

from dotenv import load_dotenv
from openai import AsyncOpenAI, OpenAI

from ragas.llms import llm_factory
from ragas.embeddings.base import embedding_factory
from ragas.metrics.collections import (
    Faithfulness,
    AnswerRelevancy,
    ContextPrecisionWithReference,
    ContextRecall,
)

load_dotenv()


async def evaluar_respuesta_ragas(
    registro: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Evalúa una respuesta comparativa usando RAGAS 0.4.4.

    Requiere una respuesta de referencia revisada
    contra los documentos originales.

    No modifica PostgreSQL ni genera comparaciones.
    """

    pregunta = str(
        registro.get("pregunta") or ""
    ).strip()

    respuesta = str(
        registro.get("respuesta") or ""
    ).strip()

    referencia = str(
        registro.get("respuesta_referencia") or ""
    ).strip()

    contextos = [
        str(texto).strip()
        for texto in registro.get("contextos", [])
        if str(texto).strip()
    ]

    if not pregunta:
        raise ValueError("Falta la pregunta.")

    if not respuesta:
        raise ValueError("Falta la respuesta generada.")

    if not contextos:
        raise ValueError(
            "No se encontraron contextos recuperados."
        )

    if not referencia:
        raise ValueError(
            "Falta la respuesta de referencia revisada."
        )

    if registro.get("estado_referencia") != "REVISADA":
        raise ValueError(
            "La respuesta de referencia debe estar revisada."
        )

    api_key = os.getenv("OPENROUTER_API_KEY")
    base_url = os.getenv(
        "OPENROUTER_BASE_URL",
        "https://openrouter.ai/api/v1",
    )

    modelo = os.getenv(
        "RAGAS_EVALUATOR_MODEL",
        "deepseek/deepseek-v3.2",
    )

    modelo_embeddings = os.getenv(
        "RAGAS_EMBEDDING_MODEL",
        "",
    ).strip()

    if not api_key:
        raise RuntimeError(
            "Falta OPENROUTER_API_KEY en .env."
        )

    if not modelo_embeddings:
        raise RuntimeError(
            "Configura RAGAS_EMBEDDING_MODEL en .env."
        )

    cliente = AsyncOpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=180,
        max_retries=2,
    )

    try:
        llm = llm_factory(
            modelo,
            provider="openai",
            client=cliente,
            temperature=0,
            max_tokens=4096,
        )

        proveedor_embeddings = os.getenv(
            "RAGAS_EMBEDDING_PROVIDER", "openrouter"
        ).strip().lower()

        if proveedor_embeddings == "ollama":
            modelo_embeddings = "nomic-embed-text"
            cliente_embeddings = AsyncOpenAI(
                api_key="ollama",
                base_url="http://localhost:11434/v1",
                timeout=180,
                max_retries=1,
            )
        else:
            cliente_embeddings = cliente

        embeddings = embedding_factory(
            "openai",
            model=modelo_embeddings,
            client=cliente_embeddings,
        )

        metricas = {
            "faithfulness": (
                Faithfulness(llm=llm),
                {
                    "user_input": pregunta,
                    "response": respuesta,
                    "retrieved_contexts": contextos,
                },
            ),
            "answer_relevancy": (
                AnswerRelevancy(
                    llm=llm,
                    embeddings=embeddings,
                ),
                {
                    "user_input": pregunta,
                    "response": respuesta,
                },
            ),
            "context_precision": (
                ContextPrecisionWithReference(llm=llm),
                {
                    "user_input": pregunta,
                    "retrieved_contexts": contextos,
                    "reference": referencia,
                },
            ),
            "context_recall": (
                ContextRecall(llm=llm),
                {
                    "user_input": pregunta,
                    "retrieved_contexts": contextos,
                    "reference": referencia,
                },
            ),
        }

        puntuaciones = {}
        errores = {}

        for nombre, (metrica, argumentos) in metricas.items():
            try:
                inicio_metrica = time.perf_counter()
                resultado = await metrica.ascore(
                    **argumentos
                )

                valor = float(resultado.value)

                if not math.isfinite(valor):
                    raise ValueError(
                        "La métrica produjo un valor no finito."
                    )

                puntuaciones[nombre] = valor

                duracion = time.perf_counter() - inicio_metrica
                print(
                    f"[TIEMPO RAGAS] {nombre}: "
                    f"{duracion:.2f} segundos",
                    flush=True,
                )

            except Exception as error:
                import traceback

                puntuaciones[nombre] = None

                errores[nombre] = (
                    f"{type(error).__name__}: {error!r}"
                )

                print(
                    f"\n[ERROR RAGAS - {nombre}]"
                )

                traceback.print_exc()

        return {
            "comparacion_id": registro.get(
                "comparacion_id"
            ),
            "pregunta": pregunta,
            "respuesta": respuesta,
            "respuesta_referencia": referencia,
            "estado_referencia": "REVISADA",
            "contextos": contextos,
            "total_contextos": len(contextos),
            "modelo_evaluador": modelo,
            "modelo_embeddings": modelo_embeddings,
            "version_ragas": "0.4.4",
            "metricas": puntuaciones,
            "errores": errores,
            "estado": (
                "COMPLETADA"
                if not errores
                else "ERROR"
            ),
        }

    finally:
        if "cliente_embeddings" in locals() and cliente_embeddings is not cliente:
            await cliente_embeddings.close()
        await cliente.close()
