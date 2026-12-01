
# Estructura del proyecto del sistema web

```mermaid
flowchart TD
    A["Proyecto Graph RAG"]

    A --> B["backend"]
    B --> B1["main.py"]
    B --> C["api"]
    C --> C1["comparison.py"]
    C --> C2["documents.py"]
    C --> C3["rag.py"]

    B --> D["routes"]
    D --> D1["documents.py"]

    B --> E["services"]
    E --> E1["change_analyzer.py"]
    E --> E2["document_comparator.py"]
    E --> E3["embeddings.py"]
    E --> E4["graph_builder.py"]
    E --> E5["graph_retrieval.py"]
    E --> E6["knowledge_extractor.py"]
    E --> E7["llm.py"]
    E --> E8["neo4j_service.py"]
    E --> E9["pdf_extractor.py"]
    E --> E10["preprocessing.py"]
    E --> E11["rag.py"]
    E --> E12["relation_evidence.py"]
    E --> E13["retrieval.py"]
    E --> E14["url_extractor.py"]
    E --> E15["version_comparator.py"]

    A --> F["data"]
    F --> F1["documents"]
    F --> F2["processed"]
    F --> F3["uploads"]

    A --> G["frontend"]
    G --> G1["app.py"]

    A --> H["tests"]
    H --> H1["test_knowledge_extractor.py"]
```
