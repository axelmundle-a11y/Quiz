"""Erzeugt figuren.txt: bekannte erfundene Figuren aus Videospielen, Anime, Serien, Sitcoms, Kinderserien, Filmen und Comics.

Daten: Wikidata (alle Unterklassen von „fiktive Figur“ mit deutschem Wikipedia-Artikel).
Die Kategorie ergibt sich aus der Art des Werks, in dem die Figur vorkommt (Videospiel, Anime-Serie, Sitcom …).
Bekanntheit = Anzahl der Wikipedia-Sprachversionen; daraus leicht/mittel/schwer.
Format wie personen.txt: Name | Figuren/Kategorie, Schwierigkeit/… | de:Artikel
Bilder stehen NICHT in der Datei – das Quiz holt sie beim Anzeigen von Wikipedia (nur frei lizenzierte).
Läuft als GitHub Action (siehe .github/workflows/figuren.yml).
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

UA = 'WerBinIchQuiz/1.0 (https://github.com/axelmundle/Quiz)'
PREFIX = '''PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX schema: <http://schema.org/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
'''
# Reihenfolge = Vorrang, wenn eine Figur zu mehreren Arten passt (englische Bezeichnungen der Werk- bzw. Figurenart)
ARTEN = [
    ('Videospiele', r'video game|videogame|computer game|game character', 900),
    ('Anime & Manga', r'anime|manga', 800),
    ('Sitcoms', r'sitcom|situation comedy', 400),
    ('Kinderserien & Zeichentrick', r"children'?s|animated|cartoon|animation|preschool", 800),
    ('Serien', r'television|tv series|web series|soap opera|drama series|telenovela|miniseries', 900),
    ('Filme', r'\bfilm\b|movie|motion picture', 700),
    ('Comics', r'comic|superhero|graphic novel', 600),
    ('Bücher', r'novel|literary|book|fairy tale|fairytale', 500),
]


def fetch(url, timeout):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)['results']['bindings']


def query(q):
    err = None
    for attempt in range(3):
        try:
            return fetch('https://qlever.cs.uni-freiburg.de/api/wikidata?query=' + urllib.parse.quote(PREFIX + q), 300)
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(10 * (attempt + 1))
    print('  QLever fehlgeschlagen:', err, '– versuche Wikidata Query Service', flush=True)
    for attempt in range(3):
        try:
            return fetch('https://query.wikidata.org/sparql?format=json&query=' + urllib.parse.quote(PREFIX + q), 120)
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(20 * (attempt + 1))
    raise err


def main():
    # 1) Figuren mit deutschem Artikel, nach Bekanntheit
    rows = query('''SELECT DISTINCT ?c ?title ?sl WHERE {
      ?c wdt:P31/wdt:P279* wd:Q95074 .
      ?c wikibase:sitelinks ?sl . FILTER(?sl >= 4)
      ?a schema:about ?c . ?a schema:isPartOf <https://de.wikipedia.org/> . ?a schema:name ?title .
    } ORDER BY DESC(?sl) LIMIT 20000''')
    figs = {}
    for b in rows:
        q = b['c']['value'].rsplit('/', 1)[-1]
        if q not in figs:
            figs[q] = {'title': b['title']['value'], 'sl': int(b['sl']['value']), 'typ': set()}
    print(len(figs), 'Figuren gefunden', flush=True)
    time.sleep(8)
    # 2) Art der Figur und Art des Werks, in dem sie vorkommt (englische Bezeichnungen)
    for teil, muster in (('Figurenart', '?c wdt:P31 ?t .'), ('Werkart', '?c wdt:P1441 ?w . ?w wdt:P31 ?t .')):
        ids = list(figs)
        for i in range(0, len(ids), 2000):
            werte = ' '.join('wd:' + q for q in ids[i:i + 2000])
            try:
                r2 = query(f'''SELECT ?c ?lab WHERE {{ VALUES ?c {{ {werte} }} {muster} ?t rdfs:label ?lab . FILTER(LANG(?lab) = "en") }}''')
            except Exception as e:  # noqa: BLE001
                print(f'{teil}: Fehler {e}', flush=True)
                continue
            for b in r2:
                q = b['c']['value'].rsplit('/', 1)[-1]
                if q in figs:
                    figs[q]['typ'].add(b['lab']['value'].lower())
            time.sleep(5)
        print(teil, 'geladen', flush=True)
    # 3) Kategorien zuordnen
    pro = defaultdict(list)
    for q, f in sorted(figs.items(), key=lambda kv: -kv[1]['sl']):
        text = ' | '.join(f['typ'])
        for name, rx, limit in ARTEN:
            if re.search(rx, text) and len(pro[name]) < limit:
                pro[name].append(q)
                break
    stufe_rang = {'leicht': 0, 'mittel': 1, 'schwer': 2}
    out = {}
    for name, liste in pro.items():
        n = len(liste)
        for i, q in enumerate(liste):
            stufe = 'leicht' if i < n / 3 else ('mittel' if i < 2 * n / 3 else 'schwer')
            e = out.setdefault(q, {'cats': [], 'stufe': stufe})
            e['cats'].append(f'Figuren/{name}')
            if stufe_rang[stufe] < stufe_rang[e['stufe']]:
                e['stufe'] = stufe
        print(f'{name}: {n}', flush=True)
    short = {q: re.sub(r'\s*\([^)]*\)$', '', figs[q]['title']).strip() for q in out}
    dup = Counter(short.values())
    lines = ['# Automatisch erzeugt von tools/figuren.py (Daten: Wikidata). Bilder sucht das Quiz beim Anzeigen auf Wikipedia.',
             '# Nicht von Hand bearbeiten – Änderungen werden beim nächsten Lauf überschrieben.', '']
    for q in sorted(out, key=lambda q: -figs[q]['sl']):
        e, title = out[q], figs[q]['title']
        name = short[q] if dup[short[q]] == 1 else title
        lines.append(f"{name} | {', '.join(e['cats'] + ['Schwierigkeit/' + e['stufe']])} | de:{title}")
    if len(lines) < 100:
        print('Zu wenige Ergebnisse – Datei bleibt unverändert.')
        sys.exit(1)
    with open('figuren.txt', 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    print(len(lines) - 3, 'Figuren geschrieben')


if __name__ == '__main__':
    main()
