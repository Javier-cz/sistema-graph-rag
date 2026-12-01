import time
from unittest.mock import patch

from backend.services.graph_builder import build_knowledge_graph
def extractor_simulado(lote):
    indice, texto = lote[0]
    time.sleep(1)

    return [{
        "indice": indice,
        "entidades": [],
        "relaciones": [],
    }]


class Neo4jSimulado:
    def __init__(self):
        self.indices = []

    def save_knowledge(self, **kwargs):
        self.indices.append(kwargs["chunk_index"])
        return {
            "entidades_guardadas": 0,
            "relaciones_guardadas": 0,
        }

    def close(self):
        print("Conexión simulada cerrada.")


neo4j_simulado = Neo4jSimulado()

with patch(
    "backend.services.graph_builder.extract_knowledge_batch",
    side_effect=extractor_simulado,
), patch(
    "backend.services.graph_builder.Neo4jService",
    return_value=neo4j_simulado,
):
    inicio = time.perf_counter()

    resultado = build_knowledge_graph(
        document_name="prueba_concurrencia.pdf",
        chunks=[
            "Fragmento de prueba uno.",
            "Fragmento de prueba dos.",
            "Fragmento de prueba tres.",
        ],
        version_id="version-prueba",
    )
    duracion = time.perf_counter() - inicio

print("\nRESULTADO:")
print(resultado)
print("Duración:", round(duracion, 2), "segundos")
print("Orden guardado:", neo4j_simulado.indices)