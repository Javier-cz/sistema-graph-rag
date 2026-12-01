
import re
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter


# ============================================================
# CONFIGURACIÓN
# ============================================================

DEFAULT_CHUNK_SIZE = 1000
DEFAULT_CHUNK_OVERLAP = 0

SEPARATORS = [
    "\n\n",
    "\n",
    ". ",
    "; ",
    ", ",
    " ",
    "",
]


# ============================================================
# LIMPIEZA CONSERVADORA
# ============================================================

def clean_text(text: str) -> str:
    """
    Limpia ruido sin eliminar contenido documental.

    Conserva los saltos de línea y no reconstruye
    palabras que hayan sido extraídas incorrectamente.
    """

    if not text:
        return ""

    text = str(text)

    text = text.replace("\x00", "")
    text = text.replace("\ufeff", "")
    text = text.replace("\u200b", "")
    text = text.replace("\u00a0", " ")

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    text = re.sub(r"[ \t]+", " ", text)

    text = "\n".join(
        linea.strip()
        for linea in text.split("\n")
    )

    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def normalize_text(text: str) -> str:
    """
    Normalización conservadora.

    No altera negaciones, cifras, condiciones
    ni palabras originales.
    """

    if not text:
        return ""

    text = clean_text(text)

    text = re.sub(
        r"[ \t]+([,.!?;:])",
        r"\1",
        text,
    )

    return text.strip()


# ============================================================
# ENCABEZADOS NUMERADOS
# ============================================================

def es_encabezado_numerado(linea: str) -> bool:
    """
    Reconoce encabezados como:

    1. Introducción
    2.1 Tratamiento de datos
    2.1.3. Restricciones
    3) Responsabilidades

    No interpreta una cifra aislada como encabezado.
    """

    if not linea:
        return False

    linea = linea.strip()

    patron = (
        r"^\d{1,3}"
        r"(?:\.\d{1,3})*"
        r"[.)]?"
        r"\s+"
        r"\S+"
    )

    if not re.match(patron, linea):
        return False

    # Evitar clasificar párrafos completos como títulos.
    if len(linea) > 150:
        return False

    return True


# ============================================================
# ENCABEZADOS NO NUMERADOS
# ============================================================

def detectar_titulo_disposicion(linea: str) -> str:
    """
    Busca un título breve al principio de una línea.

    Ejemplos:

    Usage Limits. Employee App is licensed...
    Disclaimer. AI Outputs are generated...
    No training of third party AI models. Staffbase...

    Es una heurística documental general.

    No interpreta el título como prueba de una
    obligación ni determina efectos jurídicos.
    """

    if not linea:
        return ""

    linea = linea.strip()

    if not linea:
        return ""

    # Los encabezados numerados se manejan aparte.
    if es_encabezado_numerado(linea):
        return ""

    # Caso de título seguido de contenido en la
    # misma línea.
    coincidencia = re.match(
        r"^([^.!?\n]{3,90})\.\s+(.+)$",
        linea,
    )

    if not coincidencia:
        return ""

    titulo = coincidencia.group(1).strip()
    contenido = coincidencia.group(2).strip()

    palabras = titulo.split()

    if not 1 <= len(palabras) <= 12:
        return ""

    if len(contenido) < 20:
        return ""

    if not titulo[0].isupper():
        return ""

    # Evitar tomar oraciones normativas completas
    # como si fueran títulos.
    verbos_normativos = {
        "shall",
        "should",
        "must",
        "will",
        "may",
        "deberá",
        "deberán",
        "debe",
        "deben",
        "podrá",
        "podrán",
        "tendrá",
        "tendrán",
    }

    palabras_titulo = {
        palabra.casefold().strip("():,;")
        for palabra in palabras
    }

    if palabras_titulo & verbos_normativos:
        return ""

    return titulo + "."


# ============================================================
# DIVISIÓN POR SECCIONES
# ============================================================

def dividir_por_secciones(texto: str) -> list[str]:
    """
    Conserva las secciones numeradas completas.

    Esta representación se mantiene especialmente
    para la reconstrucción documental y la
    verificación contra ambas versiones.
    """

    texto = clean_text(texto)

    if not texto:
        return []

    secciones = []
    bloque_actual = []

    for linea in texto.splitlines():

        if (
            es_encabezado_numerado(linea)
            and bloque_actual
        ):
            contenido = "\n".join(
                bloque_actual
            ).strip()

            if contenido:
                secciones.append(contenido)

            bloque_actual = [linea]

        else:
            bloque_actual.append(linea)

    contenido = "\n".join(
        bloque_actual
    ).strip()

    if contenido:
        secciones.append(contenido)

    return secciones


# ============================================================
# DIVISIÓN POR BLOQUES DOCUMENTALES
# ============================================================


def dividir_por_disposiciones(texto: str) -> list[str]:
    """
    Segmenta documentos en bloques lógicos.

    Reconoce:
    - Secciones numeradas.
    - Apartados titulados no numerados.
    - Párrafos introductorios.
    - Continuaciones de líneas dentro de una misma cláusula.

    Evita considerar automáticamente cada línea
    que contiene un punto como un nuevo apartado.

    Es una heurística general, no un clasificador
    específico de un documento o empresa.
    """

    texto = clean_text(texto)

    if not texto:
        return []

    secciones = dividir_por_secciones(texto)

    disposiciones = []

    for seccion in secciones:

        lineas = seccion.splitlines()
        bloque_actual = []

        for indice, linea in enumerate(lineas):

            linea = linea.strip()

            if not linea:
                continue

            es_numerado = es_encabezado_numerado(
                linea
            )

            titulo = detectar_titulo_disposicion(
                linea
            )

            # ============================================
            # EXAMINAR EL CONTEXTO PRECEDENTE
            # ============================================

            anterior = ""

            if indice > 0:
                anterior = lineas[indice - 1].strip()

            # Una línea anterior vacía indica
            # un posible límite de párrafo.
            limite_parrafo = (
                indice == 0
                or not anterior
            )

            # Una oración anterior terminada también
            # permite considerar un nuevo apartado.
            fin_oracion_anterior = bool(
                re.search(
                    r'[.!?]["”’\')\]]?$',
                    anterior,
                )
            )

            # Un encabezado numerado puede preceder
            # inmediatamente a un apartado titulado.
            anterior_numerado = (
                es_encabezado_numerado(anterior)
            )

            # No basta con que la línea actual tenga
            # una frase seguida de punto.
            # Debe existir alguna señal estructural.
            titulo_valido = bool(
                titulo
                and (
                    limite_parrafo
                    or fin_oracion_anterior
                    or anterior_numerado
                )
            )

            nuevo_bloque = bool(
                es_numerado
                or titulo_valido
            )

            # ============================================
            # CERRAR BLOQUE PRECEDENTE
            # ============================================

            if nuevo_bloque and bloque_actual:

                contenido = "\n".join(
                    bloque_actual
                ).strip()

                if contenido:
                    disposiciones.append(
                        contenido
                    )

                bloque_actual = []

            bloque_actual.append(linea)

        # ================================================
        # CONSERVAR EL ÚLTIMO BLOQUE DE LA SECCIÓN
        # ================================================

        if bloque_actual:

            contenido = "\n".join(
                bloque_actual
            ).strip()

            if contenido:
                disposiciones.append(
                    contenido
                )

    return disposiciones



# ============================================================
# DIVISIÓN DE BLOQUES GRANDES
# ============================================================

def dividir_bloque_grande(
    bloque: str,
    chunk_size: int,
) -> list[str]:
    """
    Divide bloques demasiado extensos.

    Prefiere límites de párrafo u oración,
    pero admite división por caracteres cuando
    ningún otro separador permite cumplir el límite.

    No añade texto que no esté en el original.
    """

    bloque = str(bloque or "").strip()

    if not bloque:
        return []

    if chunk_size <= 0:
        raise ValueError(
            "chunk_size debe ser mayor que cero."
        )

    if len(bloque) <= chunk_size:
        return [bloque]

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=0,
        separators=SEPARATORS,
        length_function=len,
        keep_separator=True,
        strip_whitespace=True,
    )

    # Conservar el encabezado inicial junto
    # con la primera parte del contenido.
    lineas = bloque.splitlines()

    primera_linea = (
        lineas[0].strip()
        if lineas
        else ""
    )

    tiene_encabezado = (
        es_encabezado_numerado(primera_linea)
        or bool(
            detectar_titulo_disposicion(
                primera_linea
            )
        )
    )

    # Los títulos no numerados que comparten
    # línea con el contenido permanecen íntegros
    # dentro del texto, para no perder palabras.
    if not tiene_encabezado:
        return splitter.split_text(bloque)

    # Si hay texto y encabezado en una sola línea,
    # dejar que el separador de oraciones decida.
    if len(lineas) <= 1:
        return splitter.split_text(bloque)

    encabezado = primera_linea
    cuerpo = "\n".join(
        lineas[1:]
    ).strip()

    if not cuerpo:
        return splitter.split_text(bloque)

    disponible = (
        chunk_size - len(encabezado) - 1
    )

    if disponible < 100:
        return splitter.split_text(bloque)

    splitter_primero = RecursiveCharacterTextSplitter(
        chunk_size=disponible,
        chunk_overlap=0,
        separators=SEPARATORS,
        length_function=len,
        keep_separator=True,
        strip_whitespace=True,
    )

    partes = splitter_primero.split_text(cuerpo)

    if not partes:
        return [encabezado]

    # La primera parte conserva el encabezado.
    resultado = [
        encabezado + "\n" + partes[0]
    ]

    # Las siguientes partes se vuelven a dividir
    # usando el tamaño completo, para no imponer
    # un límite innecesariamente pequeño.
    resto = "\n".join(partes[1:]).strip()

    if resto:
        resultado.extend(
            splitter.split_text(resto)
        )

    return resultado


# ============================================================
# CONSTRUCCIÓN DE CHUNKS
# ============================================================

def split_into_chunks(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """
    Construye chunks siguiendo bloques documentales.

    A diferencia del método anterior, no agrupa
    automáticamente dos disposiciones diferentes
    en un mismo chunk.

    Si una disposición es demasiado larga, se
    divide conservando su orden.

    chunk_overlap se mantiene como argumento por
    compatibilidad, pero no se utiliza.
    """

    if not text or not str(text).strip():
        return []

    try:
        chunk_size = int(chunk_size)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "chunk_size debe ser un entero."
        ) from error

    if chunk_size <= 0:
        raise ValueError(
            "chunk_size debe ser mayor que cero."
        )

    _ = chunk_overlap

    texto = normalize_text(
        clean_text(text)
    )

    disposiciones = dividir_por_disposiciones(
        texto
    )

    if not disposiciones:
        return []

    chunks = []

    for disposicion in disposiciones:

        if not disposicion.strip():
            continue

        if len(disposicion) <= chunk_size:

            chunks.append(
                disposicion.strip()
            )

        else:

            fragmentos = dividir_bloque_grande(
                disposicion,
                chunk_size,
            )

            chunks.extend(
                fragmento.strip()
                for fragmento in fragmentos
                if fragmento.strip()
            )

    return chunks


# ============================================================
# PREPROCESAMIENTO COMPLETO
# ============================================================

def preprocess_document(text: str) -> dict[str, Any]:
    """
    Preprocesa el contenido de un documento.

    Conserva las claves originales para los
    módulos que ya consumen esta función.

    Agrega un nuevo nivel de bloques documentales
    con sus recuentos.
    """

    texto_original = text or ""

    texto_limpio = clean_text(
        texto_original
    )

    texto_normalizado = normalize_text(
        texto_limpio
    )

    # Secciones amplias para reconstrucción
    # del documento completo.
    secciones = dividir_por_secciones(
        texto_normalizado
    )

    # Bloques más específicos para recuperar
    # contenido y localizar cambios.
    disposiciones = dividir_por_disposiciones(
        texto_normalizado
    )

    # Chunks derivados de bloques documentales.
    chunks = split_into_chunks(
        texto_normalizado,
        chunk_size=DEFAULT_CHUNK_SIZE,
        chunk_overlap=DEFAULT_CHUNK_OVERLAP,
    )

    return {
        "texto_original": texto_original,
        "texto_limpio": texto_limpio,
        "texto_normalizado": texto_normalizado,

        "chunks": chunks,
        "numero_chunks": len(chunks),

        "secciones": secciones,
        "numero_secciones": len(secciones),

        # Información adicional para una futura
        # comparación más precisa por disposiciones.
        "disposiciones": disposiciones,
        "numero_disposiciones": len(disposiciones),
    }
