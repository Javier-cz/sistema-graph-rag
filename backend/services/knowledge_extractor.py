import json
import re
import unicodedata
import logging
import time
import os
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI
from openai import APITimeoutError, APIConnectionError, APIStatusError

load_dotenv()

MODEL_NAME = os.getenv(
    "OPENROUTER_MODEL",
    "deepseek/deepseek-v3.2",
)

OPENROUTER_BASE_URL = os.getenv(
    "OPENROUTER_BASE_URL",
    "https://openrouter.ai/api/v1",
)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

NUM_PREDICT = 1024
NUM_CTX = 4096
REQUEST_TIMEOUT = 45

MAX_CHUNK_CHARS = 3000
MAX_SPLIT_DEPTH = 2
MIN_CHUNK_CHARS = 200

MAX_ENTITIES_PER_CHUNK = 10
MAX_RELATIONS_PER_CHUNK = 5

DEBUG_LLM = True

logger = logging.getLogger(__name__)

# ============================================================
# TIPOS CANÓNICOS
# ============================================================

TIPOS_ENTIDAD = {
    "Usuario", "Plataforma", "DatoPersonal", "Credenciales",
    "Servicio", "Actividad", "Entidad", "Recurso", "Cuenta",
    "Pago", "Contrato", "Empresa", "Suscripcion",
}

TIPOS_RELACION = {
    "RECOPILA", "PROTEGE", "PROHIBE", "OBLIGA_A", "PERMITE",
    "REQUIERE", "USA", "ACCEDE", "ELIMINA", "COMPARTE",
    "TRANSFIERE", "ALMACENA", "AFECTA_A", "PAGA", "CANCELA",
    "MANTIENE",
}


# ============================================================
# COMPATIBILIDAD DE TIPOS
# ============================================================

REGLAS_RELACIONES = {
    "RECOPILA": {
        ("Plataforma", "DatoPersonal"),
        ("Empresa", "DatoPersonal"),
        ("Servicio", "DatoPersonal"),
        ("Entidad", "DatoPersonal"),
    },
    "PROTEGE": {
        ("Plataforma", "DatoPersonal"),
        ("Empresa", "DatoPersonal"),
        ("Servicio", "DatoPersonal"),
        ("Usuario", "DatoPersonal"),
        ("Plataforma", "Cuenta"),
        ("Empresa", "Cuenta"),
        ("Usuario", "Cuenta"),
        ("Plataforma", "Recurso"),
        ("Empresa", "Recurso"),
    },
    "PROHIBE": {
        ("Usuario", "Actividad"),
        ("Plataforma", "Actividad"),
        ("Empresa", "Actividad"),
        ("Entidad", "Actividad"),
        ("Contrato", "Actividad"),
    },
    "OBLIGA_A": {
        ("Contrato", "Usuario"),
        ("Contrato", "Empresa"),
        ("Contrato", "Plataforma"),
        ("Plataforma", "Usuario"),
        ("Empresa", "Usuario"),
        ("Usuario", "Actividad"),
    },
    "PERMITE": {
        ("Plataforma", "Usuario"),
        ("Plataforma", "Servicio"),
        ("Empresa", "Usuario"),
        ("Usuario", "Servicio"),
        ("Contrato", "Usuario"),
        ("Usuario", "Recurso"),
    },
    "REQUIERE": {
        ("Plataforma", "Usuario"),
        ("Plataforma", "Cuenta"),
        ("Servicio", "Usuario"),
        ("Servicio", "Cuenta"),
        ("Contrato", "Usuario"),
        ("Usuario", "Servicio"),
        ("Usuario", "Contrato"),
        ("Usuario", "Pago"),
    },
    "USA": {
        ("Usuario", "Plataforma"),
        ("Usuario", "Servicio"),
        ("Usuario", "Recurso"),
        ("Plataforma", "Recurso"),
        ("Empresa", "Recurso"),
        ("Servicio", "Recurso"),
    },
    "ACCEDE": {
        ("Usuario", "Plataforma"),
        ("Usuario", "Cuenta"),
        ("Usuario", "Servicio"),
        ("Usuario", "Recurso"),
        ("Empresa", "Plataforma"),
        ("Servicio", "Recurso"),
    },
    "ELIMINA": {
        ("Usuario", "Cuenta"),
        ("Usuario", "DatoPersonal"),
        ("Plataforma", "DatoPersonal"),
        ("Plataforma", "Cuenta"),
        ("Empresa", "DatoPersonal"),
        ("Empresa", "Cuenta"),
    },
    "COMPARTE": {
        ("Plataforma", "DatoPersonal"),
        ("Empresa", "DatoPersonal"),
        ("Usuario", "DatoPersonal"),
        ("Plataforma", "Recurso"),
        ("Empresa", "Recurso"),
    },
    "TRANSFIERE": {
        ("Plataforma", "DatoPersonal"),
        ("Empresa", "DatoPersonal"),
        ("Plataforma", "Recurso"),
        ("Empresa", "Recurso"),
        ("Plataforma", "Pago"),
        ("Empresa", "Pago"),
    },
    "ALMACENA": {
        ("Plataforma", "DatoPersonal"),
        ("Plataforma", "Cuenta"),
        ("Plataforma", "Recurso"),
        ("Empresa", "DatoPersonal"),
        ("Empresa", "Cuenta"),
        ("Empresa", "Recurso"),
        ("Servicio", "DatoPersonal"),
        ("Entidad", "DatoPersonal"),
    },
    "AFECTA_A": {
        ("Actividad", "Usuario"),
        ("Actividad", "Cuenta"),
        ("Actividad", "DatoPersonal"),
        ("Empresa", "Usuario"),
        ("Plataforma", "Usuario"),
        ("Servicio", "Usuario"),
        ("Entidad", "Usuario"),
    },
    "PAGA": {
        ("Usuario", "Pago"),
        ("Usuario", "Contrato"),
        ("Empresa", "Pago"),
    },
    "CANCELA": {
        ("Usuario", "Suscripcion"),
        ("Usuario", "Servicio"),
        ("Usuario", "Contrato"),
        ("Usuario", "Cuenta"),
    },
    "MANTIENE": {
        ("Usuario", "Credenciales"),
        ("Usuario", "Cuenta"),
        ("Usuario", "Recurso"),
    },
}


# ============================================================
# NORMALIZACIÓN
# ============================================================

def normalizar_texto(texto: Any) -> str:
    """Normaliza acentos, mayúsculas, espacios y signos."""
    if texto is None:
        return ""

    texto = str(texto)
    texto = texto.replace("\r\n", " ")
    texto = texto.replace("\r", " ")
    texto = texto.replace("\n", " ")
    texto = texto.replace("\t", " ")

    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(
        c for c in texto
        if not unicodedata.combining(c)
    )

    texto = texto.casefold()
    texto = re.sub(r"[^a-z0-9]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def normalizar_nombre(nombre: Any) -> str:
    return normalizar_texto(nombre)


def normalizar_tipo_entidad(tipo: Any) -> str:
    if not tipo:
        return "Entidad"

    t = normalizar_texto(tipo)

    equivalencias = {
        "usuario": "Usuario",
        "usuarios": "Usuario",
        "user": "Usuario",
        "users": "Usuario",
        "plataforma": "Plataforma",
        "plataformas": "Plataforma",
        "platform": "Plataforma",
        "dato personal": "DatoPersonal",
        "datos personales": "DatoPersonal",
        "informacion personal": "DatoPersonal",
        "informacion privada": "DatoPersonal",
        "nombre": "DatoPersonal",
        "correo electronico": "DatoPersonal",
        "correo": "DatoPersonal",
        "email": "DatoPersonal",
        "telefono": "DatoPersonal",
        "direccion ip": "DatoPersonal",
        "ubicacion": "DatoPersonal",
        "identificador": "DatoPersonal",
        "suscripcion": "Suscripcion",
        "suscripciones": "Suscripcion",
        "suscripcion del usuario": "Suscripcion",
        "credencial": "Credenciales",
        "credenciales": "Credenciales",
        "credencial de acceso": "Credenciales",
        "credenciales de acceso": "Credenciales",
        "servicio": "Servicio",
        "servicios": "Servicio",
        "funcion premium": "Servicio",
        "funciones premium": "Servicio",
        "actividad": "Actividad",
        "actividades": "Actividad",
        "actividad ilegal": "Actividad",
        "actividades ilegales": "Actividad",
        "entidad": "Entidad",
        "entidades": "Entidad",
        "tercero": "Entidad",
        "terceros": "Entidad",
        "ley": "Entidad",
        "recurso": "Recurso",
        "recursos": "Recurso",
        "documento": "Recurso",
        "documentos": "Recurso",
        "cuenta": "Cuenta",
        "cuentas": "Cuenta",
        "pago": "Pago",
        "pagos": "Pago",
        "tarifa": "Pago",
        "tarifa del plan contratado": "Pago",
        "contrato": "Contrato",
        "contratos": "Contrato",
        "plan contratado": "Contrato",
        "plan": "Contrato",
        "empresa": "Empresa",
        "empresas": "Empresa",
        "compania": "Empresa",
        "organizacion": "Empresa",
    }

    if t in equivalencias:
        return equivalencias[t]

    for canonico in TIPOS_ENTIDAD:
        if normalizar_texto(canonico) == t:
            return canonico

    return "Entidad"


def normalizar_tipo_relacion(tipo: Any) -> str | None:
    if not tipo:
        return None

    t = str(tipo).strip().upper()
    t = t.replace("-", "_").replace(" ", "_")

    # Normalizar acentos sin cambiar el formato del identificador.
    t = "".join(
        c for c in unicodedata.normalize("NFKD", t)
        if not unicodedata.combining(c)
    )

    equivalencias = {
        "RECOPILAR": "RECOPILA",
        "RECOGE": "RECOPILA",
        "RECOLECTA": "RECOPILA",
        "RECOLECTAR": "RECOPILA",
        "RECABA": "RECOPILA",
        "OBTIENE": "RECOPILA",
        "PROTEGER": "PROTEGE",
        "PROTEGE_A": "PROTEGE",
        "PROHIBIR": "PROHIBE",
        "OBLIGA": "OBLIGA_A",
        "OBLIGAR_A": "OBLIGA_A",
        "REQUIERE_A": "REQUIERE",
        "ACCESO": "ACCEDE",
        "ACCEDER": "ACCEDE",
        "ALMACENA_EN": "ALMACENA",
        "GUARDA": "ALMACENA",
        "TRANSFERIR": "TRANSFIERE",
        "TRANSFIERE_A": "TRANSFIERE",
        "PAGAR": "PAGA",
        "PAGA_A": "PAGA",
        "CANCELAR": "CANCELA",
        "CANCELA_A": "CANCELA",
        "MANTENER": "MANTIENE",
        "MANTIENE_A": "MANTIENE",
        "AFECTA": "AFECTA_A",
    }

    t = equivalencias.get(t, t)
    return t if t in TIPOS_RELACION else None


# ============================================================
# NORMALIZAR Y DEDUPLICAR ENTIDADES
# ============================================================


def validar_y_corregir_entidades(
    entidades: list[dict],
) -> list[dict]:
    tipos_por_nombre = {
        "correo electronico": "DatoPersonal",
        "direccion": "DatoPersonal",
        "direccion de correo electronico": "DatoPersonal",
        "informacion personal": "DatoPersonal",
        "datos personales": "DatoPersonal",
        "dato personal": "DatoPersonal",
        "informacion privada": "DatoPersonal",
        "nombre": "DatoPersonal",
        "correo": "DatoPersonal",
        "email": "DatoPersonal",
        "telefono": "DatoPersonal",
        "direccion ip": "DatoPersonal",
        "ubicacion": "DatoPersonal",
        "identificador": "DatoPersonal",
        "suscripcion": "Suscripcion",
        "suscripciones": "Suscripcion",
        "usuario": "Usuario",
        "usuarios": "Usuario",
        "plataforma": "Plataforma",
        "plataformas": "Plataforma",
        "cuenta": "Cuenta",
        "cuentas": "Cuenta",
        "credenciales": "Credenciales",
        "credencial": "Credenciales",
        "actividad ilegal": "Actividad",
        "actividades ilegales": "Actividad",
        "tarifa del plan contratado": "Pago",
        "tarifa": "Pago",
        "pagos": "Pago",
        "pago": "Pago",
        "plan contratado": "Contrato",
        "contrato": "Contrato",
        "funciones premium": "Servicio",
        "funcion premium": "Servicio",
        "terceros": "Entidad",
        "tercero": "Entidad",
        "ley": "Entidad",
        "empresa": "Empresa",
        "empresas": "Empresa",
        "plataforma de servicio": "Plataforma",
    }

    nombres_dato_personal = {
        "correo electronico",
        "direccion",
        "direccion de correo electronico",
        "informacion personal",
        "datos personales",
        "dato personal",
        "informacion privada",
        "nombre",
        "correo",
        "email",
        "telefono",
        "direccion ip",
        "ubicacion",
        "identificador",
    }

    resultado = []
    vistos = set()

    for entidad in entidades or []:
        if not isinstance(entidad, dict):
            continue

        nombre = str(
            entidad.get("nombre")
            or entidad.get("name")
            or ""
        ).strip()

        if not nombre:
            continue

        clave_nombre = normalizar_nombre(nombre)
        tipo_actual = normalizar_tipo_entidad(
            entidad.get("tipo") or entidad.get("type")
        )

        tipo = tipos_por_nombre.get(clave_nombre, tipo_actual)

        # Usar el nombre canónico para datos personales genéricos.
        if clave_nombre in nombres_dato_personal:
            nombre = "DatoPersonal"
            tipo = "DatoPersonal"

        clave = (normalizar_nombre(nombre), tipo)

        if clave in vistos:
            continue

        vistos.add(clave)
        resultado.append({
            "nombre": nombre,
            "tipo": tipo,
        })

    return resultado



def normalizar_entidades(entidades: Any) -> list[dict]:
    if isinstance(entidades, dict):
        entidades = [entidades]

    if not isinstance(entidades, list):
        return []

    resultado = []
    vistos = set()

    for entidad in entidades:
        if isinstance(entidad, str):
            nombre = entidad.strip()
            tipo = "Entidad"

        elif isinstance(entidad, dict):
            nombre = str(
                entidad.get("nombre")
                or entidad.get("name")
                or entidad.get("entidad")
                or ""
            ).strip()

            tipo = normalizar_tipo_entidad(
                entidad.get("tipo")
                or entidad.get("type")
                or entidad.get("categoria")
            )
        else:
            continue

        if not nombre:
            continue

        tipo = normalizar_tipo_entidad(tipo)
        clave = (normalizar_nombre(nombre), tipo)

        if clave in vistos:
            continue

        vistos.add(clave)
        resultado.append({"nombre": nombre, "tipo": tipo})

    return resultado


# ============================================================
# NORMALIZAR RELACIONES
# ============================================================


def normalizar_relaciones(relaciones: Any) -> list[dict]:
    if isinstance(relaciones, dict):
        relaciones = [relaciones]

    if not isinstance(relaciones, list):
        return []

    nombres_dato_personal = {
        "nombre",
        "correo",
        "correo electronico",
        "direccion",
        "direccion de correo electronico",
        "email",
        "telefono",
        "direccion ip",
        "ubicacion",
        "identificador",
        "dato personal",
        "datos personales",
        "informacion personal",
        "informacion privada",
    }

    def normalizar_extremo(nombre: str) -> str:
        if normalizar_nombre(nombre) in nombres_dato_personal:
            return "DatoPersonal"
        return nombre

    resultado = []

    for relacion in relaciones:
        if not isinstance(relacion, dict):
            continue

        origen = str(
            relacion.get("origen")
            or relacion.get("source")
            or relacion.get("sujeto")
            or ""
        ).strip()

        destino = str(
            relacion.get("destino")
            or relacion.get("target")
            or relacion.get("objeto")
            or ""
        ).strip()

        tipo = normalizar_tipo_relacion(
            relacion.get("tipo")
            or relacion.get("relacion")
            or relacion.get("relation")
            or relacion.get("predicate")
        )

        evidencia = str(
            relacion.get("evidencia")
            or relacion.get("evidence")
            or ""
        ).strip()

        if not origen or not destino or not tipo:
            continue

        resultado.append({
            "origen": normalizar_extremo(origen),
            "tipo": tipo,
            "destino": normalizar_extremo(destino),
            "evidencia": evidencia,
        })

    return resultado



# ============================================================
# RECUPERAR ENTIDADES MENCIONADAS EXPLÍCITAMENTE
# ============================================================

def inferir_tipo_entidad(nombre: str, texto: str = "") -> str:
    clave = normalizar_nombre(nombre)

    tipos_por_nombre = {
        "usuario": "Usuario",
        "usuarios": "Usuario",
        "plataforma": "Plataforma",
        "plataformas": "Plataforma",
        "suscripcion": "Suscripcion",
        "suscripciones": "Suscripcion",
        "cuenta": "Cuenta",
        "cuentas": "Cuenta",
        "dato personal": "DatoPersonal",
        "datos personales": "DatoPersonal",
        "informacion personal": "DatoPersonal",
        "informacion privada": "DatoPersonal",
        "credencial": "Credenciales",
        "credenciales": "Credenciales",
        "servicio": "Servicio",
        "servicios": "Servicio",
        "empresa": "Empresa",
        "empresas": "Empresa",
        "contrato": "Contrato",
        "contratos": "Contrato",
        "pago": "Pago",
        "pagos": "Pago",
        "recurso": "Recurso",
        "recursos": "Recurso",
        "actividad": "Actividad",
        "actividades": "Actividad",
    }

    return tipos_por_nombre.get(clave, "Entidad")


def recuperar_entidades_explicitas(
    texto: str,
    entidades: list[dict],
    relaciones: Any = None,
) -> list[dict]:
    resultado = list(entidades or [])

    mapa = {
        normalizar_nombre(e.get("nombre")): e
        for e in resultado
        if e.get("nombre")
    }

    texto_norm = normalizar_texto(texto)

    # Se buscan los patrones sobre el texto ya normalizado.
    patrones = [
        (r"\bsuscripciones?\b", "Suscripcion", "Suscripcion"),
        (r"\busuarios?\b", "Usuario", "Usuario"),
        (r"\bplataformas?\b", "Plataforma", "Plataforma"),
        (r"\bcuentas?\b", "Cuenta", "Cuenta"),
        (r"\bdatos personales\b", "DatoPersonal", "DatoPersonal"),
        (r"\bdato personal\b", "DatoPersonal", "DatoPersonal"),
        (r"\binformacion personal\b", "DatoPersonal", "DatoPersonal"),
        (r"\binformacion privada\b", "DatoPersonal", "DatoPersonal"),
        (r"\bcredenciales?\b", "Credenciales", "Credenciales"),
        (r"\bservicios?\b", "Servicio", "Servicio"),
        (r"\bfunciones premium\b", "Servicio", "Servicio"),
        (r"\bfuncion premium\b", "Servicio", "Servicio"),
        (r"\bempresas?\b", "Empresa", "Empresa"),
        (r"\bcontratos?\b", "Contrato", "Contrato"),
        (r"\bplanes? contratados?\b", "Contrato", "Contrato"),
        (r"\bpagos?\b", "Pago", "Pago"),
        (r"\btarifas?\b", "Pago", "Pago"),
        (r"\brecursos?\b", "Recurso", "Recurso"),
        (r"\bactividades?\b", "Actividad", "Actividad"),
        (r"\bterceros?\b", "Entidad", "Entidad"),
    ]

    for patron, nombre_canonico, tipo in patrones:
        if not re.search(patron, texto_norm):
            continue

        clave = normalizar_nombre(nombre_canonico)

        if clave not in mapa:
            nueva = {"nombre": nombre_canonico, "tipo": tipo}
            resultado.append(nueva)
            mapa[clave] = nueva

    # Recupera extremos propuestos por Ollama solo si se mencionan
    # literalmente en el texto normalizado.
    for relacion in normalizar_relaciones(relaciones):
        for campo in ("origen", "destino"):
            nombre = relacion[campo]
            clave = normalizar_nombre(nombre)

            if clave in mapa:
                continue

            if clave and clave in texto_norm:
                nueva = {
                    "nombre": nombre,
                    "tipo": inferir_tipo_entidad(nombre, texto),
                }
                resultado.append(nueva)
                mapa[clave] = nueva

    return validar_y_corregir_entidades(resultado)


# ============================================================
# MAPA Y BÚSQUEDA DE ENTIDADES
# ============================================================

def crear_mapa_entidades(entidades: list[dict]) -> dict[str, dict]:
    mapa = {}

    for entidad in entidades or []:
        nombre = str(entidad.get("nombre") or "").strip()

        if not nombre:
            continue

        # Normalizar tanto nombres como tipos antes de indexarlos.
        clave = normalizar_nombre(nombre)
        entidad_canonica = {
            "nombre": nombre,
            "tipo": normalizar_tipo_entidad(entidad.get("tipo")),
        }

        # Si hay duplicados por diferencias de tildes, conserva
        # la primera representación canónica que se haya encontrado.
        mapa.setdefault(clave, entidad_canonica)

    return mapa


def buscar_entidad(
    nombre: Any,
    mapa: dict[str, dict],
) -> dict | None:
    if not nombre:
        return None

    return mapa.get(normalizar_nombre(nombre))


# ============================================================
# VALIDACIÓN DE EVIDENCIA
# ============================================================

def recuperar_evidencia_literal(
    texto: str,
    evidencia: str,
    tipo_relacion: str,
) -> str | None:
    """
    Recupera una oración literal del texto original si la evidencia
    generada por el modelo tiene caracteres '?' o errores de espacios.
    """
    if not texto or not evidencia:
        return None

    # Conservar la evidencia si ya es una cita literal válida.
    evidencia_valida, _ = validar_evidencia_relacion(
        texto,
        {"evidencia": evidencia},
    )
    if evidencia_valida:
        return evidencia

    evidencia_norm = normalizar_texto(evidencia)
    tipo = normalizar_tipo_relacion(tipo_relacion)

    verbos_por_tipo = {
        "RECOPILA": (
            "recopila", "recopilar", "recoge", "recolecta", "recaba",
        ),
        "CANCELA": (
            "cancela", "cancelar", "anula", "anular", "termina",
            "finaliza", "dar de baja",
        ),
    }

    verbos = verbos_por_tipo.get(tipo, ())

    # No recuperar una oración si la evidencia no menciona
    # el verbo que respalda la relación.
    if not any(verbo in evidencia_norm for verbo in verbos):
        return None

    # Examinar oraciones del texto original, conservando las tildes.
    oraciones = re.split(r"(?<=[.!?])\s+", texto.strip())

    palabras_clave = [
        palabra
        for palabra in evidencia_norm.split()
        if len(palabra) > 3
    ]

    for oracion in oraciones:
        oracion_norm = normalizar_texto(oracion)

        if not any(verbo in oracion_norm for verbo in verbos):
            continue

        if not palabras_clave:
            continue

        coincidencias = sum(
            palabra in oracion_norm
            for palabra in palabras_clave
        )

        if coincidencias / len(palabras_clave) >= 0.5:
            return oracion.strip()

    return None


def validar_evidencia_relacion(
    texto: str,
    relacion: dict,
) -> tuple[bool, str]:
    evidencia = str(relacion.get("evidencia") or "").strip()

    if not evidencia:
        return False, "La relación no contiene evidencia."

    texto_norm = normalizar_texto(texto)
    evidencia_norm = normalizar_texto(evidencia)

    if not evidencia_norm:
        return False, "La evidencia está vacía después de normalizar."

    if evidencia_norm not in texto_norm:
        return False, "La evidencia no aparece en el texto fuente."

    return True, "La evidencia aparece en el texto fuente."


# ============================================================
# VALIDACIÓN SEMÁNTICA
# ============================================================

def validar_semantica_relacion(
    tipo_relacion: str,
    evidencia: str,
    origen: str,
    destino: str,
) -> tuple[bool, str]:
    ev = normalizar_texto(evidencia)
    tipo = normalizar_tipo_relacion(tipo_relacion)

    reglas_semanticas = {
        "RECOPILA": (
            ("recopila", "recopilar", "recoge", "recolecta", "recaba", "obtiene"),
            (
                "dato", "informacion personal", "informacion privada",
                "nombre", "correo", "direccion", "telefono",
                "direccion ip", "ubicacion", "identificador",
            ),
            "La evidencia no demuestra que se recopilen datos.",
            "La evidencia no identifica los datos recopilados.",
        ),
        "TRANSFIERE": (
            (
                "transfiere", "transferir", "transmitir", "comunica",
                "envia", "cede", "facilita", "comparte con",
            ),
            (),
            "La evidencia no demuestra una transferencia.",
            "",
        ),
        "ALMACENA": (
            (
                "almacena", "almacenar", "guarda", "guardar",
                "conserva", "conservar", "registra", "registrar",
            ),
            (),
            "La evidencia no demuestra almacenamiento.",
            "",
        ),
        "PROHIBE": (
            (
                "prohibe", "prohibido", "no se permite", "no podra",
                "no puede", "no debera", "no debe",
            ),
            (),
            "La evidencia no expresa una prohibición.",
            "",
        ),
        "PAGA": (
            (
                "paga", "pagar", "abonara", "abonar", "cobra",
                "cobrar", "factura", "facturar",
            ),
            (),
            "La evidencia no demuestra pago o cobro.",
            "",
        ),
        "CANCELA": (
            (
                "cancela", "cancelar", "anula", "anular", "termina",
                "terminar", "dar de baja", "finaliza", "finalizar",
                "rescindir", "rescinde",
            ),
            (),
            "La evidencia no demuestra una cancelación.",
            "",
        ),
        "MANTIENE": (
            (
                "mantiene", "mantener", "continua", "continuar",
                "permanece", "permanecer", "vigente", "vigencia",
            ),
            (),
            "La evidencia no demuestra continuidad.",
            "",
        ),
        "PROTEGE": (
            (
                "protege", "proteger", "proteccion", "seguridad",
                "salvaguarda", "salvaguardar", "cifrado",
                "encripta", "encriptar",
            ),
            (),
            "La evidencia no demuestra protección.",
            "",
        ),
        "COMPARTE": (
            (
                "comparte", "compartir", "comunicara", "comunicar",
                "divulga", "divulgar", "revela", "revelar",
                "proporciona a", "facilita a",
            ),
            (),
            "La evidencia no demuestra que se comparta información.",
            "",
        ),
    }

    if tipo not in reglas_semanticas:
        return True, "No hay regla semántica específica para esta relación."

    verbos, terminos, mensaje_verbo, mensaje_terminos = reglas_semanticas[tipo]

    if not any(v in ev for v in verbos):
        return False, mensaje_verbo

    if terminos and not any(t in ev for t in terminos):
        return False, mensaje_terminos

    return True, "Relación semánticamente válida."


# ============================================================
# VALIDACIÓN COMPLETA DE RELACIONES
# ============================================================

def validar_relaciones(
    relaciones: Any,
    entidades: list[dict],
    texto: str,
) -> list[dict]:
    relaciones_norm = normalizar_relaciones(relaciones)
    mapa = crear_mapa_entidades(entidades)

    resultado = []
    vistos = set()

    for relacion in relaciones_norm:
        origen_nombre = relacion["origen"]
        destino_nombre = relacion["destino"]
        tipo = relacion["tipo"]
        evidencia = relacion["evidencia"]

        origen_entidad = buscar_entidad(origen_nombre, mapa)
        destino_entidad = buscar_entidad(destino_nombre, mapa)

        if origen_entidad is None or destino_entidad is None:
            logger.debug(
                "Relación rechazada: entidad desconocida. "
                "Origen=%r (clave=%r), destino=%r (clave=%r), "
                "entidades disponibles=%r",
                origen_nombre,
                normalizar_nombre(origen_nombre),
                destino_nombre,
                normalizar_nombre(destino_nombre),
                list(mapa.keys()),
            )
            continue

        origen_tipo = origen_entidad["tipo"]
        destino_tipo = destino_entidad["tipo"]

        pares_validos = REGLAS_RELACIONES.get(tipo, set())

        if (origen_tipo, destino_tipo) not in pares_validos:
            logger.debug(
                "Relación rechazada por tipos incompatibles: "
                "%s (%s) --%s--> %s (%s)",
                origen_entidad["nombre"],
                origen_tipo,
                tipo,
                destino_entidad["nombre"],
                destino_tipo,
            )
            continue

        
        evidencia_recuperada = recuperar_evidencia_literal(
            texto=texto,
            evidencia=evidencia,
            tipo_relacion=tipo,
        )

        if evidencia_recuperada is None:
            logger.debug(
                "Relación rechazada: no se pudo recuperar evidencia "
                "literal. Tipo=%s, evidencia=%r",
                tipo,
                evidencia,
            )
            continue

        evidencia = evidencia_recuperada


        semantica_valida, motivo = validar_semantica_relacion(
            tipo,
            evidencia,
            origen_entidad["nombre"],
            destino_entidad["nombre"],
        )

        if not semantica_valida:
            logger.debug(
                "Relación rechazada por semántica: %s. Evidencia=%r",
                motivo,
                evidencia,
            )
            continue

        origen_canonico = origen_entidad["nombre"]
        destino_canonico = destino_entidad["nombre"]

        clave = (
            normalizar_nombre(origen_canonico),
            tipo,
            normalizar_nombre(destino_canonico),
        )

        if clave in vistos:
            continue

        vistos.add(clave)

        resultado.append({
            "origen": origen_canonico,
            "tipo": tipo,
            "destino": destino_canonico,
            "evidencia": evidencia,
        })

    return resultado


# ============================================================
# PROMPT PARA OLLAMA
# ============================================================



def construir_prompt(texto: str) -> str:
    return f"""
Eres un extractor de entidades y relaciones jurídicas
de documentos de términos de servicio (ToS).

Analiza exclusivamente el TEXTO FUENTE.
Devuelve un único objeto JSON válido, sin Markdown
ni explicaciones.

FORMATO OBLIGATORIO:
{{
  "entidades": [
    {{"nombre": "Usuario", "tipo": "Usuario"}},
    {{"nombre": "Servicio", "tipo": "Servicio"}}
  ],
  "relaciones": [
    {{
      "origen": "Usuario",
      "tipo": "USA",
      "destino": "Servicio",
      "evidencia": "cita literal del texto fuente"
    }}
  ]
}}

TIPOS DE ENTIDAD PERMITIDOS:
{", ".join(sorted(TIPOS_ENTIDAD))}

TIPOS DE RELACION PERMITIDOS:
{", ".join(sorted(TIPOS_RELACION))}

REGLAS:
- Extrae solamente información presente en el texto.
- Identifica entidades jurídicas y sus relaciones explícitas.
- Utiliza exclusivamente los tipos permitidos.
- No generes una relación USA únicamente porque
  el texto mencione que alguien es responsable
  de un contenido o servicio.

- No generes una relación PERMITE cuando el texto
  describa una suspensión, prohibición o restricción.

- No generes una relación OBLIGA_A cuando el texto
  únicamente indique un incumplimiento contractual.

- No reemplaces una acción jurídica por otra
  para ajustarla a los tipos disponibles.

- Si ninguna relación permitida representa
  fielmente la disposición, omite esa relación.

- Es preferible devolver cero relaciones antes
  que introducir relaciones semánticamente incorrectas.
- Los extremos de cada relación deben aparecer
  en la lista de entidades.
- Los nombres de origen y destino deben coincidir
  exactamente con los nombres de las entidades.
- La evidencia debe ser un fragmento literal del texto
  fuente que demuestre la relación.
- Conserva el significado de permisos, prohibiciones
  y obligaciones.
- No interpretes una posibilidad como un hecho ocurrido.
- No inventes entidades, relaciones ni evidencias.
- No incluyas propiedades adicionales.
- Máximo {MAX_ENTITIES_PER_CHUNK} entidades.
- Máximo {MAX_RELATIONS_PER_CHUNK} relaciones.
- Si no existen relaciones justificadas, devuelve [].

TEXTO FUENTE:
<texto>
{texto}
</texto>

JSON:
""".strip()



# ============================================================
# EXTRAER JSON DE OLLAMA
# ============================================================

def extraer_json_respuesta(respuesta: str) -> dict:
    if not respuesta:
        raise ValueError("Ollama devolvió una respuesta vacía.")

    contenido = respuesta.strip()
    contenido = re.sub(
        r"^```(?:json)?\s*",
        "",
        contenido,
        flags=re.IGNORECASE,
    )
    contenido = re.sub(r"\s*```$", "", contenido)

    try:
        resultado = json.loads(contenido)
        if isinstance(resultado, dict):
            return resultado
    except json.JSONDecodeError:
        pass

    inicio = contenido.find("{")

    if inicio == -1:
        raise ValueError("No se encontró un objeto JSON en la respuesta.")

    profundidad = 0
    dentro_string = False
    escape = False

    for indice in range(inicio, len(contenido)):
        c = contenido[indice]

        if escape:
            escape = False
            continue

        if c == "\\" and dentro_string:
            escape = True
            continue

        if c == '"':
            dentro_string = not dentro_string
            continue

        if dentro_string:
            continue

        if c == "{":
            profundidad += 1
        elif c == "}":
            profundidad -= 1

            if profundidad == 0:
                fragmento = contenido[inicio:indice + 1]
                resultado = json.loads(fragmento)

                if isinstance(resultado, dict):
                    return resultado
                break

    raise ValueError("No fue posible interpretar el JSON de Ollama.")


# ============================================================
# LLAMADA A OPENROUTER
# ============================================================


# ============================================================
# LLAMADA A OPENROUTER CON REINTENTOS CONTROLADOS
# ============================================================

def llamar_ollama(texto: str) -> dict:
    """
    Extrae entidades y relaciones jurídicas mediante OpenRouter.

    Conserva el nombre llamar_ollama para mantener la
    compatibilidad con las llamadas existentes.

    Realiza reintentos si el proveedor devuelve:
    - Una respuesta sin opciones.
    - Contenido vacío.
    - JSON inválido.
    - Una estructura que no contiene listas válidas.
    """

    if not OPENROUTER_API_KEY:
        raise RuntimeError(
            "Falta OPENROUTER_API_KEY en el archivo .env."
        )

    prompt = construir_prompt(texto)
    inicio = time.perf_counter()

    MAX_INTENTOS = 3
    ESPERA_ENTRE_INTENTOS = 3

    cliente = OpenAI(
        api_key=OPENROUTER_API_KEY,
        base_url=OPENROUTER_BASE_URL,
        timeout=REQUEST_TIMEOUT,
        max_retries=2,
    )

    ultimo_error = None

    for intento in range(1, MAX_INTENTOS + 1):

        logger.info(
            "[OPENROUTER] Extracción de conocimiento. "
            "Intento %s/%s | Modelo=%s | Caracteres=%s",
            intento,
            MAX_INTENTOS,
            MODEL_NAME,
            len(texto),
        )

        try:
            # =============================================
            # 1. SOLICITAR EXTRACCIÓN A OPENROUTER
            # =============================================

            respuesta = cliente.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Extrae entidades y relaciones "
                            "del texto siguiendo estrictamente "
                            "las instrucciones proporcionadas. "
                            "Devuelve únicamente un objeto "
                            "JSON válido."
                        ),
                    },
                    {
                        "role": "user",
                        "content": prompt,
                    },
                ],
                temperature=0,
                max_tokens=NUM_PREDICT,
                response_format={
                    "type": "json_object"
                },
            )

            # =============================================
            # 2. VERIFICAR SI EXISTEN OPCIONES
            # =============================================

            if not respuesta.choices:

                detalle_proveedor = None

                if hasattr(respuesta, "model_extra"):
                    detalle_proveedor = (
                        respuesta.model_extra or {}
                    )

                logger.warning(
                    "[OPENROUTER] Respuesta sin opciones. "
                    "Intento=%s/%s | Modelo=%s | "
                    "ID=%s | Detalles=%s",
                    intento,
                    MAX_INTENTOS,
                    getattr(respuesta, "model", None),
                    getattr(respuesta, "id", None),
                    detalle_proveedor,
                )

                raise ValueError(
                    "OpenRouter devolvió choices vacío."
                )

            # =============================================
            # 3. VERIFICAR CONTENIDO
            # =============================================

            opcion = respuesta.choices[0]

            respuesta_modelo = opcion.message.content

            razon_finalizacion = getattr(
                opcion,
                "finish_reason",
                None,
            )

            if (
                not isinstance(respuesta_modelo, str)
                or not respuesta_modelo.strip()
            ):

                logger.warning(
                    "[OPENROUTER] Contenido vacío. "
                    "Intento=%s/%s | "
                    "Motivo finalización=%s",
                    intento,
                    MAX_INTENTOS,
                    razon_finalizacion,
                )

                raise ValueError(
                    "OpenRouter devolvió contenido vacío."
                )

            if razon_finalizacion == "length":

                logger.warning(
                    "[OPENROUTER] Respuesta truncada "
                    "por límite de tokens. "
                    "NUM_PREDICT=%s",
                    NUM_PREDICT,
                )

                raise ValueError(
                    "La extracción superó el límite "
                    "de tokens de salida."
                )

            # =============================================
            # 4. CONVERTIR RESPUESTA A JSON
            # =============================================

            try:
                resultado = extraer_json_respuesta(
                    respuesta_modelo
                )

            except (
                ValueError,
                json.JSONDecodeError,
            ) as error:

                raise ValueError(
                    "OpenRouter devolvió JSON inválido."
                ) from error

            if not isinstance(resultado, dict):
                raise ValueError(
                    "La respuesta JSON debe ser "
                    "un objeto."
                )

            # =============================================
            # 5. VALIDAR ENTIDADES Y RELACIONES
            # =============================================

            entidades = resultado.get("entidades", [])

            relaciones = resultado.get("relaciones", [])

            if not isinstance(entidades, list):
                raise ValueError(
                    "Las entidades extraídas "
                    "deben ser una lista."
                )

            if not isinstance(relaciones, list):
                raise ValueError(
                    "Las relaciones extraídas "
                    "deben ser una lista."
                )

            # =============================================
            # 6. REGISTRAR EJECUCIÓN CORRECTA
            # =============================================

            logger.info(
                "[OPENROUTER] Extracción correcta. "
                "Intento=%s/%s | "
                "Duración=%.2fs | "
                "Entidades=%s | "
                "Relaciones=%s | "
                "Modelo=%s",
                intento,
                MAX_INTENTOS,
                time.perf_counter() - inicio,
                len(entidades),
                len(relaciones),
                getattr(respuesta, "model", MODEL_NAME),
            )

            if DEBUG_LLM:
                logger.debug(
                    "Respuesta de OpenRouter: %r",
                    respuesta_modelo,
                )

            return resultado

        # =============================================
        # ERRORES DE CONEXIÓN Y API
        # =============================================

        except APITimeoutError as error:

            ultimo_error = (
                "OpenRouter excedió el tiempo "
                f"de espera de {REQUEST_TIMEOUT} segundos."
            )

            logger.warning(
                "[OPENROUTER] Timeout. "
                "Intento=%s/%s",
                intento,
                MAX_INTENTOS,
            )

        except APIConnectionError as error:

            ultimo_error = (
                "No fue posible conectar con OpenRouter."
            )

            logger.warning(
                "[OPENROUTER] Error de conexión. "
                "Intento=%s/%s | Error=%s",
                intento,
                MAX_INTENTOS,
                error,
            )

        except APIStatusError as error:

            codigo = error.status_code

            ultimo_error = (
                f"OpenRouter devolvió HTTP {codigo}."
            )

            logger.warning(
                "[OPENROUTER] Error HTTP %s. "
                "Intento=%s/%s | Error=%s",
                codigo,
                intento,
                MAX_INTENTOS,
                error,
            )

            # No repetir errores permanentes.
            if codigo not in (408, 429, 500, 502, 503, 504):
                raise RuntimeError(
                    ultimo_error
                ) from error

        except ValueError as error:

            ultimo_error = str(error)

            logger.warning(
                "[OPENROUTER] Respuesta inválida. "
                "Intento=%s/%s | Motivo=%s",
                intento,
                MAX_INTENTOS,
                ultimo_error,
            )

        except Exception as error:

            logger.exception(
                "[OPENROUTER] Error inesperado."
            )

            raise RuntimeError(
                "Error inesperado durante "
                f"la extracción: {error}"
            ) from error

        # =============================================
        # ESPERAR ANTES DEL SIGUIENTE INTENTO
        # =============================================

        if intento < MAX_INTENTOS:

            espera = (
                ESPERA_ENTRE_INTENTOS * intento
            )

            logger.info(
                "[OPENROUTER] Reintentando "
                "en %s segundos...",
                espera,
            )

            time.sleep(espera)

    # =============================================
    # FALLO DEFINITIVO
    # =============================================

    raise RuntimeError(
        "No fue posible completar la extracción "
        f"después de {MAX_INTENTOS} intentos. "
        f"Último error: {ultimo_error}"
    )



# ============================================================
# DIVISIÓN DE TEXTO
# ============================================================

def dividir_texto(
    texto: str,
    max_caracteres: int = MAX_CHUNK_CHARS,
) -> list[str]:
    texto = str(texto or "").strip()

    if not texto:
        return []

    if max_caracteres < 1:
        raise ValueError("max_caracteres debe ser mayor que cero.")

    if len(texto) <= max_caracteres:
        return [texto]

    parrafos = re.split(r"\n\s*\n", texto)
    fragmentos = []
    actual = ""

    def agregar_oracion(oracion: str) -> None:
        nonlocal actual
        oracion = oracion.strip()

        if not oracion:
            return

        if len(oracion) > max_caracteres:
            if actual:
                fragmentos.append(actual)
                actual = ""

            palabras = oracion.split()
            bloque = ""

            for palabra in palabras:
                if len(palabra) > max_caracteres:
                    if bloque:
                        fragmentos.append(bloque)
                        bloque = ""

                    for inicio in range(0, len(palabra), max_caracteres):
                        fragmentos.append(
                            palabra[inicio:inicio + max_caracteres]
                        )
                    continue

                candidato = f"{bloque} {palabra}".strip()

                if len(candidato) <= max_caracteres:
                    bloque = candidato
                else:
                    if bloque:
                        fragmentos.append(bloque)
                    bloque = palabra

            if bloque:
                actual = bloque
            return

        candidato = f"{actual} {oracion}".strip() if actual else oracion

        if len(candidato) <= max_caracteres:
            actual = candidato
        else:
            if actual:
                fragmentos.append(actual)
            actual = oracion

    for parrafo in parrafos:
        parrafo = parrafo.strip()

        if not parrafo:
            continue

        candidato = f"{actual}\n\n{parrafo}" if actual else parrafo

        if len(candidato) <= max_caracteres:
            actual = candidato
            continue

        if actual:
            fragmentos.append(actual)
            actual = ""

        if len(parrafo) <= max_caracteres:
            actual = parrafo
            continue

        for oracion in re.split(r"(?<=[.!?])\s+", parrafo):
            agregar_oracion(oracion)

    if actual:
        fragmentos.append(actual)

    return [f.strip() for f in fragmentos if f.strip()]


def dividir_recursivamente(
    texto: str,
    profundidad: int = 0,
) -> list[str]:
    texto = str(texto or "").strip()

    if not texto:
        return []

    if len(texto) <= MAX_CHUNK_CHARS:
        return [texto]

    partes = dividir_texto(texto, max_caracteres=MAX_CHUNK_CHARS)
    resultado = []

    for parte in partes:
        parte = parte.strip()

        if not parte:
            continue

        if len(parte) <= MAX_CHUNK_CHARS:
            resultado.append(parte)
        elif profundidad >= MAX_SPLIT_DEPTH:
            resultado.extend(
                dividir_texto(parte, max_caracteres=MAX_CHUNK_CHARS)
            )
        else:
            resultado.extend(
                dividir_recursivamente(parte, profundidad + 1)
            )

    return resultado



# ============================================================
# EXTRAER CONOCIMIENTO DE UN FRAGMENTO
# ============================================================

def recuperar_relaciones_explicitas(texto, relaciones=None):
    """
    Recupera relaciones explícitas que Ollama pudo omitir.
    Las relaciones recuperadas todavía deben pasar por validar_relaciones().
    Evita recuperar relaciones cuando la acción está negada.
    """
    import re

    relaciones = list(relaciones or [])

    patrones = [
        {
            "patron": r"\b(?:la\s+)?empresa\b.*?\bprotege\b.*?\b(?:informacion personal|datos personales)\b",
            "origen": "Empresa",
            "tipo": "PROTEGE",
            "destino": "DatoPersonal",
            "verbo": r"protege",
        },
        {
            "patron": r"\b(?:la\s+)?plataforma\b.*?\bcomparte\b.*?\b(?:correo electronico|correo|email|informacion personal|datos personales)\b",
            "origen": "Plataforma",
            "tipo": "COMPARTE",
            "destino": "DatoPersonal",
            "verbo": r"comparte",
        },
    ]

    for oracion in re.split(r"(?<=[.!?])\s+", texto.strip()):
        oracion_normalizada = normalizar_texto(oracion)

        for regla in patrones:
            coincidencia = re.search(
                regla["patron"],
                oracion_normalizada,
            )

            if not coincidencia:
                continue

            # Evitar relaciones afirmativas si el verbo está negado.
            patron_negacion = (
                rf"\bno\s+{regla['verbo']}\b"
            )

            if re.search(patron_negacion, oracion_normalizada):
                continue

            relaciones.append({
                "origen": regla["origen"],
                "tipo": regla["tipo"],
                "destino": regla["destino"],
                "evidencia": oracion.strip(),
            })

    return relaciones


def extraer_de_un_chunk(texto: str) -> dict:
    texto = str(texto or "").strip()

    if not texto:
        return {"entidades": [], "relaciones": []}

    datos = llamar_ollama(texto)

    entidades_brutas = (
        datos.get("entidades")
        or datos.get("entities")
        or []
    )

    relaciones_brutas = (
        datos.get("relaciones")
        or datos.get("relaciones_semanticas")
        or datos.get("relations")
        or []
    )

    entidades = normalizar_entidades(entidades_brutas)
    entidades = validar_y_corregir_entidades(entidades)

    # Recuperar Suscripcion y otros extremos aunque Ollama no los haya
    # incluido en la lista de entidades.
    entidades = recuperar_entidades_explicitas(
        texto=texto,
        entidades=entidades,
        relaciones=relaciones_brutas,
    )

    logger.info("Entidades tras recuperación explícita: %s", len(entidades))
    logger.info("Relaciones recibidas del modelo: %s", len(relaciones_brutas))

    if DEBUG_LLM:
        logger.debug("Entidades originales de Ollama: %r", entidades_brutas)
        logger.debug("Relaciones originales de Ollama: %r", relaciones_brutas)

    logger.info("DIAGNÓSTICO: relaciones brutas = %r", relaciones_brutas)

    
# Recuperar relaciones explícitas que Ollama haya omitido.
    relaciones_recuperadas = recuperar_relaciones_explicitas(
        texto=texto,
        relaciones=relaciones_brutas,
    )

    logger.info(
        "DIAGNÓSTICO: relaciones después de recuperación = %r",
        relaciones_recuperadas,
    )

# Validar tanto las relaciones del modelo como las recuperadas.
    relaciones = validar_relaciones(
        relaciones=relaciones_recuperadas,
        entidades=entidades,
        texto=texto,
    )


    logger.info("DIAGNÓSTICO: relaciones validadas = %r", relaciones)

    relaciones = relaciones[:MAX_RELATIONS_PER_CHUNK]

    entidades_necesarias = {
        normalizar_nombre(relacion[campo])
        for relacion in relaciones
        for campo in ("origen", "destino")
    }

    entidades_finales = []
    incluidas = set()

    # Primero, todas las entidades que participan en relaciones válidas.
    for entidad in entidades:
        clave = normalizar_nombre(entidad["nombre"])

        if clave in entidades_necesarias and clave not in incluidas:
            entidades_finales.append(entidad)
            incluidas.add(clave)

    # Después, entidades adicionales hasta alcanzar el máximo.
    for entidad in entidades:
        clave = normalizar_nombre(entidad["nombre"])

        if clave in incluidas:
            continue

        if len(entidades_finales) >= MAX_ENTITIES_PER_CHUNK:
            break

        entidades_finales.append(entidad)
        incluidas.add(clave)

    logger.info(
        "Fragmento procesado: %s entidades y %s relaciones válidas.",
        len(entidades_finales),
        len(relaciones),
    )

    return {
        "entidades": entidades_finales,
        "relaciones": relaciones,
    }


# ============================================================
# COMBINAR RESULTADOS
# ============================================================

def combinar_resultados(resultados: list[dict]) -> dict:
    entidades_finales = []
    relaciones_finales = []

    entidades_vistas = set()
    relaciones_vistas = set()

    for resultado in resultados:
        for entidad in resultado.get("entidades", []):
            nombre = str(entidad.get("nombre") or "").strip()
            tipo = normalizar_tipo_entidad(entidad.get("tipo"))

            if not nombre:
                continue

            clave = (normalizar_nombre(nombre), tipo)

            if clave in entidades_vistas:
                continue

            entidades_vistas.add(clave)
            entidades_finales.append({
                "nombre": nombre,
                "tipo": tipo,
            })

        for relacion in resultado.get("relaciones", []):
            origen = str(relacion.get("origen") or "").strip()
            tipo = normalizar_tipo_relacion(relacion.get("tipo"))
            destino = str(relacion.get("destino") or "").strip()
            evidencia = str(relacion.get("evidencia") or "").strip()

            if not origen or not tipo or not destino:
                continue

            clave = (
                normalizar_nombre(origen),
                tipo,
                normalizar_nombre(destino),
            )

            if clave in relaciones_vistas:
                continue

            relaciones_vistas.add(clave)
            relaciones_finales.append({
                "origen": origen,
                "tipo": tipo,
                "destino": destino,
                "evidencia": evidencia,
            })

    entidades_finales = validar_y_corregir_entidades(entidades_finales)

    return {
        "entidades": entidades_finales,
        "relaciones": relaciones_finales,
    }


# ============================================================
# FUNCIÓN PRINCIPAL
# ============================================================

def extract_knowledge_batch(items: Any) -> dict:
    if items is None:
        return {"entidades": [], "relaciones": []}

    if isinstance(items, str):
        elementos = [items]

    elif isinstance(items, dict):
        texto = (
            items.get("texto")
            or items.get("text")
            or items.get("contenido")
            or ""
        )
        elementos = [texto]

    elif isinstance(items, tuple) and len(items) == 2:
        elementos = [items[1]]

    elif isinstance(items, list):
        elementos = []

        for item in items:
            if isinstance(item, str):
                elementos.append(item)

            elif isinstance(item, tuple) and len(item) == 2:
                elementos.append(item[1])

            elif isinstance(item, dict):
                texto = (
                    item.get("texto")
                    or item.get("text")
                    or item.get("contenido")
                    or ""
                )

                if texto:
                    elementos.append(texto)

            else:
                logger.warning(
                    "Elemento ignorado por formato no compatible: %s",
                    type(item).__name__,
                )

    else:
        logger.warning(
            "Formato de entrada no compatible: %s",
            type(items).__name__,
        )
        return {"entidades": [], "relaciones": []}

    resultados = []

    for texto in elementos:
        if texto is None:
            continue

        texto = str(texto).strip()

        if not texto:
            continue

        fragmentos = dividir_recursivamente(texto)

        logger.info(
            "Texto de %s caracteres dividido en %s fragmentos.",
            len(texto),
            len(fragmentos),
        )

        for indice, fragmento in enumerate(fragmentos, start=1):
            if not fragmento.strip():
                continue

            logger.info(
                "Procesando fragmento %s/%s (%s caracteres).",
                indice,
                len(fragmentos),
                len(fragmento),
            )

            if len(fragmento) < MIN_CHUNK_CHARS:
                logger.debug(
                    "Procesando fragmento corto de %s caracteres.",
                    len(fragmento),
                )

            resultados.append(extraer_de_un_chunk(fragmento))

    return combinar_resultados(resultados)


# ============================================================
# ALIAS DE COMPATIBILIDAD
# ============================================================

def extract_knowledge(texto: Any) -> dict:
    return extract_knowledge_batch(texto)