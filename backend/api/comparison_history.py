from uuid import UUID
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from copy import deepcopy

from backend.services.clasificador_disposiciones import (
    clasificar_disposicion,
)
from backend.services.postgresql_service import PostgreSQLService


def mejorar_clasificaciones_historial(comparacion: dict) -> dict:
    """
    Mejora únicamente las categorías pendientes
    en la copia de un informe recuperado.

    No modifica PostgreSQL ni ejecuta OpenRouter.
    """

    if not isinstance(comparacion, dict):
        return comparacion

    comparacion = deepcopy(comparacion)

    resultado = comparacion.get("resultado")

    if not isinstance(resultado, (dict, list)):
        return comparacion

    campos_categoria = (
        "tipo_disposicion",
        "tipo_disposición",
        "clasificacion_disposicion",
    )

    valores_pendientes = {
        "por clasificar",
        "sin clasificar",
        "no clasificado",
    }

    def recorrer(objeto):

        if isinstance(objeto, list):
            for elemento in objeto:
                recorrer(elemento)
            return

        if not isinstance(objeto, dict):
            return

        analisis = objeto.get("analisis")
        if not isinstance(analisis, dict):
            analisis = {}

        titulo = (
            analisis.get("elemento_afectado")
            or objeto.get("elemento_afectado")
            or ""
        )

        descripcion = (
            analisis.get("descripcion")
            or objeto.get("descripcion")
            or ""
        )

        impacto = (
            analisis.get("impacto")
            or objeto.get("impacto")
            or ""
        )

        for campo in campos_categoria:

            categoria_actual = objeto.get(campo)

            if not isinstance(categoria_actual, str):
                continue

            if categoria_actual.strip().casefold() not in valores_pendientes:
                continue

            categoria_nueva = clasificar_disposicion(
                titulo=str(titulo),
                descripcion=(
                    f"{descripcion} {impacto}"
                ),
                categoria_actual=categoria_actual,
            )

            if categoria_nueva != "Revisión requerida":
                objeto[campo] = categoria_nueva

        for valor in objeto.values():
            if isinstance(valor, (dict, list)):
                recorrer(valor)

    recorrer(resultado)

    return comparacion

router = APIRouter(
    prefix="/comparison/history",
    tags=["Historial de comparaciones"],
)


class GuardarComparacionRequest(BaseModel):
    documento_anterior: str = Field(min_length=1)
    documento_nuevo: str = Field(min_length=1)
    resultado: dict


@router.post("")
def guardar_comparacion(payload: GuardarComparacionRequest):
    servicio = PostgreSQLService()

    try:
        return servicio.guardar_comparacion(
            documento_anterior=payload.documento_anterior,
            documento_nuevo=payload.documento_nuevo,
            resultado=payload.resultado,
        )
    finally:
        servicio.close()


@router.get("")
def listar_comparaciones(limite: int = 30):
    servicio = PostgreSQLService()

    try:
        return {
            "comparaciones": servicio.listar_comparaciones(
                limite=limite
            )
        }
    finally:
        servicio.close()


@router.get("/{comparacion_id}")
def obtener_comparacion(comparacion_id: UUID):
    servicio = PostgreSQLService()

    try:
        comparacion = servicio.obtener_comparacion(
            comparacion_id
        )

        if comparacion is None:
            raise HTTPException(
                status_code=404,
                detail="Comparación no encontrada.",
            )

        return mejorar_clasificaciones_historial(comparacion)

    finally:
        servicio.close()


# ============================================================
# ADMINISTRACIÓN DEL HISTORIAL
# ============================================================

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
        resultado = servicio.renombrar_comparacion(
            comparacion_id,
            payload.titulo,
        )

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
def eliminar_comparacion(comparacion_id: UUID):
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
