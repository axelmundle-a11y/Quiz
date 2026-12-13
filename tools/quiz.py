"""Erzeugt quiz.txt: Multiple-Choice-Fragen aus Wikidata (für Quizduell und Jeopardy).

Jede Zeile: Kategorie | Frage | Richtig | Falsch 1 | Falsch 2 | Falsch 3 | Schwierigkeit 1–5 | Wikidata-ID
Schwierigkeit: nach Bekanntheit (Anzahl Wikipedia-Sprachversionen) innerhalb der Kategorie, 1 = leicht.
Läuft als GitHub Action (siehe .github/workflows/quiz.yml).
"""
import json
import random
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
random.seed(7)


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


def ok(s):
    return s and not s.startswith('http') and not re.fullmatch(r'Q\d+', s) and len(s) <= 50 and '|' not in s


def qid(u):
    return u.rsplit('/', 1)[-1]


def pairs(where, prop, minlinks, limit, ycond=''):
    """Objekte ?x mit genau einem Wert für prop. Liefert [(qid, label, wert-label, sitelinks)]."""
    q = f'''SELECT ?x ?xl ?y ?yl ?links WHERE {{
      {{ SELECT ?x ?links WHERE {{ hint:Query hint:optimizer "None" . {where} ?x wikibase:sitelinks ?links . FILTER(?links >= {minlinks}) }} ORDER BY DESC(?links) LIMIT {limit} }}
      ?x wdt:{prop} ?y . {ycond}
      ?x rdfs:label ?xl . FILTER(LANG(?xl) = "de")
      OPTIONAL {{ ?y rdfs:label ?yl0 . FILTER(LANG(?yl0) = "de") }} BIND(COALESCE(?yl0, STR(?y)) AS ?yl)
    }}'''
    vals, info = {}, {}
    for b in sparql(q):
        x = qid(b['x']['value'])
        vals.setdefault(x, set()).add(b['yl']['value'])
        info[x] = (b['xl']['value'], int(b['links']['value']))
    out = []
    for x, ys in vals.items():
        if len(ys) == 1:
            y = next(iter(ys))
            xl, links = info[x]
            if ok(xl) and ok(y) and xl != y:
                out.append((x, xl, y, links))
    return out


ROWS = []
CLASH = [{'Vereinigtes Königreich', 'England', 'Schottland', 'Wales', 'Nordirland', 'Königreich Großbritannien'},
         {'Deutschland', 'Bundesrepublik Deutschland', 'Westdeutschland', 'Deutsches Reich', 'Deutsche Demokratische Republik'},
         {'Russland', 'Sowjetunion', 'Russisches Kaiserreich'}, {'Tschechien', 'Tschechoslowakei'},
         {'Serbien', 'Jugoslawien'}, {'Niederlande', 'Königreich der Niederlande'}, {'Dänemark', 'Königreich Dänemark'},
         {'Vereinigte Staaten', 'Vereinigte Staaten von Amerika'}, {'China', 'Volksrepublik China', 'Republik China (Taiwan)', 'Taiwan'}]


def make(cat, items, frage, pool=None):
    if not items:
        return
    pool = sorted(set(pool or [i[2] for i in items]))
    if len(pool) < 4:
        return
    items = sorted(items, key=lambda i: -i[3])
    n = len(items)
    for k, (x, xl, y, links) in enumerate(items):
        clash = set().union(*[g for g in CLASH if y in g])
        wrong = random.sample([p for p in pool if p != y and p not in clash], 3)
        stufe = min(5, 1 + k * 5 // n)
        ROWS.append((cat, frage.format(xl), y, *wrong, stufe, x))
    print(f'  {cat}: {n}')


def run():
    land = 'VALUES ?t { wd:Q6256 wd:Q3624078 } ?x wdt:P31 ?t . FILTER NOT EXISTS { ?x wdt:P576 ?e }'
    print('Hauptstädte …')
    make('Geografie', pairs(land, 'P36', 0, 400), 'Welche Stadt ist die Hauptstadt des Landes {}?')
    print('Bundesländer …')
    make('Deutschland', pairs('?x wdt:P31 wd:Q1221156 .', 'P36', 0, 50), 'Was ist die Landeshauptstadt von {}?')
    print('Städte …')
    st = pairs('?x wdt:P31 wd:Q1549591 .', 'P17', 70, 400)
    make('Geografie', st, 'In welchem Land liegt die Stadt {}?')
    print('Deutsche Städte …')
    make('Deutschland', pairs('?x wdt:P17 wd:Q183 . ?x wdt:P31 wd:Q1549591 .', 'P131+', 0, 120, '?y wdt:P31 wd:Q1221156 .'),
         'In welchem Bundesland liegt {}?')
    print('Währungen …')
    make('Geografie', pairs(land, 'P38', 0, 400), 'Welche Währung hat das Land {}?')
    print('Berge …')
    make('Geografie', pairs('?x wdt:P31 wd:Q8502 .', 'P17', 40, 300), 'In welchem Land liegt der Berg {}?')
    print('Elemente …')
    el = pairs('?x wdt:P31 wd:Q11344 .', 'P246', 0, 120)
    make('Wissenschaft', [(x, s, name, links) for x, name, s, links in el], 'Welches chemische Element hat das Symbol „{}“?',
         pool=[name for _, name, _, _ in el])
    print('Filme …')
    make('Film & TV', pairs('?x wdt:P31 wd:Q11424 .', 'P57', 60, 500), 'Wer führte Regie bei „{}“?')
    print('Bücher …')
    make('Literatur', pairs('?x wdt:P31 wd:Q7725634 .', 'P50', 50, 400), 'Wer schrieb „{}“?')
    print('Gemälde …')
    make('Kunst', pairs('?x wdt:P31 wd:Q3305213 .', 'P170', 25, 300), 'Wer malte „{}“?')
    print('Bands …')
    make('Musik', pairs('?x wdt:P31 wd:Q215380 .', 'P495', 50, 400), 'Aus welchem Land kommt die Band {}?')
    print('Videospiele …')
    make('Videospiele', pairs('?x wdt:P31 wd:Q7889 .', 'P178', 40, 400), 'Welches Studio entwickelte das Spiel „{}“?')
    print('Unternehmen …')
    make('Wirtschaft', pairs('?x wdt:P31 wd:Q4830453 .', 'P17', 50, 400), 'Aus welchem Land stammt das Unternehmen {}?')


def main():
    run()
    seen, out = set(), []
    for r in ROWS:
        if r[1] in seen:
            continue
        seen.add(r[1])
        out.append(r)
    if len(out) < 300:
        print(f'Nur {len(out)} Fragen – Datei bleibt unverändert.', file=sys.stderr)
        sys.exit(1)
    with open('quiz.txt', 'w', encoding='utf-8') as f:
        f.write('# Automatisch erzeugt von tools/quiz.py (Daten: Wikidata, CC0).\n')
        f.write('# Kategorie | Frage | Richtig | Falsch | Falsch | Falsch | Schwierigkeit | Wikidata-ID\n')
        for r in out:
            f.write(' | '.join(str(v) for v in r) + '\n')
    print(len(out), 'Fragen geschrieben.')


if __name__ == '__main__':
    main()
