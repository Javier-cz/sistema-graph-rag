
import json
import os
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
from time import perf_counter

from dotenv import load_dotenv
from openai import OpenAI


# ============================================================
# CONFIGURACIÓN
# ============================================================

load_dotenv()

MODEL_NAME = os.getenv(
    "OPENROUTER_MODEL",
    "deepseek/deepseek-v3.2",
)

OPENROUTER_BASE_URL = os.getenv(
    "OPENROUTER_BASE_URL",
    "https://openrouter.ai/api/v1",
)

OPENROUTER_TIMEOUT = float(
    os.getenv("OPENROUTER_TIMEOUT", "90")
)

VERIFIER_MAX_TOKENS = int(
    os.getenv("VERIFIER_MAX_TOKENS", "4000")
)

VERIFIER_MAX_RETRIES = int(
    os.getenv("VERIFIER_MAX_RETRIES", "1")
)

VERIFIER_CONTEXT_CHARS = int(
    os.getenv("VERIFIER_CONTEXT_CHARS", "4500")
)

ESTADOS = {
    "CONFIRMADO",
    "DESCARTADO",
    "PENDIENTE_REVISION",
}

TIPOS = {
    "MODIFICADA",
    "AGREGADA",
    "ELIMINADA",
}


# ============================================================
# NORMALIZACIÓN DE TEXTO
# ============================================================

def normalizar(texto):
    """
    Normaliza texto para verificar citas documentales.

    Corrige diferencias de espacios, comillas,
    guiones Unicode y algunos errores de extracción.

    No elimina negaciones ni modifica palabras.
    """

    if texto is None:
        return ""

    texto = unicodedata.normalize(
        "NFKC",
        str(texto),
    )

    texto = texto.replace("\u00ad", "")
    texto = texto.replace("\u200b", "")
    texto = texto.replace("\ufeff", "")

    # Corregir palabras partidas por salto de línea.
    texto = re.sub(
        r"(?<=\w)-[ \t]*\r?\n[ \t]*(?=\w)",
        "",
        texto,
    )

    # Normalizar comillas.
    for caracter in (
        "‘", "’", "ʼ", "＇", "´", "`"
    ):
        texto = texto.replace(caracter, "'")

    for caracter in (
        "“", "”", "„", "«", "»"
    ):
        texto = texto.replace(caracter, '"')

    # Normalizar guiones.
    for caracter in (
        "‐", "‑", "‒", "–", "—", "−"
    ):
        texto = texto.replace(caracter, "-")
        # Normalizar números redundantes entre paréntesis.
    # Ejemplo: "six (6)" -> "six".
    # Solo se elimina el número cuando coincide con
    # su representación escrita en inglés.

    numeros_ingles = {
        "zero": 0,
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
        "eleven": 11,
        "twelve": 12,
    }

    def normalizar_numero(match):
        palabra = match.group(1)
        numero = int(match.group(2))

        if numeros_ingles.get(palabra.lower()) == numero:
            return palabra

        return match.group(0)

    texto = re.sub(
        r"\b([A-Za-z]+)\s*\(\s*(\d+)\s*\)",
        normalizar_numero,
        texto,
        flags=re.IGNORECASE,
    )
    texto = re.sub(r"\s+", " ", texto)

    return texto.strip().casefold()


# ============================================================
# VERIFICACIÓN DE EVIDENCIA TEXTUAL
# ============================================================


def evidencia_existe(cita, documento):
    """
    Comprueba que una cita esté respaldada
    por el texto de la versión documental.

    Primero intenta una coincidencia textual
    con normalización conservadora.

    Como segunda opción, compara secuencias
    completas de palabras en el mismo orden,
    ignorando únicamente puntuación.

    No utiliza embeddings, similitud aproximada
    ni reconstrucción de palabras ausentes.
    """

    cita_normalizada = normalizar(cita)
    documento_normalizado = normalizar(documento)

    if not cita_normalizada:
        return False

    if not documento_normalizado:
        return False

    if len(cita_normalizada) < 12:
        return False

    # ========================================================
    # 1. COINCIDENCIA TEXTUAL NORMALIZADA
    # ========================================================

    if cita_normalizada in documento_normalizado:
        return True

    # ========================================================
    # 2. NORMALIZAR ESPACIOS JUNTO A PUNTUACIÓN
    # ========================================================

    def limpiar_puntuacion(texto):
        texto = re.sub(
            r"\s+([,.;:!?])",
            r"\1",
            texto,
        )

        texto = re.sub(
            r"([(\[{])\s+",
            r"\1",
            texto,
        )

        texto = re.sub(
            r"\s+([)\]}])",
            r"\1",
            texto,
        )

        return texto

    cita_limpia = limpiar_puntuacion(
        cita_normalizada
    )

    documento_limpio = limpiar_puntuacion(
        documento_normalizado
    )

    if cita_limpia in documento_limpio:
        return True

    # ========================================================
    # 3. COINCIDENCIA CONSERVADORA POR PALABRAS
    # ========================================================

    # Esta opción sirve para diferencias de signos
    # de puntuación y separadores, no para aceptar
    # paráfrasis como citas literales.

    palabras_cita = re.findall(
        r"\w+",
        cita_normalizada,
        flags=re.UNICODE,
    )

    palabras_documento = re.findall(
        r"\w+",
        documento_normalizado,
        flags=re.UNICODE,
    )

    # Permitir citas breves cuando exista una
    # secuencia textual completa y consecutiva.
    #
    # Esta comprobación no acepta palabras sueltas
    # ni coincidencias aproximadas.

    if len(palabras_cita) < 4:
        return False

    if len(cita_normalizada) < 20:
        return False

    if len(palabras_cita) > len(palabras_documento):
        return False

    # Exigir la secuencia completa y consecutiva.
    # No basta compartir palabras aisladas.

    cantidad = len(palabras_cita)

    primera = palabras_cita[0]

    for indice, palabra in enumerate(
        palabras_documento
    ):

        if palabra != primera:
            continue

        if (
            palabras_documento[
                indice:indice + cantidad
            ]
            == palabras_cita
        ):
            return True

    return False



# ============================================================
# OBTENER FRAGMENTOS RELEVANTES
# ============================================================

def obtener_contexto_relevante(
    documento,
    cambio,
    version,
    max_caracteres=VERIFIER_CONTEXT_CHARS,
):
    """
    Selecciona contenido documental relevante para un cambio.

    Prioriza fragmentos que compartan contenido con el
    hallazgo, conservando contexto antes y después.

    Esta selección es una optimización. Cuando se utiliza,
    las afirmaciones de ausencia en otras secciones deben
    permanecer pendientes si no existe evidencia suficiente.
    """

    if not documento:
        return ""

    if len(documento) <= max_caracteres:
        return documento

    analisis = cambio.get("analisis") or {}

    elemento = str(
        analisis.get("elemento_afectado") or ""
    )

    descripcion = str(
        analisis.get("descripcion") or ""
    )

    if version == 1:
        fragmento = (
            cambio.get("fragmento_version1")
            or cambio.get("texto_version1")
            or ""
        )
    else:
        fragmento = (
            cambio.get("fragmento_version2")
            or cambio.get("texto_version2")
            or ""
        )

    # Buscar palabras representativas.
    consulta = f"{elemento} {descripcion} {fragmento}"

    palabras = re.findall(
        r"\b[a-zA-ZÀ-ÿ]{5,}\b",
        normalizar(consulta),
    )

    palabras = list(dict.fromkeys(palabras))[:35]

    if not palabras:
        return documento[:max_caracteres]

    # División ligera por párrafos.
    parrafos = [
        parrafo.strip()
        for parrafo in re.split(
            r"\n\s*\n",
            documento,
        )
        if parrafo.strip()
    ]

    if not parrafos:
        return documento[:max_caracteres]

    candidatos = []

    for indice, parrafo in enumerate(parrafos):

        normalizado = normalizar(parrafo)

        coincidencias = sum(
            1
            for palabra in palabras
            if palabra in normalizado
        )

        # Similitud textual complementaria.
        muestra = normalizar(fragmento)[:500]
        objetivo = normalizado[:500]

        similitud = (
            SequenceMatcher(
                None,
                muestra,
                objetivo,
                autojunk=False,
            ).ratio()
            if muestra
            else 0.0
        )

        puntuacion = coincidencias + similitud * 5

        candidatos.append(
            (puntuacion, indice)
        )

    candidatos.sort(
        key=lambda item: item[0],
        reverse=True,
    )

    indices = set()

    longitud_aproximada = 0

    for _, indice in candidatos:

        if longitud_aproximada >= max_caracteres:
            break

        # Incluir el párrafo encontrado y vecinos.
        for vecino in (
            indice - 1,
            indice,
            indice + 1,
        ):
            if vecino < 0 or vecino >= len(parrafos):
                continue

            if vecino in indices:
                continue

            longitud = len(parrafos[vecino])

            if longitud_aproximada + longitud > max_caracteres:
                continue

            indices.add(vecino)
            longitud_aproximada += longitud

    if not indices:
        return documento[:max_caracteres]

    contexto = "\n\n".join(
        parrafos[indice]
        for indice in sorted(indices)
    )

    return contexto[:max_caracteres]


# ============================================================
# PREPARAR DATOS PARA OPENROUTER
# ============================================================


def preparar_entrada(indice, cambio):
    """
    Prepara un hallazgo con sus fragmentos de origen.

    El modelo recibe:
    - Tipo de cambio detectado.
    - Descripción e impacto propuestos.
    - Fragmentos originales de ambas versiones.

    Estos datos son hipótesis a verificar,
    no conclusiones que deba aceptar.
    """

    if not isinstance(cambio, dict):
        cambio = {}

    analisis = cambio.get("analisis") or {}

    if not isinstance(analisis, dict):
        analisis = {}

    def texto(valor, limite):
        return str(valor or "").strip()[:limite]

    fragmento_v1 = (
        cambio.get("fragmento_version1")
        or cambio.get("texto_version1")
        or ""
    )

    fragmento_v2 = (
        cambio.get("fragmento_version2")
        or cambio.get("texto_version2")
        or ""
    )

    return {
        "id": indice,
        "tipo": texto(cambio.get("tipo"), 30),
        "elemento": texto(
            analisis.get("elemento_afectado"),
            300,
        ),
        "descripcion": texto(
            analisis.get("descripcion"),
            1800,
        ),
        "impacto_propuesto": texto(
            analisis.get("impacto"),
            800,
        ),
        "fragmento_version1": texto(
            fragmento_v1,
            2500,
        ),
        "fragmento_version2": texto(
            fragmento_v2,
            2500,
        ),
    }


# ============================================================
# INSTRUCCIONES DEL VERIFICADOR
# ============================================================

INSTRUCCIONES = """
Eres un auditor especializado en comparar versiones
de documentos de cualquier temática.

Analizas contratos, reglamentos, políticas, informes,
procedimientos, manuales y otros documentos.

Tu tarea es verificar hallazgos obtenidos al comparar
dos versiones de un mismo documento, independientemente
de su temática o estructura.

Distingue los cambios de contenido de las modificaciones
de formato, estructura, numeración y presentación.

Una diferencia textual no demuestra por sí sola una
diferencia semántica.

Una disposición puede haber sido trasladada, reformulada,
dividida o combinada con otras disposiciones.

No afirmes que algo ha sido añadido o eliminado únicamente
porque no encuentres una coincidencia literal.

Si la evidencia no permite establecer con suficiente
seguridad la modificación descrita, utiliza
PENDIENTE_REVISION.

REGLAS OBLIGATORIAS:

1. Evalúa cada hallazgo de manera independiente.

2. No inventes cláusulas, obligaciones ni citas.

3. No confundas una cláusula trasladada con una
   cláusula nueva o eliminada.

4. Una diferencia de redacción no implica necesariamente
   un cambio jurídico.

5. No consideres cambios sustantivos las diferencias
   exclusivas de espacios, mayúsculas, puntuación,
   paginación o formato.

6. Una obligación ya existente en ambas versiones
   no debe clasificarse como nueva.

7. Diferencia una modificación contractual de una
   corrección de errores de extracción del PDF.

8. Cuando una cláusula aparezca incompleta por la
   segmentación, no afirmes que fue eliminada.

9. Verifica cambios relacionados con derechos,
   obligaciones, permisos, restricciones,
   responsabilidades, privacidad y licencias.

10. Si una misma obligación se aplica ahora a un
    producto diferente, examina si realmente
    cambió su alcance contractual.

ESTADOS DISPONIBLES:

CONFIRMADO:
La evidencia permite sostener que existe el cambio
contractual descrito.

DESCARTADO:
La evidencia permite demostrar que el hallazgo
no representa el cambio descrito.

PENDIENTE_REVISION:
La evidencia es insuficiente, contradictoria,
incompleta o no permite determinar el resultado.

REQUISITOS DE EVIDENCIA:

Para MODIFICADA:
Incluye una cita textual breve de ambas versiones.

Para AGREGADA:
Incluye la cita de la versión nueva.
La cita anterior puede estar vacía.

Para ELIMINADA:
Incluye la cita de la versión anterior.
La cita nueva puede estar vacía.

Para DESCARTADO:
Incluye evidencia concreta que contradiga
la afirmación original cuando esté disponible.

Las citas deben ser fragmentos literales y
contiguos del texto proporcionado.

No inventes ni reconstruyas citas.

No utilices puntos suspensivos dentro de una cita
para unir partes separadas del documento.

REGLAS OBLIGATORIAS PARA LAS EVIDENCIAS:

1. evidencia_v1 y evidencia_v2 deben contener fragmentos
   literales del texto documental recibido.

2. No reconstruyas una cita uniendo palabras separadas
   por contenido de otra columna del PDF.

3. Selecciona el fragmento literal consecutivo más corto
   que permita demostrar la diferencia identificada.

4. Para un cambio de número, conserva la cantidad exacta
   y las palabras que identifican la disposición.

5. Ejemplo de documento con columnas mezcladas:

   Texto V1:
   "Direct support is limited to four named direct-support
   of the fees for the calendar month
   contacts."

   Texto V2:
   "Direct support is limited to six (6) named direct-support
   For the third Service Level Failure
   contacts."

   Evidencias correctas:
   evidencia_v1:
   "Direct support is limited to four named direct-support"

   evidencia_v2:
   "Direct support is limited to six (6) named direct-support"

   No añadas "contacts" a estas citas, porque no aparece
   consecutivamente en el texto extraído.

6. Si no existe una cita literal suficiente para demostrar
   el hallazgo, devuelve una cadena vacía y utiliza
   PENDIENTE_REVISION.

7. Si una disposición solo fue trasladada o renumerada,
   no la presentes como una obligación nueva o eliminada.

8. Nunca marques como CONFIRMADO un cambio simplemente
   porque dos fragmentos contienen palabras diferentes.

9. Para modificaciones, proporciona una cita verificable
   de cada versión. Para adiciones o eliminaciones,
   utiliza la cita de la versión correspondiente y
   comprueba el contexto de la otra versión.

10. No inventes ni completes frases ausentes del
    texto documental proporcionado.

Devuelve exactamente una respuesta por identificador.

RESPONDE ÚNICAMENTE CON JSON VÁLIDO:

{
  "resultados": [
    {
      "id": 1,
      "estado": "CONFIRMADO",
      "motivo": "Explicación específica",
      "evidencia_v1": "Cita literal o cadena vacía",
      "evidencia_v2": "Cita literal o cadena vacía"
    }
  ]
}
"""


# ============================================================
# CREAR CLIENTE OPENROUTER
# ============================================================

def crear_cliente():
    """
    Inicializa un cliente para OpenRouter.
    """

    api_key = os.getenv(
        "OPENROUTER_API_KEY"
    )

    if not api_key:
        raise RuntimeError(
            "OPENROUTER_API_KEY no está configurada."
        )

    return OpenAI(
        api_key=api_key,
        base_url=OPENROUTER_BASE_URL,
        timeout=OPENROUTER_TIMEOUT,
        max_retries=0,
    )


# ============================================================
# INTERPRETAR JSON DEL VERIFICADOR
# ============================================================

def interpretar_json_verificador(contenido):
    """
    Interpreta JSON directo o contenido dentro
    de un bloque Markdown.

    Rechaza respuestas incompletas.
    """

    if not isinstance(contenido, str):
        raise ValueError(
            "La respuesta no contiene texto JSON."
        )

    texto = contenido.strip()

    if not texto:
        raise ValueError(
            "OpenRouter devolvió una respuesta vacía."
        )

    # Eliminar Markdown si envuelve todo el JSON.
    coincidencia = re.fullmatch(
        r"\s*```(?:json)?\s*(.*?)\s*```\s*",
        texto,
        flags=re.IGNORECASE | re.DOTALL,
    )

    if coincidencia:
        texto = coincidencia.group(1).strip()

    try:
        return json.loads(texto)

    except json.JSONDecodeError:
        pass

    # Admitir un objeto completo cuando el modelo
    # lo precede con una etiqueta Markdown.
    inicio = texto.find("{")

    if inicio < 0:
        raise ValueError(
            "No se encontró un objeto JSON."
        )

    decoder = json.JSONDecoder()

    try:
        objeto, posicion = decoder.raw_decode(
            texto[inicio:]
        )

    except json.JSONDecodeError as error:
        raise ValueError(
            "JSON inválido o truncado: "
            f"{error.msg}"
        ) from error

    resto = texto[inicio + posicion:].strip()

    if resto not in ("", "```"):
        raise ValueError(
            "Hay contenido inesperado después del JSON."
        )

    return objeto


# ============================================================
# CONSULTAR UN LOTE
# ============================================================


def consultar_lote(
    cliente,
    lote,
    documento_v1,
    documento_v2,
):
    """
    Consulta OpenRouter para verificar un lote de hallazgos.

    Utiliza los documentos completos de ambas versiones
    para evitar falsos positivos por contexto incompleto.

    Devuelve únicamente respuestas válidas asociadas
    con los identificadores recibidos.

    Función general: no depende del tipo de documento,
    empresa, producto o cláusula contractual.
    """

    if not lote:
        return {}

    # ========================================================
    # 1. PREPARAR HALLAZGOS
    # ========================================================

    entradas = [
        preparar_entrada(indice, cambio)
        for indice, cambio in lote
    ]

    ids_esperados = {
        indice
        for indice, _ in lote
    }

    # ========================================================
    # 2. VALIDAR DOCUMENTOS
    # ========================================================

    documento_v1 = str(documento_v1 or "").strip()
    documento_v2 = str(documento_v2 or "").strip()

    if not documento_v1 or not documento_v2:
        raise ValueError(
            "No se pueden verificar cambios sin "
            "ambas versiones documentales completas."
        )

    # ========================================================
    # 3. CONSTRUIR MENSAJE CON DOCUMENTOS COMPLETOS
    # ========================================================

    mensaje = (
        "DOCUMENTO COMPLETO - VERSIÓN 1:\n\n"
        + documento_v1
        + "\n\n"
        + "DOCUMENTO COMPLETO - VERSIÓN 2:\n\n"
        + documento_v2
        + "\n\n"
        + "HALLAZGOS QUE DEBES VERIFICAR:\n"
        + json.dumps(
            entradas,
            ensure_ascii=False,
        )
        + "\n\n"
        + (
            "INSTRUCCIONES ADICIONALES:\n"
            "1. Verifica cada hallazgo contra AMBOS "
            "documentos completos.\n"
            "2. Antes de confirmar una adición, comprueba "
            "si la misma disposición ya existía en "
            "cualquier sección de la versión anterior.\n"
            "3. Antes de confirmar una eliminación, "
            "comprueba si la disposición sigue existiendo "
            "en cualquier sección de la versión nueva.\n"
            "4. No confundas una cláusula trasladada, "
            "renombrada o reordenada con una cláusula nueva.\n"
            "5. Distingue diferencias de redacción de "
            "modificaciones reales de significado.\n"
            "6. Si una disposición se aplica a un ámbito "
            "nuevo, analiza si cambian sus destinatarios, "
            "obligaciones o condiciones.\n"
            "7. Utiliza citas textuales literales y "
            "contiguas de las versiones originales.\n"
            "8. No inventes evidencia ni completes "
            "fragmentos que no estén presentes.\n"
            "9. Si no puedes comprobar el hallazgo, "
            "clasifícalo como PENDIENTE_REVISION.\n"
            "10. Devuelve exactamente una respuesta "
            "por cada identificador recibido.\n"
        )
    )

    # ========================================================
    # 4. CONSULTAR OPENROUTER
    # ========================================================

    respuesta = cliente.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {
                "role": "system",
                "content": INSTRUCCIONES,
            },
            {
                "role": "user",
                "content": mensaje,
            },
        ],
        temperature=0,
        max_tokens=VERIFIER_MAX_TOKENS,
        response_format={
            "type": "json_object"
        },
    )

    # ========================================================
    # 5. VALIDAR RESPUESTA DEL MODELO
    # ========================================================

    if not respuesta.choices:
        raise ValueError(
            "OpenRouter no devolvió alternativas."
        )
    finalizacion = getattr(
        respuesta.choices[0],
        "finish_reason",
        None,
    )

    if finalizacion == "length":
        raise ValueError(
            "El verificador agotó el límite de tokens "
            "y la respuesta puede estar truncada."
        )
        
    contenido = (
        respuesta.choices[0].message.content
        or ""
    ).strip()

    if not contenido:
        raise ValueError(
            "OpenRouter devolvió contenido vacío."
        )

    try:
        datos = interpretar_json_verificador(contenido)

    except json.JSONDecodeError as error:
        raise ValueError(
            "OpenRouter devolvió JSON inválido."
        ) from error

    if not isinstance(datos, dict):
        raise ValueError(
            "La respuesta no contiene un objeto JSON."
        )

    registros = datos.get("resultados")

    if not isinstance(registros, list):
        raise ValueError(
            "No se recibió la lista resultados."
        )

    # ========================================================
    # 6. PROCESAR RESULTADOS
    # ========================================================

    resultados = {}

    for registro in registros:

        if not isinstance(registro, dict):
            continue

        try:
            indice = int(
                registro.get("id")
            )

        except (TypeError, ValueError):
            continue

        # Rechazar identificadores no solicitados.
        if indice not in ids_esperados:
            continue

        # Evitar resultados duplicados.
        if indice in resultados:
            continue

        estado = str(
            registro.get("estado") or ""
        ).strip().upper()

        # Aceptar únicamente estados conocidos.
        if estado not in ESTADOS:
            continue

        resultados[indice] = {
            "id": indice,
            "estado": estado,
            "motivo": str(
                registro.get("motivo") or ""
            ).strip(),
            "evidencia_v1": str(
                registro.get("evidencia_v1") or ""
            ).strip(),
            "evidencia_v2": str(
                registro.get("evidencia_v2") or ""
            ).strip(),
        }

    # ========================================================
    # 7. DIAGNÓSTICO DE RESPUESTAS INCOMPLETAS
    # ========================================================

    ids_recibidos = set(resultados)

    ids_faltantes = (
        ids_esperados - ids_recibidos
    )

    if ids_faltantes:
        print(
            "[VERIFICADOR] "
            "OpenRouter omitió los identificadores: "
            f"{sorted(ids_faltantes)}"
        )

    print(
        "[VERIFICADOR] "
        f"Solicitados={len(ids_esperados)} | "
        f"Recibidos={len(resultados)} | "
        f"Faltantes={len(ids_faltantes)}"
    )

    return resultados


# ============================================================
# VERIFICACIÓN POR LOTES CON REINTENTOS
# ============================================================

def verificar_lote(
    lote,
    documento_v1,
    documento_v2,
):
    """
    Verifica un lote mediante OpenRouter.

    Si la respuesta falla, intenta recuperar
    resultados mediante subdivisión controlada.

    Nunca inventa resultados faltantes.
    """

    if not lote:
        return {}

    try:
        cliente = crear_cliente()

    except Exception as error:
        print(
            f"[VERIFICADOR] No se pudo crear cliente: "
            f"{error}"
        )
        return {}

    def procesar(sub_lote, profundidad=0):

        if not sub_lote:
            return {}

        ids = [
            indice
            for indice, _ in sub_lote
        ]

        resultados = {}
        ultimo_error = None

        for intento in range(
            VERIFIER_MAX_RETRIES + 1
        ):

            try:
                resultados = consultar_lote(
                    cliente,
                    sub_lote,
                    documento_v1,
                    documento_v2,
                )

                ultimo_error = None
                break

            except Exception as error:

                ultimo_error = error

                print(
                    "[VERIFICADOR] "
                    f"Lote={ids} "
                    f"Intento={intento + 1} "
                    f"Error={type(error).__name__}: "
                    f"{error}"
                )

        faltantes = [
            (indice, cambio)
            for indice, cambio in sub_lote
            if indice not in resultados
        ]

        if not faltantes:
            return resultados

        if len(sub_lote) == 1:
            if ultimo_error:
                print(
                    "[VERIFICADOR] "
                    f"ID={ids[0]} sin respuesta válida."
                )
            return resultados

        # Dividir lotes fallidos o incompletos.
        if profundidad >= 2:
            print(
                "[VERIFICADOR] "
                f"IDs pendientes={list(i for i, _ in faltantes)}"
            )
            return resultados

        mitad = max(
            1,
            len(faltantes) // 2,
        )

        izquierda = procesar(
            faltantes[:mitad],
            profundidad + 1,
        )

        derecha = procesar(
            faltantes[mitad:],
            profundidad + 1,
        )

        resultados.update(izquierda)
        resultados.update(derecha)

        return resultados

    return procesar(lote)


def equivalencia_exclusivamente_formal(texto_v1, texto_v2):
    """
    Compara palabras en orden, ignorando diferencias
    de espacios y signos de puntuación.

    Es una heurística editorial conservadora:
    no demuestra equivalencia de significado cuando
    las palabras son diferentes.
    """

    if not texto_v1 or not texto_v2:
        return False

    def tokens(texto):
        return re.findall(
            r"\w+",
            normalizar(texto),
            flags=re.UNICODE,
        )

    palabras_v1 = tokens(texto_v1)
    palabras_v2 = tokens(texto_v2)

    if not palabras_v1 or not palabras_v2:
        return False

    return palabras_v1 == palabras_v2


def posible_equivalencia_en_documento(
    cita,
    documento_contrario,
):
    """
    Busca pasajes textualmente parecidos en la otra
    versión del documento.

    Devuelve True cuando existe una posible
    reformulación o reubicación que requiere
    revisión adicional.

    No afirma equivalencia semántica ni que
    el hallazgo sea falso.
    """

    if not cita or not documento_contrario:
        return False

    cita_norm = normalizar(cita)

    if evidencia_existe(cita, documento_contrario):
        return True

    palabras_cita = re.findall(
        r"\w+",
        cita_norm,
        flags=re.UNICODE,
    )

    if len(palabras_cita) < 8:
        return False

    documento_norm = normalizar(
        documento_contrario
    )

    palabras_doc = re.findall(
        r"\w+",
        documento_norm,
        flags=re.UNICODE,
    )

    if len(palabras_doc) < 8:
        return False

    # Analizar ventanas consecutivas de tamaño parecido
    # a la cita. Esto permite encontrar una disposición
    # aunque haya cambiado su encabezado o posición.
    longitud = len(palabras_cita)

    tamanos = sorted({
        max(8, int(longitud * 0.75)),
        longitud,
        max(8, int(longitud * 1.25)),
    })

    conjunto_cita = set(palabras_cita)

    if not conjunto_cita:
        return False

    for tamano in tamanos:

        if tamano > len(palabras_doc):
            continue

        paso = max(1, tamano // 5)

        inicios = list(
            range(
                0,
                len(palabras_doc) - tamano + 1,
                paso,
            )
        )

        ultimo = len(palabras_doc) - tamano

        if ultimo not in inicios:
            inicios.append(ultimo)

        for inicio in inicios:

            ventana = palabras_doc[
                inicio:inicio + tamano
            ]

            conjunto_ventana = set(ventana)

            cobertura = (
                len(
                    conjunto_cita & conjunto_ventana
                )
                / len(conjunto_cita)
            )

            if cobertura < 0.72:
                continue

            similitud = SequenceMatcher(
                None,
                palabras_cita,
                ventana,
                autojunk=False,
            ).ratio()

            if similitud >= 0.80:
                return True

    return False


# ============================================================
# RESOLVER ESTADO CON EVIDENCIA
# ============================================================



def resolver_estado(
    estado_modelo,
    tipo,
    cita_v1,
    cita_v2,
    documento_v1,
    documento_v2,
):
    """
    Resuelve el estado documental de un hallazgo.

    Principios:
    - Las citas deben poder verificarse.
    - Diferencias de puntuación no constituyen
      por sí solas cambios sustantivos.
    - Una cita ausente literalmente no demuestra
      ausencia semántica.
    - Una posible reformulación o reubicación
      permanece pendiente.
    - La clasificación del modelo es necesaria,
      pero no constituye prueba independiente.

    Compatible con la interfaz anterior:
    retorna (estado, valida_v1, valida_v2).
    """

    estado_modelo = str(
        estado_modelo or ""
    ).strip().upper()

    tipo = str(
        tipo or ""
    ).strip().upper()

    cita_v1 = str(cita_v1 or "").strip()
    cita_v2 = str(cita_v2 or "").strip()

    documento_v1 = str(documento_v1 or "")
    documento_v2 = str(documento_v2 or "")

    valida_v1 = evidencia_existe(
        cita_v1,
        documento_v1,
    )

    valida_v2 = evidencia_existe(
        cita_v2,
        documento_v2,
    )

    cita_v1_en_v2 = evidencia_existe(
        cita_v1,
        documento_v2,
    )

    cita_v2_en_v1 = evidencia_existe(
        cita_v2,
        documento_v1,
    )

    estado = "PENDIENTE_REVISION"

    # ====================================================
    # MODIFICACIONES
    # ====================================================

    if tipo == "MODIFICADA":

        if valida_v1 and valida_v2:

            if equivalencia_exclusivamente_formal(
                cita_v1,
                cita_v2,
            ):
                # Las citas solo difieren en formato
                # o puntuación. No confirmar una
                # modificación sustantiva por ello.
                estado = "DESCARTADO"

            elif estado_modelo == "DESCARTADO":

                if cita_v1_en_v2 and cita_v2_en_v1:
                    estado = "DESCARTADO"

            elif estado_modelo == "CONFIRMADO":

                # Existen dos citas diferentes,
                # pero esta condición por sí sola
                # no demuestra el cambio semántico.
                #
                # Se conserva la decisión del modelo
                # únicamente como un hallazgo sustentado
                # por citas, sujeto a que el verificador
                # haya evaluado el cambio descrito.
                estado = "CONFIRMADO"

    # ====================================================
    # ADICIONES
    # ====================================================

    elif tipo == "AGREGADA":

        if valida_v2:

            if cita_v2_en_v1:

                # La misma evidencia textual ya existía.
                # No confirmar una adición literal.
                #
                # Podría haber cambiado su contexto
                # de aplicación: el caso queda pendiente
                # si el modelo considera que sí hay
                # una modificación relevante.
                if estado_modelo == "DESCARTADO":
                    estado = "DESCARTADO"

            elif estado_modelo == "CONFIRMADO":

                posible_equivalente = (
                    posible_equivalencia_en_documento(
                        cita_v2,
                        documento_v1,
                    )
                )

                if not posible_equivalente:
                    estado = "CONFIRMADO"

            elif estado_modelo == "DESCARTADO":

                # El modelo puede haber localizado una
                # equivalencia semántica que la búsqueda
                # textual no puede demostrar.
                # No descartar sin esa comprobación.
                estado = "PENDIENTE_REVISION"

    # ====================================================
    # ELIMINACIONES
    # ====================================================

    elif tipo == "ELIMINADA":

        if valida_v1:

            if cita_v1_en_v2:

                if estado_modelo == "DESCARTADO":
                    estado = "DESCARTADO"

            elif estado_modelo == "CONFIRMADO":

                posible_equivalente = (
                    posible_equivalencia_en_documento(
                        cita_v1,
                        documento_v2,
                    )
                )

                if not posible_equivalente:
                    estado = "CONFIRMADO"

            elif estado_modelo == "DESCARTADO":

                estado = "PENDIENTE_REVISION"

    return (
        estado,
        valida_v1,
        valida_v2,
    )


# ============================================================
# SEGUNDA ETAPA: CORRESPONDENCIAS SEMÁNTICAS
# ============================================================

def _palabras_semanticas(texto):
    """
    Extrae palabras para recuperar pasajes candidatos.
    La comparación final no se basa en estos tokens.
    """
    return re.findall(
        r"\w+",
        normalizar(texto),
        flags=re.UNICODE,
    )


def _ventanas_documentales(documento, palabras_por_ventana=110):
    """
    Construye ventanas superpuestas del texto original.

    Preserva cadenas contiguas del documento para que
    las citas puedan comprobarse literalmente.
    """

    documento = str(documento or "")

    coincidencias = list(
        re.finditer(r"\S+", documento)
    )

    if not coincidencias:
        return []

    ventanas = []
    paso = max(1, palabras_por_ventana // 2)

    for inicio in range(0, len(coincidencias), paso):

        fin = min(
            inicio + palabras_por_ventana,
            len(coincidencias),
        )

        inicio_caracter = coincidencias[inicio].start()
        fin_caracter = coincidencias[fin - 1].end()

        fragmento = documento[
            inicio_caracter:fin_caracter
        ]

        if fragmento.strip():
            ventanas.append({
                "indice": len(ventanas),
                "texto": fragmento.strip(),
            })

        if fin == len(coincidencias):
            break

    return ventanas


def _buscar_pasajes_candidatos(
    texto_origen,
    documento_contrario,
    max_candidatos=6,
):
    """
    Recupera pasajes que podrían expresar la misma
    disposición en la versión contraria.

    La búsqueda utiliza cobertura de vocabulario y
    similitud de secuencias para seleccionar contexto.

    No decide equivalencia semántica.
    """

    palabras_origen = _palabras_semanticas(
        texto_origen
    )

    if not palabras_origen:
        return []

    conjunto_origen = {
        palabra
        for palabra in palabras_origen
        if len(palabra) >= 3
    }

    if not conjunto_origen:
        return []

    ventanas = _ventanas_documentales(
        documento_contrario
    )

    puntuadas = []

    for ventana in ventanas:

        palabras_candidatas = _palabras_semanticas(
            ventana["texto"]
        )

        conjunto_candidato = {
            palabra
            for palabra in palabras_candidatas
            if len(palabra) >= 3
        }

        cobertura = (
            len(conjunto_origen & conjunto_candidato)
            / len(conjunto_origen)
        )

        similitud = SequenceMatcher(
            None,
            palabras_origen[:120],
            palabras_candidatas[:120],
            autojunk=False,
        ).ratio()

        puntuacion = (
            cobertura * 0.75
            + similitud * 0.25
        )

        puntuadas.append({
            **ventana,
            "puntuacion": puntuacion,
        })

    puntuadas.sort(
        key=lambda item: item["puntuacion"],
        reverse=True,
    )

    # Evitar seleccionar ventanas muy solapadas
    # cuando existen otras alternativas.
    seleccionadas = []
    indices_seleccionados = set()

    for candidato in puntuadas:

        indice = candidato["indice"]

        if any(
            abs(indice - anterior) <= 1
            for anterior in indices_seleccionados
        ):
            continue

        if candidato["puntuacion"] <= 0:
            continue

        seleccionadas.append({
            "id": len(seleccionadas) + 1,
            "texto": candidato["texto"],
        })

        indices_seleccionados.add(indice)

        if len(seleccionadas) >= max_candidatos:
            break

    return seleccionadas


INSTRUCCIONES_EQUIVALENCIA = """
Eres un verificador de correspondencias entre versiones
de documentos de cualquier temática.

Determina si un pasaje de una versión ya está representado
por alguno de los pasajes candidatos de la otra versión.

No asumas que una redacción diferente implica un cambio.

Compara el contenido, las condiciones y el alcance.

Examina, cuando corresponda:
- Sujetos, destinatarios y ámbito de aplicación.
- Acciones, derechos, obligaciones y restricciones.
- Negaciones, excepciones y condiciones.
- Fechas, cifras, cantidades y requisitos.
- Definiciones y efectos del contenido.
- Cambios de producto, sección, grupo o contexto.

Los fragmentos candidatos son una selección automática.
NO representan necesariamente todo el documento.

No concluyas que una disposición es nueva o fue eliminada
solo porque no encuentres equivalencia entre candidatos.

Las opciones son:

EQUIVALENTE:
Existe un pasaje candidato que expresa sustancialmente
el mismo contenido y mantiene el mismo alcance relevante.
Puede haber cambios editoriales o una reubicación.

DIFERENTE:
Los candidatos examinados presentan diferencias de
contenido o alcance que impiden considerarlos equivalentes.
Esto NO demuestra ausencia en el documento completo.

INCIERTO:
No hay evidencia suficiente para decidir, la relación
es ambigua o falta contexto.

Solo utiliza EQUIVALENTE cuando puedas identificar
un candidato concreto y citarlo literalmente.

REGLA CRÍTICA SOBRE LAS CITAS:

El campo cita_equivalente debe contener una secuencia
continua de palabras copiada del texto del candidato
identificado por candidato_id.

No traduzcas, resumas, reformules ni corrijas la cita.

No sustituyas palabras por sinónimos.
No reconstruyas frases.
No combines fragmentos separados.

La cita debe contener preferentemente al menos
8 palabras y 40 caracteres.

Conserva las palabras originales, incluidas las
negaciones, condiciones, cifras y nombres.

Si no puedes copiar una cita literal del candidato,
responde INCIERTO.

No utilices una frase del texto_origen como evidencia
de un candidato de la versión contraria.

No inventes citas, no combines partes separadas y no
construyas paráfrasis como si fueran citas literales.

Devuelve solo un objeto JSON válido con esta estructura:

{
  "decision": "EQUIVALENTE",
  "candidato_id": 1,
  "cita_equivalente": "Cita literal del candidato",
  "motivo": "Explicación concreta"
}

Cuando no exista una equivalencia demostrable:
- candidato_id puede ser null.
- cita_equivalente debe ser una cadena vacía.
"""


def verificar_equivalencia_semantica(
    cambio,
    documento_v1,
    documento_v2,
):
    """
    Revisión contextual adicional para AGREGADA y ELIMINADA.

    Devuelve:
        decision
        motivo
        evidencia_equivalente
        candidato_id

    Ninguna respuesta sin cita validada puede demostrar
    automáticamente una equivalencia.
    """

    tipo = str(
        cambio.get("tipo") or ""
    ).strip().upper()

    if tipo not in {"AGREGADA", "ELIMINADA"}:
        return {
            "decision": "NO_APLICA",
            "motivo": "",
            "evidencia_equivalente": "",
            "candidato_id": None,
        }

    if tipo == "AGREGADA":
        texto_origen = (
            cambio.get("fragmento_version2")
            or cambio.get("texto_version2")
            or ""
        )
        documento_origen = documento_v2
        documento_destino = documento_v1
    else:
        texto_origen = (
            cambio.get("fragmento_version1")
            or cambio.get("texto_version1")
            or ""
        )
        documento_origen = documento_v1
        documento_destino = documento_v2

    texto_origen = str(texto_origen).strip()

    if not texto_origen:
        return {
            "decision": "INCIERTO",
            "motivo": "No existe fragmento de origen para revisar.",
            "evidencia_equivalente": "",
            "candidato_id": None,
        }

    # Confirmar que el origen proviene realmente
    # de la versión correspondiente.
    # Para un bloque breve, permitir comprobar
    # las primeras 300 letras del fragmento.
    origen_comprobable = (
        texto_origen
        if len(texto_origen) <= 300
        else texto_origen[:300].rstrip()
    )

    if not evidencia_existe(
        origen_comprobable,
        documento_origen,
    ):
        return {
            "decision": "INCIERTO",
            "motivo": (
                "El fragmento de origen no pudo verificarse "
                "literalmente en su versión documental."
            ),
            "evidencia_equivalente": "",
            "candidato_id": None,
        }

    candidatos = _buscar_pasajes_candidatos(
        texto_origen,
        documento_destino,
        max_candidatos=6,
    )

    if not candidatos:
        return {
            "decision": "INCIERTO",
            "motivo": (
                "La recuperación textual no encontró pasajes "
                "candidatos suficientes. No se puede demostrar "
                "ausencia semántica."
            ),
            "evidencia_equivalente": "",
            "candidato_id": None,
        }

    analisis = cambio.get("analisis") or {}

    if not isinstance(analisis, dict):
        analisis = {}

    solicitud = {
        "tipo_hallazgo": tipo,
        "elemento_propuesto": str(
            analisis.get("elemento_afectado") or ""
        )[:300],
        "descripcion_propuesta": str(
            analisis.get("descripcion") or ""
        )[:1200],
        "texto_origen": texto_origen[:3500],
        "pasajes_candidatos": candidatos,
    }

    try:
        cliente = crear_cliente()

        respuesta = cliente.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {
                    "role": "system",
                    "content": INSTRUCCIONES_EQUIVALENCIA,
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        solicitud,
                        ensure_ascii=False,
                    ),
                },
            ],
            temperature=0,
            max_tokens=min(
                VERIFIER_MAX_TOKENS,
                1800,
            ),
            response_format={
                "type": "json_object",
            },
        )

        if not respuesta.choices:
            raise ValueError(
                "El modelo no devolvió respuestas."
            )

        opcion = respuesta.choices[0]

        if getattr(opcion, "finish_reason", None) == "length":
            raise ValueError(
                "Respuesta semántica truncada."
            )

        contenido = opcion.message.content or ""

        datos = interpretar_json_verificador(
            contenido
        )

        if not isinstance(datos, dict):
            raise ValueError(
                "La respuesta semántica no es un objeto."
            )

        decision = str(
            datos.get("decision") or "INCIERTO"
        ).strip().upper()

        if decision not in {
            "EQUIVALENTE",
            "DIFERENTE",
            "INCIERTO",
        }:
            decision = "INCIERTO"

        motivo = str(
            datos.get("motivo") or ""
        ).strip()

        cita = str(
            datos.get("cita_equivalente") or ""
        ).strip()

        candidato_id = datos.get("candidato_id")

        # La equivalencia exige cita verificable
        # tanto en el candidato señalado como
        # en el documento completo de destino.
        if decision == "EQUIVALENTE":

            candidato_elegido = next(
                (
                    item
                    for item in candidatos
                    if str(item["id"]) == str(candidato_id)
                ),
                None,
            )
            print("\n[EQUIVALENCIA] Diagnóstico de cita")
            print("Candidato ID:", candidato_id)
            print("Cita devuelta:", repr(cita))
            print(
                "Cita en documento:",
                evidencia_existe(cita, documento_destino),
            )

            if candidato_elegido is not None:
                print(
                    "Cita en candidato:",
                    evidencia_existe(
                        cita,
                        candidato_elegido["texto"],
                    ),
                )
                print(
                    "Texto del candidato:",
                    repr(candidato_elegido["texto"][:700]),
                )
            if candidato_elegido is None:
                decision = "INCIERTO"
                motivo = (
                    "El modelo no identificó un "
                    "candidato válido."
                )
                cita = ""

            elif not (
                evidencia_existe(
                    cita,
                    candidato_elegido["texto"],
                )
                and evidencia_existe(
                    cita,
                    documento_destino,
                )
            ):
                decision = "INCIERTO"
                motivo = (
                    "La cita de la supuesta equivalencia "
                    "no pudo validarse literalmente."
                )
                cita = ""

        return {
            "decision": decision,
            "motivo": motivo,
            "evidencia_equivalente": (
                cita
                if decision == "EQUIVALENTE"
                else ""
            ),
            "candidato_id": (
                candidato_id
                if decision == "EQUIVALENTE"
                else None
            ),
        }

    except Exception as error:

        print(
            "[EQUIVALENCIA SEMANTICA] "
            f"Error={type(error).__name__}: {error}"
        )

        return {
            "decision": "INCIERTO",
            "motivo": (
                "No se pudo completar la revisión "
                "semántica contextual."
            ),
            "evidencia_equivalente": "",
            "candidato_id": None,
        }

# ============================================================
# VERIFICAR TODOS LOS CAMBIOS DOCUMENTALES
# ============================================================

def verificar_cambios_documentales(
    cambios,
    secciones_v1,
    secciones_v2,
    tamano_lote=4,
    max_workers=3,
):
    """
    Verifica los hallazgos entre dos versiones.

    Retorna:
        confirmados
        descartados
        pendientes

    Compatible con document_comparator.py.
    """

    inicio_total = perf_counter()

    if not isinstance(cambios, list):
        raise TypeError(
            "cambios debe ser una lista."
        )

    if not isinstance(secciones_v1, list):
        raise TypeError(
            "secciones_v1 debe ser una lista."
        )

    if not isinstance(secciones_v2, list):
        raise TypeError(
            "secciones_v2 debe ser una lista."
        )

    documento_v1 = "\n\n".join(
        str(seccion)
        for seccion in secciones_v1
        if isinstance(seccion, str)
    )

    documento_v2 = "\n\n".join(
        str(seccion)
        for seccion in secciones_v2
        if isinstance(seccion, str)
    )

    if (
        not documento_v1.strip()
        or not documento_v2.strip()
    ):
        raise ValueError(
            "No se pueden verificar cambios sin "
            "ambos documentos completos."
        )

    if not cambios:
        return {
            "confirmados": [],
            "descartados": [],
            "pendientes": [],
        }

    tamano_lote = max(
        1,
        int(tamano_lote),
    )

    max_workers = max(
        1,
        int(max_workers),
    )

    enumerados = list(
        enumerate(
            cambios,
            start=1,
        )
    )

    lotes = [
        enumerados[
            inicio:inicio + tamano_lote
        ]
        for inicio in range(
            0,
            len(enumerados),
            tamano_lote,
        )
    ]

    print(
        "[VERIFICADOR] "
        f"{len(cambios)} hallazgos, "
        f"{len(lotes)} lotes, "
        f"{max_workers} trabajadores"
    )

    respuestas = {}

    # --------------------------------------------------------
    # EJECUCIÓN PARALELA
    # --------------------------------------------------------

    with ThreadPoolExecutor(
        max_workers=max_workers
    ) as executor:

        futuros = {
            executor.submit(
                verificar_lote,
                lote,
                documento_v1,
                documento_v2,
            ): [
                indice
                for indice, _ in lote
            ]
            for lote in lotes
        }

        for futuro in as_completed(futuros):

            try:
                resultados = futuro.result()

                if isinstance(resultados, dict):
                    respuestas.update(resultados)

            except Exception as error:

                print(
                    "[VERIFICADOR] "
                    f"Error en IDs {futuros[futuro]}: "
                    f"{error}"
                )

    # ========================================================
    # SEGUNDA ETAPA: EQUIVALENCIA CONTEXTUAL
    # ========================================================
    inicio_equivalencia = perf_counter()
    revisiones_semanticas = {}

    
    # Segunda revisión únicamente para adiciones y
    # eliminaciones que el primer modelo propuso confirmar.
    #
    # Los resultados DESCARTADO y PENDIENTE_REVISION
    # no necesitan una nueva llamada para ser publicados
    # como confirmados: no se promocionan automáticamente.

    cambios_para_equivalencia = [
        (indice, cambio)
        for indice, cambio in enumerados
        if str(
            cambio.get("tipo") or ""
        ).strip().upper() in {
            "AGREGADA",
            "ELIMINADA",
        }
        and str(
            (respuestas.get(indice) or {}).get("estado") or ""
        ).strip().upper() == "CONFIRMADO"
    ]

    # Evitar revisar dos veces hallazgos idénticos.
    # No agrupar solo por fragmento: un mismo párrafo
    # puede contener varios cambios diferentes.

    grupos_equivalencia = {}

    for indice, cambio in cambios_para_equivalencia:
        clave = json.dumps(
            cambio,
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )

        grupos_equivalencia.setdefault(
            clave, []
        ).append((indice, cambio))

    # Primera aparición de cada hallazgo.
    cambios_unicos = [
        grupo[0]
        for grupo in grupos_equivalencia.values()
    ]

    # Relacionar duplicados con su revisión original.
    revisiones_reutilizadas = {}

    for grupo in grupos_equivalencia.values():
        indice_original = grupo[0][0]

        for indice, _ in grupo[1:]:
            revisiones_reutilizadas[indice] = (
                indice_original
            )

    print(
        "[OPTIMIZACIÓN VERIFICADOR] "
        f"Solicitadas={len(cambios_para_equivalencia)} | "
        f"Únicas={len(cambios_unicos)} | "
        f"Reutilizables={len(revisiones_reutilizadas)}"
    )


    if cambios_unicos:

        print(
            "[EQUIVALENCIA SEMANTICA] "
            f"Revisando {len(cambios_unicos)} "
            "adiciones o eliminaciones únicas."
        )

        with ThreadPoolExecutor(
            max_workers=min(max_workers, 3)
        ) as executor:

            futuros_equivalencia = {
                executor.submit(
                    verificar_equivalencia_semantica,
                    cambio,
                    documento_v1,
                    documento_v2,
                ): indice
                for indice, cambio
                in cambios_unicos
            }

            for futuro in as_completed(
                futuros_equivalencia
            ):

                indice = futuros_equivalencia[futuro]

                try:
                    revisiones_semanticas[indice] = (
                        futuro.result()
                    )

                except Exception as error:

                    print(
                        "[EQUIVALENCIA SEMANTICA] "
                        f"ID={indice} | "
                        f"Error={error}"
                    )

                    revisiones_semanticas[indice] = {
                        "decision": "INCIERTO",
                        "motivo": (
                            "Error al verificar "
                            "equivalencia contextual."
                        ),
                        "evidencia_equivalente": "",
                        "candidato_id": None,
                    }

        # Reutilizar las revisiones de hallazgos idénticos.
        # Cada índice conserva su propio registro.

        for indice, indice_original in (
            revisiones_reutilizadas.items()
        ):
            revision_original = (
                revisiones_semanticas.get(indice_original)
            )

            if revision_original is not None:
                revisiones_semanticas[indice] = dict(
                    revision_original
                )

        conteo = {}

        for revision in revisiones_semanticas.values():

            decision = revision.get(
                "decision",
                "INCIERTO",
            )

            conteo[decision] = (
                conteo.get(decision, 0) + 1
            )

        print(
            "[EQUIVALENCIA SEMANTICA] "
            f"Resultados={conteo}"
        )

    duracion_equivalencia = (
        perf_counter() - inicio_equivalencia
    )

    print(
        "[TIEMPO] Segunda revisión de equivalencia: "
        f"{duracion_equivalencia:.2f} s"
    )

    print(
        "[RENDIMIENTO VERIFICADOR] "
        f"Revisiones originales="
        f"{len(cambios_para_equivalencia)} | "
        f"Revisiones únicas={len(cambios_unicos)} | "
        f"Reutilizadas={len(revisiones_reutilizadas)}"
    )
    # --------------------------------------------------------
    # CLASIFICAR RESULTADOS
    # --------------------------------------------------------

    confirmados = []
    descartados = []
    pendientes = []

    for indice, cambio in enumerados:

        resultado = (
            respuestas.get(indice)
            or {}
        )

        estado_modelo = str(
            resultado.get("estado")
            or "SIN_RESPUESTA"
        ).strip().upper()

        if estado_modelo not in ESTADOS:
            estado_modelo = "SIN_RESPUESTA"

        tipo = str(
            cambio.get("tipo")
            or ""
        ).strip().upper()

        cita_v1 = str(
            resultado.get("evidencia_v1")
            or ""
        )

        cita_v2 = str(
            resultado.get("evidencia_v2")
            or ""
        )

        # Diagnóstico de citas entregadas por OpenRouter.
        # No modifica las evidencias ni sus estados.

        print(
            "[CITAS MODELO] "
            f"ID={indice} | "
            f"Tipo={tipo} | "
            f"Estado={estado_modelo} | "
            f"V1={len(cita_v1.strip())} caracteres | "
            f"V2={len(cita_v2.strip())} caracteres"
        )

        (
            estado_final,
            cita_v1_valida,
            cita_v2_valida,
        ) = resolver_estado(
            estado_modelo,
            tipo,
            cita_v1,
            cita_v2,
            documento_v1,
            documento_v2,
        )
        
        # ====================================================
        # INTEGRAR CORRESPONDENCIA SEMÁNTICA
        # ====================================================

        revision_semantica = (
            revisiones_semanticas.get(indice)
        )

        if revision_semantica:

            decision_semantica = (
                revision_semantica.get(
                    "decision",
                    "INCIERTO",
                )
            )

            # Equivalencia contextual con evidencia:
            # no clasificar el contenido como nuevo
            # ni como eliminado.
            if decision_semantica == "EQUIVALENTE":

                estado_final = "DESCARTADO"

            # Si el modelo no pudo establecer la
            # correspondencia contextual, no mantener
            # una confirmación basada únicamente en
            # ausencia literal.
            elif decision_semantica == "INCIERTO":

                if estado_final == "CONFIRMADO":
                    estado_final = "PENDIENTE_REVISION"

            # DIFERENTE significa que los candidatos
            # examinados no son equivalentes.
            #
            # No asciende un pendiente a confirmado,
            # porque la selección de candidatos no
            # demuestra ausencia en todo el documento.
            elif decision_semantica == "DIFERENTE":

                if estado_final == "DESCARTADO":
                    estado_final = "PENDIENTE_REVISION"

        motivo = str(
            resultado.get("motivo")
            or "No se obtuvo evidencia suficiente."
        )

        if (
            estado_final == "PENDIENTE_REVISION"
            and estado_modelo in {
                "CONFIRMADO",
                "DESCARTADO",
            }
        ):
            motivo += (
                " La evidencia disponible no permite "
                "validar automáticamente esta decisión."
            )

        if estado_modelo == "SIN_RESPUESTA":
            motivo = (
                "OpenRouter no devolvió una respuesta "
                "válida para este hallazgo."
            )
        
        # Adjuntar el resultado contextual al motivo
        # para que el usuario entienda la decisión.

        if revision_semantica:

            motivo_equivalencia = str(
                revision_semantica.get("motivo")
                or ""
            ).strip()

            if motivo_equivalencia:

                motivo += (
                    " Revisión de correspondencia: "
                    + motivo_equivalencia
                )

        cambio_verificado = dict(cambio)

        cambio_verificado["verificacion"] = {
            "estado": estado_final,
            "estado_modelo": estado_modelo,
            "motivo": motivo,

            "evidencia_v1": (
                cita_v1
                if cita_v1_valida
                else ""
            ),

            "evidencia_v2": (
                cita_v2
                if cita_v2_valida
                else ""
            ),

            "cita_v1_valida": cita_v1_valida,
            "cita_v2_valida": cita_v2_valida,
        }
        
        if revision_semantica:

            cambio_verificado["verificacion"][
                "revision_equivalencia"
            ] = revision_semantica

        print(
            "[DIAGNOSTICO VERIFICADOR] "
            f"ID={indice} | "
            f"Tipo={tipo} | "
            f"Modelo={estado_modelo} | "
            f"Final={estado_final} | "
            f"CitaV1={cita_v1_valida} | "
            f"CitaV2={cita_v2_valida}"
        )

        if estado_final == "CONFIRMADO":
            confirmados.append(
                cambio_verificado
            )

        elif estado_final == "DESCARTADO":
            descartados.append(
                cambio_verificado
            )

        else:
            pendientes.append(
                cambio_verificado
            )

    # --------------------------------------------------------
    # COMPROBAR INTEGRIDAD DE RESULTADOS
    # --------------------------------------------------------

    total_salida = (
        len(confirmados)
        + len(descartados)
        + len(pendientes)
    )

    if total_salida != len(cambios):
        raise RuntimeError(
            "La verificación perdió o duplicó hallazgos."
        )

    print(
        "[VERIFICACIÓN] "
        f"Entrada={len(cambios)} | "
        f"Confirmados={len(confirmados)} | "
        f"Descartados={len(descartados)} | "
        f"Pendientes={len(pendientes)} | "
        f"Salida={total_salida}"
    )

    print(
        "[TIEMPO] Verificación documental: "
        f"{perf_counter() - inicio_total:.2f} s"
    )

    return {
        "confirmados": confirmados,
        "descartados": descartados,
        "pendientes": pendientes,
    }
