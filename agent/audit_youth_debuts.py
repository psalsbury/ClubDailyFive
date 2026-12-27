#!/usr/bin/env python3
"""Check Player Wordle debut age and year for players recorded as youth debutants.

Some rows hold the year the player joined the club (the start of the Wikipedia career
range) instead of the year of the first competitive game, so the debut age is too low.

Preview:  sudo python3 agent/audit_youth_debuts.py
Apply:    sudo python3 agent/audit_youth_debuts.py --apply   (backs up the database first)

A row is changed only when reviewed below, or when Wikipedia gives a full debut date and
a date of birth. Everything else is listed for a manual check and left alone. Wikipedia
requests are limited per run: run again until nothing is reported as not yet checked.
"""
import argparse, datetime as dt, os, re, sqlite3, sys
import collect_efl_players as research

# (club, player): (date of birth, first competitive debut, source)
REVIEWED = {
    ('Nottingham Forest', 'Keith Foy'): ('1981-12-30', '2000-09-23', 'https://en.wikipedia.org/wiki/Keith_Foy'),
}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS debut_overrides(player_id INTEGER PRIMARY KEY REFERENCES players(id),debut_age INTEGER NOT NULL,
  debut_year INTEGER NOT NULL,debut_date TEXT NOT NULL,source_url TEXT NOT NULL,reviewed_at TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS preserve_reviewed_debut AFTER UPDATE OF debut_age,debut_year ON players
WHEN EXISTS(SELECT 1 FROM debut_overrides o WHERE o.player_id=NEW.id AND (NEW.debut_age!=o.debut_age OR NEW.debut_year!=o.debut_year))
BEGIN UPDATE players SET debut_age=(SELECT debut_age FROM debut_overrides WHERE player_id=NEW.id),
  debut_year=(SELECT debut_year FROM debut_overrides WHERE player_id=NEW.id) WHERE id=NEW.id; END;
'''

def age_on(dob, day):
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))

def from_wikipedia(player, club):
    """(date of birth, debut date, url), or a string saying why it cannot be verified."""
    url, raw = research.wiki_player(player)
    born = re.search(r'class="bday"[^>]*>(\d{4}-\d{2}-\d{2})<', raw)
    if not born:
        return 'no date of birth on Wikipedia'
    wanted = research.normalized(club)
    starts = [year for year, team in research.career(raw) if research.normalized(team) == wanted]
    if not starts:
        return 'club not in the Wikipedia senior career'
    member = {'name': club, 'team': club}
    # A youth signing can debut years after the career range starts, so search later years too.
    for year in range(min(starts), min(starts) + 9, 2):
        date, _ = research.debut(raw, member, year)
        if date:
            return dt.date.fromisoformat(born[1]), date, url
    return 'no full debut date on Wikipedia'

def audit(c, max_age):
    """Return (changes, confirmed, unverified, unchecked)."""
    changes, confirmed, unverified, unchecked = [], [], [], []
    rows = c.execute('''SELECT p.id,c.name,p.name,p.debut_age,p.debut_year FROM players p JOIN clubs c ON c.id=p.club_id
        ORDER BY p.debut_age,c.name,p.name''').fetchall()
    out_of_budget = False
    for pid, club, player, age, year in rows:
        reviewed = REVIEWED.get((club, player))
        if not reviewed and age > max_age:
            continue
        label = f'{club}: {player} (age {age}, {year})'
        if reviewed:
            found = dt.date.fromisoformat(reviewed[0]), dt.date.fromisoformat(reviewed[1]), reviewed[2]
        elif out_of_budget:
            unchecked.append(label)
            continue
        else:
            try:
                found = from_wikipedia(player, club)
            except RuntimeError:
                out_of_budget = True
                unchecked.append(label)
                continue
            except Exception as e:
                found = f'{type(e).__name__}: {e}'
        if isinstance(found, str):
            unverified.append(f'{label}: {found}')
            continue
        dob, date, url = found
        true_age = age_on(dob, date)
        if not 15 <= true_age <= 45:
            unverified.append(f'{label}: sources give an impossible age of {true_age}')
        elif (true_age, date.year) == (age, year):
            confirmed.append(label)
        else:
            changes.append((pid, label, true_age, date.year, date.isoformat(), url))
    return changes, confirmed, unverified, unchecked

def apply(c, changes):
    c.executescript(SCHEMA)
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    with c:
        for pid, _, age, year, date, url in changes:
            c.execute('INSERT OR REPLACE INTO debut_overrides VALUES(?,?,?,?,?,?)', (pid, age, year, date, url, now))
            c.execute('UPDATE players SET debut_age=?,debut_year=?,source_updated_at=? WHERE id=?', (age, year, now, pid))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--max-age', type=int, default=18, help='check debut ages up to this (default 18)')
    a = ap.parse_args()
    path = os.getenv('WORDLE_DB', research.DB)
    if not os.path.exists(path):
        sys.exit(f'No database at {path}')
    c = sqlite3.connect(path, timeout=60)
    changes, confirmed, unverified, unchecked = audit(c, a.max_age)
    for title, lines in (('WRONG', [f'{x[1]} -> age {x[2]}, {x[3]} (debut {x[4]}) {x[5]}' for x in changes]),
                         ('CHECK BY HAND', unverified), ('NOT YET CHECKED (run again)', unchecked)):
        print(f'\n{title}: {len(lines)}')
        for line in lines:
            print('  ' + line)
    print(f'\nCONFIRMED CORRECT: {len(confirmed)}')
    for club, player in REVIEWED:
        if not c.execute('SELECT 1 FROM players p JOIN clubs c ON c.id=p.club_id WHERE c.name=? AND p.name=?', (club, player)).fetchone():
            print(f'WARNING: reviewed player not found in the database: {club}: {player}')
    if not a.apply:
        print('\nPreview only. Use --apply to save the WRONG rows.')
    elif changes:
        backup = f"{path}.bak.pre-debut-audit-{dt.datetime.now():%Y%m%d-%H%M%S}"
        with sqlite3.connect(backup) as dst:
            c.backup(dst)
        apply(c, changes)
        print(f'\nUpdated {len(changes)} players. Backup: {backup}')

if __name__ == '__main__':
    main()
