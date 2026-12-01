from backend.services.clasificador_disposiciones import (
    clasificar_disposicion,
)
import time
import re
from time import perf_counter
from backend.services.narrative_summary import (
    generar_sintesis_narrativa,
)
from backend.services.neo4j_service import Neo4jService
from backend.services.version_comparator import compare_chunks

from backend.services.change_analyzer import (
    analyze_change,
    analyze_changes_batch,
    generate_executive_summary,
    normalize_extracted_text,
)

from backend.services.document_verifier import (
    verificar_cambios_documentales,
)


# ============================================================
# MEDICIÓN DE TIEMPO
# ============================================================

def medir_tiempo(nombre, funcion, *args, **kwargs):
    inicio = perf_counter()

    try:
        return funcion(*args, **kwargs)

    finally:
        duracion = perf_counter() - inicio
        print(f"[TIEMPO] {nombre}: {duracion:.2f} s")

import re



def clasificar_tipo_disposicion(hallazgo: dict) -> str:
    """
    Clasifica la naturaleza del CAMBIO, no de toda la
    cláusula documental.

    Usa primero el análisis del hallazgo verificado.
    Si existen señales de varias categorías, devuelve
    'Mixta' en vez de imponer una clasificación dudosa.
    """

    import re
    import unicodedata

    if not isinstance(hallazgo, dict):
        return "Por clasificar"

    analisis = hallazgo.get("analisis") or {}
    if not isinstance(analisis, dict):
        analisis = {}

    def normalizar(valor):
        texto = str(valor or "").casefold()
        texto = unicodedata.normalize("NFKD", texto)
        texto = "".join(
            caracter for caracter in texto
            if not unicodedata.combining(caracter)
        )
        return re.sub(r"\s+", " ", texto).strip()

    # Solo información sobre la diferencia identificada.
    # NO unir fragmentos completos, porque contienen
    # disposiciones adicionales que no cambiaron.
    elemento = normalizar(
        analisis.get("elemento_afectado")
        or hallazgo.get("elemento_afectado")
    )
    descripcion = normalizar(
        analisis.get("descripcion")
        or hallazgo.get("descripcion")
    )
    impacto = normalizar(
        analisis.get("impacto")
        or hallazgo.get("impacto")
    )

    texto = " ".join(
        parte for parte in (
            elemento, descripcion, impacto
        ) if parte
    )

    if not texto:
        return "Por clasificar"

    def contiene(*patrones):
        return any(
            re.search(patron, texto)
            for patron in patrones
        )

    # Una exclusión de responsabilidad no equivale a
    # cualquier mención genérica de responsabilidad.
    if contiene(
        r"exencion de responsabilidad",
        r"exclusion de responsabilidad",
        r"limitacion de responsabilidad",
        r"no (?:sera|es) responsable",
        r"no tendra responsabilidad",
        r"no tendra obligacion alguna por",
        r"sin responsabilidad",
        r"disclaimer",
        r"not liable",
        r"in no way be liable",
    ):
        return "Limitación de responsabilidad"

    # Reconocer cambios de identificación o denominación,
    # sin confundirlos con derechos y obligaciones.
    if contiene(
        r"cambio de denominacion",
        r"renombramiento",
        r"se renombra",
        r"cambio de nombre del servicio",
        r"cambio de nombre del producto",
        r"nombre de la empresa",
        r"nombre del documento",
    ):
        return "Denominación / Identificación"

    # La eliminación de una definición sigue siendo un
    # cambio de naturaleza definitoria.
    if contiene(
        r"\bdefinicion\b",
        r"\bdefiniciones\b",
        r"termino definido",
    ):
        return "Definición"

    categorias = []

    if contiene(
        r"\bprohibicion\b",
        r"\bprohibe\b",
        r"\bprohibido\b",
        r"no se (?:podra|puede)",
        r"no (?:utilizara|usara)",
        r"se impide",
        r"no training",
    ):
        categorias.append("Prohibición")

    if contiene(
        r"\bobligacion\b",
        r"\bobligaciones\b",
        r"\bdeber\b",
        r"\bdebera\b",
        r"\bdebe\b",
        r"\bexige\b",
        r"\brequiere\b",
        r"cumplir con",
        r"cumplimiento de",
        r"\bshall\b",
        r"\bmust\b",
    ):
        categorias.append("Obligación")

    if contiene(
        r"\bderecho\b",
        r"\bderechos\b",
        r"\bpropiedad\b",
        r"\btitularidad\b",
        r"\bfacultad\b",
        r"\bautorizacion\b",
        r"\bpermiso\b",
        r"retains ownership",
    ):
        categorias.append("Derecho")

    if contiene(
        r"limites de uso",
        r"limitaciones de almacenamiento",
        r"limites de almacenamiento",
        r"cuotas de uso",
        r"limite de capacidad",
        r"limites de licencia",
    ):
        categorias.append("Limitación de uso")

    categorias = list(dict.fromkeys(categorias))

    if len(categorias) > 1:
        return "Mixta"

    if len(categorias) == 1:
        return categorias[0]

    if contiene(
        r"datos personales",
        r"proteccion de datos",
        r"politica de privacidad",
        r"tratamiento de datos",
    ):
        return "Protección de datos"

    if contiene(
        r"\blicencia\b",
        r"\blicenciamiento\b",
        r"condiciones de uso",
    ):
        return "Uso / Licencia"

    if contiene(
        r"medidas de seguridad",
        r"control de acceso",
        r"autenticacion",
    ):
        return "Seguridad"

    if contiene(
        r"riesgos del contenido generado",
        r"limitaciones del contenido generado",
        r"errores del contenido generado",
        r"advertencia sobre",
        r"reconocimiento de los riesgos",
        r"reconocimiento de las limitaciones",
    ):
        return "Advertencia / Riesgos"

    categoria_complementaria = clasificar_disposicion(
        titulo=(
            analisis.get("elemento_afectado")
            or hallazgo.get("elemento_afectado")
            or ""
        ),
        descripcion=" ".join(
            str(valor)
            for valor in (
                analisis.get("descripcion")
                or hallazgo.get("descripcion")
                or "",
                analisis.get("impacto")
                or hallazgo.get("impacto")
                or "",
            )
            if valor
        ),
        categoria_actual="Por clasificar",
    )

    return categoria_complementaria 
# ============================================================
# VALIDAR SI UN CAMBIO SEMÁNTICO ES RELEVANTE
# ============================================================

def is_relevant_semantic_change(cambio):
    """
    Determina si un cambio representa una modificación
    potencialmente relevante del contenido contractual.

    Excluye diferencias exclusivamente visuales o
    tipográficas, sin descartar automáticamente cambios
    que puedan afectar derechos u obligaciones.
    """

    if not isinstance(cambio, dict):
        return False

    elemento = str(
        cambio.get("elemento_afectado") or ""
    ).strip()

    descripcion = str(
        cambio.get("descripcion") or ""
    ).strip()

    if not elemento or not descripcion:
        return False

    if len(elemento) == 1 and elemento.isalpha():
        return False

    texto_completo = (
        f"{elemento} {descripcion}"
    ).casefold()

    expresiones_irrelevantes = [
        "no es significativo",
        "no es relevante",
        "sin importancia",
        "error de formato",
        "cambio de formato",
        "diferencia de formato",
        "cambio tipográfico",
        "cambio tipografico",
        "error de extracción",
        "error de extraccion",
        "ruido de extracción",
        "ruido de extraccion",
        "letra aislada",
        "carácter aislado",
        "caracter aislado",
    ]

    if any(
        expresion in texto_completo
        for expresion in expresiones_irrelevantes
    ):
        return False

    elementos_visuales = {
        "mayúscula",
        "mayuscula",
        "minúscula",
        "minuscula",
        "espacio adicional",
        "espacios adicionales",
        "salto de línea",
        "salto de linea",
        "signo de puntuación",
        "signo de puntuacion",
        "elemento visual",
        "paginación",
        "paginacion",
    }

    if elemento.casefold() in elementos_visuales:
        return False

    return True


# ============================================================
# NORMALIZACIÓN PARA DEDUPLICACIÓN
# ============================================================

def normalize_for_key(texto):
    """
    Normaliza un texto para construir claves comparables.
    No modifica el texto presentado al usuario.
    """

    if texto is None:
        return ""

    texto = str(texto).casefold().strip()
    texto = re.sub(r"\s+", " ", texto)

    return texto


# ============================================================
# CREAR CLAVE ÚNICA PARA UN CAMBIO
# ============================================================

def build_final_change_key(
    tipo_cambio,
    fragmento_version1,
    fragmento_version2,
    analisis=None,
):
    """
    Evita duplicados exactos de un mismo hallazgo.

    Incluye elemento y descripción para conservar varios
    cambios semánticos independientes dentro del mismo
    par de fragmentos.
    """

    analisis = analisis or {}

    return (
        normalize_for_key(tipo_cambio),
        normalize_for_key(fragmento_version1),
        normalize_for_key(fragmento_version2),
        normalize_for_key(
            analisis.get("elemento_afectado", "")
        ),
        normalize_for_key(
            analisis.get("descripcion", "")
        ),
    )


# ============================================================
# NORMALIZAR TEXTO EXTRAÍDO
# ============================================================

def normalize_document_text(texto):
    """
    Normaliza el texto extraído del documento.
    """

    if texto is None:
        return ""

    texto = normalize_extracted_text(str(texto))

    return texto.strip()


# ============================================================
# RECONSTRUIR CONTEXTO DOCUMENTAL
# ============================================================

def construir_contexto_documental(secciones):
    """
    Reconstruye el contenido completo de una versión
    utilizando las secciones almacenadas en Neo4j.
    """

    if not isinstance(secciones, list):
        return ""

    return "\n\n".join(
        seccion.strip()
        for seccion in secciones
        if isinstance(seccion, str) and seccion.strip()
    )


# ============================================================
# VERIFICAR FRAGMENTOS EXISTENTES
# ============================================================

def verificar_fragmento_existente(
    fragmento,
    secciones,
):
    """
    Comprueba si un fragmento completo ya existe
    textualmente en otra versión del documento.

    No utiliza similitud aproximada para evitar
    descartar cláusulas con modificaciones reales.
    """

    fragmento_normalizado = normalize_for_key(
        fragmento
    )

    if len(fragmento_normalizado) < 20:
        return False

    documento_completo = construir_contexto_documental(
        secciones
    )

    documento_normalizado = normalize_for_key(
        documento_completo
    )

    return fragmento_normalizado in documento_normalizado


# ============================================================
# CREAR RESULTADO DE CAMBIO
# ============================================================

def build_change_result(
    cambio,
    tipo_cambio,
    texto_version1,
    texto_version2,
    fragmento_version1,
    fragmento_version2,
    analisis,
):
    """
    Construye el registro que utiliza Streamlit.

    Conserva la estructura original del backend.
    """

    return {
        "tipo": tipo_cambio,

        "chunk_version1": cambio.get(
            "chunk_version1"
        ),

        "chunk_version2": cambio.get(
            "chunk_version2"
        ),

        "similitud": cambio.get(
            "similitud",
            0.0
        ),

        "similitud_semantica": cambio.get(
            "similitud_semantica",
            0.0
        ),

        "similitud_combinada": cambio.get(
            "similitud_combinada",
            0.0
        ),

        "confianza_coincidencia_semantica": cambio.get(
            "confianza_coincidencia_semantica"
        ),

        "texto_version1": texto_version1,
        "texto_version2": texto_version2,

        "fragmento_version1": fragmento_version1,
        "fragmento_version2": fragmento_version2,

        "analisis": analisis,
    }


# ============================================================
# ANALIZAR UN CAMBIO INDIVIDUAL
# ============================================================

def analyze_single_change(cambio):
    """
    Mantiene compatibilidad con el análisis individual.

    El comparador principal utiliza análisis por lotes,
    pero esta función se conserva para otros módulos.
    """

    tipo_cambio = cambio.get(
        "tipo",
        "MODIFICADA"
    )

    texto_version1 = normalize_document_text(
        cambio.get("texto_version1")
    )

    texto_version2 = normalize_document_text(
        cambio.get("texto_version2")
    )

    fragmento_version1 = normalize_document_text(
        cambio.get("fragmento_version1")
        or texto_version1
    )

    fragmento_version2 = normalize_document_text(
        cambio.get("fragmento_version2")
        or texto_version2
    )

    try:
        analisis_llm = analyze_change(
            texto_version1=fragmento_version1,
            texto_version2=fragmento_version2,
            tipo_cambio=tipo_cambio,
        )

        if not isinstance(analisis_llm, dict):
            analisis_llm = {}

        cambios_semanticos = analisis_llm.get(
            "cambios",
            []
        )

        if not isinstance(cambios_semanticos, list):
            cambios_semanticos = []

        resultados = []

        for cambio_semantico in cambios_semanticos:

            if not is_relevant_semantic_change(
                cambio_semantico
            ):
                continue

            analisis_final = {
                "tipo_cambio": tipo_cambio,

                "elemento_afectado": cambio_semantico.get(
                    "elemento_afectado",
                    "No determinado"
                ),

                "descripcion": cambio_semantico.get(
                    "descripcion",
                    "No determinada"
                ),

                "impacto": cambio_semantico.get(
                    "impacto",
                    "No determinado"
                ),

                "importancia": cambio_semantico.get(
                    "importancia",
                    "BAJA"
                ),
            }

            resultados.append(
                build_change_result(
                    cambio=cambio,
                    tipo_cambio=tipo_cambio,
                    texto_version1=texto_version1,
                    texto_version2=texto_version2,
                    fragmento_version1=fragmento_version1,
                    fragmento_version2=fragmento_version2,
                    analisis=analisis_final,
                )
            )

        if resultados:
            return resultados

        return [
            build_change_result(
                cambio=cambio,
                tipo_cambio=tipo_cambio,
                texto_version1=texto_version1,
                texto_version2=texto_version2,
                fragmento_version1=fragmento_version1,
                fragmento_version2=fragmento_version2,
                analisis={
                    "tipo_cambio": tipo_cambio,
                    "elemento_afectado": "No determinado",
                    "descripcion": (
                        "Se detectó una diferencia, pero no "
                        "fue posible determinar su significado "
                        "semántico."
                    ),
                    "impacto": "No determinado",
                    "importancia": "BAJA",
                },
            )
        ]

    except Exception as error:

        return [
            build_change_result(
                cambio=cambio,
                tipo_cambio=tipo_cambio,
                texto_version1=texto_version1,
                texto_version2=texto_version2,
                fragmento_version1=fragmento_version1,
                fragmento_version2=fragmento_version2,
                analisis={
                    "tipo_cambio": tipo_cambio,
                    "elemento_afectado": "No determinado",
                    "descripcion": (
                        "Falló el análisis semántico "
                        "del cambio detectado."
                    ),
                    "impacto": "No determinado",
                    "importancia": "BAJA",
                    "error": str(error),
                },
            )
        ]


# ============================================================
# IDENTIFICAR ANÁLISIS INCOMPLETOS
# ============================================================

def analisis_incompleto(cambio):
    """
    Detecta hallazgos sin descripción contractual
    concreta o con errores de análisis.
    """

    analisis = cambio.get("analisis") or {}

    if not isinstance(analisis, dict):
        return True

    elementos_indeterminados = {
        "",
        "no determinado",
        "no determinada",
        "desconocido",
        "desconocida",
        "none",
    }

    elemento = normalize_for_key(
        analisis.get("elemento_afectado", "")
    )

    descripcion = normalize_for_key(
        analisis.get("descripcion", "")
    )

    if elemento in elementos_indeterminados:
        return True

    if descripcion in elementos_indeterminados:
        return True

    if analisis.get("error"):
        return True

    if descripcion.startswith(
        "se detectó una diferencia, pero no fue posible"
    ):
        return True

    return False


# ============================================================
# CREAR REGISTRO PENDIENTE
# ============================================================

def crear_cambio_pendiente(
    cambio,
    motivo,
):
    """
    Marca un hallazgo como pendiente sin eliminar
    los fragmentos ni el análisis original.
    """

    pendiente = dict(cambio)

    verificacion_anterior = (
        pendiente.get("verificacion") or {}
    )

    pendiente["verificacion"] = {
        **verificacion_anterior,
        "estado": "PENDIENTE_REVISION",
        "motivo": motivo,
        "evidencia_v1": verificacion_anterior.get(
            "evidencia_v1", ""
        ),
        "evidencia_v2": verificacion_anterior.get(
            "evidencia_v2", ""
        ),
    }

    return pendiente


def es_cambio_exclusivamente_formal(cambio):
    """
    Detecta diferencias documentales inequívocamente formales.

    - Tipografía Unicode y espacios.
    - Pies de página con versión y paginación.
    - Renumeración de encabezados breves.
    - Erratas mínimas en el nombre del documento
      cuando el resto del fragmento es idéntico.

    No elimina cambios de cifras, obligaciones,
    condiciones, negaciones ni contenido diferente.
    """

    import unicodedata
    from difflib import SequenceMatcher

    if not isinstance(cambio, dict):
        return False

    if cambio.get("tipo") != "MODIFICADA":
        return False

    anterior = str(
        cambio.get("fragmento_version1")
        or cambio.get("texto_version1")
        or ""
    )

    nueva = str(
        cambio.get("fragmento_version2")
        or cambio.get("texto_version2")
        or ""
    )

    if not anterior.strip() or not nueva.strip():
        return False

    def limpiar(texto):
        texto = unicodedata.normalize("NFKC", texto)

        for origen, destino in {
            "’": "'",
            "‘": "'",
            "ʼ": "'",
            "＇": "'",
            "“": '"',
            "”": '"',
            "„": '"',
            "ˮ": '"',
            "«": '"',
            "»": '"',
        }.items():
            texto = texto.replace(origen, destino)

        # Patrones de metadatos de versión/página.
        # No se eliminan fechas, números ni contenido
        # salvo que formen parte de este patrón.
        patrones_pie = [
            (
                r"\b[\w.-]+-v\d{4}q\d+"
                r"\s+Page\s*\d+\s*of\s*\d+\b"
            ),
            (
                r"\bProduct-SpecificTerms-v\d{4}q\d+"
                r"\s+Page\s*\d+\s*of\s*\d+\b"
            ),
        ]

        for patron in patrones_pie:
            texto = re.sub(
                patron,
                " ",
                texto,
                flags=re.IGNORECASE,
            )

        return re.sub(
            r"\s+",
            " ",
            texto,
        ).strip().casefold()

    a = limpiar(anterior)
    b = limpiar(nueva)

    if not a or not b:
        return False

    # Mismo contenido tras normalizar artefactos.
    if a == b:
        return True

    # Renumeración de un encabezado corto,
    # sin modificación de su contenido.
    patron_encabezado = (
        r"^\d+(?:\.\d+)*[.)]?\s+(.+)$"
    )

    titulo_a = re.fullmatch(patron_encabezado, a)
    titulo_b = re.fullmatch(patron_encabezado, b)

    if (
        titulo_a
        and titulo_b
        and len(a) <= 150
        and len(b) <= 150
        and titulo_a.group(1) == titulo_b.group(1)
    ):
        return True

    # Errata mínima en el encabezado identificativo.
    # No se aplica a otras disposiciones.
    analisis = cambio.get("analisis") or {}

    if not isinstance(analisis, dict):
        analisis = {}

    elemento = normalize_for_key(
        analisis.get("elemento_afectado", "")
    )

    nombres_documentales = {
        "nombre del documento",
        "título del documento",
        "titulo del documento",
        "nombre del producto",
        "nombre de la empresa",
        "nombre de la organización",
        "nombre de la entidad",
        "razón social",
    }

    if elemento not in nombres_documentales:
        return False

    diferencias = [
        (operacion, i1, i2, j1, j2)
        for operacion, i1, i2, j1, j2
        in SequenceMatcher(
            None,
            a,
            b,
            autojunk=False,
        ).get_opcodes()
        if operacion != "equal"
    ]

    if not diferencias:
        return True

    # Solo aceptar una errata de hasta tres
    # caracteres, ubicada al comienzo del texto.
    caracteres_diferentes = sum(
        max(i2 - i1, j2 - j1)
        for _, i1, i2, j1, j2 in diferencias
    )

    return (
        len(diferencias) == 1
        and caracteres_diferentes <= 3
        and diferencias[0][1] <= 100
        and diferencias[0][3] <= 100
    )



# ============================================================
# SEPARAR CAMBIOS EDITORIALES
# ============================================================

def clasificar_cambios_editoriales(cambios):
    """
    Separa cambios exclusivamente editoriales.

    No utiliza nombres de empresas, productos ni documentos.

    Conserva como materiales los cambios que pueden afectar
    derechos, obligaciones, permisos o condiciones.
    """

    confirmados_materiales = []
    cambios_editoriales = []
    cambios_pendientes = []

    for cambio in cambios:
        
        # ====================================================
        # CAMBIOS DE IDENTIFICACIÓN DEL DOCUMENTO
        # ====================================================

        analisis_titulo = cambio.get("analisis") or {}

        if not isinstance(analisis_titulo, dict):
            analisis_titulo = {}

        elemento_titulo = normalize_for_key(
            analisis_titulo.get("elemento_afectado", "")
        )

        campos_identificacion = {
            "nombre del documento",
            "titulo del documento",
            "título del documento",
            "nombre de documento",
        }

        if elemento_titulo in campos_identificacion:

            verificacion_titulo = (
                cambio.get("verificacion") or {}
            )

            cita_anterior = str(
                verificacion_titulo.get("evidencia_v1")
                or ""
            ).strip()

            cita_nueva = str(
                verificacion_titulo.get("evidencia_v2")
                or ""
            ).strip()

            # Solo clasificar automáticamente cuando
            # ambas evidencias son nombres o títulos breves.
            # Una modificación de contenido dentro de un
            # fragmento largo no debe desaparecer por
            # mencionar un título.
            if (
                cita_anterior
                and cita_nueva
                and len(cita_anterior) <= 160
                and len(cita_nueva) <= 160
            ):

                editorial = dict(cambio)

                editorial["clasificacion"] = (
                    "EDITORIAL"
                )

                editorial["motivo_clasificacion"] = (
                    "Cambio limitado a la identificación "
                    "o título del documento. Se conserva "
                    "separadamente y no se contabiliza "
                    "como cambio de contenido."
                )

                cambios_editoriales.append(editorial)
                continue

        if es_cambio_exclusivamente_formal(cambio):
            editorial = dict(cambio)
            editorial["clasificacion"] = "EDITORIAL"
            editorial["motivo_clasificacion"] = (
                "Diferencia exclusivamente formal "
                "entre los fragmentos documentales."
            )
            cambios_editoriales.append(editorial)
            continue
        analisis = cambio.get("analisis") or {}

        elemento = normalize_for_key(
            analisis.get("elemento_afectado", "")
        )

        descripcion = normalize_for_key(
            analisis.get("descripcion", "")
        )

        impacto = normalize_for_key(
            analisis.get("impacto", "")
        )

        texto = f"{elemento} {descripcion} {impacto}"

        # Señales de que el cambio afecta únicamente
        # a la presentación o identificación documental.
        indicadores_editoriales = (
            "paginación",
            "paginacion",
            "número de página",
            "numero de pagina",
            "page 1 of",
            "cambio tipográfico",
            "cambio tipografico",
            "formato del título",
            "formato del titulo",
            "numeración de la sección",
            "numeracion de la seccion",
            "mayúsculas",
            "mayusculas",
            "identificación del documento",
            "identificacion del documento",
        )

        # Una nueva versión o una renumeración no son
        # por sí mismas cambios contractuales.
        cambio_referencia_documental = (
            (
                "versión" in texto
                or "version" in texto
            )
            and (
                "página" in texto
                or "pagina" in texto
                or "page" in texto
                or "identificación del documento" in texto
            )
        )

        cambio_editorial = (
            any(
                indicador in texto
                for indicador in indicadores_editoriales
            )
            or cambio_referencia_documental
        )

        # No descartar automáticamente si también
        # se mencionan efectos jurídicos concretos.
        indicadores_materiales = (
            "nueva obligación",
            "nuevas obligaciones",
            "nuevo derecho",
            "nueva restricción",
            "nueva restriccion",
            "nueva responsabilidad",
            "se elimina la obligación",
            "se elimina la obligacion",
            "se amplía la responsabilidad",
            "se amplia la responsabilidad",
            "límite de uso",
            "limite de uso",
        )

        posible_efecto_material = any(
            indicador in texto
            for indicador in indicadores_materiales
        )

        if cambio_editorial and not posible_efecto_material:
            editorial = dict(cambio)
            editorial["clasificacion"] = "EDITORIAL"
            cambios_editoriales.append(editorial)
            continue

        # No descartar renombramientos con posibles
        # implicaciones contractuales.
        indicadores_renombramiento = (
            "cambio de denominación",
            "cambio de denominacion",
            "renombramiento",
            "renombrado",
        )

        if any(
            indicador in descripcion
            for indicador in indicadores_renombramiento
        ):
            cambios_pendientes.append(
                crear_cambio_pendiente(
                    cambio,
                    (
                        "Se detectó un posible renombramiento. "
                        "Debe comprobarse si también cambia "
                        "el alcance contractual."
                    ),
                )
            )
            continue

        confirmados_materiales.append(cambio)

    return (
        confirmados_materiales,
        cambios_editoriales,
        cambios_pendientes,
    )


# ============================================================
# CONTADORES DE CAMBIOS
# ============================================================

def summarize_change_counts(changes):
    """
    Cuenta cambios identificados y aquellos cuyo
    análisis semántico quedó incompleto.
    """

    total_identificados = 0
    total_pendientes = 0

    for cambio in changes:

        if analisis_incompleto(cambio):
            total_pendientes += 1
        else:
            total_identificados += 1

    return {
        "total_conservados": len(changes),
        "total_identificados": total_identificados,
        "total_pendientes_revision": total_pendientes,
    }


def enriquecer_resumen_ejecutivo(resumen, cambios):
    """
    Genera una introducción y una conclusión sustantivas
    usando exclusivamente los cambios confirmados.

    No llama al LLM, no altera hallazgos, no modifica
    contadores ni elimina las demás secciones del resumen.
    """

    if not isinstance(resumen, dict):
        resumen = {}

    if not isinstance(cambios, list):
        cambios = []

    confirmados = [
        cambio for cambio in cambios
        if isinstance(cambio, dict)
        and isinstance(cambio.get("verificacion"), dict)
        and str(
            cambio["verificacion"].get("estado", "")
        ).strip().upper() == "CONFIRMADO"
    ]

    total = len(confirmados)

    if total == 0:
        resumen["resumen"] = (
            "No se identificaron cambios de contenido "
            "confirmados entre las versiones analizadas."
        )
        resumen["conclusion"] = (
            "No hay hallazgos confirmados suficientes para "
            "establecer diferencias concretas entre las "
            "versiones. Esto no demuestra que los documentos "
            "sean completamente equivalentes."
        )
        return resumen

    def limpiar(valor):
        texto = re.sub(
            r"\s+", " ", str(valor or "")
        ).strip()
        return texto.rstrip(".; ")

    def frase(valor):
        texto = limpiar(valor)
        if not texto:
            return ""
        return texto[0].upper() + texto[1:] + "."

    def es_informativo(valor):
        texto = limpiar(valor)
        return bool(texto) and texto.casefold() not in {
            "no determinado",
            "no determinada",
            "sin impacto",
            "sin información",
            "no disponible",
        }

    def enumerar(elementos):
        elementos = list(elementos)

        if not elementos:
            return ""

        if len(elementos) == 1:
            return elementos[0]

        if len(elementos) == 2:
            return " y ".join(elementos)

        return (
            ", ".join(elementos[:-1])
            + " y "
            + elementos[-1]
        )

    prioridades = {
        "ALTA": 3,
        "MEDIA": 2,
        "BAJA": 1,
    }

    ordenados = sorted(
        confirmados,
        key=lambda cambio: prioridades.get(
            str(
                (cambio.get("analisis") or {}).get(
                    "importancia", "BAJA"
                )
            ).upper(),
            1,
        ),
        reverse=True,
    )

    temas = []
    impactos = []
    temas_vistos = set()
    impactos_vistos = set()

    for cambio in ordenados:

        analisis = cambio.get("analisis") or {}

        if not isinstance(analisis, dict):
            continue

        elemento = limpiar(
            analisis.get("elemento_afectado")
        )

        impacto = limpiar(
            analisis.get("impacto")
        )

        if (
            es_informativo(elemento)
            and elemento.casefold() not in temas_vistos
        ):
            temas_vistos.add(elemento.casefold())
            temas.append(elemento)

        if (
            es_informativo(impacto)
            and impacto.casefold() not in impactos_vistos
        ):
            impactos_vistos.add(impacto.casefold())
            impactos.append(impacto)

    # ========================================================
    # INTRODUCCIÓN: alcance y asuntos afectados
    # ========================================================

    if total == 1:
        introduccion = (
            "Se presenta 1 cambio de contenido confirmado "
            "entre las versiones analizadas."
        )
    else:
        introduccion = (
            f"Se presentan {total} cambios de contenido "
            "confirmados entre las versiones analizadas."
        )

    if temas:
        temas_destacados = enumerar(temas[:4])

        introduccion += (
            "\n\nLos principales asuntos afectados son: "
            + temas_destacados
            + "."
        )

    # ========================================================
    # CONCLUSIÓN: consecuencias concretas identificadas
    # ========================================================

    if impactos:

        consecuencias = [
            frase(impacto)
            for impacto in impactos[:4]
        ]

        conclusion = (
            "Las diferencias confirmadas presentan "
            "las siguientes implicaciones principales:\n\n"
            + " ".join(consecuencias)
        )

        conclusion += (
            "\n\nEstas conclusiones se basan en los "
            "hallazgos verificados y deben interpretarse "
            "junto con las disposiciones completas "
            "de ambas versiones."
        )

    else:

        conclusion = (
            "Se identificaron diferencias de contenido "
            "confirmadas, pero los hallazgos no contienen "
            "descripciones de impacto suficientes para "
            "establecer consecuencias concretas. "
            "Es necesario revisar las disposiciones "
            "originales."
        )

    # Conservar todos los otros campos del resumen.
    resumen["resumen"] = introduccion
    resumen["conclusion"] = conclusion

    return resumen

def revisar_precision_hallazgo(cambio):
    """
    Revisa inconsistencias concretas entre el análisis
    generado y los fragmentos documentales.

    Devuelve una copia del hallazgo.
    No cambia el contenido original de las versiones.
    """
    import copy
    import re

    cambio = copy.deepcopy(cambio)

    analisis = cambio.get("analisis") or {}
    if not isinstance(analisis, dict):
        return cambio

    anterior = str(
        cambio.get("fragmento_version1")
        or cambio.get("texto_version1")
        or ""
    )

    nueva = str(
        cambio.get("fragmento_version2")
        or cambio.get("texto_version2")
        or ""
    )

    impacto = str(analisis.get("impacto") or "")
    descripcion = str(analisis.get("descripcion") or "")
    explicacion = f"{descripcion} {impacto}".casefold()

    motivos = []

    # 1. No confundir suspensión de distribución
    # con suspensión del servicio completo.
    if (
        "suspend distribution" in nueva.casefold()
        and re.search(
            r"suspend(?:er|e|ido|ida|sión)?\s+"
            r"(?:todo\s+)?(?:el\s+)?servicio",
            explicacion,
        )
    ):
        motivos.append(
            "El texto menciona suspensión de distribución, "
            "pero el análisis afirma suspensión del servicio."
        )

    # 2. Un encabezado aislado no demuestra por sí solo
    # la incorporación de un nuevo producto contractual.
    if (
        cambio.get("tipo") == "AGREGADA"
        and not anterior.strip()
        and re.fullmatch(
            r"\s*\d+(?:\.\d+)*[.)]?\s+.{2,100}",
            nueva.strip(),
        )
    ):
        motivos.append(
            "El hallazgo contiene únicamente un encabezado. "
            "No demuestra por sí solo un cambio sustantivo."
        )

    if motivos:
        verificacion = cambio.get("verificacion") or {}

        if not isinstance(verificacion, dict):
            verificacion = {}

        verificacion["estado"] = "PENDIENTE_REVISION"
        verificacion["motivo_precision"] = " ".join(motivos)

        cambio["verificacion"] = verificacion

    return cambio

# ============================================================
# COMPARAR DOCUMENTOS
# ============================================================

def compare_documents(
    document_version1,
    document_version2,
):
    """
    Compara dos versiones identificadas mediante UUID.

    Etapas:
      1. Recuperación desde Neo4j.
      2. Comparación de fragmentos.
      3. Análisis semántico por lotes.
      4. Deduplicación.
      5. Validación documental exacta.
      6. Separación de hallazgos sin análisis.
      7. Verificación con OpenRouter.
      8. Clasificación de resultados.
      9. Generación del resumen ejecutivo.
    """

    inicio_total = time.perf_counter()
    tiempos = {}
    print("\n========================================")
    print("INICIO DE COMPARACIÓN DE VERSIONES")
    print("========================================")

    # ========================================================
    # 1. RECUPERAR DOCUMENTOS DESDE NEO4J
    # ========================================================

    inicio_neo4j = time.perf_counter()

    neo4j = Neo4jService()

    try:
        metadata_v1 = neo4j.get_version(
            document_version1
        )

        metadata_v2 = neo4j.get_version(
            document_version2
        )

        if not metadata_v1:
            raise ValueError(
                f"No se encontró la versión: {document_version1}"
            )

        if not metadata_v2:
            raise ValueError(
                f"No se encontró la versión: {document_version2}"
            )

        nombre_v1 = metadata_v1["document_name"]
        nombre_v2 = metadata_v2["document_name"]

        secciones_v1 = (
            metadata_v1.get("secciones") or []
        )

        secciones_v2 = (
            metadata_v2.get("secciones") or []
        )

        chunks_v1 = neo4j.get_document_chunks(
            nombre_v1,
            version_id=document_version1,
        )

        chunks_v2 = neo4j.get_document_chunks(
            nombre_v2,
            version_id=document_version2,
        )

    finally:
        neo4j.close()

        print(
            "[TIEMPO] Consulta Neo4j: "
            f"{tiempos.setdefault('neo4j', time.perf_counter() - inicio_neo4j):.2f} s"
        )

    if not chunks_v1:
        raise ValueError(
            "No se encontraron chunks para "
            f"la versión {document_version1}"
        )

    if not chunks_v2:
        raise ValueError(
            "No se encontraron chunks para "
            f"la versión {document_version2}"
        )

    textos_v1 = [
        chunk.get("texto") or ""
        for chunk in chunks_v1
    ]

    textos_v2 = [
        chunk.get("texto") or ""
        for chunk in chunks_v2
    ]

    if not secciones_v1:
        secciones_v1 = list(textos_v1)

    if not secciones_v2:
        secciones_v2 = list(textos_v2)

    contexto_v1 = construir_contexto_documental(
        secciones_v1
    )

    contexto_v2 = construir_contexto_documental(
        secciones_v2
    )

    print(
        "[CONTEXTO DOCUMENTAL] "
        f"V1={len(contexto_v1)} caracteres, "
        f"V2={len(contexto_v2)} caracteres"
    )

    print(
        "[SECCIONES] "
        f"V1={len(secciones_v1)}, "
        f"V2={len(secciones_v2)}"
    )

    print(f"Versión 1: {document_version1}")
    print(f"Versión 2: {document_version2}")
    print(f"Chunks versión 1: {len(textos_v1)}")
    print(f"Chunks versión 2: {len(textos_v2)}")

    # ========================================================
    # 2. COMPARAR FRAGMENTOS
    # ========================================================

    inicio_comparacion = time.perf_counter()

    cambios_detectados = compare_chunks(
        textos_v1,
        textos_v2,
    )

    print(
        "[TIEMPO] Comparación de fragmentos: "
        f"{tiempos.setdefault('emparejamiento', time.perf_counter() - inicio_comparacion):.2f} s"
    )

    print(
        "Cambios detectados inicialmente: "
        f"{len(cambios_detectados)}"
    )

    # ========================================================
    # 3. PREPARAR ANÁLISIS SEMÁNTICO
    # ========================================================

    inicio_analisis_total = time.perf_counter()

    entradas_lote = []

    for posicion, cambio in enumerate(
        cambios_detectados,
        start=1,
    ):
        texto_v1 = normalize_document_text(
            cambio.get("fragmento_version1")
            or cambio.get("texto_version1")
        )

        texto_v2 = normalize_document_text(
            cambio.get("fragmento_version2")
            or cambio.get("texto_version2")
        )

        entradas_lote.append({
            "id": posicion,
            "texto_version1": texto_v1,
            "texto_version2": texto_v2,
            "tipo_cambio": cambio.get(
                "tipo",
                "MODIFICADA"
            ),
        })

    # ========================================================
    # 4. ANÁLISIS SEMÁNTICO POR LOTES
    # ========================================================

    if entradas_lote:
        resultados_lote = analyze_changes_batch(
            entradas_lote,
            batch_size=4,
            max_workers=3,
        )
    else:
        resultados_lote = {}

    if not isinstance(resultados_lote, dict):
        resultados_lote = {}

    # ========================================================
    # 5. CONSTRUIR CAMBIOS INDIVIDUALES
    # ========================================================

    cambios_analizados = []
    claves_cambios = set()

    candidatos_sin_hallazgo = []
    candidatos_con_error = []

    for posicion, cambio in enumerate(
        cambios_detectados,
        start=1,
    ):

        print(
            f"Procesando cambio {posicion}/"
            f"{len(cambios_detectados)} por lotes"
        )

        tipo_cambio = cambio.get(
            "tipo",
            "MODIFICADA",
        )

        texto_version1 = normalize_document_text(
            cambio.get("texto_version1")
        )

        texto_version2 = normalize_document_text(
            cambio.get("texto_version2")
        )

        fragmento_version1 = normalize_document_text(
            cambio.get("fragmento_version1")
            or texto_version1
        )

        fragmento_version2 = normalize_document_text(
            cambio.get("fragmento_version2")
            or texto_version2
        )

        # ----------------------------------------------------
        # RECUPERAR RESULTADO DEL ANALIZADOR
        # ----------------------------------------------------

        analisis_lote = resultados_lote.get(
            posicion
        )

        if analisis_lote is None:
            analisis_lote = resultados_lote.get(
                str(posicion)
            )

        # Si no existe respuesta, es un error técnico.
        if not isinstance(analisis_lote, dict):

            analisis_lote = {
                "cambios": [],
                "error": (
                    "No se recibió un resultado válido "
                    "para este identificador."
                ),
            }

        error_analisis = analisis_lote.get("error")

        cambios_semanticos = analisis_lote.get(
            "cambios"
        )

        if not isinstance(cambios_semanticos, list):

            cambios_semanticos = []

            if not error_analisis:
                error_analisis = (
                    "El analizador devolvió una estructura "
                    "de cambios inválida."
                )

        # ----------------------------------------------------
        # CONSERVAR LOS FALLOS COMO PENDIENTES TÉCNICOS
        # ----------------------------------------------------

        if error_analisis:

            candidatos_con_error.append({
                "id": posicion,
                "tipo": tipo_cambio,
                "error": str(error_analisis),
            })

            analisis_pendiente = {
                "tipo_cambio": tipo_cambio,
                "elemento_afectado": "No determinado",
                "descripcion": (
                    "El análisis semántico no pudo "
                    "completarse por un error técnico."
                ),
                "impacto": "No determinado",
                "importancia": "BAJA",
                "error": str(error_analisis),
            }

            resultado = build_change_result(
                cambio=cambio,
                tipo_cambio=tipo_cambio,
                texto_version1=texto_version1,
                texto_version2=texto_version2,
                fragmento_version1=fragmento_version1,
                fragmento_version2=fragmento_version2,
                analisis=analisis_pendiente,
            )

            # Mantener el identificador de origen,
            # incluso si hay fragmentos repetidos.
            resultado["id_candidato"] = posicion

            cambios_analizados.append(resultado)

            continue

        # ----------------------------------------------------
        # RESPUESTA VÁLIDA SIN HALLAZGOS SEMÁNTICOS
        # ----------------------------------------------------

        if not cambios_semanticos:

            candidatos_sin_hallazgo.append({
                "id": posicion,
                "tipo": tipo_cambio,
            })

            print(
                f"[SIN HALLAZGO SEMANTICO] "
                f"ID={posicion} | Tipo={tipo_cambio}"
            )

            # No crear un cambio artificial.
            # Tampoco afirmar que las versiones
            # completas sean idénticas.
            continue

        # ----------------------------------------------------
        # CONSTRUIR LOS HALLAZGOS REALES
        # ----------------------------------------------------

        resultados_cambio = []

        for cambio_semantico in cambios_semanticos:

            if not isinstance(cambio_semantico, dict):
                continue

            if not is_relevant_semantic_change(
                cambio_semantico
            ):
                continue

            analisis_final = {
                "tipo_cambio": tipo_cambio,

                "elemento_afectado": (
                    cambio_semantico.get(
                        "elemento_afectado",
                        "No determinado",
                    )
                ),

                "descripcion": (
                    cambio_semantico.get(
                        "descripcion",
                        "No determinada",
                    )
                ),

                "impacto": (
                    cambio_semantico.get(
                        "impacto",
                        "No determinado",
                    )
                ),

                "importancia": (
                    cambio_semantico.get(
                        "importancia",
                        "BAJA",
                    )
                ),
            }

            resultado = build_change_result(
                cambio=cambio,
                tipo_cambio=tipo_cambio,
                texto_version1=texto_version1,
                texto_version2=texto_version2,
                fragmento_version1=fragmento_version1,
                fragmento_version2=fragmento_version2,
                analisis=analisis_final,
            )

            resultado["id_candidato"] = posicion

            resultados_cambio.append(resultado)

        # ----------------------------------------------------
        # SI EL FILTRO DESCARTÓ LOS HALLAZGOS DEL MODELO
        # ----------------------------------------------------

        if not resultados_cambio:

            candidatos_sin_hallazgo.append({
                "id": posicion,
                "tipo": tipo_cambio,
                "motivo": (
                    "Los resultados del analizador "
                    "no superaron el filtro de relevancia."
                ),
            })

            continue

        # ----------------------------------------------------
        # ELIMINAR DUPLICADOS EXACTOS
        # ----------------------------------------------------

        for resultado in resultados_cambio:

            clave = build_final_change_key(
                tipo_cambio=resultado.get("tipo", ""),
                fragmento_version1=resultado.get(
                    "fragmento_version1",
                    "",
                ),
                fragmento_version2=resultado.get(
                    "fragmento_version2",
                    "",
                ),
                analisis=resultado.get(
                    "analisis",
                    {},
                ),
            )

            if clave in claves_cambios:
                continue

            claves_cambios.add(clave)

            cambios_analizados.append(resultado)

    # ========================================================
    # DIAGNÓSTICO DE COBERTURA
    # ========================================================

    print(
        "[COBERTURA ANALISIS] "
        f"Candidatos={len(cambios_detectados)} | "
        f"Sin hallazgo={len(candidatos_sin_hallazgo)} | "
        f"Con error={len(candidatos_con_error)} | "
        f"Hallazgos conservados={len(cambios_analizados)}"
    )

    print(
        "[TIEMPO] Análisis semántico acumulado: "
        f"{tiempos.setdefault('analisis', time.perf_counter() - inicio_analisis_total):.2f} s"
    )

    print(
        "[ANÁLISIS] Hallazgos individuales: "
        f"{len(cambios_analizados)}"
    )
    
    # ========================================================
    # FILTRO EDITORIAL TEMPRANO
    # ========================================================

    total_analizados_original = len(cambios_analizados)

    cambios_editoriales_tempranos = []
    cambios_contenido_para_verificar = []

    for cambio in cambios_analizados:

        if es_cambio_exclusivamente_formal(cambio):

            editorial = dict(cambio)

            editorial["clasificacion"] = "EDITORIAL"

            editorial["motivo_clasificacion"] = (
                "Diferencia exclusivamente formal "
                "detectada antes de la verificación "
                "con OpenRouter."
            )

            cambios_editoriales_tempranos.append(
                editorial
            )

        else:

            cambios_contenido_para_verificar.append(
                cambio
            )

    cambios_analizados = (
        cambios_contenido_para_verificar
    )

    print(
        "[FILTRO TEMPRANO] "
        f"Analizados={total_analizados_original} | "
        f"Editoriales={len(cambios_editoriales_tempranos)} | "
        f"Para validación={len(cambios_analizados)}"
    )

    # ========================================================
    # 6. VALIDACIÓN DE DUPLICIDADES DOCUMENTALES
    # ========================================================

    cambios_verificados = []
    cambios_descartados_locales = []

    for cambio in cambios_analizados:

        tipo = cambio.get("tipo", "")

        duplicado = False

        if tipo == "AGREGADA":

            fragmento = cambio.get(
                "fragmento_version2",
                ""
            )

            duplicado = verificar_fragmento_existente(
                fragmento,
                secciones_v1,
            )

        elif tipo == "ELIMINADA":

            fragmento = cambio.get(
                "fragmento_version1",
                ""
            )

            duplicado = verificar_fragmento_existente(
                fragmento,
                secciones_v2,
            )

        if duplicado:

            descartado = dict(cambio)

            descartado["verificacion"] = {
                "estado": "DESCARTADO",
                "motivo": (
                    "El fragmento completo ya existe "
                    "textualmente en la otra versión."
                ),
                "evidencia_v1": "",
                "evidencia_v2": "",
            }

            cambios_descartados_locales.append(
                descartado
            )

            continue

        cambios_verificados.append(cambio)

    print(
        "[VALIDACIÓN DOCUMENTAL] "
        "Duplicidades exactas descartadas: "
        f"{len(cambios_descartados_locales)}"
    )

    # ========================================================
    # 7. SEPARAR HALLAZGOS SIN ANÁLISIS
    # ========================================================

    cambios_para_verificar = []
    pendientes_sin_analisis = []

    for cambio in cambios_verificados:

        
        if analisis_incompleto(cambio):

            analisis = cambio.get("analisis") or {}
            error = analisis.get("error")

            if error:
                motivo = (
                    "El análisis semántico falló por "
                    "un problema técnico. "
                    f"Detalle: {str(error)[:300]}"
                )
            else:
                motivo = (
                    "El análisis semántico no produjo "
                    "una descripción suficientemente "
                    "concreta para verificar este hallazgo."
                )

            pendiente = crear_cambio_pendiente(
                cambio,
                motivo,
            )

            pendientes_sin_analisis.append(
                pendiente
            )

        else:

            cambios_para_verificar.append(
                cambio
            )

    print(
        "[PREVERIFICACIÓN] "
        f"Para verificar={len(cambios_para_verificar)}, "
        f"Sin análisis={len(pendientes_sin_analisis)}"
    )

    # ========================================================
    # 8. VERIFICACIÓN CONTRA AMBAS VERSIONES
    # ========================================================

    inicio_verificacion = time.perf_counter()

    if cambios_para_verificar:

        resultado_verificacion = verificar_cambios_documentales(
            cambios=cambios_para_verificar,
            secciones_v1=secciones_v1,
            secciones_v2=secciones_v2,
            tamano_lote=4,
            max_workers=3,
        )

    else:

        resultado_verificacion = {
            "confirmados": [],
            "descartados": [],
            "pendientes": [],
        }

    cambios_confirmados = list(
        resultado_verificacion.get("confirmados") or []
    )

    cambios_descartados = (
        list(
            resultado_verificacion.get("descartados") or []
        )
        + cambios_descartados_locales
    )

    cambios_pendientes = (
        list(
            resultado_verificacion.get("pendientes") or []
        )
        + pendientes_sin_analisis
    )

    # ========================================================
    # 9. SEPARAR CAMBIOS EDITORIALES
    # ========================================================

    (
        cambios_confirmados,
        cambios_editoriales,
        pendientes_editoriales,
    ) = clasificar_cambios_editoriales(
        cambios_confirmados
    )
    
    cambios_editoriales = (
        cambios_editoriales_tempranos
        + cambios_editoriales
    )
    
    cambios_pendientes.extend(
        pendientes_editoriales
    )

    # ========================================================
    # 10. REGISTRAR PENDIENTES
    # ========================================================

    for numero, cambio in enumerate(
        cambios_pendientes,
        start=1,
    ):
        analisis = cambio.get("analisis") or {}
        verificacion = cambio.get("verificacion") or {}

        print(
            f"[PENDIENTE {numero}] "
            f"{cambio.get('tipo')} | "
            f"{analisis.get('elemento_afectado')} | "
            f"{str(verificacion.get('motivo', ''))[:200]}"
        )

    print(
        "[VERIFICACIÓN] "
        f"Confirmados={len(cambios_confirmados)}, "
        f"Descartados={len(cambios_descartados)}, "
        f"Pendientes={len(cambios_pendientes)}, "
        f"Editoriales={len(cambios_editoriales)}"
    )

    print(
        "[TIEMPO] Verificación documental: "
        f"{tiempos.setdefault('verificacion', time.perf_counter() - inicio_verificacion):.2f} s"
    )

    
    # ========================================================
    # 11. CONTADORES FINALES
    # ========================================================

    # Esta lista ya fue depurada por:
    # clasificar_cambios_editoriales().
    #
    # No aplicar un segundo filtro editorial.

    
    # ========================================================
    # PRECISIÓN DOCUMENTAL Y CONSERVACIÓN DE PENDIENTES
    # ========================================================

    cambios_finales = []
    pendientes_precision = []

    for cambio in cambios_confirmados:

        resultado_precision = revisar_precision_hallazgo(
            cambio
        )

        # Compatibilidad si la función devuelve
        # (cambio_revisado, motivos).
        if isinstance(resultado_precision, tuple):
            cambio_revisado = resultado_precision[0]
        else:
            cambio_revisado = resultado_precision

        if not isinstance(cambio_revisado, dict):
            raise TypeError(
                "La revisión de precisión debe devolver "
                "un diccionario de cambio."
            )

        estado = str(
            (
                cambio_revisado.get("verificacion")
                or {}
            ).get("estado") or ""
        ).strip().upper()

        if estado == "CONFIRMADO":
            cambios_finales.append(cambio_revisado)

        elif estado == "PENDIENTE_REVISION":
            pendientes_precision.append(
                cambio_revisado
            )

        else:
            raise ValueError(
                "Estado inesperado después de la "
                f"revisión de precisión: {estado}"
            )

    # No perder los hallazgos que requieren revisión.
    cambios_pendientes.extend(pendientes_precision)

    print(
        "[PRECISIÓN DOCUMENTAL] "
        f"Confirmados={len(cambios_finales)} | "
        f"Pendientes adicionales={len(pendientes_precision)} | "
        f"Pendientes totales={len(cambios_pendientes)}"
    )

        # ========================================================
    # CLASIFICACIÓN DE LA NATURALEZA DEL CAMBIO
    # ========================================================

    for cambio in cambios_finales:
        cambio["tipo_disposicion"] = (
            clasificar_tipo_disposicion(cambio)
        )

    print(
        "[TIPOS DE DISPOSICIÓN] "
        + str({
            categoria: sum(
                cambio.get("tipo_disposicion") == categoria
                for cambio in cambios_finales
            )
            for categoria in sorted({
                cambio.get("tipo_disposicion")
                for cambio in cambios_finales
            })
        })
    )

    # Comprobar que solo se publiquen como confirmados
    # hallazgos con ese estado de verificación.
    for indice, cambio in enumerate(
        cambios_finales,
        start=1,
    ):
        verificacion = cambio.get("verificacion") or {}

        estado = str(
            verificacion.get("estado") or ""
        ).strip().upper()

        if estado != "CONFIRMADO":
            raise RuntimeError(
                "Se encontró un hallazgo sin confirmación "
                "dentro de los cambios finales. "
                f"Índice={indice}, Estado={estado}"
            )

    numero_modificados = sum(
        cambio.get("tipo") == "MODIFICADA"
        for cambio in cambios_finales
    )

    numero_agregados = sum(
        cambio.get("tipo") == "AGREGADA"
        for cambio in cambios_finales
    )

    numero_eliminados = sum(
        cambio.get("tipo") == "ELIMINADA"
        for cambio in cambios_finales
    )

    total_confirmados = len(cambios_finales)

    if (
        numero_modificados
        + numero_agregados
        + numero_eliminados
    ) != total_confirmados:
        raise RuntimeError(
            "Los contadores por tipo no coinciden "
            "con los cambios confirmados."
        )

    resumen_contadores = summarize_change_counts(
        cambios_finales
    )

    # ========================================================
    # 12. GENERAR RESUMEN EJECUTIVO
    # ========================================================

    inicio_resumen = time.perf_counter()

    resumen_ejecutivo = generate_executive_summary(
        cambios_finales
    )

    if not isinstance(resumen_ejecutivo, dict):
        raise RuntimeError(
            "El generador del resumen ejecutivo "
            "no devolvió un diccionario válido."
        )

    total_resumido = resumen_ejecutivo.get(
        "total_cambios_confirmados_resumidos"
    )

    # Comprobar coherencia con la versión actualizada
    # de generate_executive_summary().
    if total_resumido is not None:

        if total_resumido != total_confirmados:

            print(
                "[ADVERTENCIA RESUMEN] "
                "El resumen no coincide con los cambios "
                "confirmados del comparador. "
                f"Comparador={total_confirmados} | "
                f"Resumen={total_resumido}"
            )

            # No publicar un resumen que contradiga
            # los contadores reales.
            resumen_ejecutivo = {
                "resumen": (
                    f"Se registraron {total_confirmados} "
                    "cambios confirmados por el proceso "
                    "de verificación documental: "
                    f"{numero_modificados} modificados, "
                    f"{numero_agregados} agregados y "
                    f"{numero_eliminados} eliminados."
                ),
                "cambios_principales": [],
                "otros_cambios": [],
                "aspectos_mantenidos": [],
                "nota_aspectos_mantenidos": (
                    "No se verificaron exhaustivamente "
                    "las disposiciones sin cambios."
                ),
                "implicaciones_usuario": [],
                "conclusion": (
                    "El resumen detallado no pudo validarse "
                    "contra los contadores del comparador. "
                    "Consulte los cambios confirmados y "
                    "sus evidencias documentales."
                ),
                "pendientes_revision": [],
                "origen": "local",
            }

    # Añadir información verificable del comparador.
    # Estas cantidades no deben ser inventadas por el LLM.
    resumen_ejecutivo["total_cambios_confirmados"] = (
        total_confirmados
    )

    resumen_ejecutivo["total_cambios_editoriales"] = len(
        cambios_editoriales
    )

    resumen_ejecutivo["total_cambios_descartados"] = len(
        cambios_descartados
    )

    resumen_ejecutivo["total_cambios_pendientes"] = len(
        cambios_pendientes
    )
        # Mejorar la introducción y la conclusión
    # sin realizar llamadas adicionales a OpenRouter.

    resumen_ejecutivo = enriquecer_resumen_ejecutivo(
        resumen_ejecutivo,
        cambios_finales,
    )
        # ========================================================
    # SÍNTESIS NARRATIVA CON DEEPSEEK
    # ========================================================

    resumen_ejecutivo = generar_sintesis_narrativa(
        resumen_ejecutivo,
        cambios_finales,
    )
    print(
        "[RESUMEN EJECUTIVO] "
        f"Confirmados={total_confirmados} | "
        f"Modificados={numero_modificados} | "
        f"Agregados={numero_agregados} | "
        f"Eliminados={numero_eliminados} | "
        f"Editoriales={len(cambios_editoriales)} | "
        f"Pendientes={len(cambios_pendientes)}"
    )

    print(
        "[TIEMPO] Generación del resumen ejecutivo: "
        f"{tiempos.setdefault('resumen', time.perf_counter() - inicio_resumen):.2f} s"
    )


    # ========================================================
    # 13. CONSTRUIR RESPUESTA FINAL
    # ========================================================

    resultado_final = {
        "version_1": document_version1,
        "version_2": document_version2,

        "numero_chunks_v1": len(textos_v1),
        "numero_chunks_v2": len(textos_v2),

        "total_cambios_detectados": len(
            cambios_detectados
        ),

        "total_hallazgos_analizados": total_analizados_original,
        
        # Diagnóstico de cobertura del analizador.
        "total_candidatos_sin_hallazgo": len(
            candidatos_sin_hallazgo
        ),

        "total_candidatos_con_error": len(
            candidatos_con_error
        ),

        "candidatos_sin_hallazgo": (
            candidatos_sin_hallazgo
        ),

        "errores_analisis": (
            candidatos_con_error
        ),

        "analisis_completo": (
            len(candidatos_con_error) == 0
        ),

        "total_cambios": len(
            cambios_finales
        ),

        "total_cambios_confirmados": len(
            cambios_finales
        ),

        "total_cambios_descartados": len(
            cambios_descartados
        ),

        "total_cambios_pendientes_verificacion": len(
            cambios_pendientes
        ),

        "total_cambios_editoriales": len(
            cambios_editoriales
        ),

        "total_cambios_identificados": (
            resumen_contadores["total_identificados"]
        ),

        "total_pendientes_revision": (
            len(cambios_pendientes)
            + resumen_contadores["total_pendientes_revision"]
        ),

        "total_cambios_conservados": (
            resumen_contadores["total_conservados"]
        ),

        "cambios_modificados": numero_modificados,
        "cambios_agregados": numero_agregados,
        "cambios_eliminados": numero_eliminados,

        "resumen_ejecutivo": resumen_ejecutivo,

        # Cambios confirmados: usados en el informe.
        "cambios": cambios_finales,

        # Cambios que requieren comprobación adicional.
        "cambios_pendientes_verificacion": (
            cambios_pendientes
        ),

        # Cambios descartados.
        "cambios_descartados": cambios_descartados,

        # Cambios editoriales separados del informe.
        "cambios_editoriales": cambios_editoriales,
    }

    # ========================================================
    # 14. REGISTRO FINAL
    # ========================================================

    print("\n========================================")
    print("COMPARACIÓN FINALIZADA")

    print(
        f"Total detectados: {len(cambios_detectados)}"
    )

    print(
        f"Hallazgos analizados: {len(cambios_analizados)}"
    )

    print(
        f"Confirmados: {len(cambios_finales)}"
    )

    print(
        f"Descartados: {len(cambios_descartados)}"
    )

    print(
        f"Pendientes: {len(cambios_pendientes)}"
    )

    print(
        f"Editoriales: {len(cambios_editoriales)}"
    )

    print(f"Modificados: {numero_modificados}")
    print(f"Agregados: {numero_agregados}")
    print(f"Eliminados: {numero_eliminados}")

    print(
        "[TIEMPO] TIEMPO TOTAL: "
        f"{time.perf_counter() - inicio_total:.2f} s"
    )

    print("========================================\n")

    # ========================================================
    # DIAGNÓSTICO FINAL DE RENDIMIENTO
    # ========================================================

    tiempo_total = time.perf_counter() - inicio_total

    tiempo_medido = sum(tiempos.values())

    print("\n========== DIAGNÓSTICO DE RENDIMIENTO ==========")

    for etapa, duracion in tiempos.items():

        porcentaje = (
            (duracion / tiempo_total) * 100
            if tiempo_total > 0
            else 0
        )

        print(
            f"{etapa.upper()}: "
            f"{duracion:.2f} s "
            f"({porcentaje:.1f}%)"
        )

    print(
        "OTRAS OPERACIONES: "
        f"{max(0, tiempo_total - tiempo_medido):.2f} s"
    )

    print(f"TOTAL: {tiempo_total:.2f} s")

    if tiempos:

        cuello_botella = max(
            tiempos,
            key=tiempos.get,
        )

        print(
            "MAYOR CUELLO DE BOTELLA: "
            f"{cuello_botella.upper()}"
        )

    print("================================================\n")

    return resultado_final
