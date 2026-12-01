
import re
import unicodedata


VALORES_SIN_CLASIFICAR = {
    "",
    "por clasificar",
    "sin clasificar",
    "no clasificado",
    "desconocido",
    "otros",
    "otro",
    "general",
    "none",
    "null",
}


def normalizar(texto):
    texto = str(texto or "")
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(
        c for c in texto
        if not unicodedata.combining(c)
    )
    return texto.lower().strip()


def contiene(texto, patrones):
    return any(
        re.search(patron, texto, re.IGNORECASE)
        for patron in patrones
    )


def clasificar_disposicion(
    titulo="",
    descripcion="",
    evidencia_anterior="",
    evidencia_nueva="",
    categoria_actual="",
):
    """
    Clasifica la materia contractual de un cambio.

    Conserva categorías existentes cuando no hay
    evidencia suficientemente clara para modificarlas.
    """

    titulo_norm = normalizar(titulo)

    texto = normalizar(" ".join([
        titulo,
        descripcion,
        evidencia_anterior,
        evidencia_nueva,
    ]))

    categoria = str(categoria_actual or "").strip()

    reglas = [
        (
            "Suspensión del servicio",
            [
                r"\bsuspension\b",
                r"\bsuspender\b",
                r"\bsuspend\b",
                r"\bsuspension del servicio\b",
                r"\bsuspension por requerimiento legal\b",
            ],
        ),
        (
            "Metadatos documentales",
            [
                r"\bfecha del documento\b",
                r"\bfecha de (?:ultima )?revision\b",
                r"\bfecha de la version\b",
                r"\bversion del documento\b",
                r"\bactualizacion de la fecha\b",
                r"\blast revised\b",
                r"\bdocument version\b",
            ],
        ),
        (
            "Información corporativa",
            [
                r"\bdireccion de (?:la empresa|kong)\b",
                r"\bdomicilio (?:legal|social)\b",
                r"\bsede (?:social|principal)\b",
                r"\bubicacion legal\b",
                r"\binformacion de contacto\b",
                r"\bprincipal place of business\b",
            ],
        ),
        (
            "Activación y desactivación del servicio",
            [
                r"\bactivacion y desactivacion\b",
                r"\bcondiciones de activacion\b",
                r"\bmecanismo de desactivacion\b",
                r"\bmecanismo de activacion\b",
                r"\bopt.out\b",
                r"\bopt.in\b",
                r"\bdesactivar el servicio\b",
                r"\bactivar el servicio\b",
            ],
        ),
        (
            "Interfaz y funcionamiento",
            [
                r"\bmecanismo de entrada\b",
                r"\binterfaz de entrada\b",
                r"\binterfaz grafica\b",
                r"\bprompt box\b",
                r"\binterfaz de usuario\b",
            ],
        ),
        (
            "Alcance del servicio",
            [
                r"\balcance del servicio\b",
                r"\balcance de los servicios\b",
                r"\bservicios de ai assistant\b",
                r"\bampliacion de servicios\b",
                r"\bnuevos servicios incluidos\b",
            ],
        ),
        (
            "Limitaciones de uso y almacenamiento",
            [
                r"\blimitaciones de espacio de almacenamiento\b",
                r"\blimites de almacenamiento\b",
                r"\blimitaciones de almacenamiento\b",
                r"\bcuotas de almacenamiento\b",
                r"\bstorage limitations\b",
                r"\bstorage limits\b",
            ],
        ),

        (
            
            "Ley aplicable y jurisdicción",
            [
                r"\bgoverning law\b",
                r"\bapplicable law\b",
                r"\bjurisdiction\b",
                r"\bexclusive jurisdiction\b",
                r"\bconflict[s]?[ -]of[ -]laws\b",
                r"\bley aplicable\b",
                r"\bjurisdiccion(?:es)?\b",
                r"\btribunales competentes\b",
            ],
        ),
        (
            "Terminación del servicio",
            [
                r"\btermination\b",
                r"\bterminate\b",
                r"\bterminacion\b",
                r"\brescision\b",
                r"\bfinalizacion del servicio\b",
                r"\bcancelacion del servicio\b",
            ],
        ),
        (
            "Protección de datos y privacidad",
            [
                r"\bpersonal data\b",
                r"\bpersonal information\b",
                r"\bprivacy\b",
                r"\bdata protection\b",
                r"\bdatos personales\b",
                r"\bprivacidad\b",
                r"\bproteccion de datos\b",
            ],
        ),
        (
            "Pagos y facturación",
            [
                r"\bpayment\b",
                r"\bbilling\b",
                r"\bsubscription fee\b",
                r"\bfacturacion\b",
                r"\btarifas?\b",
                r"\bpagos?\b",
            ],
        ),
        (
            "Propiedad intelectual y licencias",
            [
                r"\bintellectual property\b",
                r"\bcopyright\b",
                r"\blicen[sc]e\b",
                r"\bpropiedad intelectual\b",
                r"\blicencias?\b",
            ],
        ),
        (
            "Responsabilidad y garantías",
            [
                r"\bliabilit(?:y|ies)\b",
                r"\bwarrant(?:y|ies)\b",
                r"\bindemnif",
                r"\bresponsabilidad\b",
                r"\bgarantias?\b",
                r"\bindemnizacion\b",
            ],
        ),
        (
            "Acceso y uso del servicio",
            [
                r"\baccess to (?:the )?service\b",
                r"\bacceptable use\b",
                r"\buse of (?:the )?service\b",
                r"\bacceso al servicio\b",
                r"\buso aceptable\b",
                r"\buso del servicio\b",
            ],
        ),
        (
            "Modificaciones contractuales",
            [
                r"\bamendments?\b",
                r"\bmodifications? to (?:these )?terms\b",
                r"\bchanges to (?:these )?terms\b",
                r"\bmodificaciones contractuales\b",
                r"\bcambios en los terminos\b",
            ],
        ),
    ]

    # Primero se revisa el título, que normalmente
    # describe la disposición específica.
    for categoria_detectada, patrones in reglas:
        if contiene(titulo_norm, patrones):
            return categoria_detectada

    # Si ya existe una categoría válida y el título
    # no da una clasificación más específica,
    # se conserva la clasificación original.
    if normalizar(categoria) not in VALORES_SIN_CLASIFICAR:
        return categoria

    # Solo se utiliza el contexto completo si
    # una única materia contractual coincide.
    coincidencias = [
        nombre
        for nombre, patrones in reglas
        if contiene(texto, patrones)
    ]

    if len(coincidencias) == 1:
        return coincidencias[0]

    # No se inventa una clasificación cuando
    # las evidencias son insuficientes o ambiguas.
    return "Revisión requerida"
