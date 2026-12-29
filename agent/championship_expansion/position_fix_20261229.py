#!/usr/bin/env python3
"""One-off 2026-12-29: correct positions that plainly disagreed with Wikipedia, and lock them."""
import datetime as dt, json, sqlite3, urllib.parse

DB = '/var/lib/clubdailyfive/player-wordle/game.sqlite3'
FIX = {'Midfielder': (1, 2, [57, 1168, 1169, 86, 390, 391, 632, 704, 772, 846, 951, 1106, 2058, 2509, 2516, 2730, 2825, 2913, 2914, 489, 74, 1096, 2909, 3242, 3410]),
       'Defender': (1, 1, [465, 938, 2407, 3035]),
       'Forward': (1, 3, [1226])}
titles = {a['id']: a['wiki'] for a in json.load(open('/var/lib/clubdailyfive/debut-fix/audit.json'))}

now = dt.datetime.now(dt.timezone.utc).isoformat()
backup = f"{DB}.bak.pre-position-fix-{dt.datetime.now():%Y%m%d-%H%M%S}"
c = sqlite3.connect(DB, timeout=60)
d = sqlite3.connect(backup); c.backup(d); d.close()
with c:
    for position, (_, rank, ids) in FIX.items():
        for i in ids:
            name, old = c.execute('select name,position from players where id=?', (i,)).fetchone()
            url = 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(titles[i].replace(' ', '_'))
            c.execute('update players set position=?,position_rank=?,source_updated_at=? where id=?', (position, rank, now, i))
            c.execute('insert or replace into position_overrides values(?,?,?,?,?,?)', (i, position, rank, url, 'Checked against Wikipedia', now))
            print(name, old, '->', position)
    c.execute('insert into agent_runs(ran_at,status,details) values(?,?,?)', (now, 'position-fix', json.dumps({'changed': sum(len(v[2]) for v in FIX.values()), 'backup': backup})))
print('backup', backup, c.execute('pragma integrity_check').fetchone()[0])
