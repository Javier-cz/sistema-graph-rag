
# tests/test_knowledge_extractor.py

import pytest

from backend.services.knowledge_extractor import (
    normalizar_texto,
    normalizar_relaciones,
    validar_evidencia_relacion,
    validar_semantica_relacion,
    validar_relaciones,
    recuperar_relaciones_explicitas,
    recuperar_entidades_explicitas,
    validar_y_corregir_entidades,
)


def preparar_entidades(*entidades):
    return [
        {"nombre": nombre, "tipo": tipo}
        for nombre, tipo in entidades
    ]


# ============================================================
# 1. REGRESIÓN: RELACIONES QUE YA FUNCIONABAN
# ============================================================

@pytest.mark.parametrize(
    ("texto", "entidades", "esperadas"),
    [
        (
            "La plataforma recopila el nombre y la dirección de correo "
            "electrónico del usuario. El usuario puede cancelar su "
            "suscripción en cualquier momento.",
            [
                ("Plataforma", "Plataforma"),
                ("Usuario", "Usuario"),
                ("DatoPersonal", "DatoPersonal"),
                ("Suscripcion", "Suscripcion"),
            ],
            {
                ("Plataforma", "RECOPILA", "DatoPersonal"),
                ("Usuario", "CANCELA", "Suscripcion"),
            },
        ),
        (
            "El usuario puede eliminar su información personal. "
            "La plataforma almacena los datos de la cuenta.",
            [
                ("Usuario", "Usuario"),
                ("DatoPersonal", "DatoPersonal"),
                ("Plataforma", "Plataforma"),
                ("Cuenta", "Cuenta"),
            ],
            {
                ("Usuario", "ELIMINA", "DatoPersonal"),
                ("Plataforma", "ALMACENA", "Cuenta"),
            },
        ),
        (
            "La empresa protege la información personal del usuario. "
            "La plataforma comparte el correo electrónico con terceros.",
            [
                ("Empresa", "Empresa"),
                ("DatoPersonal", "DatoPersonal"),
                ("Plataforma", "Plataforma"),
                ("Correo electrónico", "DatoPersonal"),
            ],
            {
                ("Empresa", "PROTEGE", "DatoPersonal"),
                ("Plataforma", "COMPARTE", "DatoPersonal"),
            },
        ),
    ],
)

def test_relaciones_esperadas(texto, entidades, esperadas):
    entidades = validar_y_corregir_entidades(
        preparar_entidades(*entidades)
    )

    # Construye candidatos usando evidencia literal del texto.
    relaciones_candidatas = []

    patrones = {
        "RECOPILA": ("Plataforma", "DatoPersonal", "recopila"),
        "CANCELA": ("Usuario", "Suscripcion", "cancelar"),
        "ELIMINA": ("Usuario", "DatoPersonal", "eliminar"),
        "ALMACENA": ("Plataforma", "Cuenta", "almacena"),
        "PROTEGE": ("Empresa", "DatoPersonal", "protege"),
        "COMPARTE": ("Plataforma", "DatoPersonal", "comparte"),
    }

    texto_normalizado = normalizar_texto(texto)

    for tipo, (origen, destino, verbo) in patrones.items():
        if normalizar_texto(verbo) in texto_normalizado:
            relaciones_candidatas.append({
                "origen": origen,
                "tipo": tipo,
                "destino": destino,
                "evidencia": next(
                    (
                        frase.strip()
                        for frase in texto.split(".")
                        if normalizar_texto(verbo)
                        in normalizar_texto(frase)
                    ),
                    "",
                ),
            })

    relaciones = validar_relaciones(
        relaciones_candidatas,
        entidades,
        texto,
    )

    obtenidas = {
        (r["origen"], r["tipo"], r["destino"])
        for r in relaciones
    }

    assert esperadas <= obtenidas



# ============================================================
# 2. NORMALIZACIÓN DE TILDES Y NOMBRES CANÓNICOS
# ============================================================

def test_normalizacion_conserva_significado_de_tildes():
    assert normalizar_texto("dirección electrónica") == (
        "direccion electronica"
    )


def test_correo_electronico_se_normaliza_a_dato_personal():
    entidades = validar_y_corregir_entidades([
        {
            "nombre": "Correo electrónico",
            "tipo": "DatoPersonal",
        },
        {
            "nombre": "información personal",
            "tipo": "DatoPersonal",
        },
    ])

    nombres = {e["nombre"] for e in entidades}

    assert nombres == {"DatoPersonal"}


def test_evidencia_literal_conserva_tildes():
    texto = "La empresa protege la información personal del usuario."

    valida, _ = validar_evidencia_relacion(
        texto,
        {"evidencia": texto},
    )

    assert valida


# ============================================================
# 3. RELACIONES INCOMPATIBLES
# ============================================================

@pytest.mark.parametrize(
    ("origen", "tipo", "destino"),
    [
        ("Usuario", "RECOPILA", "DatoPersonal"),
        ("DatoPersonal", "PROTEGE", "Empresa"),
        ("Cuenta", "COMPARTE", "DatoPersonal"),
        ("Suscripcion", "CANCELA", "Usuario"),
    ],
)
def test_rechaza_pares_de_tipos_incompatibles(origen, tipo, destino):
    texto = "La plataforma recopila el nombre del usuario."

    entidades = preparar_entidades(
        ("Usuario", "Usuario"),
        ("Plataforma", "Plataforma"),
        ("DatoPersonal", "DatoPersonal"),
        ("Empresa", "Empresa"),
        ("Cuenta", "Cuenta"),
        ("Suscripcion", "Suscripcion"),
    )

    relacion = {
        "origen": origen,
        "tipo": tipo,
        "destino": destino,
        "evidencia": texto,
    }

    resultado = validar_relaciones(
        [relacion],
        entidades,
        texto,
    )

    assert resultado == []


# ============================================================
# 4. EVIDENCIA AUSENTE O NO RELACIONADA
# ============================================================

def test_rechaza_relacion_sin_evidencia():
    texto = "La plataforma ofrece un servicio al usuario."

    entidades = preparar_entidades(
        ("Plataforma", "Plataforma"),
        ("DatoPersonal", "DatoPersonal"),
    )

    relacion = {
        "origen": "Plataforma",
        "tipo": "PROTEGE",
        "destino": "DatoPersonal",
        "evidencia": "",
    }

    resultado = validar_relaciones(
        [relacion],
        entidades,
        texto,
    )

    assert resultado == []


def test_rechaza_evidencia_que_no_aparece_en_el_texto():
    texto = "La plataforma ofrece un servicio al usuario."

    valida, _ = validar_evidencia_relacion(
        texto,
        {"evidencia": "La empresa protege los datos personales."},
    )

    assert not valida


def test_no_inventa_relaciones_si_no_hay_patron_explicito():
    texto = (
        "La empresa ofrece una aplicación al usuario. "
        "El servicio está disponible en línea."
    )

    resultado = recuperar_relaciones_explicitas(texto, [])

    assert resultado == []


# ============================================================
# 5. SEMÁNTICA DE LAS RELACIONES
# ============================================================

@pytest.mark.parametrize(
    ("tipo", "evidencia"),
    [
        ("PROTEGE", "La empresa protege la información personal."),
        ("COMPARTE", "La plataforma comparte datos personales."),
        ("RECOPILA", "La plataforma recopila el nombre."),
        ("CANCELA", "El usuario puede cancelar su suscripción."),
        ("ALMACENA", "La plataforma almacena los datos."),
    ],
)
def test_acepta_evidencia_semanticamente_adecuada(tipo, evidencia):
    valida, _ = validar_semantica_relacion(
        tipo,
        evidencia,
        "Origen",
        "Destino",
    )

    assert valida


def test_no_acepta_verbo_ausente_para_protege():
    valida, _ = validar_semantica_relacion(
        "PROTEGE",
        "La empresa recopila la información personal.",
        "Empresa",
        "DatoPersonal",
    )

    assert not valida


# ============================================================
# 6. DUPLICADOS
# ============================================================

def test_elimina_relaciones_duplicadas():
    texto = "La empresa protege la información personal."

    entidades = preparar_entidades(
        ("Empresa", "Empresa"),
        ("DatoPersonal", "DatoPersonal"),
    )

    relacion = {
        "origen": "Empresa",
        "tipo": "PROTEGE",
        "destino": "DatoPersonal",
        "evidencia": texto,
    }

    resultado = validar_relaciones(
        [relacion, relacion],
        entidades,
        texto,
    )

    assert len(resultado) == 1


# ============================================================
# 7. NEGACIÓN: PRUEBA DE SEGURIDAD SEMÁNTICA
# ============================================================

def test_detecta_limitacion_actual_con_negacion():
    """
    Esta prueba comprueba que una oración negativa no se convierta
    accidentalmente en una relación afirmativa.

    Si falla, hay que corregir el extractor para manejar negaciones.
    """
    texto = "La empresa no protege la información personal."

    entidades = preparar_entidades(
        ("Empresa", "Empresa"),
        ("DatoPersonal", "DatoPersonal"),
    )

    candidatas = recuperar_relaciones_explicitas(texto, [])

    resultado = validar_relaciones(
        candidatas,
        entidades,
        texto,
    )

    assert not any(
        r["tipo"] == "PROTEGE"
        for r in resultado
    )
