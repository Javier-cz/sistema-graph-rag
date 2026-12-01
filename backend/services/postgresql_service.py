import json
import os
import uuid

from datetime import datetime, timezone

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv


load_dotenv()


class PostgreSQLService:
    """
    Servicio exclusivo para el historial persistente
    de comparaciones documentales.

    No modifica ni sustituye Neo4j.
    """

    def __init__(self):
        password = os.getenv("POSTGRES_PASSWORD")

        if not password:
            raise RuntimeError(
                "Falta POSTGRES_PASSWORD en el archivo .env"
            )

        self.connection = psycopg.connect(
            host=os.getenv("POSTGRES_HOST", "localhost"),
            port=int(os.getenv("POSTGRES_PORT", "5432")),
            dbname=os.getenv(
                "POSTGRES_DB",
                "graph_rag_historial",
            ),
            user=os.getenv("POSTGRES_USER", "postgres"),
            password=password,
            connect_timeout=10,
            row_factory=dict_row,
        )

    def close(self):
        if self.connection and not self.connection.closed:
            self.connection.close()

    def test_connection(self):
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT 1 AS resultado")
            return cursor.fetchone()["resultado"]

    def guardar_comparacion(
        self,
        documento_anterior,
        documento_nuevo,
        resultado,
    ):
        """
        Guarda el resultado completo de una comparación.
        """

        if not isinstance(resultado, dict):
            raise ValueError(
                "El resultado de comparación debe ser un diccionario."
            )

        version_1 = str(
            resultado.get("version_1") or ""
        )

        version_2 = str(
            resultado.get("version_2") or ""
        )

        if not version_1 or not version_2:
            raise ValueError(
                "El resultado debe incluir version_1 y version_2."
            )

        comparacion_id = uuid.uuid4()

        resultado_json = json.dumps(
            resultado,
            ensure_ascii=False,
            default=str,
        )

        with self.connection.transaction():
            with self.connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO comparaciones (
                        id,
                        version_1,
                        version_2,
                        documento_anterior,
                        documento_nuevo,
                        total_cambios,
                        resultado
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s::jsonb
                    )
                    RETURNING
                        id,
                        fecha_comparacion,
                        documento_anterior,
                        documento_nuevo,
                        total_cambios
                    """,
                    (
                        comparacion_id,
                        version_1,
                        version_2,
                        str(documento_anterior),
                        str(documento_nuevo),
                        int(resultado.get("total_cambios") or 0),
                        resultado_json,
                    ),
                )

                registro = cursor.fetchone()

        return self._serializar(registro)
    
    # ========================================================
    # EVALUACIÓN RAGAS
    # ========================================================

    def crear_evaluacion_ragas(
        self,
        comparacion_id,
        total_preguntas=0,
        modelo_generador=None,
        modelo_evaluador=None,
        version_ragas=None,
    ):
        """
        Crea una evaluación asociada a una comparación.
        No modifica el informe original.
        """

        evaluacion_id = uuid.uuid4()

        with self.connection.transaction():
            with self.connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO evaluaciones_ragas (
                        id,
                        comparacion_id,
                        estado,
                        total_preguntas,
                        modelo_generador,
                        modelo_evaluador,
                        version_ragas
                    )
                    VALUES (
                        %s, %s, 'PREPARADA', %s, %s, %s, %s
                    )
                    RETURNING *
                    """,
                    (
                        evaluacion_id,
                        comparacion_id,
                        total_preguntas,
                        modelo_generador,
                        modelo_evaluador,
                        version_ragas,
                    ),
                )

                registro = cursor.fetchone()

        return self._serializar(registro)

    def guardar_resultados_ragas(
        self,
        evaluacion_id,
        resultados,
        estado="COMPLETADA",
        observaciones=None,
    ):
        """
        Guarda el resultado de la evaluación.

        resultados debe ser un diccionario que incluya
        las puntuaciones y los casos evaluados.
        """

        if not isinstance(resultados, dict):
            raise ValueError(
                "Los resultados deben ser un diccionario."
            )

        estados_validos = {
            "PREPARADA",
            "EN_PROCESO",
            "COMPLETADA",
            "ERROR",
        }

        if estado not in estados_validos:
            raise ValueError(
                "Estado de evaluación no válido."
            )

        resultados_json = json.dumps(
            resultados,
            ensure_ascii=False,
            default=str,
        )

        with self.connection.transaction():
            with self.connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE evaluaciones_ragas
                    SET
                        resultados = %s::jsonb,
                        estado = %s,
                        observaciones = %s
                    WHERE id = %s
                    RETURNING *
                    """,
                    (
                        resultados_json,
                        estado,
                        observaciones,
                        evaluacion_id,
                    ),
                )

                registro = cursor.fetchone()

        return self._serializar(registro)

    def obtener_evaluacion_ragas(self, evaluacion_id):
        """
        Recupera una evaluación RAGAS guardada.
        """

        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT *
                FROM evaluaciones_ragas
                WHERE id = %s
                """,
                (evaluacion_id,),
            )

            registro = cursor.fetchone()

        return self._serializar(registro)

    def listar_evaluaciones_ragas(self, comparacion_id):
        """
        Recupera las evaluaciones de una comparación.
        """

        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT *
                FROM evaluaciones_ragas
                WHERE comparacion_id = %s
                ORDER BY fecha_evaluacion DESC, id DESC
                """,
                (comparacion_id,),
            )

            registros = cursor.fetchall()

        return [
            self._serializar(registro)
            for registro in registros
        ]

    
    # ========================================================
    # RENOMBRAR COMPARACIÓN
    # ========================================================

    def renombrar_comparacion(
        self,
        comparacion_id,
        nuevo_titulo,
    ):
        titulo = str(nuevo_titulo or "").strip()

        if not titulo:
            raise ValueError(
                "El título no puede estar vacío."
            )

        if len(titulo) > 120:
            raise ValueError(
                "El título no puede superar 120 caracteres."
            )

        with self.connection.transaction():
            with self.connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE comparaciones
                    SET titulo_personalizado = %s
                    WHERE id = %s
                    RETURNING
                        id,
                        titulo_personalizado,
                        fijada
                    """,
                    (titulo, comparacion_id),
                )

                registro = cursor.fetchone()

        return self._serializar(registro)

    # ========================================================
    # FIJAR O DESFIJAR COMPARACIÓN
    # ========================================================

    def fijar_comparacion(
        self,
        comparacion_id,
        fijada,
    ):
        fijada = bool(fijada)

        with self.connection.transaction():
            with self.connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE comparaciones
                    SET
                        fijada = %s,
                        fijada_en = CASE
                            WHEN %s THEN NOW()
                            ELSE NULL
                        END
                    WHERE id = %s
                    RETURNING
                        id,
                        titulo_personalizado,
                        fijada,
                        fijada_en
                    """,
                    (
                        fijada,
                        fijada,
                        comparacion_id,
                    ),
                )

                registro = cursor.fetchone()

        return self._serializar(registro)

    # ========================================================
    # ELIMINAR COMPARACIÓN DEL HISTORIAL
    # ========================================================

    def eliminar_comparacion(
        self,
        comparacion_id,
    ):
        """
        Elimina únicamente el registro del historial.

        No borra documentos, versiones ni chunks
        almacenados en Neo4j.
        """

        with self.connection.transaction():
            with self.connection.cursor() as cursor:
                cursor.execute(
                    """
                    DELETE FROM comparaciones
                    WHERE id = %s
                    RETURNING id
                    """,
                    (comparacion_id,),
                )

                registro = cursor.fetchone()

        return registro is not None

    
    def listar_comparaciones(self, limite=30):
        """
        Recupera el historial desde PostgreSQL.

        Primero muestra las comparaciones fijadas.
        Después las restantes por fecha descendente.
        """

        limite = max(1, min(int(limite), 200))

        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    id,
                    version_1,
                    version_2,
                    documento_anterior,
                    documento_nuevo,
                    fecha_comparacion,
                    total_cambios,
                    titulo_personalizado,
                    fijada,
                    fijada_en
                FROM comparaciones
                ORDER BY
                    fijada DESC,
                    fijada_en DESC NULLS LAST,
                    fecha_comparacion DESC,
                    id DESC
                LIMIT %s
                """,
                (limite,),
            )

            registros = cursor.fetchall()

        return [
            self._serializar(registro)
            for registro in registros
        ]


    def obtener_comparacion(self, comparacion_id):
        """
        Recupera un informe guardado, sin ejecutar
        nuevamente la comparación ni OpenRouter.
        """

        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    id,
                    version_1,
                    version_2,
                    documento_anterior,
                    documento_nuevo,
                    fecha_comparacion,
                    total_cambios,
                    resultado,
                    titulo_personalizado,
                    fijada,
                    fijada_en
                FROM comparaciones
                WHERE id = %s
                """,
                (comparacion_id,),
            )

            registro = cursor.fetchone()

        if registro is None:
            return None

        return self._serializar(registro)

    @staticmethod
    def _serializar(registro):
        if registro is None:
            return None

        datos = dict(registro)

        for clave, valor in datos.items():
            if isinstance(valor, uuid.UUID):
                datos[clave] = str(valor)

            elif isinstance(valor, datetime):
                datos[clave] = valor.isoformat()

        return datos
