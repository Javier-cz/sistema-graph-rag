import re
import unicodedata
from typing import Any


# ============================================================
# NORMALIZACIÓN
# ============================================================

def normalizar_texto_evidencia(texto: str) -> str:
    """
    Normaliza el texto para buscar indicios de evidencia.

    No modifica el texto original almacenado en el documento.
    """

    if not texto:
        return ""

    texto = texto.lower()

    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(
        caracter
        for caracter in texto
        if unicodedata.category(caracter) != "Mn"
    )

    texto = re.sub(r"\s+", " ", texto)

    return texto.strip()


def escapar_regex(texto: str) -> str:
    return re.escape(
        normalizar_texto_evidencia(texto)
    )


# ============================================================
# PATRONES DE EVIDENCIA
# ============================================================

PATRONES_RELACION = {
    "RECOPILA": [
        r"\brecopil\w*\b",
        r"\brecoge\b",
        r"\brecabar\b",
        r"\bsolicit\w*\b",
        r"\bobtien\w*\b",
    ],
    "PROTEGE": [
        r"\bprote\w*\b",
        r"\bsalvaguard\w*\b",
        r"\bmantener la confidencialidad\b",
        r"\bconfidencialidad\b",
        r"\bseguridad de\b",
    ],
    "PROHIBE": [
        r"\bprohib\w*\b",
        r"\bno puede\b",
        r"\bno podra\b",
        r"\bno se permite\b",
        r"\besta prohibido\b",
    ],
    "OBLIGA_A": [
        r"\bdebe\b",
        r"\bdebera\b",
        r"\bestá obligado\b",
        r"\besta obligado\b",
        r"\bse obliga\b",
    ],
    "PERMITE": [
        r"\bpermite\b",
        r"\bpodra\b",
        r"\bpuede\b",
        r"\bautoriza\b",
        r"\bposibilita\b",
    ],
    "REQUIERE": [
        r"\brequiere\b",
        r"\bnecesita\b",
        r"\bes necesario\b",
        r"\bdebe pagar\b",
        r"\bantes de utilizar\b",
        r"\bpara crear\b",
    ],
    "USA": [
        r"\butiliza\b",
        r"\butilizar\b",
        r"\busa\b",
        r"\busar\b",
        r"\bmediante\b",
    ],
    "ACCEDE": [
        r"\baccede\b",
        r"\bacceder\b",
        r"\bentra en\b",
        r"\binicia sesion\b",
    ],
    "ELIMINA": [
        r"\belimina\b",
        r"\beliminar\b",
        r"\bsuprime\b",
        r"\bborra\b",
        r"\bborrar\b",
    ],
    "COMPARTE": [
        r"\bcomparte\b",
        r"\bcompartir\b",
        r"\bdivulga\b",
        r"\bdivulgar\b",
    ],
    "TRANSFIERE": [
        r"\btransfiere\b",
        r"\btransferir\b",
        r"\btransmite\b",
        r"\btransmitir\b",
    ],
    "ALMACENA": [
        r"\balmacena\b",
        r"\balmacenar\b",
        r"\bguarda\b",
        r"\bguardar\b",
        r"\bconserva\b",
        r"\bconservar\b",
    ],
    "AFECTA_A": [
        r"\bafecta\b",
        r"\bperjudica\b",
        r"\bimpacta\b",
    ],
}


# ============================================================
# EVIDENCIA POR RELACIÓN
# ============================================================

def buscar_oracion_con_entidades(
    texto: str,
    origen: str,
    destino: str,
) -> list[str]:
    """
    Devuelve oraciones que mencionan ambos extremos.

    Esta función ayuda a localizar evidencia, pero la presencia
    de ambos nombres en una oración no demuestra por sí sola
    que exista una relación.
    """

    texto_normalizado = normalizar_texto_evidencia(texto)

    nombre_origen = normalizar_texto_evidencia(origen)
    nombre_destino = normalizar_texto_evidencia(destino)

    if not nombre_origen or not nombre_destino:
        return []

    # Separación aproximada de oraciones.
    oraciones = re.split(
        r"(?<=[.!?])\s+|\n+",
        texto_normalizado,
    )

    resultados = []

    for oracion in oraciones:
        if (
            nombre_origen in oracion
            and nombre_destino in oracion
        ):
            resultados.append(oracion.strip())

    return resultados


def tiene_indicio_relacion(
    oracion: str,
    tipo_relacion: str,
) -> bool:
    """
    Comprueba si la oración contiene algún indicio lingüístico
    asociado al tipo de relación.

    Esto es una comprobación heurística, no una prueba semántica.
    """

    patrones = PATRONES_RELACION.get(
        tipo_relacion.upper(),
        [],
    )

    if not patrones:
        return False

    texto = normalizar_texto_evidencia(oracion)

    return any(
        re.search(patron, texto)
        for patron in patrones
    )


def evaluar_evidencia_relacion(
    texto: str,
    relacion: dict[str, Any],
) -> dict[str, Any]:
    """
    Evalúa una relación candidata respecto al texto original.

    Resultado:
        {
            "aceptada": bool,
            "motivo": str,
            "evidencias": list[str]
        }

    Una relación solo pasa este filtro heurístico cuando:
      - tiene origen, destino y tipo;
      - existe una oración que menciona ambos extremos;
      - la oración contiene un indicio lingüístico compatible.

    Las relaciones aceptadas todavía requieren revisión semántica
    para garantizar que la dirección y el significado sean correctos.
    """

    origen = str(
        relacion.get("origen", "")
    ).strip()

    destino = str(
        relacion.get("destino", "")
    ).strip()

    tipo = str(
        relacion.get("tipo", "")
    ).strip().upper()

    if not origen or not destino or not tipo:
        return {
            "aceptada": False,
            "motivo": "Falta origen, destino o tipo de relación.",
            "evidencias": [],
        }

    oraciones = buscar_oracion_con_entidades(
        texto,
        origen,
        destino,
    )

    if not oraciones:
        return {
            "aceptada": False,
            "motivo": (
                "No se encontró una oración que mencione "
                "ambos extremos de la relación."
            ),
            "evidencias": [],
        }

    evidencias = [
        oracion
        for oracion in oraciones
        if tiene_indicio_relacion(oracion, tipo)
    ]

    if not evidencias:
        return {
            "aceptada": False,
            "motivo": (
                "Hay una oración con ambos extremos, pero no "
                "se encontró un indicio lingüístico compatible."
            ),
            "evidencias": oraciones,
        }

    return {
        "aceptada": True,
        "motivo": (
            "Se encontró una oración con ambos extremos y un "
            "indicio lingüístico compatible; requiere validación "
            "semántica adicional."
        ),
        "evidencias": evidencias,
    }


# ============================================================
# FILTRADO DE RELACIONES
# ============================================================

def filtrar_relaciones_por_evidencia(
    texto: str,
    relaciones: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Separa relaciones aceptadas heurísticamente de relaciones
    rechazadas.

    Devuelve:
        (relaciones_aceptadas, relaciones_rechazadas)
    """

    aceptadas = []
    rechazadas = []

    for relacion in relaciones or []:
        evaluacion = evaluar_evidencia_relacion(
            texto,
            relacion,
        )

        registro = {
            **relacion,
            "evaluacion_evidencia": evaluacion,
        }

        if evaluacion["aceptada"]:
            aceptadas.append(registro)
        else:
            rechazadas.append(registro)

    return aceptadas, rechazadas