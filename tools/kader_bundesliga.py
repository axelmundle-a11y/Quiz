"""Export: alle Bundesliga-Kader der letzten 20 Saisons (Daten: Wikidata) als CSV.

Spalten: Saison, Verein, Spieler, Position, Geburtsdatum, Wikipedia, Wikidata.
Läuft als GitHub Action (siehe .github/workflows/kader-export.yml).
"""
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from saisons import NOW_Y, fallback_teams, sparql  # noqa: E402

LQ = 'Q82595'  # Bundesliga


def teams_of(y):
    rows = sparql(f'''SELECT DISTINCT ?team ?club ?tl WHERE {{
      ?season wdt:P3450 wd:{LQ} ; wdt:P580 ?st . FILTER(YEAR(?st) = {y})
      ?season wdt:P1923 ?team .
      OPTIONAL {{ ?team rdfs:label ?tl . FILTER(LANG(?tl) = "de") }}
      OPTIONAL {{ ?team wdt:P31 wd:Q103229495 ; wdt:P361 ?club . }} }}''')
    return rows or fallback_teams(LQ, y)


def players_of(y, ids):
    vals = ' '.join('wd:' + i for i in sorted(ids))
    return sparql(f'''SELECT DISTINCT ?p ?team ?title WHERE {{
      VALUES ?team {{ {vals} }}
      ?p p:P54 ?m . ?m ps:P54 ?team ; pqv:P580 [ wikibase:timeValue ?s0 ; wikibase:timePrecision ?sp ] .
      OPTIONAL {{ ?m pqv:P582 [ wikibase:timeValue ?e0 ; wikibase:timePrecision ?ep ] }}
      BIND(IF(?sp <= 9, xsd:dateTime(CONCAT(STR(YEAR(?s0)), "-07-01T00:00:00Z")), ?s0) AS ?s)
      BIND(IF(BOUND(?e0) && ?ep <= 9, xsd:dateTime(CONCAT(STR(YEAR(?e0)), "-06-30T00:00:00Z")), ?e0) AS ?e)
      FILTER(?s <= "{y + 1}-02-15T00:00:00Z"^^xsd:dateTime && ((BOUND(?e) && ?e >= "{y}-10-01T00:00:00Z"^^xsd:dateTime) || (!BOUND(?e) && ?s >= "{y - 4}-07-01T00:00:00Z"^^xsd:dateTime)))
      ?p wdt:P106 wd:Q937857 ; wdt:P21 wd:Q6581097 .
      OPTIONAL {{ ?a schema:about ?p ; schema:isPartOf <https://de.wikipedia.org/> ; schema:name ?title . }}
    }}''')


POS_CACHE = {}


def details(qids):
    """Namen, Geburtsdatum und Positionen über die Wikidata-API (schnell, 50 pro Anfrage)."""
    import json
    import urllib.parse
    import urllib.request
    from saisons import UA
    out, pos_ids = {}, set()
    qids = list(qids)
    for i in range(0, len(qids), 50):
        url = ('https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&props=labels|claims'
               '&languages=de|en&ids=' + '|'.join(qids[i:i + 50]))
        for attempt in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=60) as r:
                    data = json.load(r)['entities']
                break
            except Exception:  # noqa: BLE001
                time.sleep(5 * (attempt + 1))
        else:
            continue
        for q, e in data.items():
            labels = e.get('labels', {})
            name = (labels.get('de') or labels.get('en') or {}).get('value', q)
            claims = e.get('claims', {})
            born = ''
            for c in claims.get('P569', [])[:1]:
                v = c['mainsnak'].get('datavalue', {}).get('value', {})
                born = v.get('time', '')[1:11] if isinstance(v, dict) else ''
            pos = [c['mainsnak'].get('datavalue', {}).get('value', {}).get('id') for c in claims.get('P413', [])]
            pos = [p for p in pos if p]
            pos_ids.update(pos)
            out[q] = {'name': name, 'born': born, 'pos': pos}
        time.sleep(0.3)
    missing = [p for p in pos_ids if p not in POS_CACHE]
    for i in range(0, len(missing), 50):
        url = ('https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&props=labels&languages=de|en&ids='
               + '|'.join(missing[i:i + 50]))
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=60) as r:
                for q, e in json.load(r)['entities'].items():
                    lab = e.get('labels', {})
                    POS_CACHE[q] = (lab.get('de') or lab.get('en') or {}).get('value', '')
        except Exception:  # noqa: BLE001
            pass
    for d in out.values():
        d['pos'] = ', '.join(POS_CACHE.get(p, '') for p in d['pos'] if POS_CACHE.get(p))
    return out


def main():
    out = []
    for y in [NOW_Y - i for i in range(20)]:
        label = f'{y}/{str(y + 1)[2:]}'
        try:
            teams = teams_of(y)
        except Exception as e:  # noqa: BLE001
            print(label, 'Fehler Vereine', e, flush=True)
            continue
        names, ids = {}, set()
        for b in teams:
            tq = b['team']['value'].rsplit('/', 1)[-1]
            ids.add(tq)
            lab = b['tl']['value'] if 'tl' in b else tq
            names[b['team']['value']] = lab
            if 'club' in b:
                ids.add(b['club']['value'].rsplit('/', 1)[-1])
                names[b['club']['value']] = lab
        rows = None
        for attempt in range(2):
            try:
                rows = players_of(y, ids)
                break
            except Exception as e:  # noqa: BLE001
                print(label, 'Fehler Spieler', e, flush=True)
                time.sleep(30)
        if rows is None:
            continue
        seen = {}
        for b in rows:
            q = b['p']['value'].rsplit('/', 1)[-1]
            club = names.get(b['team']['value'], '')
            if (q, club) in seen:
                continue
            seen[(q, club)] = b['title']['value'] if 'title' in b else ''
        info = details({q for q, _ in seen})
        lines = []
        for (q, club), title in seen.items():
            d = info.get(q, {'name': q, 'born': '', 'pos': ''})
            name = title.split(' (')[0] if title else d['name']
            lines.append([label, club, name, d['pos'], d['born'],
                          ('https://de.wikipedia.org/wiki/' + title.replace(' ', '_')) if title else '',
                          'https://www.wikidata.org/wiki/' + q])
        seen = {i: l for i, l in enumerate(lines)}
        out.extend(seen.values())
        print(label, len(teams), 'Vereine,', len(seen), 'Spieler', flush=True)
        time.sleep(2)
    os.makedirs('export', exist_ok=True)
    with open('export/bundesliga_kader.csv', 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Saison', 'Verein', 'Spieler', 'Position', 'Geburtsdatum', 'Wikipedia', 'Wikidata'])
        w.writerows(out)
    print(len(out), 'Zeilen geschrieben')


if __name__ == '__main__':
    main()
