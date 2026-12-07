"""Erzeugt personen.txt: bekannte Personen mit freiem Foto und deutschem Wikipedia-Artikel (Daten: Wikidata).

Pro Kategorie die bekanntesten Personen weltweit und aus Deutschland/Österreich/Schweiz.
Bekanntheit = Anzahl der Wikipedia-Sprachversionen. Daraus: Schwierigkeit leicht/mittel/schwer.
Fotos stehen NICHT in der Datei – das Quiz sucht sie beim Anzeigen auf Wikipedia.
Läuft als GitHub Action (siehe .github/workflows/personen.yml).
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter

UA = 'WerBinIchQuiz/1.0 (https://github.com/axelmundle-a11y/Quiz)'
PREFIX = '''PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX schema: <http://schema.org/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
'''
DACH = 'VALUES ?land { wd:Q183 wd:Q40 wd:Q39 } ?p wdt:P27 ?land .'
AB1900 = '?p wdt:P569 ?geb . FILTER(?geb >= "1900-01-01T00:00:00Z"^^xsd:dateTime)'

# (Gruppe, Kategorie, Berufe (Wikidata-IDs oder 'label:<englischer Name>'), Zusatzbedingung, Muster für die Kurzbeschreibung, Anzahl Welt, Anzahl Deutschland)
KATEGORIEN = [
    ('Film & TV', 'Schauspieler', ['Q33999', 'Q10800557', 'Q10798782'], '', r'schauspieler|\bactor|actress', 4000, 1500),
    ('Film & TV', 'Moderatoren', ['Q947873', 'Q13590141'], '', r'moderator|presenter|\bhost\b|entertainer', 600, 500),
    ('Film & TV', 'Comedians', ['Q245068'], '', r'comedian|komiker|kabarettist|comedy', 500, 300),
    ('Film & TV', 'Regisseure', ['Q2526255'], '', r'regisseur|filmemacher|director|filmmaker', 500, 200),
    ('Sport', 'Tennis', ['Q10833314'], '', r'tennis', 600, 150),
    ('Sport', 'Formel 1', ['Q10841764'], '', r'rennfahrer|formel|racing driver|racecar', 400, 80),
    ('Sport', 'Basketball', ['Q3665646'], '', r'basketball', 600, 100),
    ('Sport', 'Boxen', ['Q11338576'], '', r'boxer|boxing', 400, 100),
    ('Sport', 'Wintersport', ['Q4144610', 'Q16029547', 'Q13382608', 'Q10866633', 'Q13382460'], '', r'ski|biathlet|eisschnell|langläufer|skater|snowboard|rodler|bobfahrer', 800, 400),
    ('Sport', 'Leichtathletik', ['Q11513337'], '', r'leichtathlet|sprinter|läufer|springer|werfer|kämpfer|geher|athlet|runner|jumper|thrower', 600, 200),
    ('Sport', 'Schwimmen', ['Q10843402'], '', r'schwimm|swimmer', 300, 100),
    ('Sport', 'Radsport', ['Q2309784'], '', r'radrennfahrer|radsport|bahnradsport|cyclist', 400, 120),
    ('Sport', 'Golf', ['label:golfer'], '', r'golf', 300, 50),
    ('Sport', 'Eishockey', ['Q11774891'], '', r'eishockey|ice hockey', 400, 150),
    ('Sport', 'American Football', ['Q19204627'], '', r'american.football|footballspieler|football player|quarterback', 300, 30),
    ('Sport', 'Darts', ['label:darts player'], '', r'dart', 150, 30),
    ('Politik & Gesellschaft', 'Politiker', ['Q82955'], AB1900, r'politiker|politician|präsident|president|kanzler|minister|staatsoberhaupt|monarch|abgeordnet', 3000, 1500),
    ('Politik & Gesellschaft', 'Royals & Adel', [], '?p wdt:P97 ?titel . ' + AB1900, r'prinz|prinzessin|könig|kaiser|herzog|fürst|monarch|royal|prince|princess|king|queen|duke|duchess|emperor|empress|adlige|aristokrat', 500, 150),
    ('Politik & Gesellschaft', 'Unternehmer', ['Q131524', 'Q43845'], AB1900, r'unternehmer|manager|geschäftsmann|geschäftsfrau|investor|businessman|businesswoman|entrepreneur|executive|industrieller|milliardär', 800, 300),
    ('Internet & Sonstige', 'YouTuber', ['Q17125263'], '', r'youtube|webvideo|streamer|influencer|podcast', 600, 300),
    ('Internet & Sonstige', 'Influencer', ['Q2906862'], '', r'influencer|webvideo|youtube|social.media|instagram|tiktok|blogger', 300, 200),
    ('Internet & Sonstige', 'Models', ['Q4610556'], '', r'model|mannequin', 600, 150),
    ('Internet & Sonstige', 'Köche', ['Q3499072'], '', r'\bkoch\b|köchin|fernsehkoch|chef|gastronom', 300, 150),
    ('Internet & Sonstige', 'Wissenschaftler', ['Q901'], AB1900, r'physiker|chemiker|biolog|mathematiker|wissenschaftler|mediziner|astronom|forscher|informatiker|ökonom|psycholog|genetiker|scientist|physicist|chemist|biologist|mathematician|researcher|economist|psychologist', 800, 300),
    ('Internet & Sonstige', 'Autoren', ['Q36180'], AB1900, r'schriftsteller|autor|dichter|lyriker|dramatiker|writer|novelist|author|poet|playwright', 1500, 600),
    ('Internet & Sonstige', 'Astronauten', ['Q11631'], '', r'astronaut|kosmonaut|raumfahrer|cosmonaut|taikonaut', 200, 30),
]


def occ_by_label(label):
    url = ('https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json&language=en&type=item&limit=1&search='
           + urllib.parse.quote(label))
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=60) as r:
        hits = json.load(r).get('search', [])
    return hits[0]['id'] if hits else None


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
            return fetch('https://query.wikidata.org/sparql?format=json&query=' + urllib.parse.quote(q), 120)
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(20 * (attempt + 1))
    raise err


def top(berufe, zusatz, muster, limit):
    ids = []
    for b in berufe:
        if b.startswith('label:'):
            q = occ_by_label(b[6:])
            if q:
                print(f'  {b[6:]} = {q}', flush=True)
                ids.append(q)
        else:
            ids.append(b)
    if berufe and not ids:
        return []
    occ = ('VALUES ?beruf { ' + ' '.join('wd:' + b for b in ids) + ' } ?p wdt:P106 ?beruf .') if ids else ''
    rows = query(f'''SELECT DISTINCT ?p ?title ?sl ?dde ?den WHERE {{
      {occ}
      ?p wdt:P31 wd:Q5 .
      {zusatz}
      ?p wdt:P18 ?img .
      ?p wikibase:sitelinks ?sl .
      ?a schema:about ?p .
      ?a schema:isPartOf <https://de.wikipedia.org/> .
      ?a schema:name ?title .
      OPTIONAL {{ ?p schema:description ?dde . FILTER(LANG(?dde) = "de") }}
      OPTIONAL {{ ?p schema:description ?den . FILTER(LANG(?den) = "en") }}
    }} ORDER BY DESC(?sl) LIMIT {limit * 3}''')
    rx = re.compile(muster, re.I)
    out, seen = [], set()
    for b in rows:
        q = b['p']['value']
        if q in seen:
            continue
        beschr = (b['dde']['value'] if 'dde' in b else '') or (b['den']['value'] if 'den' in b else '')
        if not rx.search(beschr):
            continue
        seen.add(q)
        out.append(b)
        if len(out) >= limit:
            break
    return out


def main():
    people = {}
    stufe_rang = {'leicht': 0, 'mittel': 1, 'schwer': 2}
    nur = sys.argv[1:]  # optional: nur bestimmte Kategorien (zum Testen)
    for gruppe, name, berufe, zusatz, muster, n_welt, n_de in KATEGORIEN:
        if nur and name not in nur:
            continue
        for teil, extra, limit in (('Welt', '', n_welt), ('Deutschland', DACH, n_de)):
            cat = f'{gruppe}/{name} ({teil})'
            try:
                rows = top(berufe, zusatz + ' ' + extra, muster, limit)
            except Exception as e:  # noqa: BLE001
                print(f'{cat}: Fehler {e}', flush=True)
                continue
            seen = []
            for b in rows:
                q = b['p']['value'].rsplit('/', 1)[-1]
                if q in seen:
                    continue
                seen.append(q)
            n = len(seen)
            for i, q in enumerate(seen):
                b = next(x for x in rows if x['p']['value'].endswith('/' + q))
                stufe = 'leicht' if i < n / 3 else ('mittel' if i < 2 * n / 3 else 'schwer')
                e = people.setdefault(q, {'title': b['title']['value'], 'cats': [], 'stufe': 'schwer', 'sl': 0})
                if cat not in e['cats']:
                    e['cats'].append(cat)
                if stufe_rang[stufe] < stufe_rang[e['stufe']]:
                    e['stufe'] = stufe
                e['sl'] = max(e['sl'], int(b['sl']['value']))
            print(f'{cat}: {n}', flush=True)
            time.sleep(12)
    # Anzeigename: Titel ohne Klammerzusatz – außer er wäre doppelt
    short = {q: re.sub(r'\s*\([^)]*\)$', '', e['title']).strip() for q, e in people.items()}
    dup = Counter(short.values())
    lines = ['# Automatisch erzeugt von tools/personen.py (Daten: Wikidata). Fotos sucht das Quiz beim Anzeigen auf Wikipedia.',
             '# Nicht von Hand bearbeiten – Änderungen werden beim nächsten Lauf überschrieben.', '']
    for q, e in sorted(people.items(), key=lambda kv: -kv[1]['sl']):
        name = short[q] if dup[short[q]] == 1 else e['title']
        cats = e['cats'] + [f"Schwierigkeit/{e['stufe']}"]
        lines.append(f"{name} | {', '.join(cats)} | de:{e['title']}")
    with open('personen.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print(len(people), 'Personen geschrieben')


if __name__ == '__main__':
    main()
