
import os
import uuid
import unicodedata
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()
from neo4j import GraphDatabase


# ============================================================
# CONFIGURACIÓN
# ============================================================

URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
USERNAME = os.getenv("NEO4J_USERNAME", "neo4j")
PASSWORD = os.getenv("NEO4J_PASSWORD")

if not PASSWORD:
    raise RuntimeError(
        "Falta la variable de entorno NEO4J_PASSWORD. "
        "Configúrala antes de iniciar el backend."
    )


RELACIONES_VALIDAS = {
    "RECOPILA",
    "PROTEGE",
    "PROHIBE",
    "OBLIGA_A",
    "PERMITE",
    "REQUIERE",
    "USA",
    "ACCEDE",
    "ELIMINA",
    "COMPARTE",
    "TRANSFIERE",
    "ALMACENA",
    "AFECTA_A",
    "PAGA",
    "CANCELA",
    "MANTIENE",
}


# ============================================================
# NORMALIZACIÓN
# ============================================================

def normalizar_nombre_entidad(nombre: str) -> str:
    if not isinstance(nombre, str):
        return ""

    nombre = unicodedata.normalize(
        "NFC",
        " ".join(nombre.split()),
    )

    if not nombre:
        return ""

    alias = {
        "plataforma": "Plataforma",
        "usuario": "Usuario",
        "cuenta": "Cuenta",
        "empresa": "Empresa",
        "dato personal": "DatoPersonal",
        "datos personales": "DatoPersonal",
        "información personal": "DatoPersonal",
        "informacion personal": "DatoPersonal",
        "correo electrónico": "Correo electrónico",
        "correo electronico": "Correo electrónico",
    }

    return alias.get(nombre.casefold(), nombre)


def _normalizar_tipo(tipo):
    if not isinstance(tipo, str):
        return "Entidad"

    tipo = " ".join(tipo.split())
    return tipo or "Entidad"


def _validar_lista_registros(valor, nombre):
    if valor is None:
        return []

    if not isinstance(valor, list):
        raise TypeError(f"{nombre} debe ser una lista.")

    return [
        item for item in valor
        if isinstance(item, dict)
    ]


# ============================================================
# SERVICIO NEO4J
# ============================================================

class Neo4jService:

    def __init__(self):
        self.driver = GraphDatabase.driver(
            URI,
            auth=(USERNAME, PASSWORD),
        )

    def close(self):
        if self.driver is not None:
            self.driver.close()
            self.driver = None

    def test_connection(self):
        if self.driver is None:
            raise RuntimeError(
                "El controlador de Neo4j está cerrado."
            )

        with self.driver.session() as session:
            record = session.run(
                "RETURN 1 AS resultado"
            ).single()

            return record["resultado"]

    # ========================================================
    # GUARDAR DOCUMENTO Y CREAR VERSIÓN
    # ========================================================

    def save_document(
        self,
        filename,
        source,
        chunks,
        embeddings,
        titulo_extraido=None,
        fecha_vigencia=None,
        nombre_visible=None,
        secciones=None,
        disposiciones=None,
    ):
        """
        Guarda una nueva versión documental en Neo4j.

        Conserva la estructura existente:
        Documento -> VersionDocumento -> Chunk.

        Agrega:
        VersionDocumento -> BloqueDocumental.

        Toda la operación se ejecuta en una
        transacción para evitar versiones incompletas.

        No depende de la temática ni del formato
        del documento de origen.
        """

        # ====================================================
        # 1. VALIDAR DATOS
        # ====================================================

        if not isinstance(filename, str) or not filename.strip():
            raise ValueError(
                "El nombre del documento no puede estar vacío."
            )

        if not isinstance(chunks, list):
            raise TypeError(
                "chunks debe ser una lista."
            )

        if not isinstance(embeddings, list):
            raise TypeError(
                "embeddings debe ser una lista."
            )

        if len(chunks) != len(embeddings):
            raise ValueError(
                "La cantidad de chunks debe coincidir "
                "con la cantidad de embeddings."
            )

        if not chunks:
            raise ValueError(
                "No se puede guardar una versión sin chunks."
            )

        if secciones is None:
            secciones = []

        if disposiciones is None:
            disposiciones = []

        for nombre, valores in (
            ("secciones", secciones),
            ("disposiciones", disposiciones),
        ):
            if not isinstance(valores, list):
                raise TypeError(
                    f"{nombre} debe ser una lista."
                )

            if any(
                not isinstance(valor, str)
                for valor in valores
            ):
                raise ValueError(
                    f"{nombre} debe contener únicamente textos."
                )

        registros_chunks = []

        for indice, (texto, embedding) in enumerate(
            zip(chunks, embeddings)
        ):

            if not isinstance(texto, str) or not texto.strip():
                raise ValueError(
                    f"El chunk {indice} está vacío."
                )

            if embedding is None:
                raise ValueError(
                    f"El embedding del chunk {indice} está vacío."
                )

            try:
                vector = [
                    float(valor)
                    for valor in embedding
                ]

            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"El embedding del chunk {indice} "
                    "contiene valores inválidos."
                ) from error

            if len(vector) != 384:
                raise ValueError(
                    f"El embedding del chunk {indice} "
                    "debe tener 384 dimensiones."
                )

            registros_chunks.append({
                "id": str(uuid.uuid4()),
                "indice": indice,
                "texto": texto,
                "embedding": vector,
            })

        registros_bloques = [
            {
                "id": str(uuid.uuid4()),
                "indice": indice,
                "texto": texto,
            }
            for indice, texto in enumerate(disposiciones)
            if texto.strip()
        ]

        filename = filename.strip()

        version_id = str(uuid.uuid4())

        created_at = datetime.now(
            timezone.utc
        ).isoformat()

        if not nombre_visible:
            nombre_visible = titulo_extraido or filename

        # ====================================================
        # 2. TRANSACCIÓN DE GUARDADO
        # ====================================================

        def guardar_transaccion(tx):

            # -----------------------------------------------
            # CREAR DOCUMENTO Y VERSIÓN
            # -----------------------------------------------

            registro = tx.run(
                """
                MERGE (d:Documento {
                    nombre: $filename
                })

                SET d.fuente = $source

                WITH d

                OPTIONAL MATCH
                    (d)-[:TIENE_VERSION]->
                    (anterior:VersionDocumento)

                WITH
                    d,
                    coalesce(max(anterior.numero), 0) + 1
                    AS siguiente_numero

                CREATE (v:VersionDocumento {
                    version_id: $version_id,
                    document_name: $filename,
                    fuente: $source,
                    numero: siguiente_numero,
                    fecha_creacion: $created_at,
                    total_chunks: $total_chunks,
                    total_bloques: $total_bloques,
                    titulo_extraido: $titulo_extraido,
                    fecha_vigencia: $fecha_vigencia,
                    nombre_visible: $nombre_visible,
                    secciones: $secciones,
                    disposiciones: $disposiciones
                })

                CREATE (d)-[:TIENE_VERSION]->(v)

                RETURN v.version_id AS version_id
                """,
                filename=filename,
                source=source,
                version_id=version_id,
                created_at=created_at,
                total_chunks=len(registros_chunks),
                total_bloques=len(registros_bloques),
                titulo_extraido=titulo_extraido,
                fecha_vigencia=fecha_vigencia,
                nombre_visible=nombre_visible,
                secciones=secciones,
                disposiciones=disposiciones,
            ).single()

            if registro is None:
                raise RuntimeError(
                    "No se pudo crear la versión documental."
                )

            # -----------------------------------------------
            # GUARDAR CHUNKS CON SUS EMBEDDINGS
            # -----------------------------------------------

            tx.run(
                """
                MATCH (v:VersionDocumento {
                    version_id: $version_id
                })

                UNWIND $registros AS registro

                CREATE (c:Chunk {
                    id: registro.id,
                    indice: registro.indice,
                    texto: registro.texto,
                    embedding: registro.embedding,
                    documento: $filename,
                    version_id: $version_id
                })

                CREATE (v)-[:CONTIENE]->(c)
                """,
                version_id=version_id,
                filename=filename,
                registros=registros_chunks,
            ).consume()

            # -----------------------------------------------
            # GUARDAR BLOQUES DOCUMENTALES
            # -----------------------------------------------

            if registros_bloques:

                tx.run(
                    """
                    MATCH (v:VersionDocumento {
                        version_id: $version_id
                    })

                    UNWIND $registros AS registro

                    CREATE (b:BloqueDocumental {
                        id: registro.id,
                        indice: registro.indice,
                        texto: registro.texto,
                        version_id: $version_id
                    })

                    CREATE (v)-[:TIENE_BLOQUE]->(b)
                    """,
                    version_id=version_id,
                    registros=registros_bloques,
                ).consume()

            return version_id

        # ====================================================
        # 3. EJECUTAR UNA ÚNICA TRANSACCIÓN
        # ====================================================

        if self.driver is None:
            raise RuntimeError(
                "El controlador de Neo4j está cerrado."
            )

        with self.driver.session() as session:

            resultado = session.execute_write(
                guardar_transaccion
            )

        print(
            "[NEO4J] Versión guardada | "
            f"VersionID={resultado} | "
            f"Chunks={len(registros_chunks)} | "
            f"Bloques={len(registros_bloques)}"
        )

        return resultado


    # ========================================================
    # LISTAR DOCUMENTOS
    # ========================================================

    def get_documents(self):
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (d:Documento)
                OPTIONAL MATCH
                    (d)-[:TIENE_VERSION]->(v:VersionDocumento)

                WITH d, v
                ORDER BY v.numero DESC

                WITH d, collect(v)[0] AS ultima_version

                RETURN
                    d.nombre AS nombre,
                    coalesce(
                        ultima_version.fuente,
                        d.fuente
                    ) AS fuente,
                    ultima_version.version_id AS version_id,
                    ultima_version.numero AS version,
                    ultima_version.fecha_creacion AS fecha_creacion,
                    coalesce(
                        ultima_version.total_chunks,
                        0
                    ) AS total_chunks,
                    ultima_version.titulo_extraido
                        AS titulo_extraido,
                    ultima_version.fecha_vigencia
                        AS fecha_vigencia,
                    coalesce(
                        ultima_version.nombre_visible,
                        ultima_version.titulo_extraido,
                        d.nombre
                    ) AS nombre_visible

                ORDER BY d.nombre
                """
            )

            return [dict(record) for record in result]

    # ========================================================
    # LISTAR VERSIONES DE UN DOCUMENTO
    # ========================================================

    def get_document_versions(self, document_name):
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH
                    (d:Documento {nombre: $document_name})
                    -[:TIENE_VERSION]->
                    (v:VersionDocumento)

                RETURN
                    v.version_id AS version_id,
                    v.document_name AS document_name,
                    v.numero AS numero,
                    v.fecha_creacion AS fecha_creacion,
                    v.total_chunks AS total_chunks,
                    v.fuente AS fuente,
                    v.titulo_extraido AS titulo_extraido,
                    v.fecha_vigencia AS fecha_vigencia,
                    coalesce(v.secciones, []) AS secciones,
                    coalesce(v.disposiciones, []) AS disposiciones,
                    coalesce(v.total_bloques, 0) AS total_bloques,
                    coalesce(
                        v.nombre_visible,
                        v.titulo_extraido,
                        d.nombre
                    ) AS nombre_visible

                ORDER BY v.numero DESC
                """,
                document_name=document_name,
            )

            return [dict(record) for record in result]

    # ========================================================
    # OBTENER UNA VERSIÓN POR UUID
    # ========================================================

    def get_version(self, version_id):
        with self.driver.session() as session:
            record = session.run(
                """
                MATCH
                    (d:Documento)-[:TIENE_VERSION]->
                    (v:VersionDocumento {
                        version_id: $version_id
                    })

                RETURN
                    d.nombre AS document_name,
                    v.version_id AS version_id,
                    v.numero AS numero,
                    v.fecha_creacion AS fecha_creacion,
                    v.total_chunks AS total_chunks,
                    v.fuente AS fuente,
                    v.titulo_extraido AS titulo_extraido,
                    v.fecha_vigencia AS fecha_vigencia,
                    coalesce(v.secciones, []) AS secciones,
                    coalesce(v.disposiciones, []) AS disposiciones,
                    coalesce(v.total_bloques, 0) AS total_bloques,
                    coalesce(
                        v.nombre_visible,
                        v.titulo_extraido,
                        d.nombre
                    ) AS nombre_visible
                """,
                version_id=version_id,
            ).single()

            return dict(record) if record else None

    # ========================================================
    # GUARDAR CONOCIMIENTO POR VERSIÓN
    # ========================================================

    def save_knowledge(
        self,
        document_name,
        chunk_index,
        entidades,
        relaciones,
        version_id=None,
    ):
        if not version_id:
            raise ValueError(
                "save_knowledge requiere version_id para evitar "
                "guardar conocimiento en una versión incorrecta."
            )

        try:
            chunk_index = int(chunk_index)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "chunk_index debe ser un entero."
            ) from exc

        entidades = _validar_lista_registros(
            entidades,
            "entidades",
        )
        relaciones = _validar_lista_registros(
            relaciones,
            "relaciones",
        )

        with self.driver.session() as session:
            return session.execute_write(
                self._save_knowledge_tx,
                document_name,
                chunk_index,
                entidades,
                relaciones,
                version_id,
            )

    @staticmethod
    def _save_knowledge_tx(
        tx,
        document_name,
        chunk_index,
        entidades,
        relaciones,
        version_id,
    ):
        chunk_record = tx.run(
            """
            MATCH
                (d:Documento {nombre: $document_name})
                -[:TIENE_VERSION]->
                (v:VersionDocumento {version_id: $version_id})
                -[:CONTIENE]->
                (c:Chunk {indice: $chunk_index})

            RETURN c.id AS id
            LIMIT 1
            """,
            document_name=document_name,
            version_id=version_id,
            chunk_index=chunk_index,
        ).single()

        if chunk_record is None:
            raise ValueError(
                f"No se encontró el fragmento {chunk_index} "
                f"del documento {document_name} en la versión "
                f"{version_id}."
            )

        chunk_id = chunk_record["id"]
        nombres_por_original = {}
        entidades_guardadas = 0
        relaciones_guardadas = 0

        # ----------------------------------------------------
        # GUARDAR ENTIDADES
        # ----------------------------------------------------

        for entidad in entidades:
            nombre_original = entidad.get("nombre")

            if not isinstance(nombre_original, str):
                continue

            nombre_original = nombre_original.strip()
            nombre = normalizar_nombre_entidad(nombre_original)
            tipo = _normalizar_tipo(entidad.get("tipo"))

            if not nombre:
                continue

            nombres_por_original[
                nombre_original.casefold()
            ] = (nombre, tipo)

            tx.run(
                """
                MATCH (c:Chunk {id: $chunk_id})

                MERGE (e:Entidad {
                    nombre: $nombre,
                    tipo: $tipo
                })

                MERGE (c)-[:MENCIONA]->(e)
                """,
                chunk_id=chunk_id,
                nombre=nombre,
                tipo=tipo,
            ).consume()

            entidades_guardadas += 1

        # ----------------------------------------------------
        # GUARDAR RELACIONES
        # ----------------------------------------------------

        for relacion in relaciones:
            origen_original = relacion.get("origen")
            destino_original = relacion.get("destino")

            if not isinstance(origen_original, str):
                continue

            if not isinstance(destino_original, str):
                continue

            origen_original = origen_original.strip()
            destino_original = destino_original.strip()

            origen = normalizar_nombre_entidad(origen_original)
            destino = normalizar_nombre_entidad(destino_original)

            tipo_relacion = str(
                relacion.get("tipo") or ""
            ).strip().upper()

            if not origen or not destino:
                continue

            if tipo_relacion not in RELACIONES_VALIDAS:
                continue

            origen_info = nombres_por_original.get(
                origen_original.casefold(),
                (
                    origen,
                    _normalizar_tipo(
                        relacion.get("origen_tipo")
                    ),
                ),
            )

            destino_info = nombres_por_original.get(
                destino_original.casefold(),
                (
                    destino,
                    _normalizar_tipo(
                        relacion.get("destino_tipo")
                    ),
                ),
            )

            origen, origen_tipo = origen_info
            destino, destino_tipo = destino_info

            registro = tx.run(
                """
                MATCH (c:Chunk {id: $chunk_id})

                MERGE (a:Entidad {
                    nombre: $origen,
                    tipo: $origen_tipo
                })

                MERGE (b:Entidad {
                    nombre: $destino,
                    tipo: $destino_tipo
                })

                MERGE (c)-[:MENCIONA]->(a)
                MERGE (c)-[:MENCIONA]->(b)

                MERGE (a)-[r:RELACION {
                    documento: $document_name,
                    chunk: $chunk_index,
                    version_id: $version_id,
                    tipo: $tipo_relacion
                }]->(b)

                SET r.evidencia = $evidencia

                RETURN r.tipo AS tipo
                """,
                chunk_id=chunk_id,
                origen=origen,
                destino=destino,
                origen_tipo=origen_tipo,
                destino_tipo=destino_tipo,
                document_name=document_name,
                chunk_index=chunk_index,
                version_id=version_id,
                tipo_relacion=tipo_relacion,
                evidencia=relacion.get("evidencia"),
            ).single()

            if registro is not None:
                relaciones_guardadas += 1

        return {
            "entidades_guardadas": entidades_guardadas,
            "relaciones_guardadas": relaciones_guardadas,
        }


    # ========================================================
    # RECUPERAR BLOQUES DOCUMENTALES DE UNA VERSIÓN
    # ========================================================

    def get_document_blocks(self, version_id):
        """
        Recupera los bloques de una versión concreta.

        Los devuelve en el orden original y conserva
        sus identificadores y texto.

        No modifica los datos almacenados.
        """

        if not version_id:
            raise ValueError(
                "Se requiere version_id."
            )

        if self.driver is None:
            raise RuntimeError(
                "El controlador de Neo4j está cerrado."
            )

        with self.driver.session() as session:

            resultado = session.run(
                """
                MATCH (v:VersionDocumento {
                    version_id: $version_id
                })-[:TIENE_BLOQUE]->(b:BloqueDocumental)

                RETURN
                    b.id AS id,
                    b.indice AS indice,
                    b.texto AS texto,
                    b.version_id AS version_id

                ORDER BY b.indice
                """,
                version_id=version_id,
            )

            return [
                dict(registro)
                for registro in resultado
            ]

    # ========================================================
    # OBTENER FRAGMENTOS
    # ========================================================

    def get_document_chunks(
        self,
        document_name,
        version_id=None,
    ):
        with self.driver.session() as session:
            if version_id:
                result = session.run(
                    """
                    MATCH
                        (d:Documento {nombre: $document_name})
                        -[:TIENE_VERSION]->
                        (v:VersionDocumento {
                            version_id: $version_id
                        })
                        -[:CONTIENE]->(c:Chunk)

                    RETURN
                        c.indice AS indice,
                        c.texto AS texto,
                        c.id AS id,
                        v.version_id AS version_id

                    ORDER BY c.indice
                    """,
                    document_name=document_name,
                    version_id=version_id,
                )
            else:
                result = session.run(
                    """
                    MATCH
                        (d:Documento {nombre: $document_name})
                        -[:TIENE_VERSION]->(v:VersionDocumento)

                    WITH d, v
                    ORDER BY v.numero DESC

                    WITH d, collect(v)[0] AS ultima_version

                    MATCH
                        (ultima_version)-[:CONTIENE]->(c:Chunk)

                    RETURN
                        c.indice AS indice,
                        c.texto AS texto,
                        c.id AS id,
                        ultima_version.version_id AS version_id

                    ORDER BY c.indice
                    """,
                    document_name=document_name,
                )

            return [dict(record) for record in result]

    # ========================================================
    # RECUPERAR CONTEXTO DEL GRAFO
    # ========================================================

    def get_graph_context(
        self,
        document_name=None,
        chunk_indices=None,
        limit=100,
        version_id=None,
    ):
        if limit < 1:
            return []

        if chunk_indices is not None:
            if not isinstance(
                chunk_indices,
                (list, tuple, set),
            ):
                raise TypeError(
                    "chunk_indices debe ser una lista, tupla, "
                    "conjunto o None."
                )

            indices_validos = []

            for indice in chunk_indices:
                try:
                    indice = int(indice)
                except (TypeError, ValueError):
                    continue

                if (
                    indice >= 0
                    and indice not in indices_validos
                ):
                    indices_validos.append(indice)

            if not indices_validos:
                return []

            chunk_indices = indices_validos

        with self.driver.session() as session:
            if version_id:
                result = session.run(
                    """
                    MATCH
                        (d:Documento)-[:TIENE_VERSION]->
                        (v:VersionDocumento {
                            version_id: $version_id
                        })-[:CONTIENE]->(c:Chunk)

                    WHERE (
                        $document_name IS NULL
                        OR d.nombre = $document_name
                    )
                    AND (
                        $chunk_indices IS NULL
                        OR c.indice IN $chunk_indices
                    )

                    OPTIONAL MATCH (c)-[:MENCIONA]->(e:Entidad)

                    WITH
                        d, v, c,
                        collect(DISTINCT e) AS entidades

                    OPTIONAL MATCH
                        (a:Entidad)-[r:RELACION {
                            documento: d.nombre,
                            version_id: v.version_id,
                            chunk: c.indice
                        }]->(b:Entidad)

                    RETURN
                        d.nombre AS documento,
                        v.version_id AS version_id,
                        c.indice AS chunk,

                        [
                            e IN entidades
                            WHERE e IS NOT NULL |
                            {
                                nombre: e.nombre,
                                tipo: e.tipo
                            }
                        ] AS entidades,

                        collect(
                            DISTINCT CASE
                                WHEN r IS NULL THEN null
                                ELSE {
                                    origen: a.nombre,
                                    tipo_origen: a.tipo,
                                    tipo: r.tipo,
                                    destino: b.nombre,
                                    tipo_destino: b.tipo
                                }
                            END
                        ) AS relaciones

                    ORDER BY c.indice
                    LIMIT $limit
                    """,
                    document_name=document_name,
                    version_id=version_id,
                    chunk_indices=chunk_indices,
                    limit=limit,
                )
            else:
                result = session.run(
                    """
                    MATCH
                        (d:Documento)-[:TIENE_VERSION]->
                        (v:VersionDocumento)

                    WHERE (
                        $document_name IS NULL
                        OR d.nombre = $document_name
                    )

                    WITH d, max(v.numero) AS ultimo_numero

                    MATCH
                        (d)-[:TIENE_VERSION]->
                        (v:VersionDocumento {
                            numero: ultimo_numero
                        })-[:CONTIENE]->(c:Chunk)

                    WHERE (
                        $chunk_indices IS NULL
                        OR c.indice IN $chunk_indices
                    )

                    OPTIONAL MATCH (c)-[:MENCIONA]->(e:Entidad)

                    WITH
                        d, v, c,
                        collect(DISTINCT e) AS entidades

                    OPTIONAL MATCH
                        (a:Entidad)-[r:RELACION {
                            documento: d.nombre,
                            version_id: v.version_id,
                            chunk: c.indice
                        }]->(b:Entidad)

                    RETURN
                        d.nombre AS documento,
                        v.version_id AS version_id,
                        c.indice AS chunk,

                        [
                            e IN entidades
                            WHERE e IS NOT NULL |
                            {
                                nombre: e.nombre,
                                tipo: e.tipo
                            }
                        ] AS entidades,

                        collect(
                            DISTINCT CASE
                                WHEN r IS NULL THEN null
                                ELSE {
                                    origen: a.nombre,
                                    tipo_origen: a.tipo,
                                    tipo: r.tipo,
                                    destino: b.nombre,
                                    tipo_destino: b.tipo
                                }
                            END
                        ) AS relaciones

                    ORDER BY d.nombre, c.indice
                    LIMIT $limit
                    """,
                    document_name=document_name,
                    chunk_indices=chunk_indices,
                    limit=limit,
                )

            return [dict(record) for record in result]
