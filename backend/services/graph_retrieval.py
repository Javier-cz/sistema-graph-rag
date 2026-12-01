from typing import Any, Dict, List, Optional

from backend.services.neo4j_service import Neo4jService


def search_graph_context(
    documento: Optional[str] = None,
    chunk_indices: Optional[List[int]] = None,
    limit: int = 100,
    version_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Recupera entidades y relaciones del grafo para un documento,
    una versión y, opcionalmente, una lista de fragmentos.
    """
    if chunk_indices is not None and not chunk_indices:
        return []

    neo4j = Neo4jService()

    query = """
    MATCH (d:Documento)-[:TIENE_VERSION]->(v:VersionDocumento)
          -[:CONTIENE]->(c:Chunk)

    WHERE ($documento IS NULL OR d.nombre = $documento)
      AND ($version_id IS NULL OR v.version_id = $version_id)
      AND (
          $chunk_indices IS NULL
          OR c.indice IN $chunk_indices
      )

    OPTIONAL MATCH (c)-[:MENCIONA]->(e:Entidad)

    WITH d, v, c, collect(DISTINCT e) AS entidades

    OPTIONAL MATCH (a:Entidad)-[r:RELACION]->(b:Entidad)
    WHERE r IS NOT NULL
      AND r.documento = d.nombre
      AND r.version_id = v.version_id
      AND r.chunk = c.indice

    WITH d, v, c, entidades,
         collect(
             DISTINCT CASE
                 WHEN r IS NULL THEN NULL
                 ELSE {
                     entidad_origen: a.nombre,
                     tipo_origen: a.tipo,
                     tipo_relacion: r.tipo,
                     entidad_destino: b.nombre,
                     tipo_destino: b.tipo
                 }
             END
         ) AS relaciones

    RETURN
        d.nombre AS documento,
        v.version_id AS version_id,
        c.indice AS chunk,
        c.texto AS texto,
        [e IN entidades WHERE e IS NOT NULL |
            {
                entidad: e.nombre,
                tipo_entidad: e.tipo
            }
        ] AS entidades,
        [rel IN relaciones
            WHERE rel IS NOT NULL
              AND rel.tipo_relacion IS NOT NULL
        ] AS relaciones

    ORDER BY c.indice
    LIMIT $limit
    """

    try:
        with neo4j.driver.session() as session:
            records = session.run(
                query,
                documento=documento,
                version_id=version_id,
                chunk_indices=chunk_indices,
                limit=max(1, int(limit)),
            )

            contexto: List[Dict[str, Any]] = []

            for record in records:
                documento_resultado = record["documento"]
                version_resultado = record["version_id"]
                chunk = record["chunk"]

                for entidad in record["entidades"] or []:
                    nombre = entidad.get("entidad")

                    if not nombre:
                        continue

                    contexto.append(
                        {
                            "documento": documento_resultado,
                            "version_id": version_resultado,
                            "chunk": chunk,
                            "entidad": nombre,
                            "tipo_entidad": entidad.get("tipo_entidad"),
                        }
                    )

                for relacion in record["relaciones"] or []:
                    origen = relacion.get("entidad_origen")
                    destino = relacion.get("entidad_destino")
                    tipo = relacion.get("tipo_relacion")

                    if not origen or not destino or not tipo:
                        continue

                    contexto.append(
                        {
                            "documento": documento_resultado,
                            "version_id": version_resultado,
                            "chunk": chunk,
                            "entidad_origen": origen,
                            "tipo_origen": relacion.get("tipo_origen"),
                            "tipo_relacion": tipo,
                            "entidad_destino": destino,
                            "tipo_destino": relacion.get("tipo_destino"),
                        }
                    )

            return contexto

    finally:
        neo4j.close()
