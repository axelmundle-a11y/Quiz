"""Erzeugt tierstimmen.txt: Tiere mit freier Tonaufnahme (Wikidata P51 → Wikimedia Commons).

Jede Zeile: Tier | Commons-Datei | MP3-Adresse (von Commons umgewandelt) | Bekanntheit | Wikidata-ID
Läuft als GitHub Action (siehe .github/workflows/tiere.yml).
"""
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = 'WerBinIchQuiz/1.0 (https://github.com/axelmundle-a11y/Quiz)'
Q = '''PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?x ?lab ?a ?links WHERE {
  ?x wdt:P51 ?a . ?x wdt:P105 ?rank . FILTER(?rank IN (<http://www.wikidata.org/entity/Q7432>, <http://www.wikidata.org/entity/Q68947>))
  ?x wikibase:sitelinks ?links . FILTER(?links >= 25)
  ?x rdfs:label ?lab . FILTER(LANG(?lab) = "de")
}'''


def sparql(q):
    url = 'https://query.wikidata.org/sparql?format=json&query=' + urllib.parse.quote(q)
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)['results']['bindings']
        except Exception as e:  # noqa: BLE001
            print('Fehler:', e, file=sys.stderr)
            time.sleep(10)
    return []


def mp3(name):
    n = name.replace(' ', '_')
    h = hashlib.md5(n.encode('utf-8')).hexdigest()
    q = urllib.parse.quote(n)
    if n.lower().endswith('.mp3'):
        return f'https://upload.wikimedia.org/wikipedia/commons/{h[0]}/{h[:2]}/{q}'
    return f'https://upload.wikimedia.org/wikipedia/commons/transcoded/{h[0]}/{h[:2]}/{q}/{q}.mp3'


def main():
    best = {}
    for b in sparql(Q):
        x = b['x']['value'].rsplit('/', 1)[-1]
        lab = b['lab']['value']
        f = urllib.parse.unquote(b['a']['value'].rsplit('/', 1)[-1]).replace('_', ' ')
        links = int(b['links']['value'])
        if re.fullmatch(r'Q\d+', lab) or '|' in lab or '|' in f:
            continue
        if x not in best:
            best[x] = (lab, f, links)
    rows = sorted(best.items(), key=lambda kv: -kv[1][2])
    if len(rows) < 50:
        print(f'Nur {len(rows)} Tiere – Datei bleibt unverändert.', file=sys.stderr)
        sys.exit(1)
    with open('tierstimmen.txt', 'w', encoding='utf-8') as out:
        out.write('# Automatisch erzeugt von tools/tiere.py (Daten: Wikidata; Tonaufnahmen: Wikimedia Commons, Lizenz je Datei).\n')
        out.write('# Tier | Commons-Datei | MP3 | Bekanntheit | Wikidata-ID\n')
        for x, (lab, f, links) in rows:
            out.write(f'{lab} | {f} | {mp3(f)} | {links} | {x}\n')
    print(len(rows), 'Tiere geschrieben.')


if __name__ == '__main__':
    main()
