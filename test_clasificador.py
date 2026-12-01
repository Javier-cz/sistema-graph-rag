
from backend.services.clasificador_disposiciones import (
    clasificar_disposicion,
)

casos = [
    {
        "titulo": "Procedimiento de terminación",
        "descripcion": "Se modifica el proceso de terminación.",
        "categoria_actual": "Por clasificar",
    },
    {
        "titulo": "Conectivo lógico en la lista de jurisdicciones",
        "descripcion": "Se modifican las opciones de jurisdicción.",
        "categoria_actual": "Por clasificar",
    },
    {
        "titulo": "Ley aplicable para el Estado de Georgia",
        "descripcion": "Se ajusta la redacción de la ley aplicable.",
        "categoria_actual": "Obligación",
    },
]

for caso in casos:
    categoria = clasificar_disposicion(**caso)
    print(f"{caso['titulo']} -> {categoria}")
