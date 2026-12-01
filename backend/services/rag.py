import logging
import time
from typing import Any, Dict, List, Optional

from backend.services.retrieval import search_similar_chunks
from backend.services.graph_retrieval import search_graph_context
from backend.services.llm import generate_answer


logger = logging.getLogger(__name__)


def ask_question(
    pregunta: str,
    top_k: int = 5,
    document_name: Optional[str] = None,
    version_id: Optional[str] = None,
    usar_grafo: bool = True,
) -> Dict[str, Any]:
    """
    Responde una pregunta utilizando RAG con recuperación semántica
    y contexto del grafo de conocimiento.
    """
    inicio = time.perf_counter()
    pregunta = (pregunta or "").strip()

    if not pregunta:
        return {
            "documento": document_name,
            "version_id": version_id,
            "respuesta": "Escribe una pregunta para poder ayudarte.",
            "fuentes": [],
            "grafo": [],
        }

    if top_k < 1:
        top_k = 1

    try:
        # 1. Recuperar fragmentos relevantes.
        inicio_busqueda = time.perf_counter()

        fragmentos = search_similar_chunks(
            pregunta=pregunta,
            top_k=max(top_k, 10),
            document_name=document_name,
            version_id=version_id,
        )

        print(
            f"\nBúsqueda semántica completada en "
            f"{time.perf_counter() - inicio_busqueda:.3f} segundos; "
            f"{len(fragmentos)} fragmentos encontrados.",
            flush=True,
        )

        # DEPURACIÓN: inspeccionar los fragmentos originales recuperados.
        print("\n=== FRAGMENTOS RECUPERADOS POR RAG ===", flush=True)

        for fragmento in fragmentos:
            print(
                "EVIDENCIA RAG | "
                f"documento={fragmento.get('documento')} | "
                f"version={fragmento.get('version_id')} | "
                f"chunk={fragmento.get('indice')} | "
                f"score={fragmento.get('score')} | "
                f"texto={(fragmento.get('texto') or '')[:2000]}",
                flush=True,
            )

        print("=== FIN DE FRAGMENTOS RECUPERADOS ===\n", flush=True)

        if not fragmentos:
            return {
                "documento": document_name,
                "version_id": version_id,
                "respuesta": (
                    "No encontré fragmentos relevantes en la versión "
                    "seleccionada para responder a tu pregunta."
                ),
                "fuentes": [],
                "grafo": [],
            }

        # 2. Determinar documento y versión.
        documento_utilizado = (
            document_name or fragmentos[0].get("documento")
        )
        version_utilizada = (
            version_id or fragmentos[0].get("version_id")
        )

        # No mezclar versiones ni documentos.
        fragmentos = [
            fragmento
            for fragmento in fragmentos
            if (
                fragmento.get("documento") == documento_utilizado
                and fragmento.get("version_id") == version_utilizada
            )
        ]

        if not fragmentos:
            return {
                "documento": documento_utilizado,
                "version_id": version_utilizada,
                "respuesta": (
                    "No se encontraron fragmentos de la versión "
                    "seleccionada."
                ),
                "fuentes": [],
                "grafo": [],
            }

        
        # 3. Recuperar el grafo solo cuando esté habilitado.
        grafo = []

        if usar_grafo:
            indices = sorted({
                fragmento["indice"]
                for fragmento in fragmentos
                if fragmento.get("indice") is not None
            })

            if indices:
                inicio_grafo = time.perf_counter()

                grafo = search_graph_context(
                    documento=documento_utilizado,
                    chunk_indices=indices,
                    version_id=version_utilizada,
                )

                logger.info(
                    "Recuperación del grafo completada en %.3f segundos.",
                    time.perf_counter() - inicio_grafo,
                )
        else:
            logger.info(
                "Baseline RAG convencional: recuperación del grafo desactivada."
            )

        # 4. Construir el contexto del modelo.
        secciones: List[str] = []

        for fragmento in fragmentos:
            indice = fragmento.get("indice", "?")
            texto = fragmento.get("texto", "")

            if texto:
                secciones.append(f"[Fragmento {indice}]\n{texto}")

        if grafo:
            lineas_grafo: List[str] = []

            for elemento in grafo:
                if elemento.get("version_id") != version_utilizada:
                    continue

                origen = elemento.get("entidad_origen")
                destino = elemento.get("entidad_destino")
                relacion = elemento.get("tipo_relacion")

                if origen and destino and relacion:
                    lineas_grafo.append(
                        f"{origen} --[{relacion}]--> {destino}"
                    )
                    continue

                entidad = elemento.get("entidad")
                tipo_entidad = elemento.get("tipo_entidad")

                if entidad:
                    if tipo_entidad:
                        lineas_grafo.append(
                            f"Entidad: {entidad} (tipo: {tipo_entidad})"
                        )
                    else:
                        lineas_grafo.append(f"Entidad: {entidad}")

            if lineas_grafo:
                secciones.append(
                    "[Contexto del grafo de conocimiento]\n"
                    + "\n".join(dict.fromkeys(lineas_grafo))
                )

        contexto_final = "\n\n".join(secciones)

        if not contexto_final:
            return {
                "documento": documento_utilizado,
                "version_id": version_utilizada,
                "respuesta": (
                    "No hay suficiente contexto en la versión "
                    "seleccionada para responder."
                ),
                "fuentes": [],
                "grafo": [],
            }

        # 5. Generar respuesta.
        inicio_llm = time.perf_counter()

        respuesta = generate_answer(
            pregunta=pregunta,
            contexto=contexto_final,
        )

        logger.info(
            "Generación de respuesta completada en %.3f segundos.",
            time.perf_counter() - inicio_llm,
        )

        # 6. Preparar las fuentes que se devuelven al frontend.
        fuentes = [
            {
                "documento": fragmento.get("documento"),
                "version_id": fragmento.get("version_id"),
                "chunk": fragmento.get("indice"),
                "score": fragmento.get("score"),
                "texto": fragmento.get("texto"),
            }
            for fragmento in fragmentos
        ]

        logger.info(
            "Pregunta RAG completada en %.3f segundos.",
            time.perf_counter() - inicio,
        )

        
        return {
            "documento": documento_utilizado,
            "version_id": version_utilizada,
            "respuesta": respuesta,
            "fuentes": fuentes,
            "grafo": grafo,

            # Contexto exacto utilizado para generar la respuesta.
            # Se conserva para evaluación y trazabilidad.
            "contexto_rag": contexto_final,
        }


    except Exception:
        logger.exception("Error al procesar la pregunta RAG.")

        return {
            "documento": document_name,
            "version_id": version_id,
            "respuesta": (
                "Ocurrió un error al procesar la pregunta. "
                "Revisa los registros del backend para conocer el detalle."
            ),
            "fuentes": [],
            "grafo": [],
        }
