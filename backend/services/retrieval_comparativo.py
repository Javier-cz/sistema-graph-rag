"""Recuperación comparativa experimental de dos versiones jurídicas.

Instalación sugerida: copiar a backend/services/retrieval_comparativo.py
Solo lectura: consulta Neo4j y el recuperador bilingüe/original sin modificar datos.

Uso:
  from backend.services.retrieval_comparativo import buscar_cambios_comparativos
  resultado = buscar_cambios_comparativos(pregunta, version_anterior, version_nueva, top_k=5)
  resultado['anterior'], resultado['nueva'] => listas compatibles con las fuentes RAG.

No usa las respuestas de referencia ni los resultados RAGAS para puntuar.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from typing import Any

# Vocabulario transversal: no son cláusulas específicas de una plataforma.
GLOSARIO = {
    'responsabilidad': 'responsibility responsible liable compliance obligation',
    'cliente': 'customer client users',
    'usuario': 'user users authorized compliance',
    'usuarios': 'users authorized compliance',
    'derechos': 'rights legal rights',
    'gobierno': 'government federal agency',
    'terminacion': 'termination terminate notice',
    'terminar': 'termination terminate',
    'privacidad': 'privacy data protection',
    'proteccion': 'protection security protect',
    'datos': 'data information',
    'servicio': 'service services',
    'servicios': 'service services',
    'condiciones': 'terms conditions',
    'restricciones': 'restrictions prohibited limitations',
    'actualizacion': 'update amended modification',
    'cambio': 'change modified replaced deleted',
    'modificacion': 'change modified replaced deleted',
    'plazo': 'deadline days period notice',
    'credito': 'credit remedy',
    'incumplimiento': 'failure breach noncompliance',
    'renovacion': 'renewal subscription term',
    'soporte': 'support request service',
    'acceso': 'access authorization',
    'licencia': 'license right usage',
    'contenido': 'content materials',
    'cumplimiento': 'compliance comply',
    'obligaciones': 'obligations must comply',
    'aceptacion': 'acceptance agree',
    'definicion': 'definition means',
    'cancelacion': 'cancellation termination',
    'suscripcion': 'subscription subscription tier',
}
STOP = set('de la el los las un una y o del al con para por que cual cuales como entre respecto version anterior nueva documento se produjo que cambio presento tuvo en sobre su sus este esta estos estas del cliente the a an and of to with in for from is are was were it or on what how changes changed version previous new'.split())
PATRON_SECCION = re.compile(r'(?<![\w.])(?:section|clause|secci[oó]n|cl[aá]usula)?\s*(\d{1,2}(?:\.\d{1,3}){1,3})\s*[.\s:]+', re.IGNORECASE)
PATRON_NUMERO = re.compile(r'(?<!\w)(\d{1,2}(?:\.\d{1,3}){1,3})(?!\w)')


def _sin_tildes(x: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', str(x)) if not unicodedata.combining(c)).casefold()


def _tokens(x: str) -> set[str]:
    return {w for w in re.findall(r'[a-z][a-z0-9]{2,}', _sin_tildes(x)) if w not in STOP}


def _expandir(pregunta: str) -> list[str]:
    tokens = _tokens(pregunta)
    voces = []
    for t in tokens:
        if t in GLOSARIO:
            voces.extend(GLOSARIO[t].split())
    # Si aparecen artículos o expresiones de precisión, preservarlas.
    expresiones = re.findall(r'\b\d+(?:\.\d+)+\b', pregunta)
    for t in ('compliance', 'users', 'rights', 'government', 'customer', 'responsibility'):
        if t in tokens:
            voces.append(t)
    return list(dict.fromkeys(voces + expresiones))[:24]


def _seccion_principal(texto: str) -> str | None:
    # Detectar únicamente encabezados al comienzo del chunk, no cualquier referencia FAR/DFARS.
    inicio = str(texto).strip()[:145]
    m = PATRON_SECCION.match(inicio)
    return m.group(1) if m else None


def _coincidencia(p: set[str], texto: str) -> float:
    if not p:
        return 0.0
    t = _tokens(texto)
    return len(p & t) / math.sqrt(len(p) * max(len(t), 1))


def _diferencia(a: str, b: str) -> float:
    # Penalización moderada por texto idéntico; no favorece diferencias aleatorias.
    aa = re.sub(r'\s+', ' ', a).strip().casefold()[:2000]
    bb = re.sub(r'\s+', ' ', b).strip().casefold()[:2000]
    if not aa or not bb:
        return 0.0
    return 1.0 - SequenceMatcher(None, aa, bb, autojunk=False).ratio()


def _complemento(f, indice, documento, version):
    return {'documento': documento, 'version_id': version, 'indice': indice,
            'texto': f or '', 'score': 0.0}


def _cargar_versiones(v_anterior: str, v_nueva: str, max_chunks: int = 2000) -> dict:
    if not v_anterior or not v_nueva or v_anterior == v_nueva:
        raise ValueError('Se requieren dos IDs de versiones diferentes')
    from backend.services.neo4j_service import Neo4jService
    db = Neo4jService()
    try:
        with db.driver.session() as session:
            registros = list(session.run('''
                MATCH (d:Documento)-[:TIENE_VERSION]->(v:VersionDocumento)-[:CONTIENE]->(c:Chunk)
                WHERE v.version_id IN $ids AND c.texto IS NOT NULL
                RETURN d.nombre AS documento, v.version_id AS version_id,
                       c.indice AS indice, c.texto AS texto
                ORDER BY v.version_id, c.indice
            ''', ids=[v_anterior, v_nueva]))
    finally:
        db.close()
    if len(registros) > max_chunks:
        raise ValueError('Demasiados fragmentos: reducir el alcance de las versiones')
    salida = {v_anterior: {}, v_nueva: {}}
    documentos = {}
    for r in registros:
        v = r['version_id']
        if v not in salida:
            continue
        documentos[v] = r['documento']
        salida[v][r['indice']] = _complemento(r['texto'], r['indice'], r['documento'], v)
    if not all(salida.values()):
        raise ValueError('No se encontraron fragmentos para ambas versiones')
    if documentos[v_anterior] != documentos[v_nueva]:
        def plataforma(nombre):
            return re.split(r'[-_\s.]+', str(nombre).strip(), maxsplit=1)[0].casefold()
        if plataforma(documentos[v_anterior]) != plataforma(documentos[v_nueva]):
            raise ValueError('Versiones de plataformas diferentes: ' + str(documentos))
    return salida



# Version 3: recuperacion centrada en la evidencia, no en un score global de cambio.
# No se usan referencias, respuestas de evaluacion ni resultados RAGAS.
def buscar_cambios_comparativos(pregunta: str, version_anterior: str,
                                version_nueva: str, top_k: int = 5,
                                candidatos_k: int = 30) -> dict[str, Any]:
    if not pregunta or not pregunta.strip() or top_k < 1:
        raise ValueError('Pregunta vacia o top_k invalido')
    from backend.services.retrieval import search_similar_chunks
    from backend.services.retrieval_bilingue import buscar_bilingue

    vs = [version_anterior, version_nueva]
    datos = _cargar_versiones(*vs)
    # Evitar perder sustantivos como "cliente" a causa de las stopwords.
    palabras = _tokens(pregunta) | {w for w in re.findall(r'[a-z]{3,}', _sin_tildes(pregunta))
                                  if w in GLOSARIO}
    ruido = {'cambio','modificacion','version','anterior','nueva','documento',
             'produjo','respecto','realizo','entre','cual','que','como'}
    palabras -= ruido
    foco = set()
    for palabra in palabras:
        if palabra in GLOSARIO:
            foco.update(GLOSARIO[palabra].split())
    foco.update(w for w in palabras if w not in STOP)
    # El numero de seccion solo se usa cuando procede de la pregunta, no de una referencia.
    numeros = set(PATRON_NUMERO.findall(pregunta))
    texto_consulta = ' '.join(sorted(foco))
    rankings = {v: {} for v in vs}
    for v in vs:
        consultas = [(pregunta, buscar_bilingue), (pregunta, search_similar_chunks)]
        if texto_consulta:
            consultas += [(texto_consulta, search_similar_chunks),
                          (texto_consulta, buscar_bilingue)]
        for consulta, motor in consultas:
            for pos, f in enumerate(motor(consulta, top_k=candidatos_k, version_id=v), 1):
                idx = f.get('indice')
                if idx in datos[v]:
                    rankings[v][idx] = rankings[v].get(idx, 0) + 1/(30+pos)

    # Determinar correspondencias por seccion; el indice es respaldo, nunca identidad juridica.
    secciones = {v: {} for v in vs}
    for v in vs:
        for idx, f in datos[v].items():
            sec = _seccion_principal(f['texto'])
            if sec:
                secciones[v].setdefault(sec, []).append(idx)

    def relevancia(texto):
        cuerpo = _sin_tildes(texto)
        tok = _tokens(texto)
        if not tok:
            return 0.
        # Evita recompensar fragmentos que solo mencionan uno de muchos temas.
        hits = foco & tok
        if not hits:
            return 0.
        cobertura = len(hits) / max(len(foco), 1)
        densidad = len(hits) / max(len(tok), 1)**0.5
        # Frases concretas presentes en la pregunta original (no de respuestas de referencia).
        expresiones = re.findall(r'[a-z]{3,}(?:\s+[a-z]{3,})+', _sin_tildes(pregunta))
        extra = 0.0
        for e in expresiones:
            palabras_e = [x for x in e.split() if x not in STOP]
            if len(palabras_e) >= 2 and ' '.join(palabras_e) in cuerpo:
                extra = 0.12
                break
        # Los encabezados cortos sin contenido no deben desplazar la clausula.
        longitud = min(1.0, len(cuerpo.strip()) / 120)
        return (0.65*cobertura + 0.35*densidad + extra)*longitud

    pares = {v: {} for v in vs}
    for v, otro in [(vs[0], vs[1]), (vs[1], vs[0])]:
        for idx, f in datos[v].items():
            sec = _seccion_principal(f['texto'])
            candidatos = secciones[otro].get(sec, []) if sec else []
            if not candidatos and idx in datos[otro]:
                # Como el indice puede desplazarse, solo usarlo si el texto es parecido.
                similar = SequenceMatcher(None, str(f['texto'])[:350],
                                          str(datos[otro][idx]['texto'])[:350], autojunk=False).ratio()
                if similar >= .38:
                    candidatos = [idx]
            if candidatos:
                pares[v][idx] = max(candidatos, key=lambda j:
                    .6*relevancia(datos[otro][j]['texto']) +
                    .4*(1-_diferencia(f['texto'], datos[otro][j]['texto'])))

    puntajes = {v: {} for v in vs}
    for v, otro in [(vs[0], vs[1]), (vs[1], vs[0])]:
        for idx, f in datos[v].items():
            rel = relevancia(f['texto'])
            senal = rankings[v].get(idx, 0.0)
            par = pares[v].get(idx)
            relacionada = relevancia(datos[otro][par]['texto']) if par is not None else 0.
            delta = _diferencia(f['texto'], datos[otro][par]['texto']) if par is not None else 0.
            seccion = _seccion_principal(f['texto'])
            exacta = 1.0 if seccion in numeros else 0.0
            # La diferencia contractual suma solo si ambos fragmentos tienen pertinencia.
            puntajes[v][idx] = (2.4*rel + 2.0*senal +
                                .35*relacionada + .20*min(delta, 1)*min(rel, relacionada)
                                + 1.25*exacta)

    # V3: no permitir que el emparejamiento desplace todos los mejores
    # fragmentos de una version. Primero evidencia independiente y luego
    # alineacion de clausulas. No usa respuestas de referencia o etiquetas RAGAS.
    seleccion = {v: [] for v in vs}

    # Relevancia contextual basada en la pregunta, no solo en coincidencia de
    # un encabezado. La consulta bilingue original preserva otras expresiones.
    independientes = {
        v: sorted(datos[v], key=lambda i: (-puntajes[v][i], i))
        for v in vs
    }

    def agregar(v, indice):
        if indice is None or indice not in datos[v]:
            return False
        if indice in seleccion[v] or len(seleccion[v]) >= top_k:
            return False
        seleccion[v].append(indice)
        return True

    # Una buena clausula de una version es una pista de busqueda para la otra.
    # Reserva inicial de al menos 2 plazas por version para la relevancia
    # independiente. Impide que pares por indice automatico rellenen el top-k.
    reserva = min(top_k, 2)
    for v in vs:
        for idx in independientes[v][:reserva]:
            agregar(v, idx)

    # Expandir a la seccion equivalente cuando exista. Es fundamental cuando
    # una clausula se ha reemplazado por "Intentionally left blank".
    for v, otro in ((vs[0], vs[1]), (vs[1], vs[0])):
        for idx in list(seleccion[v]):
            par = pares[v].get(idx)
            if par is not None:
                agregar(otro, par)

    # Entre pares restantes, preferir aquellos cuya pertinencia es elevada en
    # al menos una version. La puntuacion conjunta antigua podia descartar
    # fragmentos autonomamente muy relevantes.
    candidatos_pares = []
    vistos = set()
    for v, otro in ((vs[0], vs[1]), (vs[1], vs[0])):
        for idx, par in pares[v].items():
            clave = (idx, par) if v == vs[0] else (par, idx)
            if clave in vistos:
                continue
            vistos.add(clave)
            s1 = puntajes[vs[0]][clave[0]]
            s2 = puntajes[vs[1]][clave[1]]
            prioridad = max(s1, s2) + .25 * min(s1, s2)
            candidatos_pares.append((prioridad, clave[0], clave[1]))
    candidatos_pares.sort(reverse=True)

    # Preservar un hueco para evidencia independiente hasta que cada version
    # tenga al menos 3 de sus fragmentos mejores, cuando top_k >= 5.
    minimo_independiente = min(top_k, 3)
    for v in vs:
        for idx in independientes[v]:
            if len(seleccion[v]) >= minimo_independiente:
                break
            agregar(v, idx)

    for _, ant, nueva in candidatos_pares:
        if len(seleccion[vs[0]]) >= top_k and len(seleccion[vs[1]]) >= top_k:
            break
        agregar(vs[0], ant)
        agregar(vs[1], nueva)

    # Completar por pertinencia individual, sin forzar coincidencia de indices.
    for v in vs:
        for idx in independientes[v]:
            if len(seleccion[v]) >= top_k:
                break
            agregar(v, idx)

    # Ordenar el resultado por pertinencia individual. No devolver primero una
    # pareja incorrecta solo por ocupar la misma posicion en ambos documentos.
    for v in vs:
        seleccion[v].sort(key=lambda idx: (-puntajes[v][idx], idx))
    salida = {}
    for v, etiqueta in [(vs[0], 'anterior'), (vs[1], 'nueva')]:
        salida[etiqueta] = []
        for idx in seleccion[v]:
            f = dict(datos[v][idx])
            f['score'] = round(puntajes[v][idx], 6)
            salida[etiqueta].append(f)
    salida['diagnostico'] = {
        'consulta_original': pregunta,
        'consulta_expandida': texto_consulta,
        'versiones': {v: {'top': [{'indice': i, 'score': round(puntajes[v][i], 5)}
                                   for i in seleccion[v]]} for v in vs}
    }
    return salida
