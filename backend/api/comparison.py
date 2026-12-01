from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from uuid import UUID

from backend.services.document_comparator import compare_documents
from backend.services.postgresql_service import PostgreSQLService

router = APIRouter(
    prefix="/comparison",
    tags=["Comparación de versiones"]
)


class ComparisonRequest(BaseModel):
    version_1: str
    version_2: str


@router.post("/compare")
async def compare_versions(request: ComparisonRequest):

    version_1 = request.version_1.strip()
    version_2 = request.version_2.strip()

    if not version_1:
        raise HTTPException(
            status_code=400,
            detail="La versión 1 no puede estar vacía."
        )

    if not version_2:
        raise HTTPException(
            status_code=400,
            detail="La versión 2 no puede estar vacía."
        )

    if version_1 == version_2:
        raise HTTPException(
            status_code=400,
            detail="Las dos versiones deben ser diferentes."
        )

    try:
        resultado = compare_documents(
            document_version1=version_1,
            document_version2=version_2
        )

        return {
            "success": True,
            **resultado
        }

    except ValueError as e:
        raise HTTPException(
            status_code=404,
            detail=str(e)
        )

    except Exception:
        import traceback

        print("\n[ERROR EN COMPARACIÓN]")
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Error interno al comparar las versiones."
        )

# ============================================================
# RENOMBRAR, FIJAR Y ELIMINAR COMPARACIONES
# ============================================================

from fastapi import Body
from pydantic import BaseModel, Field


class RenombrarComparacionRequest(BaseModel):
    titulo: str = Field(min_length=1, max_length=120)


class FijarComparacionRequest(BaseModel):
    fijada: bool


@router.patch("/{comparacion_id}/rename")
def renombrar_comparacion(
    comparacion_id: UUID,
    payload: RenombrarComparacionRequest,
):
    servicio = PostgreSQLService()

    try:
        try:
            resultado = servicio.renombrar_comparacion(
                comparacion_id,
                payload.titulo,
            )
        except ValueError as error:
            raise HTTPException(
                status_code=422,
                detail=str(error),
            ) from error

        if resultado is None:
            raise HTTPException(
                status_code=404,
                detail="Comparación no encontrada.",
            )

        return resultado

    finally:
        servicio.close()


@router.patch("/{comparacion_id}/pin")
def fijar_comparacion(
    comparacion_id: UUID,
    payload: FijarComparacionRequest,
):
    servicio = PostgreSQLService()

    try:
        resultado = servicio.fijar_comparacion(
            comparacion_id,
            payload.fijada,
        )

        if resultado is None:
            raise HTTPException(
                status_code=404,
                detail="Comparación no encontrada.",
            )

        return resultado

    finally:
        servicio.close()


@router.delete("/{comparacion_id}")
def eliminar_comparacion(
    comparacion_id: UUID,
):
    servicio = PostgreSQLService()

    try:
        eliminada = servicio.eliminar_comparacion(
            comparacion_id
        )

        if not eliminada:
            raise HTTPException(
                status_code=404,
                detail="Comparación no encontrada.",
            )

        return {
            "eliminada": True,
            "comparacion_id": str(comparacion_id),
        }

    finally:
        servicio.close()
