
from backend.services.clasificador_disposiciones import (
    clasificar_disposicion,
)

casos = [
    (
        "Alcance del daño material para justificar suspensión",
        "Suspensión del servicio",
    ),
    (
        "Condición para suspensión por requerimiento legal",
        "Suspensión del servicio",
    ),
    (
        "Fecha del documento",
        "Metadatos documentales",
    ),
    (
        "Dirección de Kong Inc.",
        "Información corporativa",
    ),
    (
        "Versión del documento",
        "Metadatos documentales",
    ),
    (
        "Fecha de última revisión",
        "Metadatos documentales",
    ),
    (
        "Condiciones de activación y desactivación",
        "Activación y desactivación del servicio",
    ),
    (
        "Mecanismo de desactivación (opt-out)",
        "Activación y desactivación del servicio",
    ),
    (
        "Mecanismo de entrada (Input)",
        "Interfaz y funcionamiento",
    ),
    (
        "Servicios de AI Assistant",
        "Alcance del servicio",
    ),
    (
        "Limitaciones de espacio de almacenamiento",
        "Limitaciones de uso y almacenamiento",
    ),
]

correctos = 0

for titulo, esperado in casos:
    obtenido = clasificar_disposicion(
        titulo=titulo,
        categoria_actual="Por clasificar",
    )

    estado = "OK" if obtenido == esperado else "REVISAR"

    if obtenido == esperado:
        correctos += 1

    print(
        f"[{estado}] {titulo} -> {obtenido}"
    )

print(
    f"\nRESULTADO: {correctos}/{len(casos)} "
    "clasificaciones correctas"
)
