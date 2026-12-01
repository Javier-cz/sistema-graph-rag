"""Control determinista conservador de precisión para hallazgos documentales.

Se aplica DESPUÉS del verificador y ANTES del resumen, no sustituye análisis LLM.
No altera datos de entrada: devuelve nuevas copias y separa confirmados/pendientes.
"""
from __future__ import annotations

import copy
import re
import unicodedata


def _texto(valor):
    return str(valor or "").strip()


def _normalizar(valor):
    s = unicodedata.normalize("NFKC", _texto(valor)).casefold()
    for c in ("’", "‘", "ʼ", "´", "`"):
        s = s.replace(c, "'")
    return re.sub(r"\s+", " ", s)


def _fragmento(cambio, numero):
    return _texto(cambio.get(f"fragmento_version{numero}") or cambio.get(f"texto_version{numero}"))


def _solo_encabezado(texto):
    """Detecta títulos numerados breves, sin frases dispositivas, de modo conservador."""
    s = _normalizar(texto)
    if not s or len(s) > 120 or '\n' in _texto(texto):
        return False
    if not re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){0,4}[.)]?\s+[^.!?]{2,95}", s):
        return False
    # No etiquetar como encabezado una frase que sí contiene una obligación.
    return not re.search(r"\b(shall|must|will|debe|debera|prohibe|prohibido|puede|may)\b", s)


def _alega_suspension_completa(texto):
    t = _normalizar(texto)
    expresiones = (
        r"\bsuspend(?:er|e|e?ra|ido|ida|ida?dos)?\s+(?:todo\s+)?(?:el\s+)?servicio\b",
        r"\bsuspension\s+(?:de\s+)?(?:todo\s+)?(?:el\s+)?servicio\b",
        r"\b(?:suspend|suspension|terminate|termination)\s+(?:the\s+)?(?:entire\s+)?service\b",
    )
    return any(re.search(p, t) for p in expresiones)


def revisar_precision_hallazgo(cambio):
    """Devuelve (copia_hallazgo, motivos). Nunca cambia el texto de evidencia.

    Sólo rechaza contradicciones claramente comprobables o hallazgos basados
    exclusivamente en un título; otros casos siguen su verificación existente.
    """
    if not isinstance(cambio, dict):
        return cambio, []
    salida = copy.deepcopy(cambio)
    analisis = salida.get("analisis") or {}
    if not isinstance(analisis, dict):
        analisis = {}
    anterior = _fragmento(salida, 1)
    nuevo = _fragmento(salida, 2)
    tipo = _normalizar(salida.get("tipo"))
    impacto = f"{_texto(analisis.get('descripcion'))} {_texto(analisis.get('impacto'))}"
    motivos = []

    # La evidencia restringe el alcance a la DISTRIBUCIÓN, no a todo el servicio.
    if (
        re.search(r"\bsuspend(?:s|ed|ing)?\s+(?:the\s+)?distribution\b", _normalizar(nuevo))
        or re.search(r"\bsuspend(?:er|ida|ido)?\s+(?:la\s+)?distribucion\b", _normalizar(nuevo))
    ) and _alega_suspension_completa(impacto):
        motivos.append(
            "El análisis afirma suspensión del servicio, pero la evidencia nueva "
            "únicamente menciona suspensión de la distribución."
        )

    # Un título nuevo puede ser relevante, pero NO es prueba de condiciones sustantivas.
    if tipo == "agregada" and not anterior and _solo_encabezado(nuevo):
        motivos.append(
            "La única evidencia nueva es un encabezado; no demuestra por sí solo "
            "la creación de un servicio ni nuevas obligaciones."
        )

    if motivos:
        verificacion = salida.get("verificacion") or {}
        if not isinstance(verificacion, dict):
            verificacion = {}
        verificacion["estado"] = "PENDIENTE_REVISION"
        verificacion["motivo_precision"] = " ".join(motivos)
        verificacion["motivo"] = (
            (str(verificacion.get("motivo") or "").strip() + " | ")
            if verificacion.get("motivo") else ""
        ) + " ".join(motivos)
        salida["verificacion"] = verificacion

    return salida, motivos


def revisar_precision_confirmados(confirmados, pendientes=None):
    """Retorna (confirmados_filtrados, pendientes_anteriores_mas_nuevos, métricas).

    Nunca elimina silenciosamente un hallazgo. Los casos ya no confirmados
    se conservan como pendientes con su motivo; no altera bases de datos.
    """
    aprobados = []
    pendientes_resultado = list(pendientes or [])
    nuevas_revisiones = 0
    for cambio in confirmados or []:
        revisado, motivos = revisar_precision_hallazgo(cambio)
        if motivos:
            pendientes_resultado.append(revisado)
            nuevas_revisiones += 1
        else:
            aprobados.append(revisado)
    return aprobados, pendientes_resultado, {
        "entrada_confirmados": len(confirmados or []),
        "confirmados": len(aprobados),
        "nuevos_pendientes": nuevas_revisiones,
    }
