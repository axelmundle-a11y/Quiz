"""Gibt jeder Person der Bibliothek eine Bekanntheits-Punktzahl von 1 (kennt jeder) bis 10 (kaum jemand kennt sie).

Grundlage:
  * Aufrufe des deutschen Wikipedia-Artikels in den letzten 60 Tagen (wie bekannt ist die Person bei uns)
  * Anzahl der Wikipedia-Sprachversionen (wie bekannt ist die Person weltweit)
Die Personen werden danach sortiert und in zehn gleich große Stufen eingeteilt.
Ergebnis: bekanntheit.txt mit Zeilen „Name | Punktzahl“.
"""
import json
import math
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import date

UA = 'WerBinIchQuiz/1.0 (https://github.com/axelmundle-a11y/Quiz)'
# Stufen werden nach unten hin größer: nur die bekanntesten 3 % bekommen eine 1
STUFEN = [0.03, 0.08, 0.15, 0.24, 0.35, 0.48, 0.62, 0.76, 0.89, 1.01]
DATEIEN = ['bibliothek.txt', 'saisons.txt', 'personen.txt']


FEHLER = []
KORREKTUR = {}
ZAEHLER = {}


def get(url, params, tries=12):
    qs = urllib.parse.urlencode(params)
    for a in range(tries):
        try:
            time.sleep(0.25)
            req = urllib.request.Request(url + '?' + qs, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)
        except Exception as e:
            warte = int(getattr(e, 'headers', {}).get('Retry-After', 0) or 0) if hasattr(e, 'headers') and e.headers else 0
            warte = max(warte, 10 * (a + 1))
            print(f'  Wiederholung in {warte}s:', e, flush=True)
            time.sleep(warte)
    FEHLER.append(url)
    return {}


def norm(s):
    s = unicodedata.normalize('NFD', s.lower())
    return re.sub(r'[^a-z0-9]', '', ''.join(c for c in s if unicodedata.category(c) != 'Mn'))


def wiki(lang, titles, extra):
    """Fragt bis zu 50 Titel ab, folgt Weiterleitungen, liefert {angefragter Titel: Seite}."""
    url = f'https://{lang}.wikipedia.org/w/api.php'
    base = dict(action='query', format='json', redirects=1, titles='|'.join(titles), **extra)
    pages, fwd, cont = {}, {}, {}
    for _ in range(30):
        j = get(url, {**base, **cont})
        q = j.get('query', {})
        for n in q.get('normalized', []) + q.get('redirects', []):
            fwd[n['from']] = n['to']
        for p in q.get('pages', {}).values():
            alt = pages.setdefault(p['title'], {'views': {}, 'll': None, 'qid': None, 'missing': 'missing' in p})
            for d, v in (p.get('pageviews') or {}).items():
                if v:
                    alt['views'][d] = v
            if p.get('langlinks'):
                alt['ll'] = p['langlinks'][0].get('*')
            if p.get('pageprops', {}).get('wikibase_item'):
                alt['qid'] = p['pageprops']['wikibase_item']
        if 'continue' not in j:
            break
        cont = j['continue']
    out = {}
    for t in titles:
        tt = t
        for _ in range(3):
            tt = fwd.get(tt, tt)
        p = pages.get(tt)
        if p and not p['missing']:
            out[t] = (tt, p)
    return out


def monate():
    ende = date.today().replace(day=1)          # erster Tag des laufenden Monats (nicht mitgezählt)
    start = date(ende.year - 1, ende.month, 1)  # zwölf volle Monate davor
    letzter = date.fromordinal(ende.toordinal() - 1)
    return start.strftime('%Y%m%d00'), letzter.strftime('%Y%m%d00')


def jahres_median(lang, title, zeitraum):
    """Mittlerer Monatswert (Median) der Aufrufe durch Menschen in den letzten 12 Monaten – Ausreißer zählen nicht."""
    url = (f'https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/{lang}.wikipedia/user/'
           + urllib.parse.quote(title.replace(' ', '_'), safe='') + f'/monthly/{zeitraum[0]}/{zeitraum[1]}')
    for a in range(10):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                werte = sorted(x.get('views', 0) for x in json.load(r).get('items', []))
            werte = [0] * (12 - len(werte)) + werte if len(werte) < 12 else werte
            return werte[len(werte) // 2]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 0
            ZAEHLER[e.code] = ZAEHLER.get(e.code, 0) + 1
            time.sleep(5 * (a + 1))
        except Exception:
            time.sleep(5 * (a + 1))
    FEHLER.append(url)
    return 0


def main():
    personen = {}  # Schlüssel -> {name, refs}
    for f in DATEIEN:
        try:
            lines = open(f, encoding='utf-8').read().splitlines()
        except FileNotFoundError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            teile = [x.strip() for x in line.split('|')]
            name = teile[0]
            k = norm(name)
            if not k:
                continue
            p = personen.setdefault(k, {'name': name, 'refs': []})
            ref = teile[2] if len(teile) > 2 else ''
            for r in ref.split(';'):
                r = r.strip()
                m = re.match(r'^(de|en):(.+)$', r, re.I)
                if m:
                    p['refs'].append((m.group(1).lower(), m.group(2).strip()))
            if not p['refs']:
                p.setdefault('fallback', True)
    for p in personen.values():
        if not p['refs']:
            p['refs'] = [('de', p['name'])]
    print(len(personen), 'Personen', flush=True)

    # 1) englische Titel auf den deutschen Artikel umlenken
    en = sorted({t for p in personen.values() for l, t in p['refs'] if l == 'en'})
    en_info = {}
    for i in range(0, len(en), 50):
        en_info.update(wiki('en', en[i:i + 50], dict(prop='langlinks|pageprops|pageviews', lllang='de', lllimit=500, ppprop='wikibase_item', pvipdays=60)))
        if i % 1000 == 0:
            print('  en', i, '/', len(en), flush=True)
    de_titles = set()
    for p in personen.values():
        p['de'] = None
        for l, t in p['refs']:
            if l == 'de':
                p['de'] = t
                break
            if l == 'en' and t in en_info:
                tt, info = en_info[t]
                p['qid'] = info['qid']
                p['en_views'] = sum(info['views'].values())
                if info['ll']:
                    p['de'] = info['ll']
                    break
        if p['de']:
            de_titles.add(p['de'])

    # 2) Aufrufe der deutschen Artikel
    de = sorted(de_titles)
    de_info = {}
    for i in range(0, len(de), 50):
        de_info.update(wiki('de', de[i:i + 50], dict(prop='pageviews|pageprops', ppprop='wikibase_item', pvipdays=60)))
        if i % 2000 == 0:
            print('  de', i, '/', len(de), flush=True)
    zeitraum = monate()
    aufgaben = set()
    for p in personen.values():
        if p['de'] in de_info:
            tt, info = de_info[p['de']]
            p['de_tt'] = tt
            p['qid'] = p.get('qid') or info['qid']
            aufgaben.add(('de', tt))
        elif p.get('en_views') is not None:
            for l, t in p['refs']:
                if l == 'en' and t in en_info:
                    p['en_tt'] = en_info[t][0]
                    aufgaben.add(('en', p['en_tt']))
                    break
    aufgaben = sorted(aufgaben)
    print('  Jahresaufrufe für', len(aufgaben), 'Artikel', zeitraum, flush=True)
    jahr = {}

    def hole(x):
        return x, jahres_median(x[0], x[1], zeitraum)
    with ThreadPoolExecutor(20) as ex:
        for k, (x, v) in enumerate(ex.map(hole, aufgaben)):
            jahr[x] = v
            if k % 2000 == 0:
                print('   ', k, '/', len(aufgaben), 'Fehlercodes:', ZAEHLER, flush=True)
    for p in personen.values():
        p['views'] = 0
        if p.get('de_tt'):
            p['views'] = jahr.get(('de', p['de_tt']), 0)
        elif p.get('en_tt'):
            p['views'] = jahr.get(('en', p['en_tt']), 0) / 10  # nur englischer Artikel: bei uns deutlich weniger bekannt

    # 3) Anzahl Sprachversionen
    qids = sorted({p['qid'] for p in personen.values() if p.get('qid')})
    sl, info_wd = {}, {}
    for i in range(0, len(qids), 50):
        j = get('https://www.wikidata.org/w/api.php', dict(action='wbgetentities', format='json', props='sitelinks|claims', ids='|'.join(qids[i:i + 50])))
        for q, ent in (j.get('entities') or {}).items():
            sl[q] = sum(1 for s in (ent.get('sitelinks') or {}) if s.endswith('wiki') and s not in ('commonswiki', 'specieswiki', 'metawiki'))
            cl = ent.get('claims') or {}
            land = {((c.get('mainsnak') or {}).get('datavalue') or {}).get('value', {}).get('id') for c in cl.get('P27', [])}
            tod = None
            for c in cl.get('P570', []):
                v = ((c.get('mainsnak') or {}).get('datavalue') or {}).get('value') or {}
                m = re.match(r'^[+-](\d{4})', v.get('time', ''))
                if m:
                    tod = int(m.group(1))
            info_wd[q] = (land, tod)
        if i % 2000 == 0:
            print('  wikidata', i, '/', len(qids), flush=True)

    if FEHLER:
        print(len(FEHLER), 'Abfragen endgültig fehlgeschlagen – Ergebnis wird nicht gespeichert', flush=True)
        return 1
    KORREKTUR.clear()
    try:
        for line in open('korrektur.txt', encoding='utf-8'):
            if '|' in line and not line.startswith('#'):
                nm, s = line.rsplit('|', 1)
                KORREKTUR[norm(nm)] = max(1, min(10, int(s.strip())))
    except FileNotFoundError:
        pass
    print(len(KORREKTUR), 'Korrekturen von Hand', flush=True)
    liste = list(personen.values())
    n = len(liste)

    def rang(werte):
        order = sorted(range(n), key=lambda i: werte[i])
        r = [0.0] * n
        for pos, i in enumerate(order):
            r[i] = pos / max(1, n - 1)
        return r

    # Deutsche Wikipedia wird auch in Österreich und der Schweiz gelesen und viel für Geschichte genutzt:
    # Österreicher/Schweizer ohne deutsche Staatsbürgerschaft und lange Verstorbene zählen hier weniger.
    for p in liste:
        land, tod = info_wd.get(p.get('qid'), (set(), None))
        f = 1.0
        if land & {'Q40', 'Q39', 'Q347'} and 'Q183' not in land:
            f *= 0.25
        if tod and tod < 1980:
            f *= 0.4
        elif tod and tod < 2000:
            f *= 0.7
        p['views'] *= f
    rv = rang([math.log1p(p['views']) for p in liste])
    rs = rang([sl.get(p.get('qid'), 0) for p in liste])
    ruhm = [0.85 * rv[i] + 0.15 * rs[i] for i in range(n)]
    order = sorted(range(n), key=lambda i: -ruhm[i])
    with open('bekanntheit.txt', 'w', encoding='utf-8') as f:
        f.write('# Bekanntheit: 1 = kennt jeder, 10 = kaum bekannt. Automatisch erzeugt von tools/bekanntheit.py\n')
        for pos, i in enumerate(order):
            anteil = pos / n
            punkte = next(s for s, g in enumerate(STUFEN, 1) if anteil < g)
            punkte = KORREKTUR.get(norm(liste[i]['name']), punkte)
            f.write(f"{liste[i]['name']} | {punkte}\n")
    print('fertig:', n, 'Personen bewertet', flush=True)
    stufe = {liste[i]['name']: KORREKTUR.get(norm(liste[i]['name']), next(s for s, g in enumerate(STUFEN, 1) if pos / n < g)) for pos, i in enumerate(order)}
    for nm in ['Angela Merkel', 'Alexander Van der Bellen', 'Christian Stocker', 'Bruno Kreisky', 'Baldur von Schirach', 'Olaf Scholz', 'Thomas Müller', 'Helene Fischer', 'Erich Honecker']:
        print('  Beispiel:', nm, stufe.get(nm), flush=True)
    for pos in range(0, n, max(1, n // 20)):
        i = order[pos]
        print(f"  Platz {pos}: {liste[i]['name']} ({int(liste[i]['views'])} Aufrufe, {sl.get(liste[i].get('qid'), 0)} Sprachen)")


if __name__ == '__main__':
    sys.exit(main())
