#!/usr/bin/env python3
"""Livelier questions for Championship clubs and recently promoted Premier League clubs (EXTRA): top scorers, transfers, managers, cup exits, league finishes,
promotions, big results, awards and players who played for two clubs.

Each season fact must agree in two places: the club's Wikipedia season article and a structured dataset
(Football-Data results, Transfermarkt player/transfer/cup data or the managers list). Anything that disagrees,
is missing or is ambiguous is dropped. Additive: existing questions are never changed or removed.

  build_championship_bank.py                      dry run, prints counts
  build_championship_bank.py --show stoke-city    print one club's questions
  build_championship_bank.py --install            insert new questions (run as www-data)
"""
import argparse, collections, csv, datetime as dt, gzip, hashlib, io, json, os, pathlib, random, re, sqlite3, time
import unicodedata, urllib.parse, urllib.request
from efl_catalog import identities
from generate_questions import pdate, scode, season_start
from question_quality import clean_option, clean_text, lint_question, team as feed_team
from source_utils import fetch

BASE = pathlib.Path('/var/lib/clubdailyfive')
CACHE = pathlib.Path(os.getenv('CHAMP_CACHE', str(BASE / 'efl-cache')))
TM = BASE / 'transfermarkt-data'
SOURCES = BASE / 'player-sources'
FIRST = 2011  # Pete's rule: the last 15 years
DIVISIONS = ('E0', 'E1', 'E2', 'E3', 'EC')
LEAGUE_IDS = {'GB1', 'GB2', 'GB3', 'GB4', 'CNAT'}
DIV_ID = {'E0': 'GB1', 'E1': 'GB2', 'E2': 'GB3', 'E3': 'GB4', 'EC': 'CNAT'}
YOUTH = re.compile(r'\b(U\d\d|Under|Res\.?|Reserves|Youth|B|II|Yth\.?|Acad\w*)\b|without club|retired|unknown|career break|ban\b|disqual', re.I)
CARETAKER = re.compile(r'caretaker|interim|acting|temporary', re.I)


TM_SHORT = {'Man Utd': 'Manchester United', 'Man City': 'Manchester City', 'Nottm Forest': 'Nottingham Forest', 'Dag & Red': 'Dagenham & Redbridge', 'Boston Utd': 'Boston United', 'Sutton Utd': 'Sutton United',
            'Fleetwood': 'Fleetwood Town', 'Peterborough': 'Peterborough United', 'FC Copenhagen': 'Copenhagen', 'FC Twente': 'Twente', 'TSG Hoffenheim': 'Hoffenheim', 'Udinese Calcio': 'Udinese', 'US Palermo': 'Palermo',
            'Slavia Praha': 'Slavia Prague', 'Paris SG': 'Paris Saint-Germain', 'Inter': 'Inter Milan', 'Inverness CT': 'Inverness Caledonian Thistle', 'Stade Rennais': 'Rennes', 'Stade Reims': 'Reims', 'Stade Brestois': 'Brest',
            'Bröndby IF': 'Brøndby', 'RSC Anderlecht': 'Anderlecht', 'KAA Gent': 'Gent', 'Atlético': 'Atlético Madrid', 'Sporting': 'Sporting Lisbon', 'Frankfurt': 'Eintracht Frankfurt', 'Dortmund': 'Borussia Dortmund', 'Leipzig': 'RB Leipzig',
            'AJ Auxerre': 'Auxerre', 'FC Empoli': 'Empoli', 'FC Schalke 04': 'Schalke', 'RCD Mallorca': 'Mallorca', 'Granada CF': 'Granada', 'CD Leganés': 'Leganés', 'Elche CF': 'Elche', 'Málaga CF': 'Málaga', 'Cádiz CF': 'Cádiz',
            'UD Almería': 'Almería', 'UD Las Palmas': 'Las Palmas', 'SM Caen': 'Caen', 'SD Eibar': 'Eibar', 'SD Huesca': 'Huesca', 'Angers SCO': 'Angers', 'Amiens SC': 'Amiens', 'FC Lorient': 'Lorient', 'FC Metz': 'Metz', 'FC Nantes': 'Nantes',
            'Loko Plovdiv': 'Lokomotiv Plovdiv', 'New York': 'New York City', 'Miami': 'Inter Miami', 'Salzburg': 'Red Bull Salzburg', 'Red Star': 'Red Star Belgrade', 'Western Sydney': 'Western Sydney Wanderers', 'Salt Lake': 'Real Salt Lake',
            'Sheff Utd': 'Sheffield United', 'Sheff Wed': 'Sheffield Wednesday', 'Charlton': 'Charlton Athletic', 'Preston': 'Preston North End', 'Rotherham': 'Rotherham United',
            'Mönchengladbach': 'Borussia Mönchengladbach', "Nott'm Forest": 'Nottingham Forest', 'G. Bordeaux': 'Bordeaux', 'Dep. La Coruña': 'Deportivo La Coruña', 'Olympique Lyon': 'Lyon', "B. Leverkusen": 'Bayer Leverkusen', 'Leverkusen': 'Bayer Leverkusen'}


def team(name):
    name = feed_team(TM_SHORT.get(name.strip(), name.strip()))
    return re.sub(r' (?:A?FC)$', '', name) if len(name.split()) > 1 else name


AWKWARD = {'DL Pro', 'DL Yifang', 'BJ Guoan', 'SH SIPG', 'CyD Leonesa', 'RM Castilla', 'Betis Deportivo', 'Paris', 'New York City', 'San Roque Cadiz', 'Zenit S-Pb', 'Odd', 'Atlas', 'Leones', 'Pereira', 'Libertad', 'Fehérvár', 'Racing Club'}


def awkward(name): return name in AWKWARD or bool(re.search(r"\.|'s |^[A-Z]{2,4}$|II$", name))


def own(name): return name + ("'" if name.endswith('s') else "'s")


def the(league): return league if league in ('League One', 'League Two') else f'the {league}'


def division(div, year):
    if div == 'EC': return 'National League' if year >= 2015 else 'Conference Premier'
    return {'E0': 'Premier League', 'E1': 'Championship', 'E2': 'League One', 'E3': 'League Two'}[div]


def season(y): return f'{y}-{str(y + 1)[-2:]}'


def ordinal(n): return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def plain(s):
    s = unicodedata.normalize('NFKD', s.replace('ø', 'o').replace('Ø', 'O').replace('ł', 'l').replace('đ', 'd').replace('ı', 'i'))
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(c for c in s if not unicodedata.combining(c)).lower().replace("'", '').replace('’', '')).strip()


def same_person(a, b):
    a, b = plain(a).split(), plain(b).split()
    if not a or not b: return False
    return a == b or (a[-1] == b[-1] and (a[0][0] == b[0][0]))


CLUB_NOISE = {'fc', 'afc', 'cf', 'sc', 'ac', 'as', 'the', 'club', 'football', 'city', 'town', 'united', 'rovers', 'wanderers', 'county', 'athletic', 'albion', 'hotspur', 'and', 'de'}


def club_core(name):
    words = plain(name).split()
    core = [w for w in words if w not in CLUB_NOISE and not w.isdigit()]
    return core or words


def same_club(a, b):
    """Every distinctive word shared; Sheffield/Manchester/Bristol clubs must match in full."""
    fa, fb = set(plain(team(a)).split()) - {'fc', 'afc'}, set(plain(team(b)).split()) - {'fc', 'afc'}
    if fa & {'sheffield', 'manchester', 'bristol', 'dundee'}: return fa == fb
    return set(club_core(team(a))) == set(club_core(team(b)))


def person(name): return re.sub(r' \(\d+\)$| (?:OBE|MBE|CBE)$', '', name or '').strip()


# ------------------------------------------------------------------ Wikipedia (wikitext, 40 pages per request)
def wiki_pages(titles):
    folder = CACHE / 'wikitext'; folder.mkdir(parents=True, exist_ok=True)
    path = lambda t: folder / (hashlib.sha256(t.encode()).hexdigest() + '.txt')
    want = [t for t in dict.fromkeys(titles) if not path(t).exists()]
    for i in range(0, len(want), 40):
        chunk = want[i:i + 40]; todo = dict(cont=None)
        found = {}; extra = {}
        while True:
            q = {'action': 'query', 'prop': 'revisions', 'rvprop': 'content', 'rvslots': 'main', 'redirects': '1', 'format': 'json',
                 'formatversion': '2', 'maxlag': '5', 'titles': '|'.join(chunk), **extra}
            req = urllib.request.Request('https://en.wikipedia.org/w/api.php', urllib.parse.urlencode(q).encode(),
                                         {'User-Agent': 'Mozilla/5.0 (compatible; ClubDailyFive/3.0; admin@clubdailyfive.com)'})
            d = json.load(urllib.request.urlopen(req, timeout=60)); r = d.get('query', {})
            moves = {m['from']: m['to'] for k in ('normalized', 'redirects') for m in r.get(k, [])}
            for p in r.get('pages', []):
                if 'revisions' in p: found[p['title']] = p['revisions'][0]['slots']['main']['content']
            if 'continue' not in d: break
            extra = d['continue']; time.sleep(0.3)
        for t in chunk:
            end = t
            for _ in range(4): end = moves.get(end, end)
            path(t).write_text(found.get(end, ''))
        time.sleep(0.5)
    return {t: path(t).read_text() for t in titles}


def strip_refs(w):
    w = re.sub(r'<!--.*?-->', '', w, flags=re.S)
    w = re.sub(r'<ref[^>/]*/>', '', w)
    return re.sub(r'<ref\b[^>]*>.*?</ref>', '', w, flags=re.S)


def link_text(s):
    s = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', s)
    s = re.sub(r'\{\{(?:nowrap|small|nobold)\|([^{}]*)\}\}', r'\1', s, flags=re.I)
    return re.sub(r"'{2,}|<[^>]+>", ' ', s)


def infobox(w):
    m = re.search(r'\{\{\s*Infobox football club season(.*?)\n\}\}', w, re.S | re.I)
    if not m: return {}
    out = {}
    for f in re.finditer(r'(?:^|\n)\s*\|\s*([a-z_0-9 ]+?)\s*=(.*?)(?=\n\s*\|\s*[a-z_0-9 ]+?\s*=|\Z)', m[1], re.S | re.I): out[f[1].strip().lower()] = f[2].strip()
    return out


def rows_of(w):
    """(headings above, row wikitext) for every table row, list item or template row in the article."""
    heads = {}
    for block in re.split(r'\n(?==+[^=\n]+=+\s*(?:\n|$))', '\n' + w):
        h = re.match(r'\s*(=+)\s*([^=\n]+?)\s*=+', block)
        if h:
            level = len(h[1]); heads = {k: v for k, v in heads.items() if k < level}; heads[level] = h[2]
        title = ' / '.join(heads[k] for k in sorted(heads))
        for row in re.split(r'\n\s*\|-|\n\*', block): yield title, row


# ------------------------------------------------------------------ datasets
def gz(name): return csv.DictReader(gzip.open(TM / f'{name}.csv.gz', 'rt', encoding='utf-8'))


def load_matches(year):
    """{(division, year): rows} and the final league position of every team."""
    tables, games = {}, {}
    for y in range(2005, year):
        for div in DIVISIONS:
            url = f'https://www.football-data.co.uk/mmz4281/{scode(y)}/{div}.csv'
            try: raw = fetch(url, CACHE / 'matches', days=365)
            except Exception as e: print('SOURCE UNAVAILABLE', div, y, type(e).__name__); continue
            rows = [r for r in csv.DictReader(io.StringIO(raw)) if all((r.get(k) or '').strip() for k in ('Date', 'HomeTeam', 'AwayTeam', 'FTHG', 'FTAG'))]
            t = collections.defaultdict(lambda: [0, 0, 0, 0])
            for r in rows:
                h, a = int(float(r['FTHG'])), int(float(r['FTAG']))
                for name, f, g in ((r['HomeTeam'], h, a), (r['AwayTeam'], a, h)):
                    s = t[name.strip()]; s[0] += 3 * (f > g) + (f == g); s[1] += f - g; s[2] += f; s[3] += 1
            order = sorted(t, key=lambda n: t[n][:3], reverse=True)
            tables[(div, y)] = {n: (i + 1, t[n][3]) for i, n in enumerate(order)}; games[(div, y)] = (url, rows)
    return tables, games


def load_performances(teams):
    """Senior appearances and goals per player for every club, plus season scoring for our clubs."""
    apps = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0, 0])); scoring = collections.defaultdict(collections.Counter); ever = collections.defaultdict(set)
    with open(SOURCES / 'performances.csv', newline='', encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            ever[r['player_id']].add(r['team_name'])
            if r['competition_id'] not in LEAGUE_IDS: continue
            m = re.fullmatch(r'(\d\d)/(\d\d)', r['season_name'])
            if not m: continue
            y = 2000 + int(m[1]) if int(m[1]) < 50 else 1900 + int(m[1]); n = int(float(r['nb_on_pitch'] or 0)); g = int(float(r['goals'] or 0))
            a = apps[r['player_id']][r['team_name']]
            if n: a[0] += n; a[1] = max(a[1], y); a[2] = min(a[2] or 9999, y)
            if r['team_name'] in teams: scoring[(r['team_name'], y, r['competition_id'])][r['player_id']] += g
    with open(SOURCES / 'profiles.csv', newline='', encoding='utf-8-sig') as f: profiles = {r['player_id']: r for r in csv.DictReader(f)}
    return apps, scoring, ever, profiles


def load_managers():
    out = collections.defaultdict(list)
    with open(TM / 'managers.csv', encoding='cp1252', errors='replace') as f:
        for r in csv.DictReader(f):
            try: a = dt.datetime.strptime(r['Start'], '%d/%m/%Y').date()
            except ValueError: continue
            try: b = dt.datetime.strptime(r['End'], '%d/%m/%Y').date()
            except ValueError: b = None
            out[plain(r['Club'])].append((person(r['Name'].strip()), r['Role'].strip(), a, b))
    return out


FAMOUS = {**{i['team']: i['name'] for i in identities().values()}, **{t: team(t) for t in ('Arsenal FC', 'Aston Villa', 'Chelsea FC', 'Everton FC', 'Fulham FC', 'Leeds United', 'Leicester City',
    'Liverpool FC', 'Manchester City', 'Manchester United', 'Newcastle United', 'Nottingham Forest', 'Sunderland AFC', 'Tottenham Hotspur', 'Crystal Palace', 'Brentford FC', 'Hull City', 'Huddersfield Town',
    'Ipswich Town', 'Reading FC', 'Sheffield Wednesday', 'Barnsley FC', 'Blackpool FC', 'Wigan Athletic', 'Rotherham United', 'Peterborough United', 'Coventry City', 'Luton Town', 'Plymouth Argyle',
    'Oxford United', 'AFC Bournemouth', 'Brighton & Hove Albion')}}


# Premier League clubs that came up recently and have small banks of their own.
EXTRA = [dict(zip(('alias', 'name', 'slug', 'team', 'wiki'), r)) for r in (
    ('Coventry', 'Coventry City', 'coventry-city', 'Coventry City', 'Coventry City F.C.'),
    ('Hull', 'Hull City', 'hull-city', 'Hull City', 'Hull City A.F.C.'),
    ('Ipswich', 'Ipswich Town', 'ipswich-town', 'Ipswich Town', 'Ipswich Town F.C.'),
    ('Sunderland', 'Sunderland', 'sunderland', 'Sunderland AFC', 'Sunderland A.F.C.'))]


class Bank:
    def __init__(self, member, cid): self.m, self.cid, self.rows = member, cid, []

    def add(self, family, suffix, text, answer, wrong, explanation, source, label, date=None):
        key = f"v4bank|efl|{family}|{self.m['slug']}|{suffix}"; answer = clean_option(str(answer))
        pool = [w for w in dict.fromkeys(clean_option(str(w)) for w in wrong) if plain(w) != plain(answer)]
        if family == 'transfers': pool = [w for i, w in enumerate(pool) if not any(same_club(w, v) for v in pool[:i])]
        pool = pool[:3]
        if len(pool) < 3 or (len(answer) > 3 and plain(answer) in plain(text)): return
        opts = [answer, *pool]; random.Random(key).shuffle(opts); text = clean_text(text, self.m['name'])
        row = {'club_id': self.cid, 'question_text': text, 'options_json': json.dumps(opts, ensure_ascii=False), 'correct_index': opts.index(answer),
               'explanation': clean_text(explanation, self.m['name']), 'source_url': source, 'source_label': label, 'semantic_key': key,
               'content_hash': hashlib.sha256((text + '|' + key).encode()).hexdigest(), 'fact_date': date}
        problems = lint_question(row)
        if problems: REJECT[problems[0]] += 1; return
        self.rows.append(row)


REJECT = collections.Counter()


def shuffled(items, seed):
    items = sorted(set(items)); random.Random(seed).shuffle(items); return items


def build(year, only=None):
    members = [*identities().values(), *EXTRA]
    con = sqlite3.connect(f"file:{os.getenv('QUIZ_DB', str(BASE / 'clubquiz.sqlite'))}?mode=ro", uri=True)
    ids = dict(con.execute("select slug,id from clubs where active=1")); con.close()
    members = [m for m in members if m['slug'] in ids and (not only or m['slug'] in only.split(','))]
    seasons = range(FIRST, year)
    title = lambda m, y: f"{y}–{str(y + 1)[-2:]} {m['wiki']} season"
    pages = wiki_pages([title(m, y) for m in members for y in seasons])
    tables, games = load_matches(year)
    apps, scoring, ever, profiles = load_performances({m['team'] for m in members})
    managers = load_managers()
    name_of = lambda pid: person(profiles.get(pid, {}).get('player_name', ''))

    cups = collections.defaultdict(list); cup_teams = collections.defaultdict(set); english = set()
    for r in gz('games'):
        if r['competition_id'] not in ('FAC', 'CGB') or int(r['season']) < FIRST: continue
        for me, other in (('home', 'away'), ('away', 'home')):
            cups[(r[f'{me}_club_name'], r['competition_id'], int(r['season']))].append((r['date'], int(r[f'{me}_club_goals']), int(r[f'{other}_club_goals']), r[f'{other}_club_name'], r['round'], r['url']))
            cup_teams[(r['competition_id'], int(r['season']), r['round'])].add(r[f'{me}_club_name']); english.add(plain(team(r[f'{me}_club_name'])))
    club_ids = {}
    for r in gz('games'):
        for s in ('home', 'away'): club_ids.setdefault(r[f'{s}_club_id'], r[f'{s}_club_name'])
    transfers = collections.defaultdict(list)
    for r in gz('transfers'):
        m = re.fullmatch(r'(\d\d)/\d\d', r['transfer_season'])
        if not m or int(m[1]) > 50 or not FIRST <= 2000 + int(m[1]) < year: continue
        transfers[r['to_club_name']].append(('in', 2000 + int(m[1]), r)); transfers[r['from_club_name']].append(('out', 2000 + int(m[1]), r))
    tm_names = collections.defaultdict(set)
    for n in transfers: tm_names[plain(team(n))].add(n)

    big = {r['club_id'] for r in gz('clubs')}  # clubs from the main leagues: believable wrong answers for a big-name move
    hats = collections.defaultdict(list);
    for r in gz('appearances'):
        if int(r['goals'] or 0) >= 3 and r['competition_id'] in ('GB1', 'FAC', 'CGB'): hats[r['game_id']].append(r)
    hat_games = {r['game_id']: r for r in gz('games') if r['game_id'] in hats}

    # Articles of everyone who might appear in a "played for both" question.
    people = {}
    for m in members:
        for p, t in apps.items():
            if t.get(m['team'], [0])[0] >= 30 and t[m['team']][1] >= FIRST and name_of(p): people.setdefault(p, []).append(m['name'])
    boxes = {}
    for form in ('{n}', '{n} (footballer)', '{n} (footballer, born {y})', '{n} (English footballer)'):
        todo = {p: form.format(n=name_of(p), y=(profiles[p].get('date_of_birth') or '')[:4]) for p in people if p not in boxes}
        found = wiki_pages(list(todo.values()))
        for p, t in todo.items():
            i = re.search(r'\{\{\s*Infobox football biography(.*?)(?=\n\}\}|\n\'\'\')', strip_refs(found[t]), re.S | re.I)
            if i and any(f' {plain(c)} ' in f' {plain(i[1])} ' for c in people[p]): boxes[p] = f' {plain(i[1])} '
    print('player articles', len(boxes), 'of', len(people))
    bio = lambda p, club: (f' {plain(club)} ' in boxes[p]) if p in boxes else None  # None = no article to check against

    banks = []
    for m in members:
        slug, name, fd = m['slug'], m['name'], m['alias']; b = Bank(m, ids[slug]); banks.append(b)
        url = lambda y: 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(title(m, y).replace(' ', '_'))
        text = {y: strip_refs(pages[title(m, y)]) for y in seasons}; box = {y: infobox(text[y]) for y in seasons}
        where = {}
        for (div, y), t in tables.items():
            if fd in t: where[y] = (div, *t[fd])
        roster = [p for p, t in apps.items() if t.get(m['team'], [0])[0] >= 30 and t[m['team']][1] >= FIRST]
        spells = [s for s in managers.get(plain(name), []) if s[1].lower() == 'manager']

        for y in seasons:
            info = box[y]
            if y not in where: continue
            div, pos, played = where[y]; league = division(div, y); complete = played == (38 if div == 'E0' else 46) or div == 'EC' and played in (42, 46)
            # League finish: the table worked out from results must match the article.
            res = link_text(info.get('league_result', '')); got = re.search(r'\b(\d{1,2})(?:st|nd|rd|th)\b', res)
            if not got and re.search(r'champions|winners', res, re.I): got = [0, '1']
            if complete and got and int(got[1]) == pos:
                size = len(tables[(div, y)]); near = [p for p in range(1, size + 1) if 2 <= abs(p - pos) <= 8]
                rnd = random.Random(f'{slug}|{y}|finish'); rnd.shuffle(near); picks = []
                for p in near:
                    if all(abs(p - q) >= 2 for q in picks): picks.append(p)
                b.add('league_finish', f'{season(y)}|position', f'Where did {name} finish in {the(league)} in the {season(y)} season?', ordinal(pos), [ordinal(p) for p in picks[:3]],
                      f'{name} finished {ordinal(pos)} in {the(league)} in the {season(y)} season.', url(y), 'Wikipedia, checked against Football-Data.co.uk results')
            # Top league scorer: article and player data must name the same player (and the same total).
            scorers = scoring.get((m['team'], y, DIV_ID[div]), collections.Counter()).most_common()
            named = link_text(info.get('league_top_scorer', '')); people = [n for n in re.split(r'<br ?/?>|\n|,| and |&|\(.*?\)|\d+ goals?', named) if len(plain(n)) > 3 and not re.search(r'\d', n) and not re.fullmatch(r'(each|goals?|league|all)', plain(n))]
            total = re.search(r'\b(\d{1,2})\b', named)
            if len(scorers) >= 4 and scorers[0][1] > scorers[1][1] and scorers[0][1] >= 5 and len(people) == 1 and total and int(total[1]) == scorers[0][1]:
                top = name_of(scorers[0][0]); others = [name_of(p) for p, g in scorers[1:7] if g and name_of(p)]
                if top and same_person(people[0], top):
                    b.add('player_scoring', f'{season(y)}|top-league', f'Who was {own(name)} top league goalscorer in the {season(y)} season?', top, others,
                          f'{top} was {own(name)} top league goalscorer in the {season(y)} season with {scorers[0][1]} goals.', url(y), 'Wikipedia, checked against Transfermarkt')
            # Manager at the start of the season.
            aug = dt.date(y, 8, 5); at = [s for s in spells if s[2] <= aug and (s[3] is None or s[3] >= aug)]
            first = re.split(r'<br ?/?>|\n|\{\{ubl\||\*', re.sub(r"\{\{(?:nowrap|flagicon|small)\|", '', info.get('manager', '').strip(' *\n')))
            first = next((f for f in first if plain(link_text(f))), '')
            if len(at) == 1 and first and not CARETAKER.search(link_text(info.get('manager', ''))[:len(link_text(first)) + 25]):
                who = re.sub(r'\(.*', '', link_text(first)).strip(' {}|')
                others = [s[0] for s in spells if s[2].year >= y - 12 and (s[2] > dt.date(y + 1, 6, 1) or (s[3] and s[3] < dt.date(y, 5, 1)))]
                if same_person(who, at[0][0]):
                    b.add('managers', f'{season(y)}|start', f'Who was {own(name)} manager at the start of the {season(y)} season?', at[0][0], shuffled(others, f'{slug}{y}'),
                          f'{at[0][0]} was in charge of {name} when the {season(y)} season began.', url(y), 'Wikipedia, checked against managers dataset')
            # Biggest win and heaviest defeat, only when one result stands alone.
            src, rows = games[(div, y)]; mine = []
            for r in rows:
                if fd in (r['HomeTeam'].strip(), r['AwayTeam'].strip()):
                    home = r['HomeTeam'].strip() == fd; f, a = int(float(r['FTHG'])), int(float(r['FTAG'])); d = pdate(r['Date'])
                    mine.append(((f - a) if home else (a - f), f if home else a, a if home else f, home, (r['AwayTeam'] if home else r['HomeTeam']).strip(), d.isoformat() if d else None))
            others = [t for t in tables[(div, y)] if t != fd]
            for sign, kind in ((1, 'win'), (-1, 'defeat')):
                best = sorted(mine, key=lambda g: sign * g[0], reverse=True)
                if not complete or len(best) < 2 or sign * best[0][0] < 4 or best[0][0] == best[1][0] or not best[0][5]: continue
                _, gf, ga, home, opp, date = best[0]; at_ = 'at home' if home else 'away'; hi, lo = max(gf, ga), min(gf, ga)
                q = f'Who did {name} beat {hi}-{lo} {at_} in their biggest league win of the {season(y)} season?' if sign > 0 else f'Who beat {name} {hi}-{lo} in their heaviest league defeat of the {season(y)} season?'
                e = f'{name} {"beat" if sign > 0 else "lost to"} {team(opp)} {hi}-{lo} {at_} on {int(date[8:])} {dt.date.fromisoformat(date):%B %Y}, their {"biggest league win" if sign > 0 else "heaviest league defeat"} of the {season(y)} season.'
                b.add('big_results', f'{season(y)}|{kind}', q, team(opp), shuffled([team(o) for o in others], f'{slug}{y}{kind}'), e, src, 'Football-Data.co.uk historical records', date)
            # Cup exits.
            for comp, label, field in (('FAC', 'FA Cup', 'fa cup'), ('CGB', 'League Cup', 'cup')):
                ties = sorted(cups.get((next((t for t in (m['team'], name) if (t, comp, y) in cups), ''), comp, y), []))
                if not ties or ties[-1][1] >= ties[-1][2] or any(t[1] < t[2] for t in ties[:-1]): continue
                date, gf, ga, opp, rnd_, link = ties[-1]
                if rnd_.lower() == 'final': continue
                said = ' '.join(info.get(f'cup{i}_result', '') for i in range(1, 7) if ('fa cup' in info.get(f'cup{i}', '').lower()) == (comp == 'FAC') and re.search(r'fa cup|league cup|efl cup|carabao|capital one', info.get(f'cup{i}', ''), re.I))
                by = re.search(r'(?:eliminated|knocked out|lost)[^\[]*\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', said)
                body = plain(link_text(text[y]))
                if by and not same_club(by[1], opp) or ' '.join(club_core(opp)) not in body: continue
                rivals = [t for t in cup_teams[(comp, y, rnd_)] if t != opp and not same_club(t, name)] or []
                b.add('cups', f'{season(y)}|{comp.lower()}-by', f'Which team knocked {name} out of the {label} in the {season(y)} season?', team(opp), shuffled([team(t) for t in rivals if t not in {x[3] for x in ties}], f'{slug}{y}{comp}'),
                      f'{team(opp)} knocked {name} out of the {label} in the {season(y)} season.', link, 'Transfermarkt, checked against Wikipedia', date)

        # Promotions and relegations: which division the club played in the following season.
        order = list(DIVISIONS); ups = [y for y in where if y + 1 in where and order.index(where[y + 1][0]) < order.index(where[y][0])]
        downs = [y for y in where if y + 1 in where and order.index(where[y + 1][0]) > order.index(where[y][0])]
        for years, verb in ((ups, 'win promotion to'), (downs, 'suffer relegation from')):
            for y in years:
                if y < FIRST or not re.search(r'promot' if years is ups else r'relegat', text[y], re.I): continue
                lg = division(where[y + 1][0], y + 1) if years is ups else division(where[y][0], y)
                wrong = [season(z) for z in sorted(where, key=lambda z: abs(z - y)) if z not in years and z != year - 1][:6]
                b.add('league_finish', f"{season(y)}|{'up' if years is ups else 'down'}", f'In which of these seasons did {name} {verb} {the(lg)}?', season(y), shuffled(wrong, f'{slug}{y}'),
                      f"{name} {'won promotion to' if years is ups else 'were relegated from'} {the(lg)} at the end of the {season(y)} season.", url(y), 'Wikipedia, checked against Football-Data.co.uk')

        # Transfers: the transfer record and a row of the season article must name the same player and club.
        mine = [t for n in tm_names.get(plain(name), []) for t in transfers[n]]
        partner = lambda way, r: r['from_club_name'] if way == 'in' else r['to_club_name']
        pool = {team(partner(w, r)) for w, _, r in mine if not YOUTH.search(partner(w, r)) and not awkward(team(partner(w, r)))}
        known = {team(partner(w, r)) for w, _, r in mine if r['from_club_id' if w == 'in' else 'to_club_id'] in big}
        seen = collections.Counter((w, y, r['player_id']) for w, y, r in mine); wrows = {y: [(h, plain(link_text(t)), t) for h, t in rows_of(text[y])] for y in seasons}
        for way, y, r in mine:
            other = partner(way, r); who = person(r['player_name']); fee = float(r['transfer_fee'] or 0); n = apps.get(r['player_id'], {}).get(m['team'], [0])[0]
            if YOUTH.search(other) or awkward(team(other)) or seen[(way, y, r['player_id'])] > 1 or same_club(other, name) or not who or len(who.split()) < 2 and fee < 5e6: continue
            if fee < 1e6 and n < 25: continue  # only players supporters will remember
            if any(w != way and q['player_id'] == r['player_id'] and same_club(partner(w, q), other) for w, _, q in mine): continue  # out and back: a loan, not a signing
            pname, cname = plain(who), ' '.join(club_core(other)); hit = loan = False
            for h, t, raw in wrows[y]:
                if len(t) > 700 or pname not in t or f' {cname} ' not in f' {t} ': continue
                if re.search(r'loan', h, re.I) or re.search(r'\bloan\b', t): loan = True; break
                if re.search(r'\bout\b|released|sold|depart', h, re.I) and way == 'in' or re.search(r'\bin\b|arriv|signed', h, re.I) and not re.search(r'\bout\b', h, re.I) and way == 'out': continue
                if re.search(r'transfer|\bin\b|\bout\b|arriv|depart|sign', h, re.I): hit = True
            if not hit or loan: continue
            home = plain(team(other)) in english; wrong = shuffled([c for c in pool if (plain(c) in english) == home and not same_club(c, other) and not any(same_club(c, x) for x in ever.get(r['player_id'], ()))], f"{slug}{r['player_id']}{y}")
            if team(other) in known and sum(c in known for c in wrong) >= 6: wrong = [c for c in wrong if c in known]
            q = f'Which club did {name} sign {who} from in the {season(y)} season?' if way == 'in' else f'Which club did {who} join from {name} in the {season(y)} season?'
            e = f"{name} signed {who} from {team(other)} in the {season(y)} season." if way == 'in' else f"{who} left {name} for {team(other)} in the {season(y)} season."
            b.add('transfers', f"{season(y)}|{way}-{r['player_id']}", q, team(other), wrong, e, url(y), 'Wikipedia, checked against Transfermarkt')

        # Players who turned out for two clubs: appearance data and the player's own article must agree.
        cands = []
        for p in roster:
            if not name_of(p) or bio(p, name) is None: continue
            for t, (n, last, _f) in apps[p].items():
                if t in FAMOUS and t != m['team'] and n >= 25 and last >= FIRST and bio(p, FAMOUS[t]): cands.append((min(n, apps[p][m['team']][0]) + (last + apps[p][m['team']][1] - 2 * FIRST) * 2, p, t))
        used = collections.Counter(); used_club = collections.Counter(); made = 0
        for _, p, t in sorted(cands, reverse=True):
            if used[p] or used_club[t] or made >= 34: continue
            core = set(club_core(FAMOUS[t])); wrong = [name_of(q) for q in roster if q != p and name_of(q) and apps[q][m['team']][0] >= 45
                and abs(apps[q][m['team']][1] - apps[p][m['team']][1]) <= 5 and not any(core <= set(plain(x).split()) for x in ever[q]) and bio(q, FAMOUS[t]) is False]
            who = name_of(p); before = len(b.rows)
            b.add('careers', f'both-{p}', f'Which of these {name} players also played for {FAMOUS[t]}?', who, shuffled(wrong, f'{slug}{p}'),
                  f'{who} played league football for both {name} and {FAMOUS[t]}.', f"https://www.transfermarkt.com/{profiles[p]['player_slug']}/leistungsdatenverein/spieler/{p}", 'Transfermarkt, checked against Wikipedia')
            if len(b.rows) > before: used[p] += 1; used_club[t] += 1; made += 1

        # Hat-tricks in the Premier League and domestic cups.
        for gid, scorers in hats.items():
            g = hat_games[gid]; y = int(g['season'])
            if y < FIRST or y >= year or len(scorers) != 1: continue
            side = next((s for s in ('home', 'away') if g[f'{s}_club_id'] == scorers[0]['player_club_id']), None)
            if not side or g[f'{side}_club_name'] not in (m['team'], name): continue
            r = scorers[0]; opp = team(g[f"{'away' if side == 'home' else 'home'}_club_name"]); who = person(r['player_name']); comp = {'GB1': 'Premier League', 'FAC': 'FA Cup', 'CGB': 'League Cup'}[g['competition_id']]
            mates = [name_of(p) for p, n in scoring.get((m['team'], y, DIV_ID[where[y][0]]), collections.Counter()).most_common(9) if p != r['player_id'] and name_of(p)] if y in where else []
            b.add('player_scoring', f'hat-trick-{gid}', f'Who scored {"an" if comp == "FA Cup" else "a"} {comp} hat-trick for {name} against {opp} in the {season(y)} season?', who, mates,
                  f"{who} scored {r['goals']} goals for {name} against {opp} in the {comp} on {int(g['date'][8:])} {dt.date.fromisoformat(g['date']):%B %Y}.", g['url'], 'Transfermarkt match records', g['date'])
    return banks


def already_asked(con, r):
    """The older banks may hold the same fact in other words: same club, topic, season and answer."""
    from question_variety import question_topics
    when = re.search(r'\d{4}-\d\d', r['question_text']); topics = question_topics(r); answer = json.loads(r['options_json'])[r['correct_index']]
    if not when or not topics & {'player_scoring', 'managers', 'cups', 'transfers'}: return False
    for t, o, i, k, f in con.execute("select question_text,options_json,correct_index,semantic_key,fact_date from questions where club_id=? and status='reviewed' and question_text like ? and semantic_key not like 'v4bank|efl|%'", (r['club_id'], f'%{when[0]}%')):
        if json.loads(o)[i] == answer and topics & question_topics({'question_text': t, 'semantic_key': k, 'fact_date': f}): return True
    return False


def install(rows):
    con = sqlite3.connect(os.getenv('QUIZ_DB', str(BASE / 'clubquiz.sqlite')), timeout=60); con.execute('pragma foreign_keys=on'); before = con.total_changes
    with con:
        for r in rows:
            if con.execute('select 1 from questions where semantic_key=? or (club_id=? and question_text=?)', (r['semantic_key'], r['club_id'], r['question_text'])).fetchone() or already_asked(con, r): continue
            con.execute("""insert into questions(club_id,question_text,options_json,correct_index,explanation,source_url,source_label,content_hash,semantic_key,status,question_kind,fact_date,use_count)
                values(:club_id,:question_text,:options_json,:correct_index,:explanation,:source_url,:source_label,:content_hash,:semantic_key,'reviewed','history',:fact_date,0)""", r)
    print('ADDED', con.total_changes - before, 'INTEGRITY', con.execute('pragma integrity_check').fetchone()[0]); con.close()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--show'); ap.add_argument('--install', action='store_true'); ap.add_argument('--json'); a = ap.parse_args()
    banks = build(season_start(dt.date.today()), a.show); fams = collections.Counter()
    for b in banks:
        n = collections.Counter(r['semantic_key'].split('|')[2] for r in b.rows); fams += n; print(f"{b.m['slug']:26}{len(b.rows):4}", dict(sorted(n.items())))
        if a.show:
            for r in b.rows: print('-', r['question_text'], '|', [('*' if i == r['correct_index'] else '') + o for i, o in enumerate(json.loads(r['options_json']))], '|', r['explanation'])
    rows = [r for b in banks for r in b.rows]; print('TOTAL', len(rows), dict(fams), 'rejected', dict(REJECT))
    if a.json: pathlib.Path(a.json).write_text(json.dumps(rows, ensure_ascii=False))
    if a.install: install(rows)


if __name__ == '__main__': main()
