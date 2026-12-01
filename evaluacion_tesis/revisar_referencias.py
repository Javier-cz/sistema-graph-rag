import json
import shutil
from datetime import datetime
from pathlib import Path

ARCHIVO = Path("evaluacion_tesis/preguntas_referencia.json")

NOMBRES = [
    "OneStream", "Momentive", "NetSuite",
    "Viber", "Atlassian", "Exasol",
    "Kong", "PowerPlan", "2Ring", "Staffbase"
]

def guardar(registros):
    temporal = ARCHIVO.with_suffix(".tmp")
    temporal.write_text(
        json.dumps(registros, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    temporal.replace(ARCHIVO)

def mostrar_evidencia(pregunta, clave, etiqueta):
    valor = str(pregunta.get(clave) or "").strip()
    print(f"\n{etiqueta}:")
    print(valor[:1000] if valor else "[SIN CITA]")

def main():
    registros = json.loads(
        ARCHIVO.read_text(encoding="utf-8-sig")
    )

    pendientes = []

    for i, registro in enumerate(registros):
        nombre = NOMBRES[i] if i < len(NOMBRES) else f"Grupo {i+1}"

        for j, pregunta in enumerate(registro.get("preguntas", [])):
            if pregunta.get("estado_referencia") != "REVISADA":
                pendientes.append((nombre, j + 1, pregunta))

    print("=" * 65)
    print("REVISION DE RESPUESTAS PARA RAGAS")
    print("Pendientes:", len(pendientes))
    print("=" * 65)

    if not pendientes:
        print("Todas las preguntas ya estan revisadas.")
        return

    respaldo = ARCHIVO.with_name(
        "preguntas_antes_revision_"
        + datetime.now().strftime("%Y%m%d_%H%M%S")
        + ".json"
    )
    shutil.copy2(ARCHIVO, respaldo)
    print("Respaldo:", respaldo)

    revisadas = 0
    corregidas = 0
    omitidas = 0

    for nombre, numero, pregunta in pendientes[:10]:

        print("\n" + "=" * 65)
        print(f"PLATAFORMA: {nombre} | PREGUNTA: {numero}")
        print("=" * 65)

        print("\nPREGUNTA:")
        print(pregunta.get("pregunta", ""))

        print("\nRESPUESTA DE REFERENCIA:")
        print(pregunta.get("respuesta_referencia", ""))

        mostrar_evidencia(
            pregunta, "evidencia_version1", "EVIDENCIA V1"
        )
        mostrar_evidencia(
            pregunta, "evidencia_version2", "EVIDENCIA V2"
        )

        for clave in (
            "evidencias_adicionales_v1",
            "evidencias_adicionales_v2"
        ):
            extras = pregunta.get(clave) or []
            if isinstance(extras, list) and extras:
                print(f"\n{clave.upper()}:")
                for e in extras:
                    print(" -", str(e)[:350])

        print("\nOPCIONES:")
        print("  R = Revisada y correcta")
        print("  C = Corregir respuesta")
        print("  S = Saltar; necesita mas revision")
        print("  Q = Salir")

        opcion = input("\nSelecciona: ").strip().upper()

        if opcion == "Q":
            break

        if opcion == "R":
            pregunta["estado_referencia"] = "REVISADA"
            revisadas += 1

        elif opcion == "C":
            print("\nEscribe la respuesta corregida:")
            nueva = input("> ").strip()

            if nueva:
                pregunta["respuesta_referencia"] = nueva
                pregunta["estado_referencia"] = "REVISADA"
                corregidas += 1
            else:
                omitidas += 1

        else:
            omitidas += 1

        guardar(registros)

    total_revisadas = sum(
        p.get("estado_referencia") == "REVISADA"
        for r in registros
        for p in r.get("preguntas", [])
    )

    print("\n" + "=" * 65)
    print("RESUMEN DE REVISION")
    print("=" * 65)
    print("Aprobadas en esta ejecucion:", revisadas)
    print("Corregidas y aprobadas:", corregidas)
    print("Omitidas:", omitidas)
    print("TOTAL REVISADAS:", total_revisadas, "/ 100")
    print("=" * 65)

if __name__ == "__main__":
    main()
