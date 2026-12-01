
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from backend.services.knowledge_extractor import (
    extract_knowledge_batch,
)

fragmentos = [
    (
        "La plataforma recopila datos personales "
        "del usuario para proporcionar el servicio."
    ),
    (
        "El usuario puede cancelar su suscripción "
        "desde la configuración de su cuenta."
    ),
    (
        "La plataforma almacena los datos personales "
        "y el usuario debe mantener sus credenciales."
    ),
]


def procesar(indice, texto):
    inicio = time.perf_counter()

    resultado = extract_knowledge_batch(
        [(indice, texto)]
    )

    duracion = time.perf_counter() - inicio

    return indice, resultado, duracion


print("\nPRUEBA REAL DE OPENROUTER EN PARALELO")
print("=" * 55)

inicio_total = time.perf_counter()

resultados = {}

with ThreadPoolExecutor(max_workers=3) as executor:

    futuros = [
        executor.submit(procesar, i, texto)
        for i, texto in enumerate(fragmentos)
    ]

    for futuro in as_completed(futuros):
        indice, resultado, duracion = futuro.result()

        resultados[indice] = resultado

        print(
            f"Chunk {indice + 1}: "
            f"{duracion:.2f} segundos"
        )

duracion_total = time.perf_counter() - inicio_total

print("\nRESULTADO FINAL")
print("=" * 55)

for indice in sorted(resultados):
    resultado = resultados[indice]

    if isinstance(resultado, list):
        datos = resultado[0] if resultado else {}
    elif isinstance(resultado, dict):
        datos = resultado
        if isinstance(datos.get("resultados"), list):
            datos = (
                datos["resultados"][0]
                if datos["resultados"]
                else {}
            )
    else:
        datos = {}

    print(
        f"Chunk {indice + 1} | "
        f"Entidades={len(datos.get('entidades', []))} | "
        f"Relaciones={len(datos.get('relaciones', []))}"
    )

print(
    "\nTiempo total:",
    round(duracion_total, 2),
    "segundos"
)
