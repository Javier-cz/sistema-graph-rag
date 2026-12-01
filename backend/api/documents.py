import os
import tempfile

from urllib.parse import urlparse

import re
import requests
from bs4 import BeautifulSoup
from fastapi import APIRouter, UploadFile, File, Form, HTTPException

from backend.services.pdf_extractor import (
    extraer_pdf,
    extraer_metadatos_documento,
)
from backend.services.url_extractor import extraer_url
from backend.services.preprocessing import preprocess_document
from backend.services.embeddings import generate_embeddings
from backend.services.neo4j_service import Neo4jService
from backend.services.graph_builder import build_knowledge_graph


router = APIRouter(prefix="/documents", tags=["Documents"])



def extraer_metadatos_url(url: str) -> dict:
    """
    Extrae el título y la fecha de vigencia de una URL.
    Prioriza la fecha de una versión archivada y, si no existe,
    busca la fecha explícita en el contenido de la página.
    """
    titulo = None
    fecha_vigencia = None
    soup = None

    try:
        respuesta = requests.get(
            url,
            timeout=20,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        respuesta.raise_for_status()
        soup = BeautifulSoup(respuesta.text, "html.parser")

        if soup.title:
            titulo = soup.title.get_text(" ", strip=True)

    except requests.RequestException as e:
        print(f"No se pudieron obtener metadatos de la URL: {e}")

    # 1. Fecha en la ruta de una versión archivada.
    coincidencia = re.search(
        r"/archive/(\d{4})(\d{2})(\d{2})",
        urlparse(url).path,
    )

    if coincidencia:
        anio, mes, dia = coincidencia.groups()
        fecha_vigencia = f"{anio}-{mes}-{dia}"

    # 2. Buscar la fecha explícita en el contenido de la página.
    if not fecha_vigencia and soup:
        texto = soup.get_text(" ", strip=True)

        patrones = [
            r"En vigencia a partir del\s+(\d{1,2})\s+de\s+"
            r"(enero|febrero|marzo|abril|mayo|junio|julio|"
            r"agosto|septiembre|octubre|noviembre|diciembre)"
            r"\s+de\s+(\d{4})",

            r"Fecha de entrada en vigor:\s*(\d{1,2})\s+de\s+"
            r"(enero|febrero|marzo|abril|mayo|junio|julio|"
            r"agosto|septiembre|octubre|noviembre|diciembre)"
            r"\s+de\s+(\d{4})",
        ]

        meses = {
            "enero": "01",
            "febrero": "02",
            "marzo": "03",
            "abril": "04",
            "mayo": "05",
            "junio": "06",
            "julio": "07",
            "agosto": "08",
            "septiembre": "09",
            "octubre": "10",
            "noviembre": "11",
            "diciembre": "12",
        }

        for patron in patrones:
            coincidencia = re.search(
                patron, texto, re.IGNORECASE
            )

            if coincidencia:
                dia, mes_nombre, anio = coincidencia.groups()
                mes = meses[mes_nombre.lower()]
                fecha_vigencia = (
                    f"{anio}-{mes}-{int(dia):02d}"
                )
                break

    return {
        "titulo_extraido": titulo,
        "fecha_vigencia": fecha_vigencia,
    }


def _save_document_version(
    filename: str,
    source: str,
    texto_extraido: str,
    titulo_extraido: str = None,
    fecha_vigencia: str = None,
    nombre_visible: str = None,
    secciones: list = None,
):
    
    """
    Procesa el texto, genera chunks y embeddings,
    guarda la versión en Neo4j y construye el grafo.
    """
    

    # ========================================================
    # PREPROCESAR EL DOCUMENTO
    # ========================================================

    resultado_preprocesamiento = preprocess_document(
        texto_extraido
    )

    texto_limpio = resultado_preprocesamiento[
        "texto_limpio"
    ]

    texto_normalizado = resultado_preprocesamiento[
        "texto_normalizado"
    ]

    chunks = resultado_preprocesamiento["chunks"]

    secciones = resultado_preprocesamiento[
        "secciones"
    ]

    disposiciones = resultado_preprocesamiento[
        "disposiciones"
    ]

    print(
        "[PREPROCESAMIENTO] "
        f"Chunks={len(chunks)} | "
        f"Secciones={len(secciones)} | "
        f"Disposiciones={len(disposiciones)}"
    )

    if not chunks:
        raise ValueError(
            "No se generaron chunks a partir del documento."
        )

    # ========================================================
    # GENERAR EMBEDDINGS
    # ========================================================

    embeddings = generate_embeddings(chunks)

    if len(embeddings) != len(chunks):
        raise RuntimeError(
            "La cantidad de embeddings generados "
            "no coincide con los chunks."
        )

    # ========================================================
    # GUARDAR VERSIÓN EN NEO4J
    # ========================================================

    neo4j = Neo4jService()

    version_id = neo4j.save_document(
        filename=filename,
        source=source,
        chunks=chunks,
        embeddings=embeddings,
        titulo_extraido=titulo_extraido,
        fecha_vigencia=fecha_vigencia,
        nombre_visible=nombre_visible,
        secciones=secciones,
        disposiciones=disposiciones,
    )


    
    # ========================================================
    # CONSTRUIR GRAFO DE CONOCIMIENTO
    # ========================================================

    try:
        print(
            "[GRAFO] Iniciando construcción | "
            f"VersionID={version_id} | "
            f"Chunks={len(chunks)}"
        )

        estadisticas_grafo = build_knowledge_graph(
            document_name=filename,
            chunks=chunks,
            version_id=version_id,
        )

        print(
            "[GRAFO] Construcción finalizada | "
            f"VersionID={version_id}"
        )

    except Exception as error:
        import traceback

        traceback.print_exc()

        print(
            "[GRAFO] ERROR durante la construcción | "
            f"VersionID={version_id} | "
            f"Documento={filename} | "
            f"Error={error}"
        )

        print(
            "[GRAFO] ADVERTENCIA: "
            "La versión documental ya fue almacenada "
            "en Neo4j, pero la construcción del grafo "
            "no terminó correctamente."
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "No se pudo completar la construcción "
                "del grafo de conocimiento. "
                f"Versión almacenada: {version_id}. "
                f"Motivo: {error}"
            ),
        ) from error


    return {
        "version_id": version_id,
        "texto_limpio": texto_limpio,
        "texto_normalizado": texto_normalizado,
        "chunks": chunks,
        "numero_chunks": len(chunks),
        "dimension_embedding": (
            len(embeddings[0])
            if embeddings is not None and len(embeddings) > 0
            else 0
        ),
        "grafo": estadisticas_grafo,
    }


@router.post("/pdf")
async def process_pdf(file: UploadFile = File(...)):
    """
    Recibe un PDF, extrae el texto y determina automáticamente
    el título y la fecha de vigencia cuando aparecen en el documento.
    """
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="El archivo no tiene un nombre válido.",
        )

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="El archivo debe ser un PDF.",
        )

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".pdf",
        ) as temp_file:
            contenido = await file.read()
            temp_file.write(contenido)
            temp_path = temp_file.name

        if not contenido:
            raise HTTPException(
                status_code=400,
                detail="El archivo PDF está vacío.",
            )

        texto_extraido = extraer_pdf(temp_path)

        if not texto_extraido or not texto_extraido.strip():
            raise HTTPException(
                status_code=422,
                detail=(
                    "No se pudo extraer texto del PDF. "
                    "Comprueba que el documento contiene texto "
                    "y no solamente páginas escaneadas."
                ),
            )

        # Extraer título y fecha de vigencia desde el texto del PDF.
        metadatos = extraer_metadatos_documento(
            texto_extraido,
            file.filename,
        )

        titulo_extraido = (
            metadatos.get("titulo")
            or os.path.splitext(file.filename)[0]
        )

        fecha_vigencia = metadatos.get("fecha_vigencia")

        nombre_visible = (
            metadatos.get("nombre_generado")
            or (
                f"{titulo_extraido} del {fecha_vigencia}"
                if fecha_vigencia
                else titulo_extraido
            )
        )

        # Mantener el nombre original como clave para conservar el historial.
# El título y la fecha extraídos se guardan como metadatos.
# El UUID de versión sigue siendo el identificador interno.
        datos = _save_document_version(
            filename=file.filename,
            source="PDF",
            texto_extraido=texto_extraido,
            titulo_extraido=titulo_extraido,
            fecha_vigencia=fecha_vigencia,
            nombre_visible=nombre_visible,
        )

        return {
            "success": True,
            "filename": file.filename,
            "document_name": titulo_extraido,
            "display_name": nombre_visible,
            "titulo_extraido": titulo_extraido,
            "fecha_vigencia": fecha_vigencia,
            "version_id": datos["version_id"],
            "texto_extraido": texto_extraido,
            "texto_limpio": datos["texto_limpio"],
            "texto_normalizado": datos["texto_normalizado"],
            "chunks": datos["chunks"],
            "numero_chunks": datos["numero_chunks"],
            "dimension_embedding": datos["dimension_embedding"],
            "grafo": datos["grafo"],
        }

    except Exception as e:
        import traceback

        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=f"Error al procesar el PDF: {e}",
        ) from e

    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass



@router.post("/url")
async def process_url(url: str = Form(...)):
    """
    Recibe una URL, extrae su contenido y sus metadatos,
    y guarda la página como una versión documental.
    """
    if not url or not url.strip():
        raise HTTPException(
            status_code=400,
            detail="Debes proporcionar una URL válida.",
        )

    url = url.strip()

    try:
        # Extraer el contenido de la página.
        texto_extraido = extraer_url(url)

        if not texto_extraido or not texto_extraido.strip():
            raise HTTPException(
                status_code=422,
                detail="No se pudo extraer texto de la URL proporcionada.",
            )

        # Extraer título y fecha de la página.
        metadatos = extraer_metadatos_url(url)
        print("URL:", url)
        print("METADATOS EXTRAÍDOS:", metadatos)
        titulo_extraido = (
            metadatos.get("titulo_extraido")
            or urlparse(url).hostname
            or url
        )

        fecha_vigencia = metadatos.get("fecha_vigencia")

        # Construir el nombre visible.
        if fecha_vigencia:
            anio, mes, dia = fecha_vigencia.split("-")
            fecha_formateada = f"{dia}/{mes}/{anio}"
            nombre_visible = (
                f"{titulo_extraido} ({fecha_formateada})"
            )
        else:
            nombre_visible = titulo_extraido

        # Guardar la versión en Neo4j con sus metadatos.
        datos = _save_document_version(
            filename=url,
            source="URL",
            texto_extraido=texto_extraido,
            titulo_extraido=titulo_extraido,
            fecha_vigencia=fecha_vigencia,
            nombre_visible=nombre_visible,
        )

        return {
            "success": True,
            "filename": url,
            "document_name": titulo_extraido,
            "display_name": nombre_visible,
            "titulo_extraido": titulo_extraido,
            "fecha_vigencia": fecha_vigencia,
            "version_id": datos["version_id"],
            "texto_extraido": texto_extraido,
            "texto_limpio": datos["texto_limpio"],
            "texto_normalizado": datos["texto_normalizado"],
            "chunks": datos["chunks"],
            "numero_chunks": datos["numero_chunks"],
            "dimension_embedding": datos["dimension_embedding"],
            "grafo": datos["grafo"],
        }

    except HTTPException:
        raise

    except Exception as exc:
        import traceback
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=f"Error al procesar la URL: {str(exc)}",
        ) from exc

        
@router.get("")
def get_documents():
    """
    Devuelve los documentos registrados en Neo4j.
    """
    neo4j = Neo4jService()

    try:
        documentos = neo4j.get_documents()
        return documentos

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error al consultar documentos: {str(exc)}",
        ) from exc
        

@router.get("/versions")
def get_document_versions(document_name: str):
    """
    Devuelve las versiones de un documento por su nombre.
    """
    if not document_name or not document_name.strip():
        raise HTTPException(
            status_code=400,
            detail="Debes proporcionar el nombre del documento.",
        )

    neo4j = Neo4jService()

    try:
        versiones = neo4j.get_document_versions(
            document_name=document_name.strip()
        )

        return versiones

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error al consultar las versiones: {str(exc)}",
        ) from exc
