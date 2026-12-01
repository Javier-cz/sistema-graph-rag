
from datetime import date
from urllib.parse import urlparse
from email.utils import parsedate_to_datetime

from fastapi import FastAPI
from bs4 import BeautifulSoup
import requests

from backend.api.documents import router as documents_router
from backend.api.rag import router as rag_router
from backend.api.comparison import router as comparison_router
from backend.api.comparison_history import (
    router as comparison_history_router,
)


def extract_page_metadata(url: str) -> dict:
    """
    Extrae el título HTML y las fechas disponibles en los metadatos.
    No considera la fecha de descarga como fecha de vigencia.
    """
    response = requests.get(
        url,
        timeout=20,
        headers={"User-Agent": "Mozilla/5.0"},
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    title = None

    if soup.title:
        title = soup.title.get_text(" ", strip=True)

    # Priorizar metadatos explícitos de fecha.
    effective_date = None

    date_selectors = [
        ("meta", {"itemprop": "datePublished"}, "content"),
        ("meta", {"itemprop": "dateModified"}, "content"),
        ("meta", {"property": "article:published_time"}, "content"),
        ("meta", {"property": "og:updated_time"}, "content"),
        ("meta", {"name": "date"}, "content"),
        ("meta", {"name": "DC.date"}, "content"),
    ]

    for tag, attrs, attribute in date_selectors:
        element = soup.find(tag, attrs=attrs)

        if element and element.get(attribute):
            raw_date = element.get(attribute).strip()

            try:
                effective_date = date.fromisoformat(
                    raw_date[:10]
                ).isoformat()
                break
            except ValueError:
                try:
                    effective_date = (
                        parsedate_to_datetime(raw_date)
                        .date()
                        .isoformat()
                    )
                    break
                except (ValueError, TypeError, OverflowError):
                    continue

    # Para URL archivadas como /archive/20200331, usar la fecha
    # indicada en la propia ruta como fecha de esa versión archivada.
    # Esto no demuestra necesariamente la fecha legal de vigencia.
    parsed = urlparse(url)
    path_parts = parsed.path.strip("/").split("/")

    for index, part in enumerate(path_parts[:-1]):
        if part.lower() == "archive":
            archive_date = path_parts[index + 1]

            if len(archive_date) == 8 and archive_date.isdigit():
                try:
                    effective_date = date(
                        int(archive_date[0:4]),
                        int(archive_date[4:6]),
                        int(archive_date[6:8]),
                    ).isoformat()
                except ValueError:
                    pass
            break

    return {
        "titulo_extraido": title,
        "fecha_vigencia": effective_date,
        "url": url,
    }


def extract_page_title(url: str):
    """Compatibilidad con el uso previo de esta función."""
    try:
        return extract_page_metadata(url).get("titulo_extraido")
    except requests.RequestException:
        return None


app = FastAPI(
    title="Sistema Graph RAG para análisis de ToS",
    description=(
        "Sistema web para análisis comparativo "
        "de términos de servicio SaaS"
    ),
    version="1.0.0",
    
)
app.include_router(comparison_history_router)
app.include_router(comparison_router)
app.include_router(documents_router)
app.include_router(rag_router)


@app.get("/")
def root():
    return {
        "mensaje": "Sistema Graph RAG funcionando",
        "estado": "activo",
    }


@app.get("/url/metadata")
def get_url_metadata(url: str):
    """
    Endpoint auxiliar para comprobar qué título y fecha
    se pueden extraer de una página.
    """
    try:
        metadata = extract_page_metadata(url)
        return metadata
    except requests.RequestException as exc:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=502,
            detail=f"No se pudo consultar la URL: {exc}",
        )
