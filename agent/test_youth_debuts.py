import sqlite3, unittest
from unittest import mock
import audit_youth_debuts as audit

def page(born, years, sentence):
    return f'''<table class="infobox"><tr><th>Date of birth</th><td><span class="bday">{born}</span></td></tr>
<tr><th>Senior career</th></tr><tr><th>{years}</th><td>Nottingham Forest</td></tr></table><h2>Career</h2><p>{sentence}</p>'''

FOY = 'Foy made his Nottingham Forest debut on 23 September 2000 against Grimsby Town, and played 38 times.'

def database(*players):
    c = sqlite3.connect(':memory:')
    c.executescript('''CREATE TABLE clubs(id INTEGER PRIMARY KEY,name TEXT);
    CREATE TABLE players(id INTEGER PRIMARY KEY,club_id INTEGER,name TEXT,debut_age INTEGER,debut_year INTEGER,source_updated_at TEXT);
    INSERT INTO clubs VALUES(1,'Nottingham Forest');''')
    for name, age, year in players:
        c.execute('INSERT INTO players(club_id,name,debut_age,debut_year) VALUES(1,?,?,?)', (name, age, year))
    return c

def row(c):
    return c.execute('SELECT debut_age,debut_year FROM players').fetchone()

class YouthDebuts(unittest.TestCase):
    def test_debut_years_after_joining_is_found(self):
        with mock.patch.object(audit.research, 'wiki_player', return_value=('url', page('1981-12-30', '1997–2003', FOY))):
            dob, date, _ = audit.from_wikipedia('Keith Foy', 'Nottingham Forest')
        self.assertEqual((audit.age_on(dob, date), date.year), (18, 2000))

    def test_reviewed_correction_survives_reimport(self):
        c = database(('Keith Foy', 15, 1997))
        changes = audit.audit(c, 18)[0]
        audit.apply(c, changes)
        self.assertEqual(row(c), (18, 2000))
        c.execute('UPDATE players SET debut_age=15,debut_year=1997')
        self.assertEqual(row(c), (18, 2000))

    def test_missing_debut_date_is_left_for_hand_check(self):
        c = database(('Someone Else', 16, 1997))
        with mock.patch.object(audit.research, 'wiki_player', return_value=('url', page('1981-01-01', '1997–2003', 'No date here.'))):
            changes, _, unverified, _ = audit.audit(c, 18)
        self.assertEqual((changes, len(unverified)), ([], 1))

    def test_request_budget_reports_remaining_players(self):
        c = database(('A Player', 16, 1997), ('B Player', 17, 1998))
        with mock.patch.object(audit.research, 'wiki_player', side_effect=RuntimeError('budget')):
            self.assertEqual(len(audit.audit(c, 18)[3]), 2)

if __name__ == '__main__':
    unittest.main()
