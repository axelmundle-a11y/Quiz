"""Erzeugt gegenstaende.txt: Gegenstände, Essen, Tiere, Pflanzen, Fahrzeuge und Bauwerke mit freiem Foto (Daten: Wikidata).

Für Pixelquiz und Bilderzoom: Statt Personen werden Dinge erraten (z. B. ein Pfirsich).
Jede Zeile: Name | Kategorie | Bild (Commons-Datei) | Schwierigkeit 1–10 | Wikidata-ID
Name = Titel des deutschen Wikipedia-Artikels (ohne Klammerzusatz).
Schwierigkeit = Rang nach Anzahl der Wikipedia-Sprachversionen innerhalb der Kategorie.
Bilder stammen von Wikimedia Commons (freie Lizenzen) und werden erst beim Spielen geladen.
Läuft als GitHub Action (siehe .github/workflows/gegenstaende.yml).
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter

UA = 'WerBinIchQuiz/1.0 (https://github.com/axelmundle/Quiz)'
PREFIX = '''PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX schema: <http://schema.org/>
'''
ART = 'wd:Q7432'  # taxonomischer Rang „Art“

# (Kategorie, Abfrage-Art, Wikidata-IDs, Anzahl). Speziellere Kategorien zuerst – jedes Ding kommt nur einmal vor.
KATEGORIEN = [
    ('Obst & Gemüse', 'klasse', ['Q1364', 'Q3314483', 'Q11004'], 700),
    ('Getränke', 'klasse', ['Q40050'], 300),
    ('Essen & Gerichte', 'klasse', ['Q746549', 'Q2095'], 1300),
    ('Fahrzeuge', 'klasse', ['Q42889'], 1500),
    ('Musikinstrumente', 'klasse', ['Q34379'], 400),
    ('Werkzeug', 'klasse', ['Q39546'], 500),
    ('Möbel & Haushalt', 'klasse', ['Q14745', 'Q212920'], 600),
    ('Spielzeug', 'klasse', ['Q11422'], 300),
    ('Kleidung', 'klasse', ['Q11460'], 400),
    ('Sportgeräte', 'klasse', ['Q768186'], 300),
    ('Säugetiere', 'taxon', ['Q7377'], 1000),
    ('Vögel', 'taxon', ['Q5113'], 700),
    ('Reptilien & Amphibien', 'taxon', ['Q10811', 'Q10908'], 300),
    ('Insekten', 'taxon', ['Q1390'], 300),
    ('Fische', 'taxon', ['Q127282', 'Q7372', 'Q152'], 300),
    ('Pflanzen & Blumen', 'taxon', ['Q46299', 'Q25400', 'Q25308', 'Q21868', 'Q44448', 'Q53476', 'Q25390', 'Q134424', 'Q156551', 'Q46309'], 900),
    ('Bauwerke & Sehenswürdigkeiten', 'direkt', ['Q570116', 'Q23413', 'Q16970', 'Q12518', 'Q12280', 'Q2977', 'Q839954', 'Q4989906', 'Q11303', 'Q16560', 'Q33506', 'Q44613', 'Q483110', 'Q34038'], 1200),
]
# Stufen wie bei der Bekanntheit: nur die bekanntesten 3 % bekommen eine 1
STUFEN = [0.03, 0.08, 0.15, 0.24, 0.35, 0.48, 0.62, 0.76, 0.89, 1.01]
# Oberbegriffe, die man auf einem Foto nicht erkennen kann
ALLGEMEIN = {'Nahrung', 'Lebensmittel', 'Getränk', 'Speise', 'Gericht', 'Werkzeug', 'Fahrzeug', 'Möbel', 'Spielzeug', 'Kleidung', 'Musikinstrument',
             'Sportgerät', 'Haushaltsgerät', 'Obst', 'Gemüse', 'Frucht', 'Getreide', 'Nahrungsmittel', 'Fertiggericht', 'Speise', 'Mahlzeit', 'Zutat',
             'Landfahrzeug', 'Luftfahrzeug', 'Wasserfahrzeug', 'Kraftfahrzeug', 'Bauwerk', 'Gebäude', 'Tier', 'Pflanze', 'Säugetiere', 'Vögel', 'Insekten'}
SCHLECHT = re.compile(r'\.(svg|gif|tiff?|pdf|djvu|webm|ogv)$|map|karte|logo|flag|flagge|wappen|coat.of.arms|diagram|schema|locator|range|verbreitung|distribution|icon|symbol', re.I)


def fetch(url, timeout):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)['results']['bindings']


def query(q):
    """Erst QLever (schnell bei großen Abfragen), sonst Wikidata Query Service."""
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


def abfrage(art, ids, limit):
    werte = 'VALUES ?root { ' + ' '.join('wd:' + i for i in ids) + ' }'
    if art == 'taxon':
        bed = f'{werte} ?x wdt:P171+ ?root . ?x wdt:P105 {ART} .'
    elif art == 'direkt':
        bed = f'{werte} ?x wdt:P31 ?root .'
    else:
        bed = f'{werte} ?x (wdt:P31|wdt:P279)/wdt:P279* ?root . FILTER NOT EXISTS {{ ?x wdt:P31 wd:Q5 }}'
    return query(f'''SELECT ?x ?title ?sl ?img WHERE {{
      {bed}
      ?x wdt:P18 ?img .
      ?x wikibase:sitelinks ?sl .
      ?a schema:about ?x .
      ?a schema:isPartOf <https://de.wikipedia.org/> .
      ?a schema:name ?title .
    }} ORDER BY DESC(?sl) LIMIT {limit * 4}''')


def datei(url):
    return urllib.parse.unquote(url.rsplit('/', 1)[-1]).replace('_', ' ')


def main():
    nur = sys.argv[1:]
    gesehen, namen, zeilen = set(), Counter(), []
    for kat, art, ids, anzahl in KATEGORIEN:
        if nur and kat not in nur:
            continue
        try:
            rows = abfrage(art, ids, anzahl)
        except Exception as e:  # noqa: BLE001
            print(f'{kat}: Fehler {e}', flush=True)
            continue
        liste, hier = [], set()
        for b in rows:
            q = b['x']['value'].rsplit('/', 1)[-1]
            if q in gesehen or q in hier:
                continue
            f = datei(b['img']['value'])
            if SCHLECHT.search(f):
                continue
            titel = b['title']['value']
            name = re.sub(r'\s*\([^)]*\)$', '', titel).strip()
            if not name or re.fullmatch(r'[\d\s.,-]+', name) or name.startswith(('Liste ', 'Datei:')) or name in ALLGEMEIN:
                continue
            hier.add(q)
            liste.append((name, f, int(b['sl']['value']), q))
            if len(liste) >= anzahl:
                break
        n = len(liste)
        for i, (name, f, sl, q) in enumerate(liste):
            stufe = next(k + 1 for k, g in enumerate(STUFEN) if (i + 1) / max(n, 1) <= g)
            gesehen.add(q)
            namen[name] += 1
            zeilen.append((name, kat, f, stufe, q))
        print(f'{kat}: {n}', flush=True)
        time.sleep(8)
    lines = ['# Automatisch erzeugt von tools/gegenstaende.py (Daten: Wikidata; Bilder: Wikimedia Commons, Lizenz je Bild).',
             '# Name | Kategorie | Bild (Commons) | Schwierigkeit 1–10 | Wikidata-ID', '']
    for name, kat, f, stufe, q in zeilen:
        if namen[name] > 1:
            continue  # gleiche Namen für verschiedene Dinge wären beim Raten unfair
        lines.append(f'{name} | {kat} | {f} | {stufe} | {q}')
    if len(lines) < 200:
        print('Zu wenige Ergebnisse – Datei bleibt unverändert.')
        sys.exit(1)
    with open('gegenstaende.txt', 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    print(len(lines) - 3, 'Gegenstände geschrieben')


if __name__ == '__main__':
    main()
