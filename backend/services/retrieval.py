
import re
from typing import Any, Dict, List, Optional

from backend.services.embeddings import generate_embeddings
from backend.services.neo4j_service import Neo4jService


STOPWORDS = {
    "que", "qué", "como", "cómo", "cual", "cuál",
    "cuando", "cuándo", "donde", "dónde",
    "sobre", "entre", "para", "desde", "hasta",
    "esta", "este", "estos", "estas", "version",
    "versión", "anterior", "nueva", "nuevo",
    "documento", "acuerdo", "establece",
    "cambio", "cambió", "modificacion",
    "modificación", "respecto", "posible",
    "puede", "pueden", "debe", "deben",
    "del", "las", "los", "una", "uno",
    "por", "con", "sus", "según", "segun",
    "tiene", "tienen", "es", "son", "se",
    "al", "el", "la", "un", "en", "y",
}


# Equivalencias útiles para documentos contractuales en inglés.
SINONIMOS = {
    "honorarios": [
    "fees",
    "attorney",
    "attorney’s fees",
    "attorney's fees",
    ],
    "legales": [
        "legal",
        "legal action",
    ],
    "legal": [
        "legal",
    ],
    "abogados": [
        "attorney",
        "attorneys",
    ],
    "abogado": [
        "attorney",
    ],
    "costas": [
        "costs",
        "legal costs",
    ],
    "costos": [
        "costs",
    ],
    "litigio": [
        "legal action",
        "litigation",
    ],
    "judicial": [
        "legal action",
    ],
    "vencedora": [
        "prevailing party",
    ],
    "vencedor": [
        "prevailing party",
    ],
    "acceso": ["access"],
    "acceder": ["access"],
    "datos": ["data"],
    "información": ["information", "data"],
    "productos": ["products"],
    "terceros": ["third-party", "third party"],
    "tercero": ["third-party", "third party"],
    "cliente": ["customer"],
    "usuarios": ["users"],
    "usuario": ["user"],
    "servicio": ["service"],
    "servicios": ["services"],
    "responsabilidad": ["responsibility", "liability"],
    "obligaciones": ["obligations"],
    "obligación": ["obligation"],
    "seguridad": ["security"],
    "protección": ["protection", "protect"],
    "proteger": ["protect"],
    "licencia": ["license"],
    "uso": ["use"],
    "utilizar": ["use"],
    "aceptación": ["acceptance", "agree"],
    "aceptar": ["agree", "accept"],
    "condiciones": ["conditions", "terms"],
    "términos": ["terms"],
    "renovación": ["renewal", "renew"],
    "subsidiarias": ["subsidiaries"],
    "subsidiaria": ["subsidiary"],
    "propiedad": ["ownership", "property"],
    "intelectual": ["intellectual"],
    "eliminar": ["remove", "delete"],
    "aviso": ["notice"],
    "avisos": ["notices"],
    "plazo": ["period", "deadline"],
    "notificar": ["notify"],
    "notificación": ["notification"],
    'disponibilidad': ['availability', 'available', 'uptime'],
    'mensual': ['monthly', 'calendar month'],
    'porcentaje': ['percentage', 'percent'],
    'mantenimiento': ['maintenance', 'scheduled downtime'],
    'programado': ['scheduled'],
    'cancelaci\xf3n': ['cancellation', 'cancel'],
    'cancelar': ['cancel', 'cancellation'],
    'terminaci\xf3n': ['termination', 'terminate'],
    'terminar': ['terminate', 'termination'],
    'confidencialidad': ['confidentiality', 'confidential information'],
    'confidencial': ['confidential'],
    'incumplimiento': ['breach', 'violation', 'failure to comply'],
    'indemnizaci\xf3n': ['indemnification', 'indemnify'],
    'retenci\xf3n': ['retention', 'retain'],
    'eliminaci\xf3n': ['deletion', 'delete', 'removal'],
    'suspensi\xf3n': ['suspension', 'suspend'],
    'vigencia': ['term', 'effective period'],
    'responsable': ['responsible', 'liable'],
}


def grupos_busqueda(pregunta: str) -> List[List[str]]:
    palabras = re.findall(
        r"[a-záéíóúüñ0-9-]+",
        pregunta.lower(),
    )

    grupos = []
    vistos = set()

    for palabra in palabras:
        if palabra in STOPWORDS or len(palabra) < 3:
            continue

        if palabra in vistos:
            continue

        vistos.add(palabra)

        grupo = [palabra]
        grupo.extend(SINONIMOS.get(palabra, []))
        grupos.append(grupo)

    return grupos[:15]


def coincidencia_textual(
    texto: str,
    grupos: List[List[str]],
) -> float:
    if not texto or not grupos:
        return 0.0

    contenido = texto.lower()

    coincidencias = sum(
        1
        for grupo in grupos
        if any(termino in contenido for termino in grupo)
    )

    return coincidencias / len(grupos)


def search_similar_chunks(
    pregunta: str,
    top_k: int = 5,
    document_name: Optional[str] = None,
    version_id: Optional[str] = None,
) -> List[Dict[str, Any]]:

    pregunta = (pregunta or "").strip()

    if not pregunta or top_k < 1:
        return []

    embeddings = generate_embeddings([pregunta])

    if not embeddings or embeddings[0] is None:
        return []

    embedding = list(embeddings[0])
    grupos = grupos_busqueda(pregunta)

    # Términos para recuperar candidatos por coincidencia literal.
    terminos = list(dict.fromkeys(
        termino
        for grupo in grupos
        for termino in grupo
    ))

    neo4j = Neo4jService()

    consulta_semantica = """
    MATCH (d:Documento)-[:TIENE_VERSION]->(v:VersionDocumento)
          -[:CONTIENE]->(c:Chunk)
    WHERE c.embedding IS NOT NULL
      AND ($document_name IS NULL OR d.nombre = $document_name)
      AND ($version_id IS NULL OR v.version_id = $version_id)

    WITH d, v, c,
         vector.similarity.cosine(c.embedding, $embedding) AS score
    WHERE score IS NOT NULL

    RETURN
        d.nombre AS documento,
        v.version_id AS version_id,
        c.indice AS indice,
        c.texto AS texto,
        score AS score

    ORDER BY score DESC
    LIMIT $limite
    """

    consulta_textual = """
    MATCH (d:Documento)-[:TIENE_VERSION]->(v:VersionDocumento)
          -[:CONTIENE]->(c:Chunk)
    WHERE ($document_name IS NULL OR d.nombre = $document_name)
      AND ($version_id IS NULL OR v.version_id = $version_id)
      AND c.texto IS NOT NULL

    WITH d, v, c,
         reduce(
             total = 0,
             termino IN $terminos |
             total + CASE
                 WHEN toLower(c.texto) CONTAINS termino
                 THEN 1 ELSE 0
             END
         ) AS coincidencias

    WHERE coincidencias > 0

    RETURN
        d.nombre AS documento,
        v.version_id AS version_id,
        c.indice AS indice,
        c.texto AS texto,
        coincidencias AS coincidencias

    ORDER BY coincidencias DESC
    LIMIT $limite
    """

    candidatos = {}

    try:
        with neo4j.driver.session() as session:

            # Resolver la versión más reciente si corresponde.
            if document_name and not version_id:
                registro = session.run(
                    """
                    MATCH (d:Documento {nombre: $nombre})
                          -[:TIENE_VERSION]->(v:VersionDocumento)
                    RETURN v.version_id AS version_id
                    ORDER BY v.numero DESC
                    LIMIT 1
                    """,
                    nombre=document_name,
                ).single()

                if not registro:
                    return []

                version_id = registro["version_id"]

            # Validar versión y documento.
            if version_id:
                registro = session.run(
                    """
                    MATCH (d:Documento)-[:TIENE_VERSION]->(v:VersionDocumento)
                    WHERE v.version_id = $version_id
                      AND ($document_name IS NULL
                           OR d.nombre = $document_name)
                    RETURN v.version_id AS version_id
                    LIMIT 1
                    """,
                    version_id=version_id,
                    document_name=document_name,
                ).single()

                if not registro:
                    return []

            limite = max(30, top_k * 4)

            # Primera vía: similitud vectorial.
            registros = session.run(
                consulta_semantica,
                document_name=document_name,
                version_id=version_id,
                embedding=embedding,
                limite=limite,
            )

            for registro in registros:
                clave = (
                    registro["documento"],
                    registro["version_id"],
                    registro["indice"],
                )

                candidatos[clave] = {
                    "documento": registro["documento"],
                    "version_id": registro["version_id"],
                    "indice": registro["indice"],
                    "texto": registro["texto"],
                    "score_semantico": float(registro["score"]),
                }

            # Segunda vía: coincidencias textuales.
            if terminos:
                registros = session.run(
                    consulta_textual,
                    document_name=document_name,
                    version_id=version_id,
                    terminos=terminos,
                    limite=max(60, top_k * 8),
                )

                for registro in registros:
                    clave = (
                        registro["documento"],
                        registro["version_id"],
                        registro["indice"],
                    )

                    if clave not in candidatos:
                        candidatos[clave] = {
                            "documento": registro["documento"],
                            "version_id": registro["version_id"],
                            "indice": registro["indice"],
                            "texto": registro["texto"],
                            "score_semantico": 0.0,
                        }

    finally:
        neo4j.close()

    resultados = []

    for candidato in candidatos.values():
        texto = candidato.get("texto") or ""

        puntuacion_textual = coincidencia_textual(
            texto, grupos
        )

        puntuacion_semantica = max(
            0.0,
            min(1.0, candidato["score_semantico"]),
        )

        # Priorización híbrida.
        puntuacion_final = (
            0.65 * puntuacion_textual
            + 0.35 * puntuacion_semantica
        )

        resultados.append({
            "documento": candidato["documento"],
            "version_id": candidato["version_id"],
            "indice": candidato["indice"],
            "texto": texto,
            "score": puntuacion_final,
            "score_semantico": puntuacion_semantica,
            "score_textual": puntuacion_textual,
        })

    resultados.sort(
        key=lambda elemento: elemento["score"],
        reverse=True,
    )

    return resultados[:top_k]


def retrieve_context(
    pregunta: str,
    top_k: int = 5,
    document_name: Optional[str] = None,
    version_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    return search_similar_chunks(
        pregunta=pregunta,
        top_k=top_k,
        document_name=document_name,
        version_id=version_id,
    )
