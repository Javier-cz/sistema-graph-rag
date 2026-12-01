from typing import Any, Dict, List, Optional
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from backend.services.knowledge_extractor import extract_knowledge_batch
from backend.services.neo4j_service import Neo4jService


def build_knowledge_graph(
    document_name: str,
    chunks: List[str],
    version_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Extrae conocimiento con concurrencia controlada.

    - Procesa hasta 3 fragmentos simultáneamente.
    - Conserva el índice original de cada fragmento.
    - Valida los resultados antes de guardarlos.
    - Escribe secuencialmente en Neo4j.
    """

    if not document_name or not document_name.strip():
        raise ValueError("document_name no puede estar vacío.")

    if not version_id or not version_id.strip():
        raise ValueError(
            "version_id es obligatorio para construir el grafo."
        )

    if not isinstance(chunks, list):
        raise TypeError("chunks debe ser una lista de textos.")

    if not chunks:
        return {
            "documento": document_name,
            "version_id": version_id,
            "fragmentos_procesados": 0,
            "fragmentos_con_conocimiento": 0,
            "entidades_guardadas": 0,
            "relaciones_guardadas": 0,
        }

    for indice, texto in enumerate(chunks):
        if not isinstance(texto, str):
            raise TypeError(
                f"El fragmento {indice} debe ser texto."
            )

    MAX_TRABAJADORES = 3
    inicio_total = time.perf_counter()

    print(
        f"\n[GRAFO] Inicio | Documento={document_name} "
        f"| Fragmentos={len(chunks)} "
        f"| Trabajadores={MAX_TRABAJADORES}",
        flush=True,
    )

    # ========================================================
    # EXTRAER Y VALIDAR UN FRAGMENTO
    # ========================================================

    def procesar_fragmento(indice: int, texto: str) -> dict:

        inicio = time.perf_counter()

        print(
            f"[GRAFO] Iniciando chunk {indice + 1}/{len(chunks)}",
            flush=True,
        )

        resultado_chunk = extract_knowledge_batch(
            [(indice, texto)]
        )

        if isinstance(resultado_chunk, dict):

            if (
                "entidades" in resultado_chunk
                or "relaciones" in resultado_chunk
            ):
                resultado = {
                    "indice": indice,
                    "entidades": resultado_chunk.get(
                        "entidades", []
                    ),
                    "relaciones": resultado_chunk.get(
                        "relaciones", []
                    ),
                }

            elif isinstance(
                resultado_chunk.get("resultados"), list
            ):
                lista = resultado_chunk["resultados"]

                if len(lista) != 1:
                    raise ValueError(
                        f"Chunk {indice}: se esperaban "
                        f"1 resultado y llegaron {len(lista)}."
                    )

                resultado = lista[0]

            else:
                raise ValueError(
                    f"Formato desconocido en el chunk {indice}."
                )

        elif isinstance(resultado_chunk, list):

            if len(resultado_chunk) != 1:
                raise ValueError(
                    f"Chunk {indice}: se esperaba "
                    "un único resultado."
                )

            resultado = resultado_chunk[0]

        else:
            raise TypeError(
                f"Tipo de resultado inválido "
                f"en el chunk {indice}."
            )

        if not isinstance(resultado, dict):
            raise TypeError(
                f"El resultado del chunk {indice} "
                "debe ser un diccionario."
            )

        indice_resultado = resultado.get("indice")

        if indice_resultado is not None:
            try:
                indice_resultado = int(indice_resultado)
            except (TypeError, ValueError, OverflowError) as error:
                raise ValueError(
                    f"Índice inválido en el chunk {indice}."
                ) from error

            if indice_resultado != indice:
                raise ValueError(
                    f"Índice incorrecto: esperado {indice}, "
                    f"recibido {indice_resultado}."
                )

        entidades = resultado.get("entidades") or []
        relaciones = resultado.get("relaciones") or []

        if not isinstance(entidades, list):
            raise TypeError(
                f"Entidades inválidas en chunk {indice}."
            )

        if not isinstance(relaciones, list):
            raise TypeError(
                f"Relaciones inválidas en chunk {indice}."
            )

        duracion = time.perf_counter() - inicio

        print(
            f"[GRAFO] Chunk {indice + 1} terminado "
            f"| Tiempo={duracion:.2f}s "
            f"| Entidades={len(entidades)} "
            f"| Relaciones={len(relaciones)}",
            flush=True,
        )

        return {
            "indice": indice,
            "entidades": entidades,
            "relaciones": relaciones,
        }

    # ========================================================
    # EXTRAER EN PARALELO
    # ========================================================

    resultados = [None] * len(chunks)

    with ThreadPoolExecutor(
        max_workers=MAX_TRABAJADORES
    ) as ejecutor:

        futuros = {
            ejecutor.submit(
                procesar_fragmento,
                indice,
                texto,
            ): indice
            for indice, texto in enumerate(chunks)
        }

        errores = []

        for futuro in as_completed(futuros):

            indice = futuros[futuro]

            try:
                resultados[indice] = futuro.result()

            except Exception as error:
                print(
                    f"[GRAFO] ERROR en chunk {indice + 1}: "
                    f"{type(error).__name__}: {error}",
                    flush=True,
                )

                errores.append((indice, error))

        if errores:
            indice, error = errores[0]

            raise RuntimeError(
                f"Falló la extracción del chunk {indice + 1}. "
                "No se guardó conocimiento nuevo "
                "en esta ejecución. "
                f"Motivo: {error}"
            ) from error

    tiempo_extraccion = (
        time.perf_counter() - inicio_total
    )

    print(
        f"\n[GRAFO] Extracción finalizada "
        f"en {tiempo_extraccion:.2f}s",
        flush=True,
    )

    # ========================================================
    # GUARDAR SECUENCIALMENTE EN NEO4J
    # ========================================================

    neo4j = Neo4jService()

    fragmentos_con_conocimiento = 0
    entidades_guardadas = 0
    relaciones_guardadas = 0

    try:
        for indice, resultado in enumerate(resultados):

            entidades = resultado["entidades"]
            relaciones = resultado["relaciones"]

            if entidades or relaciones:
                fragmentos_con_conocimiento += 1

            guardado = neo4j.save_knowledge(
                document_name=document_name,
                chunk_index=indice,
                entidades=entidades,
                relaciones=relaciones,
                version_id=version_id,
            )

            if isinstance(guardado, dict):

                entidades_guardadas += int(
                    guardado.get("entidades_guardadas", 0)
                )

                relaciones_guardadas += int(
                    guardado.get("relaciones_guardadas", 0)
                )

        tiempo_total = time.perf_counter() - inicio_total

        print(
            f"\n[GRAFO] Construcción finalizada "
            f"| Tiempo total={tiempo_total:.2f}s "
            f"| Entidades={entidades_guardadas} "
            f"| Relaciones={relaciones_guardadas}",
            flush=True,
        )

        return {
            "documento": document_name,
            "version_id": version_id,
            "fragmentos_procesados": len(chunks),
            "fragmentos_con_conocimiento": (
                fragmentos_con_conocimiento
            ),
            "entidades_guardadas": entidades_guardadas,
            "relaciones_guardadas": relaciones_guardadas,
        }

    finally:
        neo4j.close()
