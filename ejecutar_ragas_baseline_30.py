"""Evaluacion experimental: 3 preguntas por plataforma, nuevas respuestas y RAGAS.
Ejecutar desde la raiz del proyecto Graph RAG: python ejecutar_ragas_bilingue_30.py
No cambia el backend, las comparaciones, Neo4j ni resultados previos.
"""
import csv
import json
import os
import sys
import traceback
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv

BASE = Path.cwd()
load_dotenv(dotenv_path=BASE / '.env', override=False)
DIR = BASE / 'evaluacion_tesis'
BANCO = DIR / 'seleccion_ragas_50.json'
HIST = DIR / 'resultados_ragas_10_contextos'
OUT = DIR / 'ragas_baseline_30'
OUT.mkdir(parents=True, exist_ok=True)
MANIFIESTO = DIR / 'ragas_bilingue_30' / 'seleccion_30.json'
RESUMEN = OUT / 'resumen_30.csv'
METRICAS = ['faithfulness', 'answer_relevancy', 'context_precision', 'context_recall']


def guardar(path, obj):
    temporal = path.with_suffix('.tmp')
    temporal.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
    temporal.replace(path)


def leer(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def normalizar_plataforma(nombre):
    return str(nombre).strip().casefold()


def preparar_seleccion():
    if MANIFIESTO.exists():
        lista = leer(MANIFIESTO)
        if len(lista) != 30 or len({x['plataforma'] for x in lista}) != 10:
            raise ValueError('La seleccion guardada no corresponde a 30 preguntas de 10 plataformas.')
        return lista
    banco = leer(BANCO)
    grupos = defaultdict(list)
    for item in banco:
        grupo = normalizar_plataforma(item.get('plataforma'))
        pregunta = (item.get('referencia') or {}).get('pregunta')
        respuesta = (item.get('referencia') or {}).get('respuesta_referencia')
        if pregunta and respuesta:
            grupos[grupo].append(item)
    if len(grupos) != 10:
        raise ValueError(f'Se esperaban 10 plataformas, se encontraron {len(grupos)}: {list(grupos)}')
    seleccion = []
    for plataforma, opciones in sorted(grupos.items()):
        opciones.sort(key=lambda x: int(x['numero']))
        # Distribucion sistematica dentro de las cinco preguntas disponibles.
        if len(opciones) < 3:
            raise ValueError(f'{plataforma} solo tiene {len(opciones)} preguntas con referencia')
        indices = [0, len(opciones)//2, len(opciones)-1]
        for idx in indices:
            item = opciones[idx]
            num = int(item['numero'])
            nombre = f'{plataforma}_p{num}_graph_rag.json'
            ruta = HIST / nombre
            if not ruta.exists():
                candidatos = [p for p in HIST.glob('*_graph_rag.json') if p.name.casefold() == nombre.casefold()]
                if not candidatos:
                    raise FileNotFoundError(f'Faltan IDs de versiones para {plataforma} P{num}: {ruta}')
                ruta = candidatos[0]
            historico = leer(ruta).get('salida_original') or {}
            v1, v2 = historico.get('version_1'), historico.get('version_2')
            if not v1 or not v2:
                raise ValueError(f'Faltan versiones para {plataforma} P{num}')
            seleccion.append({
                'plataforma': plataforma, 'numero': num,
                'comparacion_id': item.get('comparacion_id'),
                'pregunta': item['referencia']['pregunta'],
                'respuesta_referencia': item['referencia']['respuesta_referencia'],
                'version_1': v1, 'version_2': v2,
                'documento_anterior': item.get('documento_anterior'),
                'documento_nuevo': item.get('documento_nuevo'),
            })
    if len(seleccion) != 30:
        raise AssertionError('La seleccion no contiene exactamente 30 preguntas')
    guardar(MANIFIESTO, seleccion)
    return seleccion


def generar_respuesta(caso):
    # La sustitucion temporal solo afecta a este proceso, no a la aplicacion.
    import backend.services.rag as rag
    from backend.services.retrieval_bilingue import buscar_bilingue
    from backend.services.llm import generate_answer
    original = rag.search_similar_chunks
    rag.search_similar_chunks = buscar_bilingue
    try:
        p = caso['pregunta']
        
        r1 = rag.ask_question(
            p,
            top_k=5,
            version_id=caso['version_1'],
            usar_grafo=False,
        )

        r2 = rag.ask_question(
            p,
            top_k=5,
            version_id=caso['version_2'],
            usar_grafo=False,
        )

    finally:
        rag.search_similar_chunks = original
    # Cada llamada anterior incluye la evidencia textual y las relaciones del grafo.
    c1 = r1.get('contexto_rag') or ''
    c2 = r2.get('contexto_rag') or ''
    if not c1.strip() or not c2.strip():
        raise ValueError('Una version no devolvio contexto RAG verificable')
    contexto = ('[VERSION ANTERIOR]\n' + c1 + '\n\n[VERSION NUEVA]\n' + c2)
    instruccion = (
        p + '\n\nCompare solo las dos versiones identificadas en el contexto. '
        'Responda en espanol de manera directa. Indique que cambio y cite los '
        'fragmentos de evidencia disponibles. Si un cambio no esta respaldado, '
        'diga que no puede determinarse; no invente clausulas.'
    )
    respuesta = generate_answer(instruccion, contexto)
    if not isinstance(respuesta, str) or not respuesta.strip():
        raise ValueError('DeepSeek no genero una respuesta de texto')
    fuentes1 = r1.get('fuentes') or []
    fuentes2 = r2.get('fuentes') or []
    contextos = []
    for etiqueta, fuentes in [('anterior', fuentes1), ('nueva', fuentes2)]:
        for f in fuentes:
            texto = f.get('texto') or ''
            if texto.strip():
                contextos.append(f'[{etiqueta} - Fragmento {f.get("indice", "?")}]\n{texto}')
    # La generacion tambien puede incluir relaciones del grafo: registrar
    # los contextos completos para que el evaluador vea toda la evidencia.
    # Cada version se agrega como contexto completo, incluidos sus grafos.
    contextos_ragas = [f'[VERSION ANTERIOR]\n{c1}', f'[VERSION NUEVA]\n{c2}']
    return {
        **caso, 'respuesta': respuesta, 'contextos': contextos_ragas,
        'fragmentos_textuales': contextos, 'contexto_generacion': contexto,
        'fuentes_v1': fuentes1, 'fuentes_v2': fuentes2,
        'estado': 'respuesta_generada',
    }


def preparar_evaluador():
    from ragas import evaluate
    from ragas.metrics import faithfulness, answer_relevancy, context_precision, context_recall
    from ragas.llms import LangchainLLMWrapper
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from langchain_openai import ChatOpenAI
    try:
        from langchain_huggingface import HuggingFaceEmbeddings
    except ImportError:
        from langchain_community.embeddings import HuggingFaceEmbeddings
    from datasets import Dataset
    key = os.getenv('OPENROUTER_API_KEY') or os.getenv('OPENAI_API_KEY')
    if not key:
        raise RuntimeError('Falta OPENROUTER_API_KEY u OPENAI_API_KEY en .env')
    model = os.getenv('RAGAS_JUDGE_MODEL') or os.getenv('OPENROUTER_MODEL') or 'deepseek/deepseek-v3.2'
    judge = ChatOpenAI(model=model, api_key=key, base_url='https://openrouter.ai/api/v1', temperature=0, max_retries=2)
    embeddings_model = os.getenv('RAGAS_EMBEDDING_MODEL', 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')
    embeddings = HuggingFaceEmbeddings(model_name=embeddings_model)
    return evaluate, Dataset, [faithfulness, answer_relevancy, context_precision, context_recall], LangchainLLMWrapper(judge), LangchainEmbeddingsWrapper(embeddings)


def evaluar_uno(registro, evaluador):
    evaluate, Dataset, metricas, llm, embeddings = evaluador
    fila = {
        'question': registro['pregunta'],
        'answer': registro['respuesta'],
        'contexts': registro['contextos'],
        'ground_truth': registro['respuesta_referencia'],
    }
    resultado = evaluate(
        Dataset.from_list([fila]),
        metrics=metricas,
        llm=llm,
        embeddings=embeddings,
        raise_exceptions=False,
        show_progress=False,
    )
    score = resultado.scores[0]
    import math
    limpio = {}
    for m in METRICAS:
        valor = score.get(m)
        try:
            valor = float(valor)
            limpio[m] = valor if math.isfinite(valor) else None
        except (ValueError, TypeError):
            limpio[m] = None
    return limpio


def actualizar_resumen(seleccion):
    filas = []
    for caso in seleccion:
        ruta = OUT / f"{caso['plataforma']}_p{caso['numero']}.json"
        if ruta.exists():
            r = leer(ruta)
            fila = {'plataforma': caso['plataforma'], 'numero': caso['numero'], 'estado': r.get('estado', '')}
            fila.update(r.get('metricas') or {})
            filas.append(fila)
    with RESUMEN.open('w', encoding='utf-8-sig', newline='') as h:
        w = csv.DictWriter(h, fieldnames=['plataforma', 'numero', 'estado'] + METRICAS)
        w.writeheader()
        w.writerows(filas)
    completos = [x for x in filas if x.get('estado') == 'completada']
    print(f'\nEVALUACIONES COMPLETADAS: {len(completos)} / 30')
    for m in METRICAS:
        valores = [x[m] for x in completos if isinstance(x.get(m), (float, int))]
        print(f'{m}: {sum(valores)/len(valores):.4f} (n={len(valores)})' if valores else f'{m}: SIN DATOS')
    print('Resumen:', RESUMEN)


def main():
    seleccion = preparar_seleccion()
    print('SELECCION FIJA: 30 preguntas, 3 por plataforma; sin respuestas historicas.')
    for x in seleccion:
        print(f"{x['plataforma']} P{x['numero']}: {x['pregunta'][:90]}")
    # Verificar el evaluador primero para no generar respuestas sin poder evaluarlas.
    evaluador = preparar_evaluador()
    for i, caso in enumerate(seleccion, 1):
        ruta = OUT / f"{caso['plataforma']}_p{caso['numero']}.json"
        print(f"\n[{i}/30] {caso['plataforma'].upper()} P{caso['numero']}", flush=True)
        try:
            if ruta.exists():
                registro = leer(ruta)
            else:
                registro = generar_respuesta(caso)
                guardar(ruta, registro)
                print('Nueva respuesta guardada.')
            if registro.get('estado') == 'completada':
                print('Evaluacion ya completada; se omite.')
                continue
            metricas = evaluar_uno(registro, evaluador)
            registro['metricas'] = metricas
            registro['estado'] = 'completada' if all(v is not None for v in metricas.values()) else 'metricas_incompletas'
            guardar(ruta, registro)
            print('RAGAS:', metricas)
        except Exception as exc:
            print('ERROR:', type(exc).__name__, exc)
            traceback.print_exc(limit=2)
            # No borrar ni reemplazar respuestas ya generadas.
            (OUT / f"{caso['plataforma']}_p{caso['numero']}_error.txt").write_text(traceback.format_exc(), encoding='utf-8')
        finally:
            actualizar_resumen(seleccion)
    print('\nEJECUCION TERMINADA. Revisar el contador de completadas.')


if __name__ == '__main__':
    main()
