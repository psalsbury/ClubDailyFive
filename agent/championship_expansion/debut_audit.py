#!/usr/bin/env python3
"""Recheck debut date / age / year for every Player Wordle player. Read-only on the game DB.

Writes audit.json (one record per player). Order of trust for the debut:
  1. a dated debut in the player's Wikipedia article,
  2. first match with minutes in the Transfermarkt match data (seasons it covers fully),
  3. a month and year stated on Wikipedia,
  4. otherwise only the first season with real appearances is known.
"""
import collections, csv, datetime as dt, gzip, json, pathlib, re, sqlite3, sys, urllib.parse
sys.path.insert(0, '/opt/clubdailyfive/bin')
sys.path.insert(0, '/srv/clubdailyfive-source/agent/championship_expansion')
import collect_efl_players as r, debut_finder as df, fetch_wiki as fw, build as bd

BASE = pathlib.Path('/var/lib/clubdailyfive')
WORK = BASE/'debut-fix'
DB = 'file:' + str(BASE/'player-wordle/game.sqlite3') + '?mode=ro'
EXTRA = {'man-city': 'manchester-city', 'man-utd': 'manchester-united', 'newcastle': 'newcastle-united', 'tottenham': 'tottenham-hotspur',
         'leeds': 'leeds-united', 'coventry': 'coventry-city', 'hull': 'hull-city', 'ipswich': 'ipswich-town'}
TEAM = {'bournemouth': 'AFC Bournemouth', 'arsenal': 'Arsenal FC', 'brighton': 'Brighton & Hove Albion', 'wolverhampton-wanderers': 'Wolverhampton Wanderers'}
norm = bd.norm

def members(db):
    meta = {m['slug']: m for m in json.load(open(BASE/'efl-clubs.json'))}
    out = {}
    for cid, slug, name in db.execute('select id,slug,name from clubs'):
        m = dict(meta.get(slug) or meta.get(EXTRA.get(slug)) or {})
        m.setdefault('name', name); m.setdefault('team', TEAM.get(slug, name)); m['slug'] = slug
        out[cid] = m
    return out

def main():
    WORK.mkdir(exist_ok=True)
    db = sqlite3.connect(DB, uri=True); db.row_factory = sqlite3.Row
    clubs = members(db)
    players = [dict(p) for p in db.execute('select * from players')]
    research = {(c, n): (pid, reason) for c, n, pid, reason in db.execute('select club_id,player_name,profile_id,reason from efl_player_research')}

    profiles = {}; by_name = collections.defaultdict(list)
    with open(BASE/'player-sources/profiles.csv', encoding='utf-8-sig') as f:
        for p in csv.DictReader(f):
            profiles[p['player_id']] = p
            by_name[norm(re.sub(r' \(\d+\)$', '', p['player_name']))].append(p['player_id'])

    qids = {}
    for p in players:
        u = p['source_url'] or ''
        m = re.search(r'/spieler/(\d+)', u)
        p['tm'] = m[1] if m else (research.get((p['club_id'], p['name'])) or (None,))[0]
        q = re.search(r'wikidata\.org/wiki/(Q\d+)', u)
        if q and not p['tm']: qids.setdefault(q[1], []).append(p)
    keys = sorted(qids)
    for i in range(0, len(keys), 200):
        query = 'SELECT ?p ?tm WHERE { VALUES ?p { %s } ?p wdt:P2446 ?tm }' % ' '.join('wd:' + k for k in keys[i:i+200])
        data = json.loads(fw.get('https://query.wikidata.org/sparql?' + urllib.parse.urlencode({'query': query}), 'application/sparql-results+json'))
        for b in data['results']['bindings']:
            for p in qids[b['p']['value'].rsplit('/', 1)[1]]: p['tm'] = b['tm']['value']

    # Season data: which of our clubs each ID played for, so the rest can be matched by name.
    rows = collections.defaultdict(list)
    with open(BASE/'player-sources/performances.csv', encoding='utf-8-sig') as f:
        for x in csv.DictReader(f):
            try: n = int(float(x['nb_on_pitch'] or 0)); start = bd_season(x['season_name'])
            except ValueError: continue
            if n > 0: rows[x['player_id']].append((start, x['season_name'], norm(x['team_name']), x['team_id'], x['competition_name']))
    def club_norms(m):
        return {norm(v) for v in (m['name'], m['team'], m.get('alias', '')) if v}
    for p in players:
        cn = club_norms(clubs[p['club_id']])
        if p['tm'] in profiles: continue
        hits = [i for i in by_name.get(norm(p['name']), []) if any(t in cn for _, _, t, _, _ in rows.get(i, []))]
        p['tm'] = hits[0] if len(hits) == 1 else p['tm']

    ids = {p['tm'] for p in players if p['tm']}
    links_path = WORK/'links.json'
    links = json.load(open(links_path)) if links_path.exists() else {}
    old = BASE/'championship-expansion/wikidata_links.json'
    if old.exists():
        for k, v in json.load(open(old)).items(): links.setdefault(k, v)
    missing = ids - set(links)
    if missing:
        found = fw.sitelinks(missing)
        for k in missing: links[k] = found.get(k, {'items': [], 'titles': [], 'dobs': []})
        links_path.write_text(json.dumps(links))

    # Match data: first game with minutes for (club, player).
    first = {}; earliest = '9999'
    with gzip.open(BASE/'transfermarkt-data/appearances.csv.gz', 'rt', encoding='utf-8') as f:
        for x in csv.DictReader(f):
            earliest = min(earliest, x['date'])
            if x['player_id'] in ids and int(x['minutes_played'] or 0) > 0:
                k = (x['player_club_id'], x['player_id'])
                if k not in first or x['date'] < first[k][0]: first[k] = (x['date'], x['competition_id'])
    print('match data starts', earliest, flush=True)

    out = []; fetched = 0
    for n, p in enumerate(players, 1):
        if n % 250 == 0: print(f'{n}/{len(players)} ({fetched} articles)', flush=True)
        m = clubs[p['club_id']]; cn = club_norms(m)
        rec = {'id': p['id'], 'club': m['slug'], 'name': p['name'], 'tm': p['tm'], 'old_age': p['debut_age'], 'old_year': p['debut_year'],
               'old_prior': p['prior_clubs'], 'old_position': p['position'], 'source_url': p['source_url'],
               'reason': (research.get((p['club_id'], p['name'])) or (None, ''))[1]}
        out.append(rec)
        link = links.get(p['tm']) if p['tm'] else None
        title = link['titles'][0] if link and len(link['titles']) == 1 else None
        if not title:
            w = re.match(r'https://en\.wikipedia\.org/wiki/(.+)$', p['source_url'] or '')
            title = urllib.parse.unquote(w[1]).replace('_', ' ') if w else None
        raw = None
        if title:
            try: raw = fw.article(title); fetched += 1
            except Exception as e: rec['fetch_error'] = f'{type(e).__name__}: {e}'
        dob = None
        prof = profiles.get(p['tm'])
        if prof and prof['date_of_birth']: dob = prof['date_of_birth']
        bday = re.search(r'class="bday"[^>]*>(\d{4}-\d{2}-\d{2})<', raw or '')
        if bday:
            if dob and dob != bday[1]: rec['dob_conflict'] = [dob, bday[1]]
            dob = dob or bday[1]
        rec['dob'] = dob; rec['wiki'] = title
        mine = [x for x in rows.get(p['tm'], []) if x[2] in cn]
        S = min(x[0] for x in mine) if mine else None
        rec['first_season'] = S
        career = r.career(raw) if raw else []
        names = {norm(m['name']), norm(m['team'].removesuffix(' FC').removesuffix(' AFC'))} | cn
        match = [i for i, (_, t) in enumerate(career) if norm(t) in names]
        Y = career[match[0]][0] if match else None
        rec['career_year'] = Y
        if match: rec['wiki_prior'] = [t for y, t in career[:match[0]]]
        if raw: rec['wiki_position'] = bd.broad_position(bd.clean(bd.infobox(raw).get('Position(s)', bd.infobox(raw).get('Position', ''))))
        club_names = [v for v in (m['name'], m['team'], m.get('alias', '')) if v]
        # Season windows to try: the season data's first season, then (dated prose only) earlier ones back to the Wikipedia joining year.
        tries = ([S] if S else []) + [y for y in ([] if Y is None else range(Y, min(Y + 6, S or Y + 6)))]
        found = None; month = None
        for season in tries:
            window = (dt.date(season, 7, 1), dt.date(season + 1, 8, 31) if season == 2019 else dt.date(season + 1, 6, 30))
            comps = sorted({x[4] for x in mine if x[0] == season})
            if not raw: break
            date, precision, evidence = df.find_debut(raw, m, window, comps, df.club_games(club_names, window))
            # Outside the first season with appearances, only a debut with a full stated date is trusted.
            if date and season != S and not evidence.startswith('stated date'): continue
            if date and dob and not 15 <= bd.age_on(dt.date.fromisoformat(dob), date) <= 45: continue
            if date and precision == 'day':
                if found is None or date < found[0]: found = (date, evidence)
            elif date and month is None: month = (date.replace(day=15), evidence)
        team_ids = {x[3] for x in mine}
        match_hits = [first[(t, p['tm'])] for t in team_ids if (t, p['tm']) in first]
        game = min(match_hits) if match_hits else None
        # Match data only counts if it reaches back to the first season the player appeared.
        if game and S and not (S >= int(earliest[:4]) + 1 and dt.date(S, 6, 1) <= dt.date.fromisoformat(game[0]) <= dt.date(S + 1, 8, 31)): game = None
        # Minutes played on an earlier date beat a later date read from prose.
        if found and game and dt.date.fromisoformat(game[0]) < found[0]: found = None
        if found: rec.update(method='wiki', date=found[0].isoformat(), evidence=found[1])
        if game:
            rec['match_date'] = game[0]
            if not found: rec.update(method='match', date=game[0], evidence='Transfermarkt match data ' + game[1])
        if 'method' not in rec and month: rec.update(method='month', date=month[0].isoformat(), evidence=month[1])
        if 'method' not in rec: rec['method'] = 'season' if S else 'none'
        if 'date' in rec and dob:
            d, b = dt.date.fromisoformat(rec['date']), dt.date.fromisoformat(dob)
            rec['age'] = bd.age_on(b, d); rec['year'] = d.year
    (WORK/'audit.json').write_text(json.dumps(out, ensure_ascii=False))
    print('DONE', collections.Counter(x['method'] for x in out))

def bd_season(s):
    if '/' in s:
        y = int(s.split('/')[0]); return 2000 + y if y < 50 else 1900 + y
    return int(s)

if __name__ == '__main__': main()
