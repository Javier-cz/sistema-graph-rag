
import json
import os
from time import perf_counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

MODEL_NAME = os.getenv(
    "OPENROUTER_MODEL",
    "deepseek/deepseek-v3.2",
)

OPENROUTER_BASE_URL = os.getenv(
    "OPENROUTER_BASE_URL",
    "https://openrouter.ai/api/v1",
)

MAX_WORKERS = int(os.getenv("SEMANTIC_MATCH_WORKERS", "3"))


def _evaluar_lote(cliente, lote, numero_lote):
    """Envía un lote a OpenRouter y valida su respuesta."""

    tiempo_inicio = perf_counter()

    ids_lote = {c["id"] for c in lote}

    prompt_data = [
        {
            "id": c["id"],
            "fragmento_version1": c["texto1"],
            "fragmento_version2": c["texto2"],
        }
        for c in lote
    ]

    prompt = f"""
Compara los pares de fragmentos de documentos jurídicos.

Decide si cada par trata sustancialmente de la misma cláusula,
disposición u obligación, aunque cambie su redacción.

Marca coincide=true únicamente cuando exista una correspondencia
semántica clara entre ambos fragmentos. Si solo comparten palabras
o tratan de temas relacionados, pero expresan disposiciones distintas,
marca coincide=false.

No confundas una modificación de una cláusula con una cláusula nueva.
No inventes información. Evalúa cada par de forma independiente.

Devuelve únicamente JSON válido con esta estructura:
{{
  "resultados": [
    {{
      "id": "identificador recibido",
      "coincide": true,
      "confianza": 0.95
    }}
  ]
}}

Incluye exactamente una respuesta por cada identificador recibido.
"confianza" debe ser un número entre 0 y 1.
No alteres ni inventes identificadores.

Pares:
{json.dumps(prompt_data, ensure_ascii=False)}
"""

    print(
        f"[SEMANTIC MATCH] Lote {numero_lote}: "
        f"{len(lote)} candidatos"
    )

    try:
        respuesta = cliente.chat.completions.create(
            model=MODEL_NAME,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            max_tokens=min(1200, 200 + 120 * len(lote)),
            response_format={"type": "json_object"},
        )

        contenido = respuesta.choices[0].message.content or ""
        datos = json.loads(contenido)

        if not isinstance(datos, dict):
            raise ValueError("La respuesta JSON no es un objeto")

        registros = datos.get("resultados")

        if not isinstance(registros, list):
            raise ValueError("Falta la lista resultados")

        resultados_lote = {}
        ids_recibidos = set()

        for registro in registros:
            if not isinstance(registro, dict):
                continue

            candidato_id = registro.get("id")

            if (
                candidato_id not in ids_lote
                or candidato_id in ids_recibidos
            ):
                continue

            ids_recibidos.add(candidato_id)

            coincide = registro.get("coincide")
            confianza = registro.get("confianza")

            if not isinstance(coincide, bool):
                resultados_lote[candidato_id] = {
                    "coincide": False,
                    "confianza": 0.0,
                    "error": "Campo coincide inválido",
                }
                continue

            if isinstance(confianza, bool) or not isinstance(
                confianza, (int, float)
            ):
                resultados_lote[candidato_id] = {
                    "coincide": False,
                    "confianza": 0.0,
                    "error": "Campo confianza inválido",
                }
                continue

            confianza = float(confianza)

            if not 0.0 <= confianza <= 1.0:
                resultados_lote[candidato_id] = {
                    "coincide": False,
                    "confianza": 0.0,
                    "error": "Confianza fuera del rango permitido",
                }
                continue

            resultados_lote[candidato_id] = {
                "coincide": coincide,
                "confianza": confianza,
                "error": None,
            }

        for candidato in lote:
            candidato_id = candidato["id"]

            if candidato_id not in ids_recibidos:
                resultados_lote[candidato_id] = {
                    "coincide": False,
                    "confianza": 0.0,
                    "error": "OpenRouter no devolvió el identificador",
                }

        return resultados_lote

    except Exception as error:
        return {
            candidato["id"]: {
                "coincide": False,
                "confianza": 0.0,
                "error": f"Error de evaluación: {type(error).__name__}",
            }
            for candidato in lote
        }

    finally:
        duracion = perf_counter() - tiempo_inicio
        print(
            f"[SEMANTIC MATCH] Lote {numero_lote} "
            f"finalizado en {duracion:.2f} segundos"
        )


def match_candidates_batch(candidates, batch_size=10):
    """
    Evalúa candidatos por lotes en paralelo mediante OpenRouter.
    Conserva el formato original de resultados.
    """

    resultados = {}

    if not candidates:
        return resultados

    try:
        batch_size = max(1, int(batch_size))
    except (TypeError, ValueError):
        batch_size = 10

    candidatos_validos = []
    ids_vistos = set()

    for candidato in candidates:
        if not isinstance(candidato, dict):
            continue

        candidato_id = candidato.get("id")

        if not isinstance(candidato_id, str) or not candidato_id:
            continue

        if candidato_id in ids_vistos:
            continue

        ids_vistos.add(candidato_id)

        texto1 = str(candidato.get("texto1") or "")
        texto2 = str(candidato.get("texto2") or "")

        resultados[candidato_id] = {
            "coincide": False,
            "confianza": 0.0,
            "error": "Candidato todavía no evaluado",
        }

        if not texto1.strip() or not texto2.strip():
            resultados[candidato_id] = {
                "coincide": False,
                "confianza": 0.0,
                "error": "Uno de los fragmentos está vacío",
            }
            continue

        candidatos_validos.append({
            "id": candidato_id,
            "indice1": candidato.get("indice1"),
            "indice2": candidato.get("indice2"),
            "texto1": texto1,
            "texto2": texto2,
        })

    if not candidatos_validos:
        return resultados

    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        for candidato in candidatos_validos:
            resultados[candidato["id"]] = {
                "coincide": False,
                "confianza": 0.0,
                "error": "OPENROUTER_API_KEY no está configurada",
            }
        return resultados

    try:
        cliente = OpenAI(
            api_key=api_key,
            base_url=OPENROUTER_BASE_URL,
            timeout=45.0,
            max_retries=0,
        )
    except Exception as error:
        for candidato in candidatos_validos:
            resultados[candidato["id"]] = {
                "coincide": False,
                "confianza": 0.0,
                "error": f"Error al crear cliente: {type(error).__name__}",
            }
        return resultados

    lotes = [
        candidatos_validos[i:i + batch_size]
        for i in range(0, len(candidatos_validos), batch_size)
    ]

    trabajadores = max(1, min(MAX_WORKERS, len(lotes)))

    print(
        f"[SEMANTIC MATCH] {len(lotes)} lotes, "
        f"{trabajadores} trabajadores"
    )

    tiempo_total = perf_counter()

    with ThreadPoolExecutor(max_workers=trabajadores) as executor:

        tareas = {
            executor.submit(
                _evaluar_lote,
                cliente,
                lote,
                numero_lote,
            ): numero_lote
            for numero_lote, lote in enumerate(lotes, start=1)
        }

        for futuro in as_completed(tareas):
            try:
                resultados.update(futuro.result())
            except Exception as error:
                numero_lote = tareas[futuro]
                print(
                    f"[SEMANTIC MATCH] Error inesperado "
                    f"en lote {numero_lote}: {error}"
                )

    print(
        f"[SEMANTIC MATCH] Tiempo total paralelo: "
        f"{perf_counter() - tiempo_total:.2f} segundos"
    )

    return resultados
