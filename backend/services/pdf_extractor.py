
import re
import unicodedata
from pathlib import Path

import pdfplumber


# ============================================================
# LIMPIEZA CONSERVADORA DEL TEXTO
# ============================================================

def limpiar_texto_pdf(texto: str) -> str:
    """
    Limpia caracteres de control y espacios innecesarios.

    No reescribe palabras.
    No añade obligaciones ni contenido.
    No elimina cláusulas o encabezados.
    """

    if not texto:
        return ""

    texto = str(texto)

    # Normalizar caracteres invisibles habituales.
    texto = texto.replace("\ufeff", "")
    texto = texto.replace("\u200b", "")
    texto = texto.replace("\u00ad", "")
    texto = texto.replace("\u00a0", " ")

    # Normalizar saltos de línea.
    texto = texto.replace("\r\n", "\n")
    texto = texto.replace("\r", "\n")

    # Eliminar espacios laterales sin juntar palabras.
    lineas = []

    for linea in texto.split("\n"):
        linea = linea.strip()
        linea = re.sub(r"[ \t]+", " ", linea)
        lineas.append(linea)

    texto = "\n".join(lineas)

    # Evitar bloques excesivos de líneas vacías.
    texto = re.sub(r"\n{3,}", "\n\n", texto)

    return texto.strip()


# ============================================================
# EVALUACIÓN BÁSICA DE CALIDAD DE EXTRACCIÓN
# ============================================================

def evaluar_calidad_extraccion(texto: str) -> float:
    """
    Calcula una puntuación heurística de legibilidad.

    No determina si el contenido es jurídicamente correcto.

    Penaliza textos con demasiadas palabras
    alfabéticas excepcionalmente largas, que pueden
    indicar errores al unir palabras del PDF.
    """

    if not texto or not texto.strip():
        return float("-inf")

    palabras = re.findall(
        r"[^\W\d_]+",
        texto,
        flags=re.UNICODE,
    )

    if not palabras:
        return float("-inf")

    cantidad_palabras = len(palabras)

    palabras_muy_largas = sum(
        1
        for palabra in palabras
        if len(palabra) >= 28
    )

    letras_aisladas = sum(
        1
        for palabra in palabras
        if len(palabra) == 1
    )

    proporcion_largas = (
        palabras_muy_largas / cantidad_palabras
    )

    proporcion_aisladas = (
        letras_aisladas / cantidad_palabras
    )

    # Puntuación de diagnóstico y selección
    # de configuraciones, no de validez documental.
    return (
        100.0
        - 150.0 * proporcion_largas
        - 15.0 * proporcion_aisladas
    )


# ============================================================
# EXTRAER TEXTO DE UNA PÁGINA
# ============================================================

def extraer_texto_pagina(pagina) -> str:
    """
    Prueba diferentes tolerancias horizontales.

    La configuración alternativa solo se selecciona
    si ofrece una mejora clara de legibilidad y
    conserva aproximadamente el contenido extraído.

    Evita intentar separar palabras mediante
    sustituciones arbitrarias.
    """

    configuraciones = [
        {"x_tolerance": 2, "y_tolerance": 3},
        {"x_tolerance": 1, "y_tolerance": 3},
        {"x_tolerance": 3, "y_tolerance": 3},
    ]

    alternativas = []

    for indice, configuracion in enumerate(
        configuraciones
    ):

        try:
            texto = pagina.extract_text(
                layout=False,
                **configuracion,
            )

        except Exception as error:
            print(
                "[PDF] Error en configuración "
                f"{indice + 1}: "
                f"{type(error).__name__}: {error}"
            )
            continue

        texto = limpiar_texto_pdf(texto or "")

        if not texto:
            continue

        alternativas.append({
            "texto": texto,
            "puntuacion": evaluar_calidad_extraccion(
                texto
            ),
            "configuracion": configuracion,
        })

    if not alternativas:
        return ""

    # La primera configuración es el respaldo.
    referencia = alternativas[0]

    mejor = referencia

    longitud_referencia = len(
        referencia["texto"]
    )

    for alternativa in alternativas[1:]:

        longitud_alternativa = len(
            alternativa["texto"]
        )

        # No elegir una alternativa que haya perdido
        # una parte importante del contenido extraído.
        if (
            longitud_referencia > 0
            and longitud_alternativa
            < longitud_referencia * 0.90
        ):
            continue

        # Cambiar solamente cuando existe una mejora
        # clara de la puntuación heurística.
        if (
            alternativa["puntuacion"]
            > mejor["puntuacion"] + 2.0
        ):
            mejor = alternativa

    return mejor["texto"]


# ============================================================
# EXTRACCIÓN PRINCIPAL DE PDF
# ============================================================

def extraer_pdf(ruta_pdf: str) -> str:
    """
    Extrae texto de todas las páginas de un PDF.

    Características:
    - Conserva el orden de las páginas.
    - Conserva los saltos de línea.
    - Separa páginas con líneas vacías.
    - Prueba tolerancias de extracción.
    - No inventa texto para páginas escaneadas.
    - Detecta PDFs sin texto extraíble.

    Devuelve una cadena para mantener compatibilidad
    con el resto del backend.
    """

    ruta = Path(ruta_pdf)

    if not ruta.is_file():
        raise FileNotFoundError(
            f"No se encontró el PDF: {ruta}"
        )

    paginas_extraidas = []
    paginas_sin_texto = []

    try:

        with pdfplumber.open(str(ruta)) as pdf:

            total_paginas = len(pdf.pages)

            if total_paginas == 0:
                raise ValueError(
                    "El PDF no contiene páginas."
                )

            print(
                "[PDF] Iniciando extracción: "
                f"{ruta.name} | "
                f"Páginas={total_paginas}"
            )

            for numero, pagina in enumerate(
                pdf.pages,
                start=1,
            ):

                texto_pagina = extraer_texto_pagina(
                    pagina
                )

                if not texto_pagina:

                    paginas_sin_texto.append(
                        numero
                    )

                    print(
                        f"[PDF] Página {numero}: "
                        "sin texto extraíble."
                    )

                    continue

                paginas_extraidas.append(
                    texto_pagina
                )

                print(
                    f"[PDF] Página {numero}: "
                    f"{len(texto_pagina)} caracteres."
                )

    except ValueError:
        raise

    except Exception as error:
        raise RuntimeError(
            "No se pudo extraer el contenido del PDF. "
            f"Detalle: {type(error).__name__}: {error}"
        ) from error

    # No presentar un documento parcialmente leído
    # como si la extracción estuviera completa.
    if paginas_sin_texto:

        print(
            "[PDF] ADVERTENCIA: páginas sin texto "
            f"extraíble: {paginas_sin_texto}. "
            "Puede ser necesario OCR."
        )

    if not paginas_extraidas:

        raise ValueError(
            "No se encontró texto extraíble en el PDF. "
            "Puede ser un documento escaneado "
            "o compuesto por imágenes. "
            "Se necesita una etapa de OCR."
        )

    # Mantener la separación entre páginas.
    texto_final = "\n\n".join(
        paginas_extraidas
    ).strip()

    print(
        "[PDF] Extracción finalizada | "
        f"Caracteres={len(texto_final)} | "
        f"Páginas con texto={len(paginas_extraidas)} | "
        f"Páginas sin texto={len(paginas_sin_texto)}"
    )

    return texto_final


# ============================================================
# EXTRACCIÓN DE METADATOS
# ============================================================

def extraer_metadatos_documento(
    texto: str,
    nombre_archivo: str = "Documento",
) -> dict:
    """
    Detecta título y fecha de vigencia cuando están
    explícitamente identificados en el documento.

    No presupone que la primera fecha encontrada
    sea la fecha de vigencia.

    Mantiene las claves utilizadas por el backend:
    titulo, fecha_vigencia y nombre_generado.
    """

    texto = limpiar_texto_pdf(
        texto or ""
    )

    lineas = [
        re.sub(r"\s+", " ", linea).strip(" \t|:-")
        for linea in texto.splitlines()
    ]

    lineas = [
        linea
        for linea in lineas
        if linea
    ]

    titulo = None
    fecha = None

    # ========================================================
    # 1. RECONOCER FECHAS
    # ========================================================

    meses = (
        r"enero|febrero|marzo|abril|mayo|junio|"
        r"julio|agosto|septiembre|setiembre|"
        r"octubre|noviembre|diciembre|"
        r"january|february|march|april|may|"
        r"june|july|august|september|"
        r"october|november|december"
    )

    patron_fecha = (
        rf"(?:"
        rf"\d{{1,2}}\s+de\s+(?:{meses})"
        rf"(?:\s+de)?\s+\d{{4}}"
        rf"|(?:{meses})\s+\d{{1,2}},?\s+\d{{4}}"
        rf"|\d{{1,2}}\s+(?:{meses})\s+\d{{4}}"
        rf"|\d{{4}}-\d{{1,2}}-\d{{1,2}}"
        rf"|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{4}}"
        rf")"
    )

    # Se busca la fecha asociada expresamente
    # con la entrada en vigor o vigencia.
    patrones_vigencia = [
        rf"en\s+vigencia\s+a\s+partir\s+del\s*[:\-]?\s*({patron_fecha})",
        rf"vigente\s+desde\s+(?:el\s+)?({patron_fecha})",
        rf"fecha\s+de\s+vigencia\s*[:\-]?\s*({patron_fecha})",
        rf"fecha\s+de\s+entrada\s+en\s+vigor\s*[:\-]?\s*({patron_fecha})",
        rf"entra\s+en\s+vigor\s+(?:el\s+)?({patron_fecha})",
        rf"effective\s+as\s+of\s*[:\-]?\s*({patron_fecha})",
        rf"effective\s+date\s*[:\-]?\s*({patron_fecha})",
        rf"effective\s+from\s*[:\-]?\s*({patron_fecha})",
        rf"takes?\s+effect\s+(?:on\s+)?({patron_fecha})",
    ]

    texto_inicial = "\n".join(
        lineas[:120]
    )

    for patron in patrones_vigencia:

        coincidencia = re.search(
            patron,
            texto_inicial,
            flags=re.IGNORECASE,
        )

        if coincidencia:

            fecha = coincidencia.group(1).strip()
            break

    # No utilizar una fecha sin etiqueta como
    # fecha de vigencia.
    #
    # Si no está explícita, fecha permanece None.

    # ========================================================
    # 2. RECONOCER TÍTULO
    # ========================================================

    palabras_no_titulo = (
        "en vigencia",
        "vigente desde",
        "fecha de vigencia",
        "effective date",
        "effective as of",
        "effective from",
        "last updated",
        "última actualización",
        "table of contents",
        "tabla de contenido",
        "http://",
        "https://",
        "versiones anteriores",
    )

    patron_uuid = (
        r"\b[0-9a-f]{8}-"
        r"(?:[0-9a-f]{4}-){3}"
        r"[0-9a-f]{12}\b"
    )

    patron_titulo = (
        r"\b("
        r"condiciones|términos|terminos|"
        r"servicio|services|terms|agreement|"
        r"política|politica|privacy|"
        r"acuerdo|contrato|"
        r"reglamento|manual|informe|report|"
        r"procedimiento|procedure|"
        r"guía|guia|guide|"
        r"normativa|documento|document"
        r")\b"
    )

    for linea in lineas[:30]:

        normalizada = linea.casefold()

        if any(
            palabra in normalizada
            for palabra in palabras_no_titulo
        ):
            continue

        if re.search(
            patron_fecha,
            linea,
            flags=re.IGNORECASE,
        ):
            continue

        if re.search(
            patron_uuid,
            linea,
            flags=re.IGNORECASE,
        ):
            continue

        if len(linea) < 8 or len(linea) > 140:
            continue

        if len(linea.split()) > 18:
            continue

        if (
            linea.isupper()
            or re.search(
                patron_titulo,
                linea,
                flags=re.IGNORECASE,
            )
        ):

            titulo = linea
            break

    # ========================================================
    # 3. RESPALDO DEL TÍTULO
    # ========================================================

    nombre_original = Path(
        nombre_archivo
    ).name.strip()

    if not titulo:

        titulo = (
            Path(nombre_archivo).stem.strip()
            or "Documento"
        )

    titulo = re.sub(
        r"\s+",
        " ",
        titulo,
    ).strip(" .:-")

    # No aplicar .capitalize() automáticamente:
    # podría modificar siglas y nombres propios.
    if not titulo:
        titulo = "Documento"

    nombre_generado = (
        nombre_original
        if (
            nombre_original
            and nombre_original != "Documento"
        )
        else titulo
    )

    return {
        "titulo": titulo,
        "fecha_vigencia": fecha,
        "nombre_generado": nombre_generado,
    }
