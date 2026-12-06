"""Erzeugt saisons.txt: pro Liga und Saison die 11 bekanntesten Spieler je Verein (Daten: Wikidata).

Läuft als GitHub Action (siehe .github/workflows/saisons.yml).
"""
import datetime
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request

LEAGUES = [('Bundesliga', 'Q82595'), ('Premier League', 'Q9448'), ('La Liga', 'Q324867'),
           ('Serie A', 'Q15804'), ('Ligue 1', 'Q13394')]
PER_TEAM = 11
UA = 'WerBinIchQuiz/1.0 (https://github.com/axelmundle-a11y/Quiz)'
LOGO = re.compile(r'\.svg|logo|schriftzug|signatur|signature|wordmark|unterschrift|cover|album|single|emblem|flag', re.I)


def sparql(q):
    err = None
    for attempt in range(5):
        req = urllib.request.Request(
            'https://query.wikidata.org/sparql?format=json&query=' + urllib.parse.quote(q),
            headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)['results']['bindings']
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(15 * (attempt + 1))
    raise err


def commons_url(file_url, w=960):
    f = urllib.parse.unquote(file_url.rsplit('/', 1)[-1]).replace(' ', '_')
    if not re.search(r'\.(jpe?g|png|webp)$', f, re.I) or LOGO.search(f):
        return ''
    h = hashlib.md5(f.encode('utf-8')).hexdigest()
    enc = urllib.parse.quote(f, safe='')
    return f'https://upload.wikimedia.org/wikipedia/commons/thumb/{h[0]}/{h[:2]}/{enc}/{w}px-{enc}'


NOW_Y = datetime.date.today().year if datetime.date.today().month >= 7 else datetime.date.today().year - 1


def fallback_teams(lq, y):
    """Wenn Wikidata für eine Saison keine Vereine kennt: aktuelle Ligavereine bzw. Vereine der nächstgelegenen Saison."""
    if y >= NOW_Y - 3:
        cur = sparql(f'''SELECT DISTINCT ?team ?tl WHERE {{ ?team wdt:P118 wd:{lq} ; wdt:P31/wdt:P279* wd:Q476028 .
          OPTIONAL {{ ?team rdfs:label ?tl . FILTER(LANG(?tl) = "de") }} }}''')
        if len(cur) >= 10:
            return cur
    near = sparql(f'''SELECT ?st ?team ?club ?tl WHERE {{
      ?season wdt:P3450 wd:{lq} ; wdt:P580 ?st ; wdt:P1923 ?team .
      OPTIONAL {{ ?team rdfs:label ?tl . FILTER(LANG(?tl) = "de") }}
      OPTIONAL {{ ?team wdt:P31 wd:Q103229495 ; wdt:P361 ?club . }} }}''')
    if not near:
        return []
    years = sorted({int(b['st']['value'][:4]) for b in near}, key=lambda v: (abs(v - y), -v))
    best = years[0]
    return [b for b in near if int(b['st']['value'][:4]) == best]


def season_players(lq, y):
    teams = sparql(f'''SELECT DISTINCT ?team ?club ?tl WHERE {{
      ?season wdt:P3450 wd:{lq} ; wdt:P580 ?st . FILTER(YEAR(?st) = {y})
      ?season wdt:P1923 ?team .
      OPTIONAL {{ ?team rdfs:label ?tl . FILTER(LANG(?tl) = "de") }}
      OPTIONAL {{ ?team wdt:P31 wd:Q103229495 ; wdt:P361 ?club . }} }}''')
    if not teams:
        teams = fallback_teams(lq, y)
    if not teams:
        return {}, []
    ids = set()
    names = {}
    for b in teams:
        tq = b['team']['value'].rsplit('/', 1)[-1]
        ids.add(tq)
        label = b['tl']['value'] if 'tl' in b else tq
        names[b['team']['value']] = label
        if 'club' in b:
            ids.add(b['club']['value'].rsplit('/', 1)[-1])
            names[b['club']['value']] = label
    vals = ' '.join('wd:' + i for i in sorted(ids))
    return names, sparql(f'''SELECT DISTINCT ?p ?img ?title ?team ?sl WHERE {{
      VALUES ?team {{ {vals} }}
      ?p p:P54 ?m . ?m ps:P54 ?team ; pqv:P580 [ wikibase:timeValue ?s0 ; wikibase:timePrecision ?sp ] .
      OPTIONAL {{ ?m pqv:P582 [ wikibase:timeValue ?e0 ; wikibase:timePrecision ?ep ] }}
      BIND(IF(?sp <= 9, xsd:dateTime(CONCAT(STR(YEAR(?s0)), "-07-01T00:00:00Z")), ?s0) AS ?s)
      BIND(IF(BOUND(?e0) && ?ep <= 9, xsd:dateTime(CONCAT(STR(YEAR(?e0)), "-06-30T00:00:00Z")), ?e0) AS ?e)
      FILTER(?s <= "{y + 1}-02-15T00:00:00Z"^^xsd:dateTime && ((BOUND(?e) && ?e >= "{y}-10-01T00:00:00Z"^^xsd:dateTime) || (!BOUND(?e) && ?s >= "{y - 4}-07-01T00:00:00Z"^^xsd:dateTime)))
      ?p wdt:P106 wd:Q937857 ; wdt:P21 wd:Q6581097 ; wdt:P18 ?img ; wikibase:sitelinks ?sl .
      ?a schema:about ?p ; schema:isPartOf <https://de.wikipedia.org/> ; schema:name ?title .
    }}''')


def main():
    today = datetime.date.today()
    now_y = today.year if today.month >= 7 else today.year - 1
    seasons = [now_y - i for i in range(20)]
    people = {}  # qid -> {name, cats, src, clubs}
    report = []
    for ln, lq in LEAGUES:
        for y in seasons:
            label = f'{str(y)[2:]}/{str(y + 1)[2:]}'
            try:
                names, rows = season_players(lq, y)
            except Exception as e:  # noqa: BLE001
                print(f'{ln} {label}: Fehler {e} – zweiter Versuch', flush=True)
                time.sleep(30)
                try:
                    names, rows = season_players(lq, y)
                except Exception as e2:  # noqa: BLE001
                    report.append(f'{ln} {label}: Fehler {e2}')
                    print(report[-1], flush=True)
                    continue
            by_team = {}
            for b in rows:
                t = b['team']['value']
                q = b['p']['value'].rsplit('/', 1)[-1]
                by_team.setdefault(t, {})
                if q not in by_team[t] or int(b['sl']['value']) > int(by_team[t][q]['sl']['value']):
                    by_team[t][q] = b
            n = 0
            for t, ps in by_team.items():
                for b in sorted(ps.values(), key=lambda b: -int(b['sl']['value']))[:PER_TEAM]:
                    q = b['p']['value'].rsplit('/', 1)[-1]
                    if not commons_url(b['img']['value']):
                        continue  # nur Spieler mit brauchbarem Foto
                    title = b['title']['value']
                    src = 'de:' + title
                    name = re.sub(r'\s*\([^)]*\)$', '', title).strip()
                    e = people.setdefault(q, {'name': name, 'cats': [], 'src': src, 'clubs': {}})
                    cat = f'Fußball-Saisons/{ln} {label}'
                    if cat not in e['cats']:
                        e['cats'].append(cat)
                        n += 1
                    club = names.get(t, '').replace(';', ',').replace('=', '-').replace('|', '/')
                    if club and f'{ln} {label}' not in e['clubs']:
                        e['clubs'][f'{ln} {label}'] = club
            report.append(f'{ln} {label}: {n}')
            print(report[-1], flush=True)
            time.sleep(2)
    lines = ['# Automatisch erzeugt von tools/saisons.py (Daten: Wikidata). Fotos sucht das Quiz beim Laden auf Wikipedia.',
             f'# Stand: {today.isoformat()} · pro Verein die {PER_TEAM} bekanntesten Spieler der Saison.',
             '# Nicht von Hand bearbeiten – Änderungen werden beim nächsten Lauf überschrieben.', '']
    for e in sorted(people.values(), key=lambda e: e['name'].lower()):
        clubs = '; '.join(f'{k}={v}' for k, v in e['clubs'].items())
        lines.append(f"{e['name']} | {', '.join(e['cats'])} | {e['src']} | {clubs}")
    with open('saisons.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print(f'{len(people)} Spieler geschrieben')


if __name__ == '__main__':
    main()
