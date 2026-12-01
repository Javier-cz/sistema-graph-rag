import re
import html
import pandas as pd
import streamlit as st
import requests
from datetime import datetime

def recortar_texto(texto: str, limite: int = 450) -> str:
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()
    if len(texto) <= limite:
        return texto
    return texto[:limite].rstrip() + "..."

def mostrar_pendientes_verificacion(resultado):
    pendientes = resultado.get(
        "cambios_pendientes_verificacion", []
    ) or []

    if not pendientes:
        return

    with st.expander(
        f"Hallazgos pendientes de revisión ({len(pendientes)})",
        expanded=False,
    ):
        st.info(
            "Estos hallazgos no están confirmados ni descartados. "
            "Requieren revisión de la evidencia documental."
        )

        for numero, cambio in enumerate(pendientes, start=1):
            analisis = cambio.get("analisis") or {}
            verificacion = cambio.get("verificacion") or {}

            elemento = analisis.get(
                "elemento_afectado", "No determinado"
            )

            with st.expander(f"{numero}. {elemento}"):
                st.write(
                    "**Tipo detectado:**",
                    cambio.get("tipo", "No determinado"),
                )
                st.write(
                    "**Descripción:**",
                    analisis.get("descripcion", ""),
                )
                st.write(
                    "**Motivo de revisión:**",
                    verificacion.get("motivo", ""),
                )

                if verificacion.get("evidencia_v1"):
                    st.write(
                        "**Evidencia 2023:**",
                        verificacion["evidencia_v1"],
                    )

                if verificacion.get("evidencia_v2"):
                    st.write(
                        "**Evidencia 2025:**",
                        verificacion["evidencia_v2"],
                    )

# ============================================================
# CONFIGURACIÓN
# ============================================================

st.set_page_config(
    page_title="Graph RAG | Comparador",
    page_icon="🔎",
    layout="wide",
    initial_sidebar_state="expanded",
)

API_URL = "http://127.0.0.1:8000"
TIMEOUT = 300



# ============================================================
# ESTILOS
# ============================================================

st.markdown(
    """
    <style>
    /* =============================================
       ESTILOS GENERALES
       ============================================= */

    .stApp {
        background: #ffffff;
        color: #202123;
    }

    section[data-testid="stSidebar"] {
        background: #f7f7f8;
        border-right: 1px solid #e5e7eb;
    }

    .app-title {
        font-size: 23px;
        font-weight: 700;
        margin-bottom: 3px;
        color: #202123;
    }

    .app-subtitle {
        font-size: 13px;
        color: #6b7280;
        margin-bottom: 24px;
    }

    .document-card {
        background: #ffffff;
        border: 1px solid #e5e7eb;
        border-radius: 12px;
        padding: 14px;
        margin-bottom: 10px;
    }

    div.stButton > button {
        border-radius: 9px;
        min-height: 2.5rem;
        text-align: left;
    }

    div[data-testid="stMetric"] {
        background: #ffffff;
        border: 1px solid #e5e7eb;
        padding: 12px;
        border-radius: 12px;
    }

    div[data-testid="stExpander"] {
        border: 1px solid #e5e7eb;
        border-radius: 10px;
    }

    .muted {
        color: #6b7280;
        font-size: 13px;
    }

    /* =============================================
       BARRA LATERAL
       ============================================= */

    section[data-testid="stSidebar"]
    div[data-testid="stButton"] > button {
        min-height: 36px;
        height: 36px;
        border-radius: 9px;
        padding: 0.35rem 0.55rem;
        font-size: 0.82rem;
    }


    /* =============================================
    RECIENTES
    ============================================= */

    /* Contenedor completo de cada comparación */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"] {
        background: transparent;
        border-radius: 9px;
        padding: 2px 4px;
        margin-bottom: 3px;
        transition: background 0.15s ease;
    }

    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]:hover {
        background: #e9eaed;
    }

    /* Nombre y menú dentro de una sola fila */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]
    div[data-testid="stHorizontalBlock"] {
        gap: 0 !important;
        align-items: center;
        flex-wrap: nowrap;
    }

    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]
    div[data-testid="stColumn"] {
        min-width: 0 !important;
    }

    /* Botón que abre la comparación */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]
    div[data-testid="stButton"] > button {
        width: 100%;
        height: 36px;
        min-height: 36px;
        padding: 0 7px;
        border: none !important;
        box-shadow: none !important;
        background: transparent !important;
        border-radius: 7px;
        justify-content: flex-start;
        text-align: left;
        font-size: 12px;
        color: #263244;
    }

    
    /* Cada comparación ocupa una sola fila */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"] {
        width: 100%;
        min-width: 0;
        padding: 2px 4px;
        margin-bottom: 3px;
        border-radius: 8px;
        background: transparent;
    }

    /* Eliminar separación entre columnas */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]
    div[data-testid="stHorizontalBlock"] {
        display: flex !important;
        flex-wrap: nowrap !important;
        gap: 0 !important;
        width: 100%;
        align-items: center;
    }

    /* Permitir que el nombre se reduzca */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]
    div[data-testid="stColumn"] {
        min-width: 0 !important;
        padding: 0 !important;
    }

    /* Botón del nombre */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]
    div[data-testid="stButton"] > button {
        display: flex !important;
        width: 100%;
        height: 36px !important;
        min-height: 36px !important;
        padding: 0 8px !important;
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        justify-content: flex-start !important;
        overflow: hidden !important;
    }

    /* Forzar que el texto no salte de línea */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]
    div[data-testid="stButton"] > button p {
        display: block !important;
        width: 100%;
        min-width: 0;
        max-width: 100%;
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
        word-break: normal !important;
        overflow-wrap: normal !important;
        text-align: left !important;
        margin: 0;
    }

    /* Menú sin caja separada */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]
    div[data-testid="stPopover"] > button {
        width: 30px !important;
        min-width: 30px !important;
        height: 34px !important;
        min-height: 34px !important;
        padding: 0 !important;
        border: none !important;
        box-shadow: none !important;
        background: transparent !important;
        border-radius: 7px;
    }

    /* Fondo común al pasar el cursor */
    section[data-testid="stSidebar"]
    [class*="st-key-recent_item_"]:hover {
        background: #e9eaed;
    }


    </style>
    """,
    unsafe_allow_html=True,
)

# ============================================================
# ESTADO DE LA SESIÓN
# ============================================================

DEFAULTS = {
    "view": "compare",
    "comparison_result": None,
    "comparison_pair": None,
    "recent_comparisons": [],
    "chat_messages": [],
    "selected_document": None,
    "selected_version_id": None,
    "selected_history_index": None,
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value


# ============================================================
# FUNCIONES GENERALES
# ============================================================

def clean_text(value):
    """Limpia textos y elimina la frase de relleno no deseada."""
    if not isinstance(value, str):
        return value

    phrases = [
        (
            "No se verificaron sistemáticamente las cláusulas sin cambios. "
            "Este informe resume las diferencias detectadas."
        ),
        (
            "No se verificaron sistemáticamente las cláusulas sin cambios."
        ),
    ]

    for phrase in phrases:
        value = value.replace(phrase, "")

    return value.strip()


def extract_text(item, *keys):
    """Obtiene el primer texto válido de un diccionario."""
    if isinstance(item, str):
        return clean_text(item)

    if not isinstance(item, dict):
        return ""

    for key in keys:
        value = item.get(key)

        if isinstance(value, str) and value.strip():
            return clean_text(value)

    return ""


def api_request(
    method,
    path,
    *,
    params=None,
    json_data=None,
    data=None,
    files=None,
    timeout=None,
):
    try:
        response = requests.request(
            method,
            f"{API_URL}{path}",
            params=params,
            json=json_data,
            data=data,
            files=files,
            timeout=TIMEOUT if timeout is None else timeout,
        )
    except requests.RequestException as exc:
        return None, f"No se pudo conectar con el backend: {exc}"

    if not response.ok:
        try:
            body = response.json()
            detail = body.get("detail", response.text)
        except (ValueError, AttributeError):
            detail = response.text

        return None, f"Error {response.status_code}: {detail}"

    if not response.content:
        return {}, None

    try:
        return response.json(), None
    except ValueError:
        return {}, None


# ============================================================
# HISTORIAL DE COMPARACIONES - POSTGRESQL
# ============================================================

def guardar_en_historial(
    documento_anterior,
    documento_nuevo,
    resultado,
):
    return api_request(
        "POST",
        "/comparison/history",
        json_data={
            "documento_anterior": documento_anterior,
            "documento_nuevo": documento_nuevo,
            "resultado": resultado,
        },
        timeout=60,
    )


def cargar_historial(limite=30):
    datos, error = api_request(
        "GET",
        "/comparison/history",
        params={"limite": limite},
    )

    if error:
        return [], error

    return (
        datos.get("comparaciones", [])
        if isinstance(datos, dict)
        else []
    ), None


def recuperar_comparacion(comparacion_id):
    datos, error = api_request(
        "GET",
        f"/comparison/history/{comparacion_id}",
    )

    if error:
        return None, error

    if not isinstance(datos, dict):
        return None, "Respuesta inválida del historial."

    resultado = datos.get("resultado")

    if not isinstance(resultado, dict):
        return None, "El informe guardado no es válido."

    return datos, None


# ============================================================
# ADMINISTRAR COMPARACIONES GUARDADAS
# ============================================================

def renombrar_historial(comparacion_id, titulo):
    return api_request(
        "PATCH",
        f"/comparison/history/{comparacion_id}/rename",
        json_data={
            "titulo": titulo.strip(),
        },
    )


def fijar_historial(comparacion_id, fijada):
    return api_request(
        "PATCH",
        f"/comparison/history/{comparacion_id}/pin",
        json_data={
            "fijada": fijada,
        },
    )


def eliminar_historial(comparacion_id):
    return api_request(
        "DELETE",
        f"/comparison/history/{comparacion_id}",
    )

# ============================================================
# DOCUMENTOS Y VERSIONES
# ============================================================

def document_name(payload, fallback="Documento"):
    if isinstance(payload, str):
        return payload

    if isinstance(payload, dict):
        return (
            payload.get("display_name")
            or payload.get("nombre_visible")
            or payload.get("titulo_extraido")
            or payload.get("document_name")
            or payload.get("nombre_documento")
            or payload.get("documento")
            or payload.get("filename")
            or payload.get("nombre")
            or payload.get("url")
            or fallback
        )

    return fallback


def version_id(payload):
    """
    Devuelve exclusivamente un identificador de versión conocido.
    No usa títulos ni nombres legibles como sustitutos del ID.
    """
    if not isinstance(payload, dict):
        return None

    for key in (
        "version_id",
        "id_version",
        "versionId",
        "id_version_documento",
    ):
        value = payload.get(key)

        if value is not None and str(value).strip():
            return str(value)

    return None


def get_documents():
    payload, error = api_request("GET", "/documents")

    if error:
        return [], error

    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = (
            payload.get("documents")
            or payload.get("documentos")
            or payload.get("items")
            or payload.get("results")
            or []
        )
    else:
        items = []

    documents = []
    seen = set()

    for item in items:
        if isinstance(item, str):
            item = {
                "document_name": item,
                "filename": item,
                "display_name": item,
            }

        if not isinstance(item, dict):
            continue

        internal_name = (
            item.get("document_name")
            or item.get("filename")
            or item.get("nombre_documento")
            or item.get("url")
        )

        if not internal_name:
            continue

        internal_name = str(internal_name)

        if internal_name in seen:
            continue

        seen.add(internal_name)

        visible_name = (
            item.get("display_name")
            or item.get("nombre_visible")
            or item.get("titulo_extraido")
            or item.get("document_name")
            or item.get("filename")
            or internal_name
        )

        documents.append({
            **item,
            "internal_name": internal_name,
            "display_name": str(visible_name),
        })

    return documents, None


def get_versions(name):
    payload, error = api_request(
        "GET",
        "/documents/versions",
        params={"document_name": name},
    )

    if error:
        return [], error

    if isinstance(payload, list):
        return payload, None

    if isinstance(payload, dict):
        return (
            payload.get("versions")
            or payload.get("versiones")
            or payload.get("items")
            or []
        ), None

    return [], None


def version_label(item, index):
    if isinstance(item, str):
        return item

    if isinstance(item, dict):
        title = (
            item.get("nombre_visible")
            or item.get("display_name")
            or item.get("etiqueta")
            or item.get("version_label")
            or item.get("titulo_extraido")
            or item.get("document_name")
            or f"Versión {index + 1}"
        )

        date = (
            item.get("fecha_vigencia")
            or item.get("effective_date")
            or item.get("fecha")
        )

        if date and str(date) not in str(title):
            return f"{title} · {date}"

        return str(title)

    return f"Versión {index + 1}"


# ============================================================
# PROCESAMIENTO DE PDF Y URL
# ============================================================

def process_pdf(uploaded_file):
    payload, error = api_request(
        "POST",
        "/documents/pdf",
        files={
            "file": (
                uploaded_file.name,
                uploaded_file.getvalue(),
                "application/pdf",
            )
        },
    )

    if error:
        return None, error

    if not isinstance(payload, dict):
        return None, "El backend no devolvió los metadatos del PDF."

    vid = version_id(payload)

    if not vid:
        return None, (
            f"El backend procesó '{uploaded_file.name}', "
            "pero no devolvió un version_id válido."
        )

    original_name = (
        payload.get("filename")
        or uploaded_file.name
    )

    visible_name = document_name(payload, original_name)

    return {
        "name": visible_name,
        "filename": original_name,
        "document_name": (
            payload.get("document_name")
            or original_name
        ),
        "version_id": vid,
        "source_type": "PDF",
    }, None



def process_url(url):
    cleaned_url = url.strip()

    payload, error = api_request(
        "POST",
        "/documents/url",
        data={"url": cleaned_url},
    )

    if error:
        return None, error

    if not isinstance(payload, dict):
        return None, "El backend no devolvió los metadatos de la URL."

    vid = version_id(payload)

    lookup_name = (
        payload.get("document_name")
        or payload.get("filename")
        or payload.get("url")
        or cleaned_url
    )

    # Si el endpoint no devuelve el ID, intentar recuperarlo
    # consultando las versiones del documento.
    if not vid:
        versions, versions_error = get_versions(lookup_name)

        if versions_error:
            return None, versions_error

        for item in reversed(versions):
            candidate = version_id(item)

            if candidate:
                vid = candidate
                break

    if not vid:
        return None, (
            "El backend procesó la URL, pero no devolvió un "
            "identificador de versión válido."
        )

    # Priorizar el título extraído de la página, no la URL.
    
    # Obtener el título del documento.
    name = (
        payload.get("titulo_extraido")
        or payload.get("title")
        or payload.get("page_title")
        or payload.get("document_title")
        or payload.get("nombre_visible")
        or payload.get("display_name")
        or payload.get("document_name")
        or payload.get("nombre_documento")
        or payload.get("filename")
    )

    # Obtener la fecha de vigencia de los metadatos.
    effective_date = (
        payload.get("fecha_vigencia")
        or payload.get("effective_date")
        or payload.get("fecha_efectiva")
        or payload.get("fecha_publicacion")
        or payload.get("publication_date")
    )

    # Si no hay título, usar un nombre basado en la URL.
    if not name or str(name).strip() == cleaned_url:
        from urllib.parse import urlparse

        parsed = urlparse(cleaned_url)
        path = parsed.path.rstrip("/")

        name = (
            f"{parsed.netloc}{path}"
            if path
            else parsed.netloc or cleaned_url
        )

    name = str(name).strip()

    # Convertir fechas ISO (YYYY-MM-DD) a formato legible.
    if effective_date:
        effective_date = str(effective_date).strip()

        try:
            from datetime import date, datetime

            date_value = datetime.fromisoformat(
                effective_date.replace("Z", "+00:00")
            ).date()

            effective_date = date_value.strftime("%d/%m/%Y")
        except (ValueError, TypeError):
            try:
                date_value = date.fromisoformat(effective_date[:10])
                effective_date = date_value.strftime("%d/%m/%Y")
            except (ValueError, TypeError):
                pass

        # Evitar añadir la fecha dos veces.
        if effective_date not in name:
            name = f"{name} ({effective_date})"

    return {
        "name": name,
        "document_name": lookup_name,
        "version_id": vid,
        "source_type": "URL",
        "url": cleaned_url,
        "fecha_vigencia": effective_date,
    }, None




# ============================================================
# CONCLUSIÓN BASADA EN LOS CAMBIOS DEL INFORME
# ============================================================

def build_conclusion(summary):
    """
    Prioriza cambios concretos e impactos del informe.
    No sustituye una conclusión específica por texto genérico.
    """
    if not isinstance(summary, dict):
        return (
            "No se recibió un resumen ejecutivo estructurado. "
            "Revisa los cambios detectados y sus evidencias para "
            "determinar qué disposiciones fueron modificadas."
        )

    principal = summary.get("cambios_principales") or []
    others = summary.get("otros_cambios") or []
    implications = summary.get("implicaciones_usuario") or []

    changes = []

    def add_changes(items, limit):
        for item in items[:limit]:
            element = extract_text(
                item,
                "elemento",
                "elemento_afectado",
                "titulo",
                "tema",
            )
            description = extract_text(
                item,
                "descripcion",
                "cambio",
                "resumen",
            )
            impact = extract_text(
                item,
                "impacto",
                "implicacion",
            )

            if not element and not description:
                continue

            combined = f"{element} {description}".strip().lower()

            duplicate = any(
                combined
                and combined
                == f'{change["elemento"]} {change["descripcion"]}'
                .strip()
                .lower()
                for change in changes
            )

            if not duplicate:
                changes.append({
                    "elemento": element,
                    "descripcion": description,
                    "impacto": impact,
                })

    add_changes(principal, 5)
    add_changes(others, 3)

    original = clean_text(summary.get("conclusion") or "")
    original_lower = original.lower()

    generic_phrases = (
        "la comparación detectó modificaciones entre las versiones analizadas",
        "los cambios presentados resumen las diferencias más relevantes identificadas",
        "se recomienda consultar las cláusulas originales para valorar el alcance de cada modificación",
        "la comparación identificó modificaciones entre las dos versiones",
        "los cambios identificados resumen las diferencias",
    )

    is_generic = (
        not original
        or len(original) < 100
        or (
            any(phrase in original_lower for phrase in generic_phrases)
            and not any(
                phrase not in original_lower
                and phrase in original_lower
                for phrase in generic_phrases
            )
        )
    )

    # Si hay cambios estructurados, construir una conclusión específica
    # incluso cuando la conclusión original parezca genérica.
    if changes:
        paragraphs = []

        for change in changes[:4]:
            element = change["elemento"]
            description = change["descripcion"]
            impact = change["impacto"]

            if description:
                sentence = description.rstrip(" .;")
            else:
                sentence = element.rstrip(" .;")

            if not sentence:
                continue

            if impact and impact.casefold() not in sentence.casefold():
                sentence += ". Impacto señalado en el informe: " + impact.rstrip(" .")

            paragraphs.append(sentence)

        if paragraphs:
            topics = [
                change["elemento"]
                for change in changes[:4]
                if change["elemento"]
            ]

            topics_text = ", ".join(topics)

            conclusion = (
                "La comparación identifica cambios concretos en "
                f"{topics_text}. "
                + " ".join(paragraphs)
                + " En conjunto, estas modificaciones pueden afectar "
                "las reglas de uso, las obligaciones de los usuarios "
                "y el alcance de las responsabilidades contractuales, "
                "según las cláusulas modificadas. Se recomienda contrastar "
                "estos puntos con el texto original de ambas versiones "
                "antes de extraer conclusiones jurídicas definitivas."
            )

            return clean_text(conclusion)

    # Si no hay cambios estructurados, usar implicaciones disponibles.
    implication_texts = []

    for item in implications[:3]:
        text = extract_text(
            item,
            "descripcion",
            "impacto",
            "texto",
            "implicacion",
        )

        if not text and isinstance(item, str):
            text = clean_text(item)

        if text:
            implication_texts.append(text)

    if implication_texts:
        return clean_text(
            "El informe señala las siguientes posibles implicaciones "
            "para el usuario: "
            + " ".join(implication_texts)
            + " Es necesario revisar las cláusulas y evidencias originales "
            "para confirmar el alcance de estos efectos."
        )

    # Si la conclusión original sí aporta información, conservarla.
    if original and not is_generic:
        return original

    return (
        "El informe detecta diferencias entre las versiones, pero no "
        "incluye suficiente detalle estructurado para determinar sus "
        "efectos concretos. Revisa cada cambio y la evidencia asociada "
        "antes de establecer cómo afecta a las obligaciones o los "
        "derechos de las partes."
    )


def mostrar_tabla_disposiciones(result):
    """
    Presenta los hallazgos de la comparación en tablas HTML.

    Compatible con PDF y URL, sin reglas específicas
    de una empresa, documento o tipo de cláusula.

    No convierte hallazgos pendientes en confirmados.
    """

    import html

    if not isinstance(result, dict):
        return

    grupos = [
        (
            "Cambios confirmados",
            "cambios",
            "CONFIRMADO",
        ),
        (
            "Pendientes de revisión",
            "cambios_pendientes_verificacion",
            "PENDIENTE_REVISION",
        ),
        (
            "Cambios descartados",
            "cambios_descartados",
            "DESCARTADO",
        ),
        (
            "Cambios editoriales",
            "cambios_editoriales",
            "EDITORIAL",
        ),
    ]

    def escapar(valor):
        if valor is None:
            return ""
        return html.escape(
            str(valor),
            quote=True,
        )

    def obtener_texto(cambio, clave_fragmento, clave_texto):
        return (
            cambio.get(clave_fragmento)
            or cambio.get(clave_texto)
            or ""
        )

    
    def renderizar_grupo(titulo, clave, estado_default):
        """
        Renderiza exclusivamente cambios confirmados.

        Columnas:
            1. Elemento afectado y categoría jurídica
            2. Impacto
            3. Versión anterior
            4. Versión nueva

        Conserva todos los cambios, sin límite de filas.
        """

        import html

        # En este backend, los cambios confirmados finales
        # están almacenados en la clave "cambios".
        cambios = result.get("cambios") or []

        if not isinstance(cambios, list):
            cambios = []

        cambios_confirmados = []

        for cambio in cambios:

            if not isinstance(cambio, dict):
                continue

            verificacion = cambio.get("verificacion") or {}

            if not isinstance(verificacion, dict):
                continue

            estado = str(
                verificacion.get("estado") or ""
            ).strip().upper()

            if estado != "CONFIRMADO":
                continue

            if str(
                cambio.get("clasificacion") or ""
            ).upper() == "EDITORIAL":
                continue

            cambios_confirmados.append(cambio)

        def escapar_html(valor):
            return html.escape(
                str(valor if valor is not None else ""),
                quote=True,
            )

        def mostrar_texto(valor):
            texto = str(valor or "").strip()

            if not texto:
                return "<span class='sin-texto'>—</span>"

            texto_escapado = escapar_html(texto)

            # Mantener todo el texto original, pero permitir
            # desplegarlo cuando sea demasiado extenso.
            if len(texto) > 260:
                vista_previa = escapar_html(
                    texto[:220].rstrip() + "…"
                )

                return f"""
                    <details class="detalle-version">
                        <summary>{vista_previa}
                            <span class="ver-mas">
                                Ver texto completo
                            </span>
                        </summary>
                        <div class="texto-completo">
                            {texto_escapado}
                        </div>
                    </details>
                """

            return f"""
                <div class="texto-version">
                    {texto_escapado}
                </div>
            """

        filas = []

        for cambio in cambios_confirmados:

            analisis = cambio.get("analisis") or {}

            if not isinstance(analisis, dict):
                analisis = {}

            elemento = (
                analisis.get("elemento_afectado")
                or cambio.get("elemento_afectado")
                or "No determinado"
            )

            impacto = (
                analisis.get("impacto")
                or cambio.get("impacto")
                or "No determinado"
            )

            categoria = (
                cambio.get("tipo_disposicion")
                or "Por clasificar"
            )

            texto_v1 = obtener_texto(
                cambio,
                "fragmento_version1",
                "texto_version1",
            )

            texto_v2 = obtener_texto(
                cambio,
                "fragmento_version2",
                "texto_version2",
            )

            # Cada fila contiene exclusivamente
            # las cuatro columnas solicitadas.
            fila = f"""
            <tr>
                <td>
                    <div class="elemento-afectado">
                        {escapar_html(elemento)}
                    </div>
                    <span class="categoria-juridica">
                        {escapar_html(categoria)}
                    </span>
                </td>

                <td class="celda-impacto">
                    {escapar_html(impacto)}
                </td>

                <td>
                    {mostrar_texto(texto_v1)}
                </td>

                <td>
                    {mostrar_texto(texto_v2)}
                </td>
            </tr>
            """

            filas.append(fila)

        st.markdown(
            f"### Cambios confirmados ({len(filas)})"
        )

        if not filas:
            st.info(
                "No existen cambios de contenido "
                "confirmados para mostrar."
            )
            return

        contenido = f"""
        <style>

        .tabla-documental {{
            width: 100%;
            overflow-x: auto;
            margin: 12px 0 22px 0;
            border: 1px solid #d9dee7;
            border-radius: 10px;
        }}

        .tabla-documental table {{
            width: 100%;
            min-width: 850px;
            border-collapse: collapse;
            table-layout: fixed;
            font-family: inherit;
            font-size: 13px;
        }}

        .tabla-documental th {{
            background: #eef2f7;
            color: #1f2937;
            text-align: left;
            padding: 13px;
            font-weight: 650;
            border-bottom: 1px solid #d9dee7;
        }}

        .tabla-documental td {{
            padding: 13px;
            color: #243041;
            line-height: 1.55;
            vertical-align: top;
            border-bottom: 1px solid #e5e7eb;
            overflow-wrap: anywhere;
            word-break: normal;
            white-space: normal;
        }}

        .tabla-documental th:nth-child(1),
        .tabla-documental td:nth-child(1) {{
            width: 20%;
        }}

        .tabla-documental th:nth-child(2),
        .tabla-documental td:nth-child(2) {{
            width: 24%;
        }}

        .tabla-documental th:nth-child(3),
        .tabla-documental td:nth-child(3) {{
            width: 28%;
        }}

        .tabla-documental th:nth-child(4),
        .tabla-documental td:nth-child(4) {{
            width: 28%;
        }}

        .tabla-documental tbody tr:nth-child(even) {{
            background: #f8fafc;
        }}

        .tabla-documental tbody tr:hover {{
            background: #f1f5f9;
        }}

        .elemento-afectado {{
            font-weight: 650;
            color: #172b4d;
            margin-bottom: 9px;
        }}

        .categoria-juridica {{
            display: inline-block;
            background: #e8edf6;
            color: #253958;
            border: 1px solid #cad5e8;
            padding: 4px 9px;
            border-radius: 6px;
            font-size: 11px;
            font-weight: 600;
            line-height: 1.4;
        }}

        .celda-impacto {{
            font-weight: 400;
        }}

        .texto-version,
        .texto-completo {{
            white-space: pre-wrap;
            overflow-wrap: anywhere;
        }}

        .detalle-version summary {{
            cursor: pointer;
            color: #334155;
            line-height: 1.55;
        }}

        .detalle-version summary::marker {{
            color: #64748b;
        }}

        .ver-mas {{
            display: block;
            color: #2563eb;
            font-size: 12px;
            font-weight: 600;
            margin-top: 6px;
        }}

        .texto-completo {{
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 6px;
            padding: 10px;
            margin-top: 10px;
            max-height: 350px;
            overflow-y: auto;
        }}

        .sin-texto {{
            color: #94a3b8;
        }}

        </style>

        <div class="tabla-documental">
            <table>
                <thead>
                    <tr>
                        <th>Elemento afectado</th>
                        <th>Impacto</th>
                        <th>Versión anterior</th>
                        <th>Versión nueva</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(filas)}
                </tbody>
            </table>
        </div>
        """

        st.html(contenido)

    
    st.markdown("### Detalle de hallazgos documentales")

    renderizar_grupo(
        titulo="Cambios confirmados",
        clave="cambios",
        estado_default="CONFIRMADO",
    )

def resolver_categoria_disposicion(cambio):
    """
    Recupera la clasificación del backend.

    Si no existe, intenta completar categorías generales
    mediante reglas conservadoras de presentación.

    No modifica el estado de verificación ni confirma
    cambios jurídicos.
    """

    import re
    import unicodedata

    if not isinstance(cambio, dict):
        return "Por clasificar"

    analisis = cambio.get("analisis") or {}

    if not isinstance(analisis, dict):
        analisis = {}

    def normalizar(valor):
        texto = unicodedata.normalize(
            "NFKD",
            str(valor or "").casefold(),
        )

        texto = "".join(
            caracter
            for caracter in texto
            if not unicodedata.combining(caracter)
        )

        return re.sub(r"\s+", " ", texto).strip()

    categoria = (
        cambio.get("tipo_disposicion")
        or analisis.get("tipo_disposicion")
        or ""
    )

    categoria = str(categoria).strip()

    # Conservar las clasificaciones que ya determina
    # correctamente el backend.
    if normalizar(categoria) not in {
        "",
        "otro",
        "otros",
        "por clasificar",
        "no determinado",
        "no determinada",
    }:
        return categoria

    elemento = normalizar(
        analisis.get("elemento_afectado")
        or cambio.get("elemento_afectado")
    )

    descripcion = normalizar(
        analisis.get("descripcion")
    )

    impacto = normalizar(
        analisis.get("impacto")
    )

    interpretacion = (
        f"{elemento} {descripcion} {impacto}"
    )

    texto_anterior = str(
        cambio.get("fragmento_version1")
        or cambio.get("texto_version1")
        or ""
    ).strip()

    texto_nuevo = str(
        cambio.get("fragmento_version2")
        or cambio.get("texto_version2")
        or ""
    ).strip()

    # Encabezados aislados.
    encabezado = texto_nuevo or texto_anterior

    if (
        not texto_anterior or not texto_nuevo
    ) and re.fullmatch(
        r"\d+(?:\.\d+)*[.)]?\s+.{2,100}",
        encabezado,
    ):
        return "Estructura documental"

    # Cambios en referencias documentales.
    referencias = (
        "referencia a la documentacion",
        "referencia documental",
        "documentacion especifica",
        "fuente o documento",
        "documento donde se especific",
        "referencia especifica",
    )

    if any(
        expresion in interpretacion
        for expresion in referencias
    ):
        return "Referencia documental"

    # Cambios en el alcance de una disposición.
    alcance = (
        "ambito de aplicacion",
        "alcance de la clausula",
        "amplia el alcance",
        "amplia el ambito",
        "ya no se limita",
        "escenarios en los que",
    )

    if any(
        expresion in interpretacion
        for expresion in alcance
    ):
        return "Alcance de aplicación"

    # Cambios exclusivamente relacionados con la
    # denominación de un producto, servicio o concepto.
    denominacion = (
        "nombre del servicio",
        "nombre del producto",
        "denominacion",
        "renombramiento",
        "se renombra",
        "se especifica el nombre",
        "cambio de nombre",
    )

    if any(
        expresion in interpretacion
        for expresion in denominacion
    ):
        return "Denominación"

    # No asignar obligaciones, derechos o prohibiciones
    # por simples palabras sueltas del texto.
    return "Por clasificar"

# ============================================================
# MOSTRAR COMPARACIÓN
# ============================================================


def show_comparison(result):
    """
    Informe de comparación documental.

    - Una sola tabla de cambios confirmados.
    - Cuatro columnas.
    - Sin límite de diez registros en la tabla.
    - Mantiene el resumen ejecutivo y la conclusión.
    """

    import pandas as pd

    if not isinstance(result, dict):
        st.error("El backend no devolvió una comparación válida.")
        return

    def limpiar(valor):
        if valor is None:
            return ""
        return re.sub(r"\s+", " ", str(valor)).strip()

    def lista(valor):
        return valor if isinstance(valor, list) else []

    # ========================================================
    # IDENTIFICACIÓN DE VERSIONES
    # ========================================================

    par = st.session_state.get("comparison_pair") or {}

    nombre_anterior = (
        par.get("anterior")
        or result.get("nombre_version_1")
        or result.get("version_1_nombre")
        or result.get("version_1")
        or "Versión anterior"
    )

    nombre_nuevo = (
        par.get("nueva")
        or result.get("nombre_version_2")
        or result.get("version_2_nombre")
        or result.get("version_2")
        or "Versión nueva"
    )

    izquierda, derecha = st.columns(2)

    with izquierda:
        st.markdown("#### Versión anterior")
        st.write(nombre_anterior)

    with derecha:
        st.markdown("#### Versión nueva")
        st.write(nombre_nuevo)

    # ========================================================
    # SOLO HALLAZGOS CONFIRMADOS
    # ========================================================

    cambios = []

    for cambio in lista(result.get("cambios")):

        if not isinstance(cambio, dict):
            continue

        verificacion = cambio.get("verificacion") or {}

        if not isinstance(verificacion, dict):
            continue

        estado = limpiar(
            verificacion.get("estado")
        ).upper()

        if estado != "CONFIRMADO":
            continue

        # El backend ya separa los cambios editoriales.
        # Este control evita publicar los marcados como
        # editoriales en resultados antiguos o mixtos.
        clasificacion = limpiar(
            cambio.get("clasificacion")
        ).upper()

        if clasificacion == "EDITORIAL":
            continue

        cambios.append(cambio)

    total = len(cambios)

    # ========================================================
    # RESUMEN EJECUTIVO
    # ========================================================

    resumen = (
        result.get("resumen_ejecutivo")
        or result.get("resumen")
        or {}
    )

    if not isinstance(resumen, dict):
        resumen = {}

    st.markdown("### Resumen ejecutivo")

    # El total procede de los registros confirmados
    # realmente incluidos en este informe.
    introduccion = str(
        resumen.get("resumen") or ""
    ).strip()

    if introduccion:
        st.write(introduccion)
    else:
        st.write(
            f"Se presentan {total} cambios de contenido "
            "confirmados."
        )

    # ========================================================
    # CAMBIOS PRINCIPALES Y OTROS CAMBIOS
    # ========================================================

    def mostrar_temas(titulo, temas):

        temas = lista(temas)

        if not temas:
            return

        st.markdown(f"#### {titulo}")

        for indice, tema in enumerate(temas, 1):

            if isinstance(tema, str):
                if limpiar(tema):
                    st.markdown(
                        f"**{indice}.** {limpiar(tema)}"
                    )
                continue

            if not isinstance(tema, dict):
                continue

            elemento = limpiar(
                tema.get("elemento")
                or tema.get("elemento_afectado")
                or f"Cambio {indice}"
            )

            descripcion = limpiar(
                tema.get("descripcion")
            )

            impacto = limpiar(
                tema.get("impacto")
            )

            st.markdown(
                f"**{indice}. {elemento}**"
            )

            if descripcion:
                st.write(descripcion)

            if impacto and impacto.casefold() != "no determinado":
                st.markdown(
                    f"**Impacto:** {impacto}"
                )

    mostrar_temas(
        "Cambios principales",
        resumen.get("cambios_principales"),
    )

    mostrar_temas(
        "Otros cambios importantes",
        resumen.get("otros_cambios"),
    )

    # ========================================================
    # IMPLICACIONES
    # ========================================================

    implicaciones = lista(
        resumen.get("implicaciones_usuario")
    )

    if implicaciones:

        st.markdown("#### ¿Qué significa para el usuario?")

        for implicacion in implicaciones:

            if isinstance(implicacion, dict):
                texto = limpiar(
                    implicacion.get("impacto")
                    or implicacion.get("descripcion")
                    or implicacion.get("texto")
                )
            else:
                texto = limpiar(implicacion)

            if texto:
                st.markdown(f"- {texto}")

    # ========================================================
    # TABLA ÚNICA: TODOS LOS CAMBIOS CONFIRMADOS
    # ========================================================

    st.markdown(
        f"### Cambios confirmados ({total})"
    )

    
    # ========================================================
    # TABLA HTML CON ETIQUETAS JURÍDICAS
    # ========================================================

    colores = {
        "Obligación": ("#dbeafe", "#1d4ed8"),
        "Prohibición": ("#fee2e2", "#b91c1c"),
        "Derecho": ("#dcfce7", "#166534"),
        "Limitación de responsabilidad": ("#ffedd5", "#9a3412"),
        "Definición": ("#f3e8ff", "#7e22ce"),
        "Uso / Licencia": ("#e0f2fe", "#075985"),
        "Advertencia / Riesgos": ("#fef3c7", "#92400e"),
        "Mixta": ("#e5e7eb", "#374151"),
        "Por clasificar": ("#f3f4f6", "#4b5563"),
        "Alcance de aplicación": ("#dbeafe", "#1d4ed8"),
        "Referencia documental": ("#fef3c7", "#92400e"),
        "Denominación": ("#e0e7ff", "#4338ca"),
        "Estructura documental": ("#f3f4f6", "#4b5563"),
    }

    def texto_desplegable(valor):
        texto = str(valor or "").strip()

        if not texto:
            return "—"

        vista = html.escape(texto[:160])
        completo = html.escape(texto)

        if len(texto) <= 160:
            return (
                f'<div class="texto-version">'
                f'{completo}</div>'
            )

        return (
            '<details class="detalle-version">'
            f'<summary>{vista}...</summary>'
            f'<div class="texto-completo">{completo}</div>'
            '</details>'
        )

    filas_html = []

    for cambio in cambios:

        analisis = cambio.get("analisis") or {}

        if not isinstance(analisis, dict):
            analisis = {}

        elemento = limpiar(
            analisis.get("elemento_afectado")
            or cambio.get("elemento_afectado")
            or "No determinado"
        )

        impacto = limpiar(
            analisis.get("impacto")
            or cambio.get("impacto")
            or "No determinado"
        )

        categoria = resolver_categoria_disposicion(cambio)

        # Conservar el texto íntegro de las versiones.
        anterior = (
            cambio.get("fragmento_version1")
            or cambio.get("texto_version1")
            or ""
        )

        nueva = (
            cambio.get("fragmento_version2")
            or cambio.get("texto_version2")
            or ""
        )

        fondo, color = colores.get(
            categoria,
            ("#f3f4f6", "#4b5563"),
        )

        etiqueta = (
            '<span class="etiqueta-juridica" '
            f'style="background:{fondo};color:{color};">'
            f'{html.escape(categoria)}'
            '</span>'
        )

        filas_html.append(
            '<tr>'
            '<td>'
            f'<div class="nombre-elemento">'
            f'{html.escape(elemento)}</div>'
            f'<div>{etiqueta}</div>'
            '</td>'
            f'<td>{html.escape(impacto)}</td>'
            f'<td>{texto_desplegable(anterior)}</td>'
            f'<td>{texto_desplegable(nueva)}</td>'
            '</tr>'
        )

    if filas_html:

        estilos_tabla = """
        <style>
        .contenedor-tabla {
            width: 100%;
            overflow-x: auto;
        }

        .tabla-juridica {
            width: 100%;
            min-width: 900px;
            border-collapse: collapse;
            table-layout: fixed;
            font-size: 13px;
            line-height: 1.55;
        }

        .tabla-juridica th,
        .tabla-juridica td {
            border: 1px solid #e5e7eb;
            padding: 12px;
            text-align: left;
            vertical-align: top;
            overflow-wrap: anywhere;
        }

        .tabla-juridica th {
            background: #f8fafc;
            color: #334155;
            font-weight: 600;
        }

        .tabla-juridica th:nth-child(1) { width: 24%; }
        .tabla-juridica th:nth-child(2) { width: 28%; }
        .tabla-juridica th:nth-child(3) { width: 24%; }
        .tabla-juridica th:nth-child(4) { width: 24%; }

        .nombre-elemento {
            font-weight: 600;
            margin-bottom: 7px;
        }

        .etiqueta-juridica {
            display: inline-block;
            padding: 3px 9px;
            border-radius: 999px;
            font-size: 11px;
            font-weight: 600;
            white-space: normal;
        }

        .detalle-version summary {
            cursor: pointer;
            color: #334155;
        }

        .texto-version,
        .texto-completo {
            white-space: pre-wrap;
            overflow-wrap: anywhere;
        }

        .texto-completo {
            margin-top: 10px;
            padding-top: 8px;
            border-top: 1px solid #e5e7eb;
        }

        .tabla-juridica tr:nth-child(even) {
            background: #fafafa;
        }
        </style>
        """

        tabla_html = (
            estilos_tabla
            + '<div class="contenedor-tabla">'
            + '<table class="tabla-juridica">'
            + '<thead><tr>'
            + '<th>Elemento afectado</th>'
            + '<th>Impacto</th>'
            + '<th>Versión anterior</th>'
            + '<th>Versión nueva</th>'
            + '</tr></thead><tbody>'
            + "".join(filas_html)
            + '</tbody></table></div>'
        )

        st.html(tabla_html)

        st.caption(
            "Las etiquetas indican el tipo de disposición. "
            "Haz clic sobre un fragmento largo para consultar "
            "su texto completo."
        )

    else:
        st.info(
            "No hay cambios de contenido confirmados "
            "para mostrar."
        )


        # ========================================================
    # CONCLUSIÓN
    # ========================================================

    conclusion = limpiar(
        resumen.get("conclusion")
    )

    if conclusion:
        st.markdown("### Conclusión")
        st.write(conclusion)
    else:
        st.caption(
            "No hay información suficiente para elaborar "
            "una conclusión basada en cambios confirmados."
        )


def mostrar_tabla_confirmados(cambios):
    """Muestra cuatro columnas con categoría dentro de la primera."""

    if not cambios:
        st.info("No hay cambios confirmados.")
        return

    estilos = {
        "Obligación": ("#dbeafe", "#1d4ed8"),
        "Prohibición": ("#fee2e2", "#b91c1c"),
        "Derecho": ("#dcfce7", "#166534"),
        "Definición": ("#f3e8ff", "#7e22ce"),
        "Limitación de responsabilidad": ("#ffedd5", "#9a3412"),
        "Advertencia / Riesgos": ("#fef3c7", "#92400e"),
        "Uso / Licencia": ("#e0f2fe", "#075985"),
        "Mixta": ("#e5e7eb", "#374151"),
        "Por clasificar": ("#f3f4f6", "#4b5563"),
    }

    filas = []

    for cambio in cambios:
        if not isinstance(cambio, dict):
            continue

        analisis = cambio.get("analisis") or {}
        if not isinstance(analisis, dict):
            analisis = {}

        elemento = str(
            analisis.get("elemento_afectado")
            or cambio.get("elemento_afectado")
            or "Cambio documental"
        )

        impacto = str(
            analisis.get("impacto")
            or cambio.get("impacto")
            or "No determinado"
        )

        categoria = str(
            cambio.get("tipo_disposicion")
            or analisis.get("tipo_disposicion")
            or "Por clasificar"
        ).strip()

        anterior = str(
            cambio.get("texto_version1")
            or cambio.get("fragmento_version1")
            or ""
        )

        nueva = str(
            cambio.get("texto_version2")
            or cambio.get("fragmento_version2")
            or ""
        )

        fondo, color = estilos.get(
            categoria,
            ("#f3f4f6", "#4b5563"),
        )

        etiqueta = (
            f'<span class="tipo-etiqueta" '
            f'style="background:{fondo};color:{color};">'
            f'{html.escape(categoria)}</span>'
        )

        def texto_expandible(texto):
            if not texto.strip():
                return "—"

            vista = html.escape(texto[:180])
            completo = html.escape(texto)

            if len(texto) <= 180:
                return vista

            return (
                f'<details><summary>{vista}...</summary>'
                f'<div class="texto-completo">{completo}</div>'
                f'</details>'
            )

        filas.append(
            "<tr>"
            "<td>"
            f'<strong>{html.escape(elemento)}</strong>'
            f"<div>{etiqueta}</div>"
            "</td>"
            f"<td>{html.escape(impacto)}</td>"
            f"<td>{texto_expandible(anterior)}</td>"
            f"<td>{texto_expandible(nueva)}</td>"
            "</tr>"
        )

    tabla = """
    <style>
    .tabla-confirmados {
        width: 100%;
        border-collapse: collapse;
        table-layout: fixed;
        font-size: 13px;
    }

    .tabla-confirmados th,
    .tabla-confirmados td {
        border: 1px solid #e5e7eb;
        padding: 12px;
        text-align: left;
        vertical-align: top;
        overflow-wrap: anywhere;
    }

    .tabla-confirmados th {
        background: #f8fafc;
        color: #334155;
    }

    .tabla-confirmados th:nth-child(1) { width: 24%; }
    .tabla-confirmados th:nth-child(2) { width: 28%; }
    .tabla-confirmados th:nth-child(3) { width: 24%; }
    .tabla-confirmados th:nth-child(4) { width: 24%; }

    .tipo-etiqueta {
        display: inline-block;
        margin-top: 8px;
        padding: 4px 9px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 600;
    }

    .texto-completo {
        margin-top: 10px;
        white-space: pre-wrap;
        line-height: 1.5;
    }

    .tabla-confirmados summary {
        cursor: pointer;
    }
    </style>

    <table class="tabla-confirmados">
        <thead>
            <tr>
                <th>Elemento afectado</th>
                <th>Impacto</th>
                <th>Versión anterior</th>
                <th>Versión nueva</th>
            </tr>
        </thead>
        <tbody>
    """

    tabla += "".join(filas)
    tabla += "</tbody></table>"

    st.markdown(tabla, unsafe_allow_html=True)


# ============================================================
# FUENTES Y GRAFO
# ============================================================

def show_sources(sources):
    # Visualizacion desactivada.
    return



def show_graph(graph):
    # Visualizacion desactivada.
    return



# ============================================================
# CARGAR DOCUMENTOS
# ============================================================

documents, documents_error = get_documents()


# ============================================================
# VENTANA PARA RENOMBRAR
# ============================================================

@st.dialog("Renombrar comparación", width="small")
def ventana_renombrar(comparacion_id, titulo_actual):

    st.caption(
        "Escribe el nombre con el que deseas "
        "identificar esta comparación."
    )

    with st.form(
        key=f"dialog_rename_{comparacion_id}"
    ):
        nuevo_titulo = st.text_input(
            "Nombre de la comparación",
            value=titulo_actual,
            max_chars=120,
        )

        guardar = st.form_submit_button(
            "Guardar cambios",
            type="primary",
            use_container_width=True,
        )

    if guardar:

        if not nuevo_titulo.strip():
            st.error("El nombre no puede estar vacío.")
            return

        resultado, error = renombrar_historial(
            comparacion_id,
            nuevo_titulo.strip(),
        )

        if error:
            st.error(error)
            return

        # Actualizar el nombre si el informe está abierto.
        item = st.session_state.comparison_pair or {}

        if str(item.get("id")) == str(comparacion_id):
            item["titulo"] = nuevo_titulo.strip()
            st.session_state.comparison_pair = item

        st.rerun()


# ============================================================
# VENTANA PARA CONFIRMAR ELIMINACIÓN
# ============================================================

@st.dialog("Eliminar comparación", width="small")
def ventana_eliminar(comparacion_id, titulo):

    st.warning(
        "¿Estás seguro de que deseas eliminar "
        "esta comparación del historial?"
    )

    st.write(f"**{titulo}**")

    col_cancelar, col_eliminar = st.columns(2)

    with col_cancelar:

        if st.button(
            "Cancelar",
            key=f"cancel_delete_{comparacion_id}",
            use_container_width=True,
        ):
            st.rerun()

    with col_eliminar:

        if st.button(
            "Eliminar",
            key=f"confirm_delete_{comparacion_id}",
            type="primary",
            use_container_width=True,
        ):

            resultado, error = eliminar_historial(
                comparacion_id
            )

            if error:
                st.error(error)
                return

            item = st.session_state.comparison_pair or {}

            if str(item.get("id")) == str(comparacion_id):
                st.session_state.comparison_result = None
                st.session_state.comparison_pair = None

                if st.session_state.view == "history_item":
                    st.session_state.view = "history"

            st.rerun()


# ============================================================
# BARRA LATERAL - POSTGRESQL
# ============================================================

with st.sidebar:

    st.markdown(
        '<div class="app-title">🔎 Graph RAG</div>'
        '<div class="app-subtitle">Comparador de documentos</div>',
        unsafe_allow_html=True,
    )

    # ========================================================
    # NAVEGACIÓN
    # ========================================================

    if st.button(
        "＋ Nueva comparación",
        use_container_width=True,
        type="primary",
    ):
        st.session_state.view = "compare"
        st.session_state.comparison_result = None
        st.session_state.comparison_pair = None
        st.session_state.selected_history_index = None
        st.rerun()

    if st.button(
        "📚 Consultar documentos",
        use_container_width=True,
    ):
        st.session_state.view = "documents"
        st.rerun()

    st.divider()
    st.markdown("**Recientes**")

    # ========================================================
    # HISTORIAL PERSISTENTE
    # ========================================================

    recientes, error_recientes = cargar_historial(limite=30)

    if error_recientes:

        st.caption(
            "No se pudo cargar el historial de PostgreSQL."
        )

    elif not recientes:

        st.caption(
            "Las comparaciones aparecerán aquí."
        )

    
    else:

        for item in recientes:

            comparacion_id = item.get("id")

            if not comparacion_id:
                continue

            anterior = item.get(
                "documento_anterior",
                "Documento anterior",
            )

            nueva = item.get(
                "documento_nuevo",
                "Documento nuevo",
            )

            titulo = (
                item.get("titulo_personalizado")
                or f"{anterior} ↔ {nueva}"
            )

            fijada = bool(item.get("fijada", False))
            fecha = item.get("fecha_comparacion", "")

            icono = "📌" if fijada else ""

            # =========================================
            # CONTENEDOR INTEGRADO DE CADA COMPARACIÓN
            # =========================================

            with st.container(
                key=f"recent_item_{comparacion_id}"
            ):

                col_nombre, col_menu = st.columns(
                    [0.85, 0.15],
                    gap=None,
                    vertical_alignment="center",
                )

                # =====================================
                # NOMBRE DE LA COMPARACIÓN
                # =====================================

                with col_nombre:
                    # Crear el nombre corto antes de mostrar el botón
                    titulo_visible = str(titulo)

                    if len(titulo_visible) > 38:
                        titulo_visible = titulo_visible[:37] + "…"
                    if st.button(
                        f"{icono + ' ' if fijada else ''}{titulo_visible}",
                        key=f"abrir_reciente_{comparacion_id}",
                        use_container_width=True,
                        help=f"{titulo}\n{fecha}",
                    ):

                        comparacion, error = recuperar_comparacion(
                            comparacion_id
                        )

                        if error:
                            st.error(error)

                        elif comparacion:

                            resultado = comparacion.get("resultado")

                            if not isinstance(resultado, dict):
                                st.error(
                                    "El informe guardado no es válido."
                                )

                            else:

                                st.session_state.comparison_result = (
                                    resultado
                                )

                                st.session_state.comparison_pair = {
                                    "id": comparacion.get("id"),
                                    "anterior": comparacion.get(
                                        "documento_anterior",
                                        anterior,
                                    ),
                                    "nueva": comparacion.get(
                                        "documento_nuevo",
                                        nueva,
                                    ),
                                    "titulo": comparacion.get(
                                        "titulo_personalizado"
                                    ),
                                    "fecha": comparacion.get(
                                        "fecha_comparacion"
                                    ),
                                    "resultado": resultado,
                                }

                                st.session_state.selected_history_index = None
                                st.session_state.view = "history_item"
                                st.rerun()

                # =====================================
                # MENÚ DE LOS TRES PUNTOS
                # =====================================

                with col_menu:

                    with st.popover(
                        "⋯",
                        use_container_width=False,
                    ):

                        # RENOMBRAR
                        if st.button(
                            "✏️ Renombrar",
                            key=f"renombrar_{comparacion_id}",
                            use_container_width=True,
                        ):
                            ventana_renombrar(
                                comparacion_id,
                                titulo,
                            )

                        # FIJAR O DESFIJAR
                        texto_fijar = (
                            "📌 Desfijar"
                            if fijada
                            else "📌 Fijar"
                        )

                        if st.button(
                            texto_fijar,
                            key=f"fijar_{comparacion_id}",
                            use_container_width=True,
                        ):

                            _, error = fijar_historial(
                                comparacion_id,
                                not fijada,
                            )

                            if error:
                                st.error(
                                    f"No se pudo fijar: {error}"
                                )
                            else:
                                st.rerun()

                        st.divider()

                        # ELIMINAR
                        if st.button(
                            "🗑️ Eliminar",
                            key=f"eliminar_{comparacion_id}",
                            use_container_width=True,
                        ):
                            ventana_eliminar(
                                comparacion_id,
                                titulo,
                            )


    st.divider()

    # ========================================================
    # HISTORIAL COMPLETO
    # ========================================================

    if st.button(
        "🗂️ Ver historial completo",
        use_container_width=True,
    ):

        st.session_state.view = "history"
        st.rerun()

    # ========================================================
    # ACTUALIZAR
    # ========================================================

    if st.button(
        "↻ Actualizar documentos",
        use_container_width=True,
    ):
        st.rerun()


# ============================================================
# CABECERA
# ============================================================

st.title("Graph RAG")

if st.session_state.view == "compare":
    st.caption(
        "Compara dos versiones de un documento e identifica "
        "cambios importantes."
    )


# ============================================================
# VISTA: COMPARAR
# ============================================================

if st.session_state.view == "compare":

    st.subheader("⚖️ Comparar versiones")

    source_type = st.radio(
        "¿Cómo quieres cargar los documentos?",
        ["PDF", "URL"],
        horizontal=True,
        key="source_type",
    )

    with st.form("comparison_form"):

        col_old, col_new = st.columns(
            2,
            gap="large",
        )

        # ====================================================
        # CARGA DE DOCUMENTOS PDF
        # ====================================================

        if source_type == "PDF":

            with col_old:

                st.markdown("#### Versión anterior")

                pdf_old = st.file_uploader(
                    "Sube el PDF anterior",
                    type=["pdf"],
                    key="pdf_old",
                )

            with col_new:

                st.markdown("#### Versión nueva")

                pdf_new = st.file_uploader(
                    "Sube el PDF nuevo",
                    type=["pdf"],
                    key="pdf_new",
                )

            url_old = ""
            url_new = ""

        # ====================================================
        # CARGA DE DOCUMENTOS DESDE URL
        # ====================================================

        else:

            pdf_old = None
            pdf_new = None

            with col_old:

                st.markdown("#### URL anterior")

                url_old = st.text_input(
                    "Dirección anterior",
                    placeholder=(
                        "https://sitio.com/terminos-2024"
                    ),
                    key="url_old",
                )

            with col_new:

                st.markdown("#### URL nueva")

                url_new = st.text_input(
                    "Dirección nueva",
                    placeholder=(
                        "https://sitio.com/terminos-2025"
                    ),
                    key="url_new",
                )

        submitted = st.form_submit_button(
            "Comparar versiones",
            type="primary",
            use_container_width=True,
        )

    # ========================================================
    # VALIDACIÓN DE ENTRADAS
    # ========================================================

    if submitted:

        if source_type == "PDF" and (
            pdf_old is None
            or pdf_new is None
        ):

            st.warning(
                "Selecciona los dos archivos PDF."
            )

        elif source_type == "URL" and (
            not url_old.strip()
            or not url_new.strip()
        ):

            st.warning(
                "Introduce las dos URL."
            )

        elif source_type == "URL" and any(
            not url.strip().lower().startswith(
                ("http://", "https://")
            )
            for url in (url_old, url_new)
        ):

            st.warning(
                "Las dos URL deben comenzar "
                "con http:// o https://."
            )

        else:

            old_doc = None
            new_doc = None
            result = None
            compare_error = None

            # =================================================
            # PROCESAR DOCUMENTOS Y COMPARAR
            # =================================================

            with st.spinner(
                "Procesando las dos versiones y comparando..."
            ):

                if source_type == "PDF":

                    old_doc, error = process_pdf(
                        pdf_old
                    )

                    if error:
                        st.error(
                            "No se pudo procesar el PDF "
                            f"anterior: {error}"
                        )

                    if old_doc:

                        new_doc, error = process_pdf(
                            pdf_new
                        )

                        if error:
                            st.error(
                                "No se pudo procesar el PDF "
                                f"nuevo: {error}"
                            )

                else:

                    old_doc, error = process_url(
                        url_old
                    )

                    if error:
                        st.error(
                            "No se pudo procesar la URL "
                            f"anterior: {error}"
                        )

                    if old_doc:

                        new_doc, error = process_url(
                            url_new
                        )

                        if error:
                            st.error(
                                "No se pudo procesar la URL "
                                f"nueva: {error}"
                            )

                # =============================================
                # EJECUTAR COMPARACIÓN
                # =============================================

                if old_doc and new_doc:

                    if (
                        old_doc["version_id"]
                        == new_doc["version_id"]
                    ):

                        compare_error = (
                            "Ambas entradas devolvieron el "
                            "mismo identificador de versión. "
                            "No se puede confirmar una "
                            "comparación entre versiones "
                            "distintas."
                        )

                    else:

                        result, compare_error = api_request(
                            "POST",
                            "/comparison/compare",
                            timeout=600,
                            json_data={
                                "version_1": (
                                    old_doc["version_id"]
                                ),
                                "version_2": (
                                    new_doc["version_id"]
                                ),
                            },
                        )

            # =================================================
            # PRESENTAR ERRORES
            # =================================================

            if compare_error:

                st.error(
                    f"No se pudo comparar: {compare_error}"
                )

            # =================================================
            # COMPARACIÓN EXITOSA
            # =================================================

            elif isinstance(result, dict) and result:

                nombre_documento_anterior = old_doc["name"]
                nombre_documento_nuevo = new_doc["name"]

                pair = {
                    "anterior": nombre_documento_anterior,
                    "nueva": nombre_documento_nuevo,
                    "tipo": source_type,
                    "resultado": result,
                    "fecha": datetime.now().strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                }

                # Mostrar el informe inmediatamente.
                st.session_state.comparison_result = (
                    result
                )

                st.session_state.comparison_pair = pair

                st.session_state.selected_history_index = None

                st.success(
                    "Comparación terminada."
                )

                # =============================================
                # GUARDAR AUTOMÁTICAMENTE EN POSTGRESQL
                # =============================================

                try:

                    guardado, error_guardado = (
                        guardar_en_historial(
                            documento_anterior=(
                                nombre_documento_anterior
                            ),
                            documento_nuevo=(
                                nombre_documento_nuevo
                            ),
                            resultado=result,
                        )
                    )

                    if error_guardado:

                        st.warning(
                            "La comparación terminó, pero "
                            "no se pudo guardar en PostgreSQL: "
                            f"{error_guardado}"
                        )

                    else:

                        if isinstance(guardado, dict):

                            st.session_state.comparison_pair[
                                "id"
                            ] = guardado.get("id")

                        st.success(
                            "Comparación guardada "
                            "correctamente en PostgreSQL."
                        )

                except Exception as error:

                    st.warning(
                        "La comparación terminó, pero "
                        "ocurrió un error al guardar "
                        f"el historial: {error}"
                    )

            elif old_doc and new_doc:

                st.error(
                    "El backend no devolvió un resultado "
                    "válido de comparación."
                )

    # ========================================================
    # MOSTRAR RESULTADO
    # ========================================================

    if (
        st.session_state.comparison_result
        is not None
    ):

        st.divider()

        show_comparison(
            st.session_state.comparison_result
        )



# ============================================================
# VISTA: HISTORIAL COMPLETO
# ============================================================

elif st.session_state.view == "history":

    st.subheader("🕘 Historial de comparaciones")

    st.caption(
        "Tus comparaciones guardadas en PostgreSQL."
    )

    saved_history, history_error = cargar_historial(
        limite=100
    )

    if history_error:

        st.error(
            f"No se pudo consultar PostgreSQL: {history_error}"
        )

    elif not saved_history:

        st.info(
            "Todavía no existen comparaciones guardadas."
        )

    else:

        st.caption(
            f"{len(saved_history)} comparaciones encontradas"
        )

        for item in saved_history:

            comparacion_id = item.get("id")

            if not comparacion_id:
                continue

            anterior = item.get(
                "documento_anterior",
                "Versión anterior",
            )

            nueva = item.get(
                "documento_nuevo",
                "Versión nueva",
            )

            
            titulo = (
                item.get("titulo_personalizado")
                or f"{anterior} ↔ {nueva}"
            )

            # Nombre corto para mostrar en Recientes
            MAX_CARACTERES_RECIENTE = 23

            titulo_visible = (
                titulo[:MAX_CARACTERES_RECIENTE - 1] + "…"
                if len(titulo) > MAX_CARACTERES_RECIENTE
                else titulo
            )

            fijada = bool(item.get("fijada", False))
            fecha = item.get("fecha_comparacion", "")
            
            total = item.get("total_cambios", 0)
            icono = "📌" if fijada else ""


            with st.expander(
                f"{icono} {titulo}"
            ):

                st.caption(f"Fecha: {fecha}")

                st.write(
                    f"**Documento anterior:** {anterior}"
                )

                st.write(
                    f"**Documento nuevo:** {nueva}"
                )
                
                st.write(
                    f"**Cambios confirmados:** {total}"
                )

                if st.button(
                    "Abrir informe",
                    key=f"historial_abrir_{comparacion_id}",
                    use_container_width=True,
                ):

                    comparacion, error = (
                        recuperar_comparacion(
                            comparacion_id
                        )
                    )

                    if error:
                        st.error(error)

                    elif comparacion:

                        resultado = comparacion.get(
                            "resultado"
                        )

                        if not isinstance(resultado, dict):
                            st.error(
                                "El informe guardado no es válido."
                            )

                        else:

                            st.session_state.comparison_result = (
                                resultado
                            )

                            st.session_state.comparison_pair = {
                                "id": comparacion.get("id"),
                                "anterior": anterior,
                                "nueva": nueva,
                                "titulo": comparacion.get(
                                    "titulo_personalizado"
                                ),
                                "fecha": fecha,
                                "resultado": resultado,
                            }

                            st.session_state.view = (
                                "history_item"
                            )

                            st.rerun()




# ============================================================
# VISTA: COMPARACIÓN RECIENTE
# ============================================================

elif st.session_state.view == "history_item":

    # ========================================================
    # BOTONES DE NAVEGACIÓN
    # ========================================================

    col_volver, col_historial = st.columns(2)

    with col_volver:
        if st.button(
            "← Volver a comparar",
            use_container_width=True,
        ):
            st.session_state.view = "compare"
            st.rerun()

    with col_historial:
        if st.button(
            "🕘 Ver historial",
            use_container_width=True,
        ):
            st.session_state.view = "history"
            st.rerun()

    # ========================================================
    # INFORMACIÓN DE LA COMPARACIÓN
    # ========================================================

    item = st.session_state.comparison_pair or {}

    resultado = st.session_state.comparison_result

    if item:

        # Priorizar el título personalizado de PostgreSQL.
        titulo = item.get("titulo")

        if titulo:
            st.subheader(f"📖 {titulo}")
        else:
            st.subheader("📖 Comparación guardada")

        # Mostrar documentos originales.
        anterior = item.get(
            "anterior",
            "Versión anterior",
        )

        nueva = item.get(
            "nueva",
            "Versión nueva",
        )

        st.caption(
            f"{anterior} → {nueva}"
        )

        # Mostrar fecha si está disponible.
        fecha = item.get("fecha")

        if fecha:
            st.caption(
                f"Fecha de comparación: {fecha}"
            )
        

# ============================================================
# TABLA COMPARATIVA ADAPTABLE
# ============================================================

    def mostrar_tabla_disposiciones(resultado):
        """
        Muestra una tabla comparativa legible.

        Las celdas se adaptan al contenido.
        Las filas aumentan su altura automáticamente.
        Funciona con cualquier documento.
        """

        from html import escape

        cambios = resultado.get("cambios") or []

        if not cambios:
            st.info(
                "No existen cambios confirmados para mostrar."
            )
            return

        filas_html = []

        for cambio in cambios:

            if not isinstance(cambio, dict):
                continue

            analisis = cambio.get("analisis") or {}

            tipo = str(
                cambio.get("tipo") or "MODIFICADA"
            ).upper()

            elemento = str(
                analisis.get("elemento_afectado")
                or "Disposición documental"
            )

            texto_anterior = str(
                cambio.get("fragmento_version1")
                or cambio.get("texto_version1")
                or ""
            )

            texto_nuevo = str(
                cambio.get("fragmento_version2")
                or cambio.get("texto_version2")
                or ""
            )

            if tipo == "AGREGADA":
                texto_anterior = (
                    "No se identificó una disposición equivalente "
                    "en la versión anterior."
                )

            elif tipo == "ELIMINADA":
                texto_nuevo = (
                    "No se identificó una disposición equivalente "
                    "en la versión nueva."
                )

            if not texto_anterior.strip():
                texto_anterior = "Sin texto disponible"

            if not texto_nuevo.strip():
                texto_nuevo = "Sin texto disponible"

            filas_html.append(
                f"""
                <tr>
                    <td class="col-disposicion">
                        <strong>{escape(elemento)}</strong>
                        <div class="tipo-cambio">
                            {escape(tipo)}
                        </div>
                    </td>

                    <td class="col-version">
                        {escape(texto_anterior)}
                    </td>

                    <td class="col-version">
                        {escape(texto_nuevo)}
                    </td>
                </tr>
                """
            )

        if not filas_html:
            st.info(
                "No hay disposiciones disponibles."
            )
            return

        st.markdown(
            "### 📋 Tabla comparativa de disposiciones"
        )

        st.caption(
            "Los textos corresponden a los fragmentos "
            "asociados con cambios confirmados."
        )

        tabla_html = f"""
        <style>
            .tabla-comparativa-contenedor {{
                width: 100%;
                overflow-x: auto;
                margin-top: 12px;
                margin-bottom: 20px;
            }}

            .tabla-comparativa {{
                width: 100%;
                border-collapse: collapse;
                table-layout: fixed;
                font-family: Arial, sans-serif;
                font-size: 13px;
                color: #202123;
            }}

            .tabla-comparativa th {{
                background: #f3f4f6;
                border: 1px solid #d1d5db;
                padding: 13px;
                text-align: left;
                vertical-align: top;
                font-weight: 700;
            }}

            .tabla-comparativa td {{
                border: 1px solid #e5e7eb;
                padding: 14px;
                text-align: left;
                vertical-align: top;

                /* Adaptar la celda a todo el contenido */
                white-space: pre-wrap;
                overflow-wrap: anywhere;
                word-break: normal;
                line-height: 1.65;
                height: auto;
            }}

            .tabla-comparativa .col-disposicion {{
                width: 20%;
                background: #fafafa;
            }}

            .tabla-comparativa .col-version {{
                width: 40%;
            }}

            .tabla-comparativa tr:nth-child(even) {{
                background: #fcfcfd;
            }}

            .tipo-cambio {{
                margin-top: 8px;
                font-size: 11px;
                font-weight: 600;
                color: #6b7280;
            }}

            @media (max-width: 800px) {{
                .tabla-comparativa {{
                    min-width: 800px;
                }}
            }}
        </style>

        <div class="tabla-comparativa-contenedor">
            <table class="tabla-comparativa">
                <thead>
                    <tr>
                        <th style="width:20%">
                            Disposición
                        </th>
                        <th style="width:40%">
                            Versión anterior
                        </th>
                        <th style="width:40%">
                            Versión nueva
                        </th>
                    </tr>
                </thead>

                <tbody>
                    {''.join(filas_html)}
                </tbody>
            </table>
        </div>
        """

        st.html(tabla_html)


    # ========================================================
    # MOSTRAR INFORME COMPLETO
    # ========================================================

    if resultado is not None:

        st.divider()

        show_comparison(resultado)

    else:

        st.info(
            "No hay un resultado de comparación seleccionado."
        )

# ============================================================
# VISTA: CONSULTAR DOCUMENTOS
# ============================================================

elif st.session_state.view == "documents":
    st.subheader("📚 Consultar documentos")

    st.caption(
        "Selecciona un documento y una versión para hacer preguntas "
        "sobre su contenido y sus relaciones."
    )

    # ========================================================
    # DOCUMENTOS AGRUPADOS POR PLATAFORMA
    # Fuente: historial persistente de PostgreSQL
    # ========================================================

    import re

    historial_payload, historial_error = api_request(
        "GET",
        "/comparison/history",
        params={"limite": 200},
    )

    if isinstance(historial_payload, list):
        historial_items = historial_payload
    elif isinstance(historial_payload, dict):
        historial_items = (
            historial_payload.get("comparaciones")
            or historial_payload.get("history")
            or historial_payload.get("historial")
            or historial_payload.get("items")
            or []
        )
    else:
        historial_items = []

    def obtener_plataforma(nombre):
        nombre = str(nombre or "").strip()
        nombre = nombre.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        nombre = re.sub(r"\.pdf$", "", nombre, flags=re.I)

        partes = re.split(r"[-_.\s]+", nombre)
        partes = [p for p in partes if p]

        return partes[0].capitalize() if partes else "Sin identificar"

    plataformas = {}

    for comparacion in historial_items:
        if not isinstance(comparacion, dict):
            continue

        anterior = (
            comparacion.get("documento_anterior")
            or comparacion.get("version_1")
            or comparacion.get("anterior")
        )

        nueva = (
            comparacion.get("documento_nuevo")
            or comparacion.get("version_2")
            or comparacion.get("nueva")
        )

        if not anterior and not nueva:
            continue

        plataforma = obtener_plataforma(anterior or nueva)

        if plataforma not in plataformas:
            plataformas[plataforma] = []

        par = (str(anterior or ""), str(nueva or ""))

        if par not in plataformas[plataforma]:
            plataformas[plataforma].append(par)

    
    # ========================================================
    # SELECCIÓN DE DOCUMENTOS PARA GRAPH RAG
    # ========================================================

    st.markdown("### Plataformas y documentos guardados")

    if "rag_documento_activo" not in st.session_state:
        st.session_state.rag_documento_activo = None

    if historial_error:
        st.error(
            f"No se pudo consultar el historial: {historial_error}"
        )

    elif not historial_items:
        st.info("No hay comparaciones guardadas.")

    else:
        # Organizar las versiones por plataforma.
        documentos_agrupados = {}
        ids_agregados = set()

        for registro in historial_items:
            if not isinstance(registro, dict):
                continue

            pares = [
                (
                    registro.get("documento_anterior"),
                    registro.get("version_1"),
                    "Versión anterior",
                ),
                (
                    registro.get("documento_nuevo"),
                    registro.get("version_2"),
                    "Versión nueva",
                ),
            ]

            for nombre, identificador, etiqueta in pares:
                if not nombre or not identificador:
                    continue

                identificador = str(identificador)

                if identificador in ids_agregados:
                    continue

                ids_agregados.add(identificador)

                plataforma = obtener_plataforma(nombre)

                documentos_agrupados.setdefault(
                    plataforma, []
                ).append({
                    "nombre": str(nombre),
                    "version_id": identificador,
                    "etiqueta": etiqueta,
                    "plataforma": plataforma,
                })

        for plataforma in sorted(documentos_agrupados):

            with st.expander(
                f"📁 {plataforma}",
                expanded=True,
            ):

                for documento in documentos_agrupados[plataforma]:

                    columna_info, columna_boton = st.columns(
                        [5, 1],
                        vertical_alignment="center",
                    )

                    with columna_info:
                        st.markdown(
                            f"**📄 {documento['etiqueta']}**"
                        )
                        st.caption(documento["nombre"])

                    with columna_boton:
                        if st.button(
                            "Consultar",
                            key=(
                                "rag_select_"
                                + documento["version_id"]
                            ),
                            use_container_width=True,
                        ):
                            st.session_state.rag_documento_activo = (
                                documento.copy()
                            )

                            st.session_state.selected_version_id = (
                                documento["version_id"]
                            )

                            st.session_state.selected_document = (
                                documento["nombre"]
                            )

                            # No mezclar conversaciones de versiones.
                            st.session_state.chat_messages = []

                            st.rerun()

    # ========================================================
    # CONVERSACIÓN CON EL DOCUMENTO SELECCIONADO
    # ========================================================

    documento_activo = st.session_state.rag_documento_activo

    if documento_activo:

        st.divider()
        st.markdown("### 💬 Conversación con Graph RAG")

        st.success(
            f"Documento seleccionado: "
            f"{documento_activo['plataforma']} — "
            f"{documento_activo['etiqueta']}"
        )

        st.caption(documento_activo["nombre"])

        for mensaje in st.session_state.chat_messages:

            with st.chat_message(mensaje["role"]):
                st.markdown(mensaje["content"])

                if mensaje["role"] == "assistant":
                    show_sources(mensaje.get("fuentes", []))
                    show_graph(mensaje.get("grafo", []))

        pregunta = st.chat_input(
            "Haz una pregunta sobre este documento...",
            key="rag_pregunta_documento",
        )

        if pregunta:

            st.session_state.chat_messages.append({
                "role": "user",
                "content": pregunta,
            })

            with st.chat_message("user"):
                st.markdown(pregunta)

            payload = {
                "pregunta": pregunta,
                "top_k": 5,
                "document_name": documento_activo["nombre"],
                "version_id": documento_activo["version_id"],
            }

            with st.chat_message("assistant"):

                with st.spinner(
                    "Consultando contenido y relaciones..."
                ):
                    respuesta, error = api_request(
                        "POST",
                        "/rag/ask",
                        json_data=payload,
                    )

                if error:
                    texto_respuesta = error
                    fuentes = []
                    grafo = []
                    st.error(error)

                else:
                    if not isinstance(respuesta, dict):
                        respuesta = {}

                    texto_respuesta = (
                        respuesta.get("respuesta")
                        or "No se encontró información suficiente."
                    )

                    fuentes = respuesta.get("fuentes") or []
                    grafo = respuesta.get("grafo") or []

                    st.markdown(texto_respuesta)
                    show_sources(fuentes)
                    show_graph(grafo)

            st.session_state.chat_messages.append({
                "role": "assistant",
                "content": texto_respuesta,
                "fuentes": fuentes,
                "grafo": grafo,
            })


    st.divider()

    if documents_error:
        st.error(
            f"No se pudieron cargar los documentos: {documents_error}"
        )

    elif not documents:
        st.caption(
            "Los documentos del historial se muestran arriba. "
            "La consulta individual requiere que el backend "
            "también los encuentre en Neo4j."
        )

    
    else:
        # Identificadores internos de los documentos disponibles.
        internal_names = [
            doc["internal_name"]
            for doc in documents
        ]

        # Relacionar identificadores con nombres visibles.
        document_labels = {
            doc["internal_name"]: doc["display_name"]
            for doc in documents
        }

        # Recuperar selección anterior si sigue disponible.
        default_doc = st.session_state.get(
            "selected_document"
        )

        if default_doc not in internal_names:
            default_doc = internal_names[0]

        default_index = internal_names.index(default_doc)

        # Seleccionar documento mediante su identificador.
        internal_name = st.selectbox(
            "Documento",
            options=internal_names,
            index=default_index,
            format_func=lambda name: document_labels.get(
                name, name
            ),
            key="selected_rag_document",
        )

        st.session_state.selected_document = internal_name

        # Recuperar versiones del documento seleccionado.
        versions, versions_error = get_versions(internal_name)

        version_options = {"Última versión": None}

        for index, item in enumerate(versions):
            vid = version_id(item)

            if not vid:
                continue

            label = version_label(item, index)
            display_label = f"{label} · {vid}"

            version_options[display_label] = vid

        if versions_error:
            st.warning(
                f"No se pudieron recuperar las versiones: {versions_error}"
            )

        # Selector de versión.
        selected_version_label = st.selectbox(
            "Versión",
            options=list(version_options.keys()),
            key=f"selected_rag_version_{internal_name}",
        )

        selected_vid = version_options[selected_version_label]

        st.session_state.selected_version_id = selected_vid


        st.divider()
        st.markdown("### Conversación")

        for message in st.session_state.chat_messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])

                if message["role"] == "assistant":
                    show_sources(message.get("fuentes", []))
                    show_graph(message.get("grafo", []))

        question = st.chat_input(
            "Pregunta sobre el documento seleccionado...",
            key="rag_question",
        )

        if question:
            st.session_state.chat_messages.append({
                "role": "user",
                "content": question,
            })

            with st.chat_message("user"):
                st.markdown(question)

            payload = {
                "pregunta": question,
                "top_k": 5,
                "document_name": internal_name,
            }

            if selected_vid is not None:
                payload["version_id"] = selected_vid

            with st.chat_message("assistant"):
                with st.spinner(
                    "Buscando información en el grafo..."
                ):
                    answer, error = api_request(
                        "POST",
                        "/rag/ask",
                        json_data=payload,
                    )

                if error:
                    response_text = error
                    sources = []
                    graph = []
                    st.error(error)

                else:
                    if not isinstance(answer, dict):
                        answer = {}

                    response_text = (
                        answer.get("respuesta")
                        or "El backend no devolvió una respuesta."
                    )

                    sources = answer.get("fuentes") or []
                    graph = answer.get("grafo") or []

                    st.markdown(response_text)
                    show_sources(sources)
                    show_graph(graph)

            st.session_state.chat_messages.append({
                "role": "assistant",
                "content": response_text,
                "fuentes": sources,
                "grafo": graph,
            })
