
import re
import unicodedata
from typing import Any, Dict, List, Optional

from backend.services.retrieval import search_similar_chunks


TRADUCCIONES = {
    "procedimiento": ["procedure", "process"],
    "terminacion": ["termination", "terminate"],
    "cancelacion": ["cancellation", "cancel"],
    "responsabilidad": ["responsibility", "responsible"],
    "cliente": ["customer"],
    "usuarios": ["users"],
    "usuario": ["user"],
    "cumplimiento": ["compliance"],
    "definicion": ["definition"],
    "servicio": ["service"],
    "servicios": ["services"],
    "garantia": ["warranty"],
    "interoperabilidad": ["interoperability", "interoperate"],
    "terceros": ["third-party"],
    "tercero": ["third-party"],
    "productos": ["products"],
    "disponibilidad": ["availability", "uptime"],
    "mensual": ["monthly"],
    "porcentaje": ["percentage"],
    "seguridad": ["security"],
    "datos": ["data"],
    "proteccion": ["protection"],
    "confidencialidad": ["confidentiality"],
    "propiedad": ["property", "ownership"],
    "intelectual": ["intellectual"],
    "obligaciones": ["obligations"],
    "obligacion": ["obligation"],
    "derechos": ["rights"],
    "gobierno": ["government"],
    "aviso": ["notice"],
    "avisos": ["notices"],
    "restricciones": ["restrictions"],
    "restriccion": ["restriction"],
    "contenido": ["content"],
    "comercial": ["commercial"],
    "autorizados": ["authorized"],
    "autorizado": ["authorized"],
    "licencia": ["license"],
    "renovacion": ["renewal"],
    "plazo": ["term", "period"],
    "pago": ["payment"],
    "pagos": ["payments"],
    "tarifas": ["fees"],
    "notificacion": ["notification"],
    "eliminacion": ["deletion"],
    "modificacion": ["modification"],
    "suspension": ["suspension"],
    "incumplimiento": ["breach"],
    "indemnizacion": ["indemnification"],
}


# INICIO VOCABULARIO JURIDICO ADICIONAL
TRADUCCIONES.update({
    "activacion": ["activation", "enable", "opt in"],
    "desactivacion": ["deactivation", "disable", "opt out"],
    "activado": ["enabled"],
    "desactivado": ["disabled"],
    "condiciones": ["conditions", "terms"],
    "propositos": ["purposes", "purpose"],
    "proposito": ["purpose"],
    "procesamiento": ["processing", "process"],
    "procesar": ["process"],
    "aceptar": ["accept", "agree"],
    "acepte": ["accept", "agree"],
    "aceptacion": ["acceptance", "agreement"],
    "terminos": ["terms", "agreement"],
    "indicacion": ["instruction", "read carefully"],
    "indica": ["states", "specifies"],
    "credenciales": ["credentials", "login"],
    "credencial": ["credential"],
    "concede": ["grants", "grant"],
    "concedidos": ["granted"],
    "uso": ["use", "usage"],
    "exclusion": ["exclusion", "exclude"],
    "excluye": ["excludes"],
    "exclusiones": ["exclusions"],
    "maximo": ["maximum", "max"],
    "numero": ["number"],
    "contactos": ["contacts"],
    "contacto": ["contact"],
    "soporte": ["support"],
    "directo": ["direct"],
    "recibir": ["receive"],
    "leyes": ["laws", "regulations"],
    "ley": ["law"],
    "privacidad": ["privacy"],
    "aplicables": ["applicable"],
    "lista": ["list"],
    "distribucion": ["distribution", "distribute"],
    "informacion": ["information"],
    "requerida": ["required"],
    "requisitos": ["requirements"],
    "tienda": ["store"],
    "prohibicion": ["prohibition", "prohibited"],
    "prohibido": ["prohibited"],
    "publicidad": ["advertising"],
    "publicitario": ["advertising"],
    "obtener": ["obtain"],
    "acceso": ["access"],
    "almacenamiento": ["storage"],
    "retencion": ["retention"],
    "eliminar": ["delete", "remove"],
    "eliminado": ["removed", "deleted"],
    "modificar": ["modify"],
    "actualizacion": ["update"],
    "vigencia": ["term", "effective period"],
    "renuncia": ["waiver"],
    "limitacion": ["limitation"],
    "responsable": ["responsible"],
    "deberes": ["duties", "obligations"],
    "obligatorio": ["mandatory", "required"],
    "notificar": ["notify"],
    "aviso": ["notice"],
    "incumplimiento": ["breach", "noncompliance"],
})
# FIN VOCABULARIO JURIDICO ADICIONAL

IGNORAR = {
    "que", "como", "cual", "cuales", "cuando",
    "donde", "entre", "respecto", "sobre",
    "segun", "documento", "version", "anterior",
    "nueva", "nuevo", "cambio", "cambios",
    "produjo", "establece", "indica", "existe",
    "comparacion", "comparar", "del", "las",
    "los", "una", "uno", "por", "con", "sus",
    "para", "desde", "hasta", "este", "esta",
    "son", "fue", "han", "es", "de", "el",
    "la", "un", "en", "y", "se", "al",
}

# Terminos ingleses que pueden aparecer directamente
# en una pregunta escrita principalmente en espanol.
INGLES = {
    "cloud", "services", "service", "third-party",
    "products", "customer", "support", "software",
    "terms", "privacy", "data", "subscription",
    "trial", "license", "users", "agreement",
}


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(
        c for c in texto
        if not unicodedata.combining(c)
    )


def expandir_consulta(pregunta: str) -> str:
    palabras = re.findall(
        r"[a-z0-9]+(?:-[a-z0-9]+)*",
        normalizar(pregunta),
    )

    salida = []
    vistos = set()

    for palabra in palabras:
        if palabra in IGNORAR:
            continue

        equivalencias = TRADUCCIONES.get(
            palabra,
            [palabra] if palabra in INGLES else [],
        )

        # Se usan conceptos generales de la pregunta,
        # nunca las respuestas de referencia.
        for termino in equivalencias:
            if termino not in vistos:
                vistos.add(termino)
                salida.append(termino)

    return " ".join(salida[:24])


def buscar_bilingue(
    pregunta: str,
    top_k: int = 5,
    document_name: Optional[str] = None,
    version_id: Optional[str] = None,
) -> List[Dict[str, Any]]:

    if not pregunta or not pregunta.strip():
        return []

    if top_k < 1:
        return []

    consulta_en = expandir_consulta(pregunta)

    # Candidatos por cada via, sin cambiar los
    # pesos ni el codigo de recuperacion existente.
    candidatos_k = max(30, top_k * 6)

    resultados_es = search_similar_chunks(
        pregunta=pregunta,
        top_k=candidatos_k,
        document_name=document_name,
        version_id=version_id,
    )

    if not consulta_en:
        return resultados_es[:top_k]

    resultados_en = search_similar_chunks(
        pregunta=consulta_en,
        top_k=candidatos_k,
        document_name=document_name,
        version_id=version_id,
    )

    def clave(item):
        return (
            item.get("documento"),
            item.get("version_id"),
            item.get("indice"),
        )

    # Reciprocal Rank Fusion: combina posiciones,
    # sin comparar scores de consultas diferentes.
    fusion = {}

    for origen, resultados in (
        ("ES", resultados_es),
        ("EN", resultados_en),
    ):
        for posicion, item in enumerate(resultados, 1):
            identificador = clave(item)

            if identificador not in fusion:
                fusion[identificador] = {
                    **item,
                    "score_fusion": 0.0,
                    "origenes_busqueda": [],
                }

            fusion[identificador]["score_fusion"] += (
                1.0 / (60 + posicion)
            )
            fusion[identificador][
                "origenes_busqueda"
            ].append(origen)

    ordenados = sorted(
        fusion.values(),
        key=lambda x: x["score_fusion"],
        reverse=True,
    )

    # Prueba experimental de diversidad:
    # reservar hasta dos resultados de cada via.
    seleccion = []
    seleccionados = set()

    for conjunto in (
        resultados_en[:2],
        resultados_es[:2],
        ordenados,
    ):
        for item in conjunto:
            identificador = clave(item)

            if identificador in seleccionados:
                continue

            seleccionados.add(identificador)
            seleccion.append(fusion[identificador])

            if len(seleccion) >= top_k:
                return seleccion

    return seleccion



def buscar_bilingue_rrf(
    pregunta: str,
    top_k: int = 5,
    document_name: Optional[str] = None,
    version_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Recuperacion bilingue con Reciprocal Rank Fusion puro.
    No reserva posiciones ni utiliza respuestas de referencia.
    """
    if not pregunta or not pregunta.strip() or top_k < 1:
        return []

    consulta_en = expandir_consulta(pregunta)
    candidatos_k = max(30, top_k * 6)

    resultados_es = search_similar_chunks(
        pregunta=pregunta,
        top_k=candidatos_k,
        document_name=document_name,
        version_id=version_id,
    )

    if not consulta_en:
        return resultados_es[:top_k]

    resultados_en = search_similar_chunks(
        pregunta=consulta_en,
        top_k=candidatos_k,
        document_name=document_name,
        version_id=version_id,
    )

    fusion = {}

    for origen, resultados in (
        ("ES", resultados_es),
        ("EN", resultados_en),
    ):
        for posicion, item in enumerate(resultados, 1):
            clave = (
                item.get("documento"),
                item.get("version_id"),
                item.get("indice"),
            )

            if clave not in fusion:
                fusion[clave] = {
                    **item,
                    "score_fusion": 0.0,
                    "origenes_busqueda": [],
                }

            fusion[clave]["score_fusion"] += (
                1.0 / (60 + posicion)
            )

            fusion[clave]["origenes_busqueda"].append(origen)

    ordenados = sorted(
        fusion.values(),
        key=lambda item: (
            -item["score_fusion"],
            str(item.get("documento") or ""),
            str(item.get("version_id") or ""),
            str(item.get("indice") or ""),
        ),
    )

    return ordenados[:top_k]
