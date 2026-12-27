#!/usr/bin/env python3
"""Turn audit.json into a list of changes (changes.json). --apply writes them after a backup."""
import collections, csv, datetime as dt, json, pathlib, re, sqlite3, sys
sys.path.insert(0, '/opt/clubdailyfive/bin')
sys.path.insert(0, '/srv/clubdailyfive-source/agent/championship_expansion')
import collect_efl_players as r, build as bd

BASE = pathlib.Path('/var/lib/clubdailyfive'); WORK = BASE/'debut-fix'
DB = BASE/'player-wordle/game.sqlite3'
YOUTH = re.compile(r'\b(U\d{2}|Reserves?|Youth|Academy|II|B|Jong|Primavera|Juniors?|Yth\.?)\b', re.I)
norm = bd.norm

def season(s):
    if '/' in s:
        y = int(s.split('/')[0]); return 2000 + y if y < 50 else 1900 + y
    return int(s)

def plan():
    audit = json.load(open(WORK/'audit.json'))
    history = collections.defaultdict(list)
    with open(BASE/'player-sources/performances.csv', encoding='utf-8-sig') as f:
        for x in csv.DictReader(f):
            try: n = int(float(x['nb_on_pitch'] or 0)); s = season(x['season_name'])
            except ValueError: continue
            if n > 0 and not YOUTH.search(x['team_name']): history[x['player_id']].append((s, norm(x['team_name']), x['competition_name']))
    meta = {m['slug']: m for m in json.load(open(BASE/'efl-clubs.json'))}
    changes = []
    for a in audit:
        S = a.get('first_season'); dob = a.get('dob'); old_y = a['old_year']; new = None
        if not dob or a.get('dob_conflict'): continue
        born = dt.date.fromisoformat(dob)
        method = a['method']
        why_text = a.get('evidence', '')
        if method == 'wiki' and re.search(r'\b(full|starting|home|away)\b( \w+)? debut', why_text) and not re.search(r'first.team|senior|professional|competitive', why_text): method = 'season'
        in_pl = bool(S) and any(s == S and comp == 'Premier League' for s, _, comp in history.get(a['tm'], []))
        if method == 'match' and not (in_pl and a['date'] < f'{S+1}-{"09" if S == 2019 else "08"}-01'): method = 'season'
        if method == 'match':
            # The match files have no Championship or League Cup games: trust them for Premier League debuts only.
            if not a['evidence'].endswith('GB1'): method = 'season'
        if method == 'season' and in_pl and a.get('match_date') and a['match_date'] < f'{S+1}-{"09" if S == 2019 else "08"}-01':
            method = 'match'; a['date'] = a['match_date']; a['evidence'] = 'Transfermarkt match data'
        if method in ('wiki', 'match', 'month'):
            day = dt.date.fromisoformat(a['date']); new = (bd.age_on(born, day), day.year, method, a['date'], a['evidence'][-300:])
        elif S and 'exact debut' not in a['reason']:
            if old_y not in (S, S + 1):
                day = dt.date(S + 1, 2, 1) if a.get('career_year') == S + 1 else dt.date(S, 8, 15)
                new = (bd.age_on(born, day), day.year, 'first season played', None, f'first season with appearances {S}; was {old_y}')
            elif a['old_age'] not in (old_y - born.year, old_y - born.year - 1):
                day = dt.date(old_y, 8, 15)
                new = (bd.age_on(born, day), old_y, 'age from date of birth', None, f'born {dob}, debut year {old_y}')
        if not new or not 15 <= new[0] <= 45: continue
        age, year, how, date, why = new
        if age == a['old_age'] and year == old_y: continue
        prior = a['old_prior']
        if year != old_y and 'wiki_prior' in a:
            names = {a['club']} | {norm(v) for v in (meta.get(a['club'], {}).get(k) for k in ('name', 'team', 'alias')) if v}
            own = lambda t: any(t == norm(n) or t.startswith(norm(n)) or norm(n).startswith(t) for n in names)
            before = {norm(t) for t in a['wiki_prior'] if t and not YOUTH.search(t)}
            before |= {t for s, t, _ in history.get(a['tm'], []) if s < (year if not S else min(year, S))}
            prior = len({t for t in before if t and not own(t)})
        changes.append({'id': a['id'], 'club': a['club'], 'name': a['name'], 'how': how, 'date': date, 'why': why, 'source_url': a['source_url'], 'wiki': a.get('wiki'),
                        'old': [a['old_age'], old_y, a['old_prior']], 'new': [age, year, prior]})
    return changes

def apply(changes):
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    backup = f"{DB}.bak.pre-debut-fix-{dt.datetime.now():%Y%m%d-%H%M%S}"
    c = sqlite3.connect(str(DB), timeout=60); d = sqlite3.connect(backup); c.backup(d); d.close()
    print('backup:', backup)
    with c:
        for x in changes:
            c.execute('update players set debut_age=?,debut_year=?,prior_clubs=?,source_updated_at=? where id=? and debut_age=? and debut_year=?',
                      (*x['new'], now, x['id'], x['old'][0], x['old'][1]))
        # The player in the report: a defender stored as a midfielder.
        foy = c.execute("select id from players where name='Keith Foy'").fetchone()[0]
        c.execute("update players set position='Defender',position_rank=1 where id=?", (foy,))
        c.execute('insert or replace into position_overrides values(?,?,?,?,?,?)', (foy, 'Defender', 1, 'https://en.wikipedia.org/wiki/Keith_Foy', 'Reported by owner; played as a defender', now))
        c.execute('insert into agent_runs(ran_at,status,details) values(?,?,?)', (now, 'debut-fix', json.dumps({'changed': len(changes), 'backup': backup})))
    print('integrity', c.execute('pragma integrity_check').fetchone()[0])

if __name__ == '__main__':
    if '--apply' in sys.argv:
        changes = json.load(open(WORK/'changes.json')); apply(changes)
    else:
        changes = plan(); (WORK/'changes.json').write_text(json.dumps(changes, ensure_ascii=False, indent=1))
        print(len(changes), collections.Counter(x['how'] for x in changes))
        print('age changed', sum(x['old'][0] != x['new'][0] for x in changes), 'year changed', sum(x['old'][1] != x['new'][1] for x in changes), 'prior changed', sum(x['old'][2] != x['new'][2] for x in changes))
        print('year shift', collections.Counter(max(-4, min(4, x['new'][1] - x['old'][1])) for x in changes))
        big = [x for x in changes if abs(x['new'][1] - x['old'][1]) >= 2 or abs(x['new'][0] - x['old'][0]) >= 3]
        print('BIG', len(big))
        for x in big: print(f"{x['id']}|{x['club']}|{x['name']}|{x['old']}>{x['new']}|{x['how']}|{(x['why'] or '')[-170:]}")
