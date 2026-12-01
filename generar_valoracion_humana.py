import json
import re
from pathlib import Path
from collections import Counter

from openpyxl import Workbook
from openpyxl.styles import (
    Font,
    PatternFill,
    Alignment,
    Border,
    Side
)
from openpyxl.worksheet.datavalidation import DataValidation


ROOT = Path(__file__).resolve().parent

ORIGEN = (
    ROOT / "evaluacion_tesis" / "ragas_bilingue_30"
)

DESTINO = (
    ROOT / "evaluacion_tesis" / "valoracion_humana"
)

DESTINO.mkdir(parents=True, exist_ok=True)

NUM_EVALUADORES = 3
NUM_PREGUNTAS = 30

PLATAFORMAS = {
    "2ring": "2Ring",
    "atlassian": "Atlassian",
    "exasol": "Exasol",
    "kong": "Kong Cloud Services",
    "momentive": "Momentive",
    "netsuite": "NetSuite",
    "onestream": "OneStream",
    "powerplan": "PowerPlan",
    "staffbase": "Staffbase",
    "viber": "Viber"
}


def limpiar_texto(texto):

    if texto is None:
        return ""

    texto = str(texto)

    # Corregir caracteres mal interpretados,
    # únicamente cuando la conversión es válida.
    for _ in range(2):

        if not any(
            marca in texto
            for marca in ("Ã", "Â", "â€")
        ):
            break

        corregido = False

        for codificacion in ("cp1252", "latin1"):

            try:
                nuevo = texto.encode(
                    codificacion
                ).decode("utf-8")

                if nuevo != texto:
                    texto = nuevo
                    corregido = True
                    break

            except (UnicodeEncodeError,
                    UnicodeDecodeError):
                continue

        if not corregido:
            break

    # Eliminar caracteres incompatibles con Excel.
    texto = re.sub(
        r"[\x00-\x08\x0B\x0C\x0E-\x1F]",
        "",
        texto
    )

    return texto


def leer_json(ruta):

    with ruta.open(
        "r",
        encoding="utf-8-sig"
    ) as archivo:

        return json.load(archivo)


def cargar_preguntas():

    seleccion = leer_json(
        ORIGEN / "seleccion_30.json"
    )

    registros = []
    identificadores = set()

    for item in seleccion:

        plataforma = item["plataforma"]
        numero = int(item["numero"])

        identificador = f"{plataforma}_p{numero}"

        if identificador in identificadores:
            raise ValueError(
                f"Pregunta duplicada: {identificador}"
            )

        identificadores.add(identificador)

        ruta = ORIGEN / f"{identificador}.json"

        if not ruta.exists():
            raise FileNotFoundError(ruta)

        datos = leer_json(ruta)

        if (
            datos["plataforma"] != plataforma
            or int(datos["numero"]) != numero
        ):
            raise ValueError(
                f"Identificador incorrecto: {ruta}"
            )

        if datos.get("pregunta") != item.get("pregunta"):
            raise ValueError(
                f"La pregunta no coincide: {ruta}"
            )

        respuesta = limpiar_texto(
            datos.get("respuesta")
        )

        if not respuesta.strip():
            raise ValueError(
                f"Respuesta vacía: {ruta}"
            )

        contextos = datos.get("contextos", [])

        if isinstance(contextos, str):
            contextos = [contextos]

        registros.append({
            "id": identificador,
            "plataforma": PLATAFORMAS.get(
                plataforma,
                plataforma
            ),
            "numero": numero,
            "pregunta": limpiar_texto(
                datos["pregunta"]
            ),
            "respuesta": respuesta,
            "documento_anterior": limpiar_texto(
                datos["documento_anterior"]
            ),
            "documento_nuevo": limpiar_texto(
                datos["documento_nuevo"]
            ),
            "contextos": [
                limpiar_texto(c)
                for c in contextos
            ]
        })

    if len(registros) != NUM_PREGUNTAS:
        raise ValueError(
            f"Se esperaban {NUM_PREGUNTAS} preguntas, "
            f"pero se encontraron {len(registros)}."
        )

    distribucion = Counter(
        r["plataforma"] for r in registros
    )

    if (
        len(distribucion) != 10
        or any(n != 3 for n in distribucion.values())
    ):
        raise ValueError(
            f"Distribución incorrecta: {distribucion}"
        )

    return registros


AZUL = "17365D"
AZUL_CLARO = "DCE6F1"
AMARILLO = "FFF2CC"
GRIS = "F2F2F2"
BLANCO = "FFFFFF"

BORDE = Border(
    left=Side(style="thin", color="D0D0D0"),
    right=Side(style="thin", color="D0D0D0"),
    top=Side(style="thin", color="D0D0D0"),
    bottom=Side(style="thin", color="D0D0D0")
)


def encabezado(ws):

    for celda in ws[1]:

        celda.font = Font(
            bold=True,
            color=BLANCO
        )

        celda.fill = PatternFill(
            "solid",
            fgColor=AZUL
        )

        celda.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True
        )

        celda.border = BORDE

    ws.row_dimensions[1].height = 35


def crear_instrucciones(wb, evaluador):

    ws = wb.active
    ws.title = "Instrucciones"

    filas = [
        ["VALORACIÓN HUMANA", ""],
        ["Código del evaluador", evaluador],
        ["Perfil profesional", ""],
        ["Área de conocimiento", ""],
        ["Fecha de evaluación", ""],
        ["Objetivo",
         "Evaluar la calidad de las respuestas "
         "generadas por el sistema Graph RAG."],
        ["Cantidad de preguntas", 30],
        ["Escala", "1 a 5 puntos"],
        ["Instrucción 1",
         "Lea la pregunta y la respuesta generada."],
        ["Instrucción 2",
         "Consulte los documentos PDF originales "
         "y los contextos recuperados."],
        ["Instrucción 3",
         "Asigne una puntuación por cada criterio "
         "utilizando la rúbrica."],
        ["Instrucción 4",
         "Realice la evaluación de forma independiente."],
        ["Instrucción 5",
         "Si no dispone de evidencia suficiente, "
         "seleccione NE (No evaluable)."],
        ["Instrucción 6",
         "Justifique las puntuaciones de 1 o 2 "
         "y los casos no evaluables."],
        ["Instrucción 7",
         "No modifique las preguntas ni las "
         "respuestas generadas por el sistema."],
        ["Confidencialidad",
         "Los resultados se utilizarán con fines "
         "académicos y se identificarán mediante "
         "el código del evaluador."]
    ]

    for fila in filas:
        ws.append(fila)

    encabezado(ws)

    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 95

    for fila in ws.iter_rows(min_row=2):

        for celda in fila:

            celda.alignment = Alignment(
                vertical="center",
                wrap_text=True
            )

            celda.border = BORDE

        ws.row_dimensions[fila[0].row].height = 42

    for numero in (3, 4, 5):

        ws[f"B{numero}"].fill = PatternFill(
            "solid",
            fgColor=AMARILLO
        )


def crear_rubrica(wb):

    ws = wb.create_sheet("Rúbrica")

    filas = [
        [
            "Criterio",
            "1 - Deficiente",
            "2 - Regular",
            "3 - Aceptable",
            "4 - Bueno",
            "5 - Excelente"
        ],
        [
            "Claridad",
            "Incomprensible.",
            "Difícil de comprender.",
            "Parcialmente clara.",
            "Clara, con detalles menores mejorables.",
            "Completamente clara y comprensible."
        ],
        [
            "Coherencia",
            "Presenta contradicciones graves.",
            "Ideas poco organizadas.",
            "Presenta inconsistencias menores.",
            "Lógica y organizada.",
            "Totalmente lógica y consistente."
        ],
        [
            "Pertinencia",
            "No responde la pregunta.",
            "Responde mínimamente.",
            "Responde parcialmente.",
            "Responde casi por completo.",
            "Responde completamente."
        ],
        [
            "Correspondencia documental",
            "Contradice los documentos o "
            "carece de respaldo documental.",
            "Presenta escaso respaldo.",
            "Presenta respaldo parcial.",
            "Respaldo suficiente con "
            "omisiones menores.",
            "Las afirmaciones relevantes "
            "están respaldadas por los documentos."
        ]
    ]

    for fila in filas:
        ws.append(fila)

    encabezado(ws)

    for columna in "ABCDEF":
        ws.column_dimensions[columna].width = 30

    for fila in ws.iter_rows(min_row=2):

        for celda in fila:

            celda.alignment = Alignment(
                wrap_text=True,
                vertical="center"
            )

            celda.border = BORDE

        ws.row_dimensions[fila[0].row].height = 85

    ws.append([
        "NE",
        "No evaluable por evidencia insuficiente."
    ])


def crear_evaluacion(wb, registros):

    ws = wb.create_sheet("Evaluación")

    ws.append([
        "N.º",
        "ID",
        "Plataforma",
        "Pregunta",
        "Respuesta generada",
        "Documento anterior",
        "Documento nuevo",
        "Claridad",
        "Coherencia",
        "Pertinencia",
        "Correspondencia documental",
        "Observaciones"
    ])

    for numero, registro in enumerate(
        registros, start=1
    ):

        ws.append([
            numero,
            registro["id"],
            registro["plataforma"],
            registro["pregunta"],
            registro["respuesta"],
            registro["documento_anterior"],
            registro["documento_nuevo"],
            None,
            None,
            None,
            None,
            None
        ])

    encabezado(ws)

    anchos = {
        "A": 7,
        "B": 20,
        "C": 22,
        "D": 55,
        "E": 95,
        "F": 45,
        "G": 45,
        "H": 14,
        "I": 14,
        "J": 14,
        "K": 23,
        "L": 50
    }

    for columna, ancho in anchos.items():
        ws.column_dimensions[columna].width = ancho

    for fila in ws.iter_rows(min_row=2):

        ws.row_dimensions[fila[0].row].height = 230

        for celda in fila:

            celda.alignment = Alignment(
                vertical="top",
                wrap_text=True
            )

            celda.border = BORDE

            if 8 <= celda.column <= 12:

                celda.fill = PatternFill(
                    "solid",
                    fgColor=AMARILLO
                )

            elif fila[0].row % 2 == 0:

                celda.fill = PatternFill(
                    "solid",
                    fgColor=GRIS
                )

    validacion = DataValidation(
        type="list",
        formula1='"1,2,3,4,5,NE"',
        allow_blank=True
    )

    validacion.errorTitle = "Puntuación incorrecta"
    validacion.error = (
        "Seleccione un valor entre 1 y 5 o NE."
    )

    validacion.errorStyle = "stop"
    validacion.showErrorMessage = True

    ws.add_data_validation(validacion)
    validacion.add(f"H2:K{ws.max_row}")

    ws.freeze_panes = "D2"
    ws.auto_filter.ref = ws.dimensions


def crear_contextos(wb, registros):

    ws = wb.create_sheet("Evidencia recuperada")

    ws.append([
        "ID pregunta",
        "Plataforma",
        "N.º contexto",
        "Parte",
        "Contexto recuperado"
    ])

    for registro in registros:

        for numero, contexto in enumerate(
            registro["contextos"], start=1
        ):

            # Evita truncar textos largos
            # por el límite de caracteres de Excel.
            partes = [
                contexto[i:i + 30000]
                for i in range(
                    0, len(contexto), 30000
                )
            ]

            for parte, texto in enumerate(
                partes, start=1
            ):

                ws.append([
                    registro["id"],
                    registro["plataforma"],
                    numero,
                    parte,
                    texto
                ])

    encabezado(ws)

    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 15
    ws.column_dimensions["D"].width = 10
    ws.column_dimensions["E"].width = 120

    for fila in ws.iter_rows(min_row=2):

        ws.row_dimensions[fila[0].row].height = 260

        for celda in fila:

            celda.alignment = Alignment(
                vertical="top",
                wrap_text=True
            )

            celda.border = BORDE

    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "C2"


def main():

    registros = cargar_preguntas()

    print("=" * 60)
    print("VALORACIÓN HUMANA - SISTEMA GRAPH RAG")
    print("=" * 60)

    print(f"Preguntas recuperadas: {len(registros)}")

    distribucion = Counter(
        r["plataforma"] for r in registros
    )

    for plataforma, cantidad in distribucion.items():
        print(f"{plataforma}: {cantidad} preguntas")

    for i in range(1, NUM_EVALUADORES + 1):

        evaluador = f"E{i:02d}"

        wb = Workbook()

        crear_instrucciones(wb, evaluador)
        crear_rubrica(wb)
        crear_evaluacion(wb, registros)
        crear_contextos(wb, registros)

        nombre = (
            f"valoracion_evaluador_{i:02d}.xlsx"
        )

        ruta = DESTINO / nombre

        if ruta.exists():
            raise FileExistsError(
                f"El archivo ya existe: {ruta}. "
                "No se sobrescribirá la evaluación."
            )

        wb.save(ruta)

        print(f"Archivo generado: {nombre}")

    print("=" * 60)
    print("GENERACIÓN COMPLETADA")
    print(f"Carpeta de salida: {DESTINO}")


if __name__ == "__main__":
    main()