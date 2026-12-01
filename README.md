# Sistema web basado en Graph RAG para el análisis comparativo automático de términos de servicio de plataformas SaaS

## Descripción

Sistema web desarrollado como parte del trabajo de integración curricular de la Universidad Técnica del Norte. Su propósito es automatizar el análisis comparativo de términos de servicio de plataformas SaaS mediante Graph Retrieval-Augmented Generation (Graph RAG), grafos de conocimiento y modelos de lenguaje.

## Funcionalidades

- Carga de documentos legales mediante archivos PDF o URL.
- Extracción y normalización de contenido textual.
- Identificación de entidades y relaciones jurídicas.
- Construcción y visualización de grafos de conocimiento.
- Comparación de versiones de documentos legales.
- Identificación de contenido agregado, eliminado y modificado.
- Verificación de cambios mediante evidencia documental.
- Generación de informes comparativos.
- Consultas contextualizadas mediante Graph RAG.
- Almacenamiento del historial de comparaciones.

## Tecnologías utilizadas

| Tecnología | Propósito |
|---|---|
| Python 3.11 | Lenguaje de programación |
| FastAPI | Backend y servicios API REST |
| Streamlit | Interfaz web |
| Neo4j | Grafos de conocimiento |
| PostgreSQL | Persistencia de comparaciones |
| OpenRouter | Acceso a modelos de lenguaje |
| DeepSeek V3.2 | Generación de respuestas |
| RAGAS 0.4.4 | Evaluación del sistema |
| Sentence Transformers | Representaciones vectoriales |

## Arquitectura

El sistema está organizado en cuatro capas:

1. Presentación: interfaz web desarrollada con Streamlit.
2. API: comunicación entre la interfaz y los servicios mediante FastAPI.
3. Procesamiento: extracción, segmentación, comparación, recuperación de información y generación de respuestas.
4. Datos: almacenamiento mediante Neo4j y PostgreSQL.

## Estructura del proyecto

```text
sistema-graph-rag/
├── backend/
│   ├── api/
│   ├── routes/
│   ├── services/
│   └── main.py
├── frontend/
│   └── app.py
├── data/
│   ├── documents/
│   ├── processed/
│   └── uploads/
├── evaluacion_tesis/
├── tests/
├── ejecutar_ragas_bilingue_30.py
├── ejecutar_ragas_baseline_30.py
├── generar_valoracion_humana.py
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## Requisitos previos

- Python 3.11.
- Git.
- Neo4j.
- PostgreSQL.
- Cuenta y clave API de OpenRouter.
- Conexión a Internet para acceder a los modelos externos.

## Instalación

Crear un entorno virtual:

```powershell
python -m venv venv
```

Activar el entorno virtual:

```powershell
.\venv\Scripts\Activate.ps1
```

Instalar las dependencias:

```powershell
python -m pip install -r requirements.txt
```

## Configuración

Crear el archivo de variables de entorno:

```powershell
Copy-Item .env.example .env
```

Configurar las credenciales correspondientes a OpenRouter, Neo4j y PostgreSQL.

Las bases de datos deben estar disponibles antes de iniciar el sistema. El archivo .env contiene información confidencial y no debe publicarse.

## Ejecución

### Backend

```powershell
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Documentación de la API:

http://127.0.0.1:8000/docs

### Frontend

En una segunda terminal, con el entorno virtual activado:

```powershell
python -m streamlit run frontend/app.py
```

Interfaz web:

http://localhost:8501

## Evaluación experimental

La evaluación del sistema considera 30 consultas distribuidas equitativamente entre 10 plataformas SaaS, utilizando tres preguntas por plataforma.

Las métricas consideradas mediante RAGAS son:

- Faithfulness.
- Answer Relevancy.
- Context Precision.
- Context Recall.

Los resultados de la evaluación Graph RAG se encuentran en:

```text
evaluacion_tesis/ragas_bilingue_30/
```

La reproducción de la evaluación requiere disponer de los documentos originales, las comparaciones correspondientes, los identificadores de las versiones almacenadas y la configuración experimental de los modelos.

## Consideraciones

El sistema constituye una herramienta de apoyo para el análisis documental y no sustituye el asesoramiento jurídico profesional.

Los documentos cargados, las credenciales, los entornos virtuales y los datos personales de los evaluadores se excluyen del repositorio.

## Autor

Vicente Javier Castillo Zhiminaicela

Universidad Técnica del Norte

Carrera de Tecnologías de la Información

2026
