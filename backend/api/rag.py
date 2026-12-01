
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services.rag import ask_question


router = APIRouter(
    prefix="/rag",
    tags=["RAG"],
)


class PreguntaRequest(BaseModel):
    pregunta: str = Field(
        ...,
        min_length=1,
        description="Pregunta que se desea responder.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=50,
        description="Cantidad máxima de fragmentos relevantes.",
    )
    document_name: Optional[str] = Field(
        default=None,
        description="Nombre del documento que se desea consultar.",
    )
    version_id: Optional[str] = Field(
        default=None,
        description="Identificador de la versión del documento.",
    )


@router.post("/ask")
def preguntar(request: PreguntaRequest):
    """
    Responde una pregunta usando RAG.

    Permite limitar la recuperación a un documento y a una versión.
    """
    pregunta = request.pregunta.strip()

    if not pregunta:
        raise HTTPException(
            status_code=422,
            detail="La pregunta no puede estar vacía.",
        )

    try:
        resultado = ask_question(
            pregunta=pregunta,
            top_k=request.top_k,
            document_name=request.document_name,
            version_id=request.version_id,
        )

        return {
            "success": True,
            "pregunta": pregunta,
            "documento": resultado.get("documento"),
            "version_id": resultado.get("version_id"),
            "respuesta": resultado.get("respuesta", ""),
            "fuentes": resultado.get("fuentes", []),
            "grafo": resultado.get("grafo", []),
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Error interno al procesar la pregunta.",
        ) from exc
