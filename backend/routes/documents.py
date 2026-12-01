from fastapi import APIRouter, UploadFile, File, Form, HTTPException
import os
import tempfile

from backend.services.pdf_extractor import extraer_pdf
from backend.services.url_extractor import extraer_url
from backend.services.preprocessing import preprocess_document
from backend.services.embeddings import generate_embeddings

router = APIRouter(
    prefix="/documents",
    tags=["Documents"]
)


@router.post("/pdf")
async def process_pdf(file: UploadFile = File(...)):
    """
    Recibe un PDF, extrae su contenido y lo preprocesa.
    """

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="El archivo debe ser un PDF."
        )

    temp_path = None

    try:
        # Crear archivo temporal
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".pdf"
        ) as temp_file:

            contenido = await file.read()
            temp_file.write(contenido)
            temp_path = temp_file.name

        # Extraer texto utilizando el extractor existente
        texto_extraido = extraer_pdf(temp_path)

        if not texto_extraido:
            raise HTTPException(
                status_code=400,
                detail="No se pudo extraer texto del PDF."
            )

        # Preprocesar el texto
        resultado = preprocess_document(texto_extraido)

        return {
            "success": True,
            "filename": file.filename,
            "texto_extraido": texto_extraido,
            "texto_limpio": resultado["texto_limpio"],
            "texto_normalizado": resultado["texto_normalizado"],
            "chunks": resultado["chunks"],
            "numero_chunks": resultado["numero_chunks"]
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al procesar el PDF: {str(e)}"
        )

    finally:
        # Eliminar archivo temporal
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


@router.post("/url")
async def process_url(url: str = Form(...)):
    """
    Recibe una URL, extrae su contenido y lo preprocesa.
    """

    if not url.strip():
        raise HTTPException(
            status_code=400,
            detail="La URL no puede estar vacía."
        )

    try:
        # Extraer texto utilizando el extractor existente
        texto_extraido = extraer_url(url)

        if not texto_extraido:
            raise HTTPException(
                status_code=400,
                detail="No se pudo extraer texto de la URL."
            )

        # Preprocesar el texto
        resultado = preprocess_document(texto_extraido)
        embeddings = generate_embeddings(resultado["chunks"])
        
        return {
            "success": True,
            "url": url,
            "texto_extraido": texto_extraido,
            "texto_limpio": resultado["texto_limpio"],
            "texto_normalizado": resultado["texto_normalizado"],
            "chunks": resultado["chunks"],
            "numero_chunks": resultado["numero_chunks"],
            "embeddings": embeddings
        }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error al procesar la URL: {str(e)}"
        )   