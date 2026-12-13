"""Erzeugt flaggen.txt und orte.txt aus Wikidata (Bilder liegen auf Wikimedia Commons).

flaggen.txt: Land | Commons-Datei der Flagge | Bekanntheit | Wikidata-ID
orte.txt:    Sehenswürdigkeit | Land | Commons-Datei | Bekanntheit | Wikidata-ID
Läuft als GitHub Action (siehe .github/workflows/bilder.yml).
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = 'WerBinIchQuiz/1.0 (https://github.com/axelmundle-a11y/Quiz)'
PREFIX = '''PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX hint: <http://www.bigdata.com/queryHints#>
'''


def sparql(q):
    url = 'https://query.wikidata.org/sparql?format=json&query=' + urllib.parse.quote(PREFIX + q)
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)['results']['bindings']
        except Exception as e:  # noqa: BLE001
            print('Fehler:', e, file=sys.stderr)
            time.sleep(10)
    return []


def ok(s):
    return s and not re.fullmatch(r'Q\d+', s) and '|' not in s and len(s) <= 60


def fname(u):
    return urllib.parse.unquote(u.rsplit('/', 1)[-1]).replace('_', ' ')


def main():
    flags = {}
    for b in sparql('''SELECT ?x ?lab ?f ?links WHERE {
      VALUES ?t { wd:Q6256 wd:Q3624078 } ?x wdt:P31 ?t . FILTER NOT EXISTS { ?x wdt:P576 ?e }
      ?x wdt:P41 ?f . ?x wikibase:sitelinks ?links .
      ?x rdfs:label ?lab . FILTER(LANG(?lab) = "de") }'''):
        x = b['x']['value'].rsplit('/', 1)[-1]
        if x not in flags and ok(b['lab']['value']):
            flags[x] = (b['lab']['value'], fname(b['f']['value']), int(b['links']['value']))
    print(len(flags), 'Flaggen')
    orte = {}
    for b in sparql('''SELECT ?x ?lab ?cl ?f ?links WHERE {
      { SELECT ?x ?links WHERE { hint:Query hint:optimizer "None" .
        VALUES ?t { wd:Q12518 wd:Q16560 wd:Q23413 wd:Q2977 wd:Q4989906 wd:Q11303 wd:Q12280 wd:Q44539 wd:Q570116 wd:Q839954 wd:Q1081138 }
        ?x wdt:P31 ?t . ?x wikibase:sitelinks ?links . FILTER(?links >= 50) } ORDER BY DESC(?links) LIMIT 600 }
      ?x wdt:P18 ?f . ?x wdt:P17 ?c .
      ?x rdfs:label ?lab . FILTER(LANG(?lab) = "de")
      ?c rdfs:label ?cl . FILTER(LANG(?cl) = "de") }'''):
        x = b['x']['value'].rsplit('/', 1)[-1]
        if x not in orte and ok(b['lab']['value']) and ok(b['cl']['value']):
            orte[x] = (b['lab']['value'], b['cl']['value'], fname(b['f']['value']), int(b['links']['value']))
    print(len(orte), 'Sehenswürdigkeiten')
    if len(flags) < 100 or len(orte) < 80:
        print('Zu wenige Daten – Dateien bleiben unverändert.', file=sys.stderr)
        sys.exit(1)
    with open('flaggen.txt', 'w', encoding='utf-8') as f:
        f.write('# Automatisch erzeugt von tools/bilder.py (Daten: Wikidata; Bilder: Wikimedia Commons).\n# Land | Flagge (Commons) | Bekanntheit | Wikidata-ID\n')
        for x, (l, fl, n) in sorted(flags.items(), key=lambda kv: -kv[1][2]):
            f.write(f'{l} | {fl} | {n} | {x}\n')
    with open('orte.txt', 'w', encoding='utf-8') as f:
        f.write('# Automatisch erzeugt von tools/bilder.py (Daten: Wikidata; Bilder: Wikimedia Commons, Lizenz je Bild).\n# Ort | Land | Bild (Commons) | Bekanntheit | Wikidata-ID\n')
        for x, (l, c, fl, n) in sorted(orte.items(), key=lambda kv: -kv[1][3]):
            f.write(f'{l} | {c} | {fl} | {n} | {x}\n')


if __name__ == '__main__':
    main()
