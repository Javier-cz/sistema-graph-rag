from difflib import SequenceMatcher
from time import perf_counter
import re

from backend.services.semantic_matcher import match_candidates_batch



# ============================================================
# CONFIGURACIÓN
# ============================================================

SIMILARITY_THRESHOLD = 0.70
SEMANTIC_THRESHOLD = 0.72
COMBINED_THRESHOLD = 0.68

# Umbral mínimo para considerar que dos chunks están relacionados.
# Se utiliza para encontrar candidatos, no para descartar cambios.
MATCH_THRESHOLD = 0.45

# ============================================================
# NORMALIZACIÓN
# ============================================================


def normalize_for_comparison(texto: str):
    """
    Normalización conservadora para comparar fragmentos.

    Corrige diferencias tipográficas comunes de PDF,
    sin eliminar palabras, cifras, negaciones ni signos
    que puedan modificar el significado.
    """
    import unicodedata

    if not texto:
        return ""

    texto = unicodedata.normalize("NFKC", str(texto))

    # Caracteres invisibles habituales en PDF.
    for caracter in ("\u00ad", "\u200b", "\ufeff"):
        texto = texto.replace(caracter, "")

    # Unificar variantes de comillas simples.
    for caracter in ("‘", "’", "ʼ", "＇"):
        texto = texto.replace(caracter, "'")

    # Unificar variantes de comillas dobles.
    for caracter in ("“", "”", "„", "«", "»"):
        texto = texto.replace(caracter, '"')

    # Unificar variantes tipográficas de guiones.
    for caracter in ("‐", "‑", "‒", "–", "—", "−"):
        texto = texto.replace(caracter, "-")

    texto = texto.casefold()
    texto = re.sub(r"\s+", " ", texto)

    return texto.strip()



# ============================================================
# TOKENIZACIÓN
# ============================================================

def tokenize(texto: str):
    if not texto:
        return []

    return re.findall(
        r"\b[\wÀ-ÿ]+\b",
        texto,
        flags=re.UNICODE
    )


# ============================================================
# SIMILITUD POR PALABRAS
# ============================================================

def calculate_token_similarity(texto1, texto2):
    """
    Compara conjuntos de palabras.

    Complementa SequenceMatcher cuando los textos
    están reorganizados o presentan diferencias
    de saltos de línea y espaciado.

    No es similitud semántica por IA.
    """

    tokens1 = set(
        tokenize(normalize_for_comparison(texto1))
    )

    tokens2 = set(
        tokenize(normalize_for_comparison(texto2))
    )

    if not tokens1 or not tokens2:
        return 0.0

    interseccion = len(tokens1 & tokens2)
    union = len(tokens1 | tokens2)

    return interseccion / union if union else 0.0


def calculate_token_containment(texto1, texto2):
    """
    Detecta cuando gran parte del vocabulario de
    un fragmento está presente en otro más largo.

    Se usa para buscar candidatos, NO para confirmar
    que las cláusulas sean equivalentes.
    """

    tokens1 = set(
        tokenize(normalize_for_comparison(texto1))
    )

    tokens2 = set(
        tokenize(normalize_for_comparison(texto2))
    )

    if not tokens1 or not tokens2:
        return 0.0

    comunes = len(tokens1 & tokens2)

    return comunes / min(
        len(tokens1),
        len(tokens2),
    )


def calculate_candidate_similarity(texto1, texto2):
    """
    Puntuación combinada para seleccionar candidatos.

    Las tres medidas son textuales. No se presentan
    como una probabilidad de equivalencia semántica.
    """

    similitud_secuencia = calculate_similarity(
        texto1,
        texto2,
    )

    similitud_tokens = calculate_token_similarity(
        texto1,
        texto2,
    )

    cobertura_tokens = calculate_token_containment(
        texto1,
        texto2,
    )

    return max(
        similitud_secuencia,
        similitud_tokens,
        0.85 * cobertura_tokens,
    )


def fragmento_existe_en_documento(
    fragmento,
    chunks_documento,
):
    """
    Detecta únicamente fragmentos completos presentes
    textualmente en otra versión.

    Normaliza espacios y saltos de línea, pero NO
    utiliza coincidencias semánticas aproximadas.

    Si solo una parte del fragmento existe, devuelve
    False para no ocultar una modificación real.
    """

    fragmento_norm = normalize_for_comparison(
        fragmento
    )

    if len(fragmento_norm) < 30:
        return False

    documento_norm = normalize_for_comparison(
        "\n".join(
            str(texto or "")
            for texto in chunks_documento
        )
    )

    return fragmento_norm in documento_norm

# ============================================================
# SIMILITUD TEXTUAL
# ============================================================

def calculate_similarity(texto1: str, texto2: str):
    texto1 = normalize_for_comparison(texto1)
    texto2 = normalize_for_comparison(texto2)

    if not texto1 or not texto2:
        return 0.0

    return SequenceMatcher(
        None,
        texto1,
        texto2
    ).ratio()


# ============================================================
# SIMILITUD SEMÁNTICA
# ============================================================

def calculate_semantic_similarity(texto1: str, texto2: str):
    """No calcula embeddings locales; la evaluación semántica se delega a OpenRouter."""
    return 0.0


# ============================================================
# SIMILITUD COMBINADA (COMPATIBILIDAD)
# ============================================================

def calculate_combined_similarity(texto1: str, texto2: str):
    """Métricas ligeras basadas en texto, sin cargar un modelo local."""
    textual = calculate_similarity(texto1, texto2)
    return {
        "textual": textual,
        "semantic": 0.0,
        "combined": textual,
    }


# ============================================================
# VALIDAR CAMBIO SIGNIFICATIVO
# ============================================================

def is_meaningful_change(texto_version1, texto_version2):
    texto1 = normalize_for_comparison(
        texto_version1 or ""
    )

    texto2 = normalize_for_comparison(
        texto_version2 or ""
    )

    if texto1 == texto2:
        return False

    # Ignorar texto vacío frente a un único carácter.
    if not texto1 and len(texto2) <= 1:
        return False

    if not texto2 and len(texto1) <= 1:
        return False

    tokens1 = tokenize(texto1)
    tokens2 = tokenize(texto2)

    if len(tokens1) <= 1 and len(tokens2) <= 1:
        if len(texto1) <= 1 or len(texto2) <= 1:
            return False

    return True


# ============================================================
# AGRUPAR OPCODES
# ============================================================

def group_opcodes(opcodes, max_distance=2):
    grupos = []
    grupo_actual = None

    for opcode in opcodes:
        etiqueta, i1, i2, j1, j2 = opcode

        if etiqueta == "equal":
            continue

        if grupo_actual is None:
            grupo_actual = [
                etiqueta,
                i1,
                i2,
                j1,
                j2
            ]
            continue

        (
            etiqueta_actual,
            gi1,
            gi2,
            gj1,
            gj2
        ) = grupo_actual

        distancia_v1 = i1 - gi2
        distancia_v2 = j1 - gj2

        if (
            distancia_v1 <= max_distance
            and distancia_v2 <= max_distance
        ):
            grupo_actual[2] = i2
            grupo_actual[4] = j2

            if etiqueta != etiqueta_actual:
                grupo_actual[0] = "replace"

        else:
            grupos.append(tuple(grupo_actual))

            grupo_actual = [
                etiqueta,
                i1,
                i2,
                j1,
                j2
            ]

    if grupo_actual is not None:
        grupos.append(tuple(grupo_actual))

    return grupos


# ============================================================
# CREAR RESULTADO DE CAMBIO
# ============================================================

def build_change(
    tipo,
    indice1,
    indice2,
    texto1,
    texto2,
    metricas=None,
    confianza_coincidencia_semantica=None
):
    metricas = metricas or {
        "textual": 0.0,
        "semantic": 0.0,
        "combined": 0.0
    }

    return {
        "tipo": tipo,

        "chunk_version1": indice1,
        "chunk_version2": indice2,

        "similitud": metricas["textual"],
        "similitud_semantica": metricas["semantic"],
        "similitud_combinada": metricas["combined"],
        "confianza_coincidencia_semantica": confianza_coincidencia_semantica,

        "texto_version1": texto1,
        "texto_version2": texto2,

        "fragmento_version1": texto1,
        "fragmento_version2": texto2
    }


# ============================================================
# DETECTAR CAMBIOS DENTRO DE UN CHUNK
# ============================================================

def detect_changes_inside_chunk(
    texto_version1,
    texto_version2,
    chunk_version1,
    chunk_version2,
    confianza_coincidencia_semantica=None
):
    texto_v1 = texto_version1 or ""
    texto_v2 = texto_version2 or ""

    normalizado_v1 = normalize_for_comparison(texto_v1)
    normalizado_v2 = normalize_for_comparison(texto_v2)

    if normalizado_v1 == normalizado_v2:
        return []

    if not is_meaningful_change(texto_v1, texto_v2):
        return []

    metricas = calculate_combined_similarity(texto_v1, texto_v2)

    return [
        build_change(
            tipo="MODIFICADA",
            indice1=chunk_version1,
            indice2=chunk_version2,
            texto1=texto_v1,
            texto2=texto_version2,
            metricas=metricas,
            confianza_coincidencia_semantica=confianza_coincidencia_semantica
        )
    ]


# ============================================================
# BUSCAR LA MEJOR COINCIDENCIA
# ============================================================

def find_best_match(
    chunk1,
    chunks_version2,
    usados_version2
):
    mejor_indice = None
    mejor_resultado = None

    for indice2, chunk2 in enumerate(chunks_version2):

        if indice2 in usados_version2:
            continue

        metricas = calculate_combined_similarity(
            chunk1,
            chunk2
        )

        textual = metricas["textual"]
        semantic = metricas["semantic"]
        combined = metricas["combined"]

        relacionado = (
            textual >= SIMILARITY_THRESHOLD
            or semantic >= SEMANTIC_THRESHOLD
            or combined >= MATCH_THRESHOLD
        )

        if not relacionado:
            continue

        if (
            mejor_resultado is None
            or combined > mejor_resultado["combined"]
        ):
            mejor_indice = indice2

            mejor_resultado = {
                "textual": textual,
                "semantic": semantic,
                "combined": combined
            }

    return mejor_indice, mejor_resultado


# ============================================================
# EMPAREJAR CHUNKS POR SIMILITUD
# ============================================================


def match_chunks(
    chunks_version1,
    chunks_version2,
    return_confidences=False,
):
    """
    Empareja fragmentos de dos versiones documentales.

    Estrategia:
    1. Coincidencias textuales exactas.
    2. Selección de candidatos con distintas métricas.
    3. Evaluación semántica de los candidatos con OpenRouter.
    4. Asignación global de parejas sin reutilización.
    5. Respaldo textual conservador si no hay
       confirmación semántica.

    Conserva la estructura utilizada por
    document_comparator.py.

    IMPORTANTE:
    El emparejamiento sigue siendo uno a uno.
    Los cambios de división de chunks se manejarán
    posteriormente en una etapa de cobertura documental.
    """

    pares = {}
    usados_v2 = set()
    confianzas_semanticas = {}

    if not isinstance(chunks_version1, list):
        chunks_version1 = []

    if not isinstance(chunks_version2, list):
        chunks_version2 = []

    # ========================================================
    # 1. NORMALIZACIÓN
    # ========================================================

    normalizados_v1 = [
        normalize_for_comparison(texto)
        for texto in chunks_version1
    ]

    normalizados_v2 = [
        normalize_for_comparison(texto)
        for texto in chunks_version2
    ]

    # Preparar tokens una sola vez por fragmento.
    # Evita repetir la tokenización en cada comparación.

    tokens_v1 = [
        set(tokenize(texto))
        for texto in normalizados_v1
    ]

    tokens_v2 = [
        set(tokenize(texto))
        for texto in normalizados_v2
    ]

    # ========================================================
    # 2. EMPAREJAR COINCIDENCIAS EXACTAS
    # ========================================================

    # Índice invertido para evitar comparar todos los
    # fragmentos cuando los textos son idénticos.
    indices_v2 = {}

    for indice2, texto in enumerate(normalizados_v2):

        if not texto:
            continue

        indices_v2.setdefault(
            texto,
            [],
        ).append(indice2)

    for indice1, texto in enumerate(normalizados_v1):

        if not texto:
            continue

        opciones = indices_v2.get(
            texto,
            [],
        )

        for indice2 in opciones:

            if indice2 in usados_v2:
                continue

            pares[indice1] = indice2
            usados_v2.add(indice2)
            break

    print(
        "[MATCH] Coincidencias exactas: "
        f"{len(pares)}"
    )

    # 3. GENERAR CANDIDATOS TEXTUALES

    inicio_candidatos = perf_counter()

    candidatos = []
    puntuaciones_por_id = {}

    # Limitar llamadas semánticas manteniendo tres alternativas por fragmento.
    # Para restaurar la cobertura anterior, volver temporalmente a 5.
    max_candidatos = 3

    for indice1, chunk1 in enumerate(chunks_version1):

        if indice1 in pares:
            continue

        if not normalizados_v1[indice1]:
            continue

        posibles = []

        for indice2, chunk2 in enumerate(
            chunks_version2
        ):

            if indice2 in usados_v2:
                continue

            if not normalizados_v2[indice2]:
                continue

            
            # Textos y tokens precalculados.
            texto1 = normalizados_v1[indice1]
            texto2 = normalizados_v2[indice2]

            palabras1 = tokens_v1[indice1]
            palabras2 = tokens_v2[indice2]

            # Misma similitud de secuencia que antes,
            # sin normalizar otra vez los textos.
            similitud_secuencia = SequenceMatcher(
                None,
                texto1,
                texto2,
            ).ratio()

            # Calcular la intersección solo una vez.
            comunes = len(palabras1 & palabras2)

            union = len(palabras1 | palabras2)

            similitud_tokens = (
                comunes / union
                if union
                else 0.0
            )

            minimo = min(
                len(palabras1),
                len(palabras2),
            )

            similitud_cobertura = (
                comunes / minimo
                if minimo
                else 0.0
            )


            puntuacion = max(
                similitud_secuencia,
                similitud_tokens,
                0.85 * similitud_cobertura,
            )

            posibles.append({
                "indice2": indice2,
                "puntuacion": puntuacion,
                "textual": similitud_secuencia,
                "tokens": similitud_tokens,
                "cobertura": similitud_cobertura,
            })

        posibles.sort(
            key=lambda candidato: (
                candidato["puntuacion"],
                candidato["textual"],
            ),
            reverse=True,
        )

        for opcion in posibles[:max_candidatos]:

            indice2 = opcion["indice2"]

            candidato_id = f"{indice1}:{indice2}"

            candidatos.append({
                "id": candidato_id,
                "indice1": indice1,
                "indice2": indice2,
                "texto1": chunk1,
                "texto2": chunks_version2[indice2],
            })

            puntuaciones_por_id[candidato_id] = (
                opcion
            )

    print(
        "[MATCH] Candidatos para evaluación semántica: "
        f"{len(candidatos)}"
    )
    print(
        "[TIEMPO] Generación de candidatos: "
        f"{perf_counter() - inicio_candidatos:.2f} s"
    )
    # ========================================================
    # 4. EVALUACIÓN SEMÁNTICA CON OPENROUTER
    # ========================================================

    if candidatos:

        try:

            evaluaciones = match_candidates_batch(
                candidatos,
                batch_size=10,
            )

        except Exception as error:

            print(
                "[MATCH] Falló la evaluación semántica: "
                f"{type(error).__name__}: {error}"
            )

            evaluaciones = {}

    else:

        evaluaciones = {}

    if not isinstance(evaluaciones, dict):
        evaluaciones = {}

    # ========================================================
    # 5. RECOGER COINCIDENCIAS SEMÁNTICAS
    # ========================================================

    confirmados = []

    for candidato in candidatos:

        candidato_id = candidato["id"]

        evaluacion = evaluaciones.get(
            candidato_id,
            {},
        )

        if not isinstance(evaluacion, dict):
            continue

        if evaluacion.get("coincide") is not True:
            continue

        try:
            confianza = float(
                evaluacion.get(
                    "confianza",
                    0.0,
                )
            )

        except (TypeError, ValueError):
            continue

        confianza = max(
            0.0,
            min(1.0, confianza),
        )

        if confianza < 0.75:
            continue

        puntuacion_textual = (
            puntuaciones_por_id[candidato_id][
                "puntuacion"
            ]
        )

        confirmados.append((
            confianza,
            puntuacion_textual,
            candidato["indice1"],
            candidato["indice2"],
        ))

    # Preferir coincidencias de mayor confianza.
    confirmados.sort(
        key=lambda item: (
            item[0],
            item[1],
        ),
        reverse=True,
    )

    for (
        confianza,
        puntuacion_textual,
        indice1,
        indice2,
    ) in confirmados:

        if indice1 in pares:
            continue

        if indice2 in usados_v2:
            continue

        pares[indice1] = indice2
        usados_v2.add(indice2)

        confianzas_semanticas[indice1] = (
            confianza
        )

    total_semanticos = len(
        confianzas_semanticas
    )

    print(
        "[MATCH] Pares semánticos aceptados: "
        f"{total_semanticos}"
    )

    # ========================================================
    # 6. RESPALDO TEXTUAL CONSERVADOR
    # ========================================================

    alternativas = []

    for candidato in candidatos:

        indice1 = candidato["indice1"]
        indice2 = candidato["indice2"]

        if indice1 in pares:
            continue

        if indice2 in usados_v2:
            continue

        metricas = puntuaciones_por_id[
            candidato["id"]
        ]

        # El respaldo usa similitud de secuencia,
        # no solo palabras compartidas.
        textual = metricas["textual"]

        if textual < SIMILARITY_THRESHOLD:
            continue

        alternativas.append((
            textual,
            indice1,
            indice2,
        ))

    alternativas.sort(
        reverse=True
    )

    pares_antes = len(pares)

    for textual, indice1, indice2 in alternativas:

        if indice1 in pares:
            continue

        if indice2 in usados_v2:
            continue

        pares[indice1] = indice2
        usados_v2.add(indice2)

    print(
        "[MATCH] Pares textuales adicionales: "
        f"{len(pares) - pares_antes}"
    )

    # ========================================================
    # 7. DIAGNÓSTICO FINAL
    # ========================================================

    sin_pareja_v1 = (
        len(chunks_version1) - len(pares)
    )

    sin_pareja_v2 = (
        len(chunks_version2) - len(usados_v2)
    )

    print(
        "[MATCH] Resultado: "
        f"Pares={len(pares)} | "
        f"Sin pareja V1={sin_pareja_v1} | "
        f"Sin pareja V2={sin_pareja_v2}"
    )

    if return_confidences:

        return (
            pares,
            usados_v2,
            confianzas_semanticas,
        )

    return pares, usados_v2


# ============================================================
# COMPARAR CHUNKS
# ============================================================


def compare_chunks(
    chunks_version1,
    chunks_version2,
    threshold=SIMILARITY_THRESHOLD,
):
    """
    Compara los chunks de dos versiones documentales.

    Mantiene:
    - MODIFICADA
    - AGREGADA
    - ELIMINADA

    Los cambios sin pareja se consideran candidatos,
    no cambios confirmados.

    Registra cuándo un chunk completo también aparece
    en la otra versión, para que el verificador pueda
    investigar una posible reubicación o duplicación.
    """

    resultados = []

    if not isinstance(chunks_version1, list):
        chunks_version1 = []

    if not isinstance(chunks_version2, list):
        chunks_version2 = []

    chunks_version1 = [
        str(texto or "")
        for texto in chunks_version1
    ]

    chunks_version2 = [
        str(texto or "")
        for texto in chunks_version2
    ]

    if not chunks_version1 and not chunks_version2:
        return resultados

    # ========================================================
    # 1. EMPAREJAR FRAGMENTOS
    # ========================================================

    (
        pares,
        usados_version2,
        confianzas_semanticas,
    ) = match_chunks(
        chunks_version1,
        chunks_version2,
        return_confidences=True,
    )

    candidatos_reubicacion = 0

    # ========================================================
    # 2. FRAGMENTOS DE VERSIÓN ANTERIOR
    # ========================================================

    for indice1, chunk1 in enumerate(
        chunks_version1
    ):

        if not normalize_for_comparison(chunk1):
            continue

        indice2 = pares.get(indice1)

        # ----------------------------------------------------
        # CANDIDATO DE ELIMINACIÓN
        # ----------------------------------------------------

        if indice2 is None:

            if not is_meaningful_change(
                chunk1,
                "",
            ):
                continue

            resultado = build_change(
                tipo="ELIMINADA",
                indice1=indice1,
                indice2=None,
                texto1=chunk1,
                texto2=None,
            )

            aparece_en_v2 = (
                fragmento_existe_en_documento(
                    chunk1,
                    chunks_version2,
                )
            )

            if aparece_en_v2:

                resultado["posible_reubicacion"] = True
                candidatos_reubicacion += 1

            resultados.append(resultado)
            continue

        # ----------------------------------------------------
        # FRAGMENTOS EMPAREJADOS
        # ----------------------------------------------------

        chunk2 = chunks_version2[indice2]

        cambios = detect_changes_inside_chunk(
            texto_version1=chunk1,
            texto_version2=chunk2,
            chunk_version1=indice1,
            chunk_version2=indice2,
            confianza_coincidencia_semantica=(
                confianzas_semanticas.get(indice1)
            ),
        )

        resultados.extend(cambios)

    # ========================================================
    # 3. FRAGMENTOS DE VERSIÓN NUEVA
    # ========================================================

    for indice2, chunk2 in enumerate(
        chunks_version2
    ):

        if indice2 in usados_version2:
            continue

        if not normalize_for_comparison(chunk2):
            continue

        if not is_meaningful_change(
            "",
            chunk2,
        ):
            continue

        resultado = build_change(
            tipo="AGREGADA",
            indice1=None,
            indice2=indice2,
            texto1=None,
            texto2=chunk2,
        )

        aparece_en_v1 = (
            fragmento_existe_en_documento(
                chunk2,
                chunks_version1,
            )
        )

        if aparece_en_v1:

            resultado["posible_reubicacion"] = True
            candidatos_reubicacion += 1

        resultados.append(resultado)

    # ========================================================
    # 4. ORDENAR POR POSICIÓN DOCUMENTAL
    # ========================================================

    resultados.sort(
        key=lambda cambio: (
            cambio["chunk_version1"]
            if cambio["chunk_version1"] is not None
            else float("inf"),

            cambio["chunk_version2"]
            if cambio["chunk_version2"] is not None
            else float("inf"),
        )
    )

    # ========================================================
    # 5. DIAGNÓSTICO
    # ========================================================

    modificados = sum(
        item.get("tipo") == "MODIFICADA"
        for item in resultados
    )

    agregados = sum(
        item.get("tipo") == "AGREGADA"
        for item in resultados
    )

    eliminados = sum(
        item.get("tipo") == "ELIMINADA"
        for item in resultados
    )

    print(
        "[VERSION COMPARATOR] "
        f"Modificados={modificados} | "
        f"Agregados={agregados} | "
        f"Eliminados={eliminados} | "
        f"Posibles reubicaciones={candidatos_reubicacion}"
    )

    return resultados
