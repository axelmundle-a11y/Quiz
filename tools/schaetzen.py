"""Erzeugt schaetzen.txt: Schätzfragen mit Zahlen aus Wikidata (für das Spiel „Schätzmeister“).

Jede Zeile: Kategorie | Frage | Antwort (Zahl) | Einheit | Stand | Wikidata-ID
Läuft als GitHub Action (siehe .github/workflows/schaetzen.yml). Nicht von Hand bearbeiten –
eigene Fragen lassen sich im Quiz unter „Verwaltung“ als CSV dazuladen.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = 'WerBinIchQuiz/1.0 (https://github.com/axelmundle/Quiz)'
PREFIX = '''PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX p: <http://www.wikidata.org/prop/>
PREFIX ps: <http://www.wikidata.org/prop/statement/>
PREFIX psn: <http://www.wikidata.org/prop/statement/value-normalized/>
PREFIX pq: <http://www.wikidata.org/prop/qualifier/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX schema: <http://schema.org/>
PREFIX bd: <http://www.bigdata.com/rdf#>
PREFIX hint: <http://www.bigdata.com/queryHints#>
'''


def sparql(q, tries=3):
    url = 'https://query.wikidata.org/sparql?format=json&query=' + urllib.parse.quote(PREFIX + q)
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)['results']['bindings']
        except Exception as e:  # noqa: BLE001
            print('  Fehler:', e, file=sys.stderr)
            time.sleep(5 * (i + 1))
    return []


def label_ok(s):
    return s and not re.fullmatch(r'Q\d+', s) and len(s) <= 60


def qid(uri):
    return uri.rsplit('/', 1)[-1]


# Wert mit Stichtag: nimmt pro Objekt den Wert mit dem neuesten Datum (P585)
def dated(where, prop, minlinks, limit, normalized=False):
    val = f'?st psn:{prop}/wikibase:quantityAmount ?v .' if normalized else f'?st ps:{prop} ?v .'
    q = f'''SELECT ?x ?lab ?v ?d ?links WHERE {{
      {{ SELECT ?x ?links WHERE {{ hint:Query hint:optimizer "None" . {where} ?x wikibase:sitelinks ?links . FILTER(?links >= {minlinks}) }} ORDER BY DESC(?links) LIMIT {limit} }}
      ?x p:{prop} ?st . {val} ?st wikibase:rank ?r . FILTER(?r != wikibase:DeprecatedRank)
      OPTIONAL {{ ?st pq:P585 ?d }}
      ?x rdfs:label ?lab . FILTER(LANG(?lab) = "de")
    }}'''
    best = {}
    for b in sparql(q):
        x = qid(b['x']['value'])
        d = b.get('d', {}).get('value', '')
        try:
            v = float(b['v']['value'])
        except ValueError:
            continue
        cur = best.get(x)
        LINKS[x] = max(LINKS.get(x, 0), int(b['links']['value']))
        if cur is None or d > cur[2]:
            best[x] = (b['lab']['value'], v, d, int(b['links']['value']))
    return best


def first_date(where, prop, minlinks, limit):
    q = f'''SELECT ?x ?lab (MIN(?d) AS ?dd) (MAX(?links) AS ?l) WHERE {{
      {{ SELECT ?x ?links WHERE {{ hint:Query hint:optimizer "None" . {where} ?x wikibase:sitelinks ?links . FILTER(?links >= {minlinks}) }} ORDER BY DESC(?links) LIMIT {limit} }}
      ?x wdt:{prop} ?d .
      ?x rdfs:label ?lab . FILTER(LANG(?lab) = "de")
    }} GROUP BY ?x ?lab'''
    out = {}
    for b in sparql(q):
        m = re.match(r'(-?\d+)-', b['dd']['value'])
        if m:
            out[qid(b['x']['value'])] = (b['lab']['value'], int(m.group(1)), '', int(b['l']['value']))
            LINKS[qid(b['x']['value'])] = max(LINKS.get(qid(b['x']['value']), 0), int(b['l']['value']))
    return out


def year(d):
    return d[:4] if d else ''


ROWS = []
LINKS = {}  # Wikidata-ID -> Anzahl Wikipedia-Sprachversionen (für die Schwierigkeit)
STUFEN = [0.06, 0.14, 0.24, 0.35, 0.47, 0.59, 0.71, 0.82, 0.92, 1.01]


def add(cat, frage, wert, einheit, stand, x):
    if wert is None or wert <= 0:
        return
    ROWS.append((cat, frage, wert, einheit, stand, x))


def run():
    print('Länder …')
    land = 'VALUES ?t { wd:Q6256 wd:Q3624078 } ?x wdt:P31 ?t . FILTER NOT EXISTS { ?x wdt:P576 ?ende }'
    for x, (lab, v, d, _) in dated(land, 'P1082', 0, 400).items():
        if label_ok(lab):
            add('Länder', f'Wie viele Einwohner hat {lab}?', round(v), 'Einwohner', year(d), x)
    for x, (lab, v, d, _) in dated(land, 'P2046', 0, 400, normalized=True).items():
        if label_ok(lab):
            add('Länder', f'Wie groß ist die Fläche von {lab}?', round(v / 1e6), 'km²', '', x)

    print('Deutsche Städte …')
    de = '?x wdt:P17 wd:Q183 . ?x wdt:P31 wd:Q1549591 .'
    for x, (lab, v, d, _) in dated(de, 'P1082', 0, 150).items():
        if label_ok(lab) and v >= 80000:
            add('Deutschland', f'Wie viele Einwohner hat {lab}?', round(v), 'Einwohner', year(d), x)

    print('Weltstädte …')
    for x, (lab, v, d, _) in dated('?x wdt:P31 wd:Q1637706 .', 'P1082', 100, 150).items():
        if label_ok(lab) and v >= 300000:
            add('Städte der Welt', f'Wie viele Einwohner hat die Stadt {lab}?', round(v), 'Einwohner', year(d), x)

    print('Berge …')
    for x, (lab, v, d, _) in dated('?x wdt:P31 wd:Q8502 .', 'P2044', 30, 200, normalized=True).items():
        if label_ok(lab) and 300 < v < 9000:
            add('Natur', f'Wie hoch ist der Berg {lab}?', round(v), 'm', '', x)

    print('Flüsse …')
    for x, (lab, v, d, _) in dated('?x wdt:P31 wd:Q4022 .', 'P2043', 40, 200, normalized=True).items():
        if label_ok(lab) and v >= 50000:
            add('Natur', f'Wie lang ist der Fluss {lab}?', round(v / 1000), 'km', '', x)

    print('Seen …')
    for x, (lab, v, d, _) in dated('?x wdt:P31 wd:Q23397 .', 'P2046', 40, 150, normalized=True).items():
        if label_ok(lab) and v >= 1e6:
            add('Natur', f'Wie groß ist die Fläche des Sees {lab}?', round(v / 1e6), 'km²', '', x)

    print('Hochhäuser und Türme …')
    bau = 'VALUES ?t { wd:Q11303 wd:Q12518 wd:Q11166728 } ?x wdt:P31 ?t .'
    for x, (lab, v, d, _) in dated(bau, 'P2048', 25, 200, normalized=True).items():
        if label_ok(lab) and 50 < v < 1000:
            add('Bauwerke', f'Wie hoch ist {lab}?', round(v), 'm', '', x)

    print('Filme …')
    for x, (lab, y, _, _) in first_date('?x wdt:P31 wd:Q11424 .', 'P577', 70, 400).items():
        if label_ok(lab) and 1900 < y <= 2026:
            add('Film', f'In welchem Jahr kam der Film „{lab}“ heraus?', y, 'Jahr', '', x)

    print('Entfernungen …')
    import math
    q = """SELECT ?x ?lab ?c WHERE {
      { SELECT ?x WHERE { hint:Query hint:optimizer "None" . VALUES ?t { wd:Q1637706 wd:Q5119 } ?x wdt:P31 ?t . ?x wikibase:sitelinks ?l . FILTER(?l >= 120) } ORDER BY DESC(?l) LIMIT 60 }
      ?x wdt:P625 ?c . ?x rdfs:label ?lab . FILTER(LANG(?lab) = "de") }"""
    q2 = """SELECT ?x ?lab ?c WHERE {
      { SELECT ?x WHERE { hint:Query hint:optimizer "None" . ?x wdt:P17 wd:Q183 . ?x wdt:P31 wd:Q1549591 . ?x wikibase:sitelinks ?l } ORDER BY DESC(?l) LIMIT 30 }
      ?x wdt:P625 ?c . ?x rdfs:label ?lab . FILTER(LANG(?lab) = "de") }"""
    def pts(qq):
        out = {}
        for b in sparql(qq):
            m = re.match(r'Point\(([-\d.]+) ([-\d.]+)\)', b['c']['value'])
            if m and label_ok(b['lab']['value']):
                out.setdefault(qid(b['x']['value']), (b['lab']['value'], float(m.group(2)), float(m.group(1))))
        return list(out.values())
    def dist(a, b):
        r = math.radians
        h = math.sin(r(b[1] - a[1]) / 2) ** 2 + math.cos(r(a[1])) * math.cos(r(b[1])) * math.sin(r(b[2] - a[2]) / 2) ** 2
        return 2 * 6371 * math.asin(math.sqrt(h))
    import random
    rnd = random.Random(5)
    for cat, lst, n in (('Entfernungen', pts(q), 120), ('Entfernungen Deutschland', pts(q2), 60)):
        for _ in range(n):
            if len(lst) < 2:
                break
            a, b = rnd.sample(lst, 2)
            d = round(dist(a, b))
            if d >= 20:
                add(cat, f'Wie weit ist es Luftlinie von {a[0]} nach {b[0]}?', d, 'km', '', 'geo')

    print('Gewichte …')
    # Tiergewichte bei Wikidata sind oft Geburtsgewichte – deshalb nur Bauwerke und Schiffe.
    for x, (lab, v, d, _) in dated('VALUES ?t { wd:Q11446 wd:Q12518 wd:Q11303 wd:Q2811 wd:Q174736 } ?x wdt:P31 ?t .', 'P2067', 40, 150, normalized=True).items():
        if label_ok(lab) and 100 < v:
            add('Gewichte', f'Wie viel wiegt „{lab}“ ungefähr?', round(v / 1000), 't', '', x)

    print('Unternehmen …')
    for x, (lab, y, _, _) in first_date('?x wdt:P31 wd:Q4830453 .', 'P571', 50, 250).items():
        if label_ok(lab) and 1600 < y <= 2026:
            add('Wirtschaft', f'In welchem Jahr wurde das Unternehmen {lab} gegründet?', y, 'Jahr', '', x)



def main():
    run()
    seen, out = set(), []
    for r in ROWS:
        if r[1] in seen:
            continue
        seen.add(r[1])
        out.append(r)
    if len(out) < 200:
        print(f'Nur {len(out)} Fragen – Datei bleibt unverändert.', file=sys.stderr)
        sys.exit(1)
    with open('schaetzen.txt', 'w', encoding='utf-8') as f:
        f.write('# Automatisch erzeugt von tools/schaetzen.py (Daten: Wikidata, CC0).\n')
        f.write('# Kategorie | Frage | Antwort | Einheit | Stand | Wikidata-ID | Schwierigkeit 1–10\n')
        # Schwierigkeit: Rang nach Bekanntheit innerhalb der Kategorie (bekannteste = 1)
        diff = {}
        for cat in {r[0] for r in out}:
            rows = sorted([r for r in out if r[0] == cat], key=lambda r: -LINKS.get(r[5], 0))
            for i, r in enumerate(rows):
                diff[r[1]] = next(k + 1 for k, g in enumerate(STUFEN) if (i + 1) / len(rows) <= g) if r[5] in LINKS else 5
        for c, q, v, u, s, x in out:
            f.write(f'{c} | {q} | {v} | {u} | {s} | {x} | {diff.get(q, 5)}\n')
    print(len(out), 'Fragen geschrieben.')


if __name__ == '__main__':
    main()
