"""Local storage. All revisions of a public channel share a numeric Telegram ID."""
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path


def data_dir():
    default = Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local/share')/'ChannelAtlas'
    return Path(os.getenv('ATLAS_DATA', default))


def legacy_dir():
    return Path(os.getenv('ATLAS_LEGACY', Path.home()/'Desktop'/'tg-parser'))


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS channels(
 id INTEGER PRIMARY KEY, username TEXT, raw TEXT, updated INTEGER DEFAULT 0,
 status TEXT NOT NULL DEFAULT '', proof TEXT NOT NULL DEFAULT '', verified INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS channel_name ON channels(username COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS jobs(
 id INTEGER PRIMARY KEY, created INTEGER, state TEXT NOT NULL, config TEXT NOT NULL,
 checked INTEGER DEFAULT 0, added INTEGER DEFAULT 0, errors INTEGER DEFAULT 0,
 until_ts INTEGER DEFAULT 0, reason TEXT DEFAULT '', finished INTEGER
);
CREATE TABLE IF NOT EXISTS tasks(
 seq INTEGER PRIMARY KEY, job INTEGER REFERENCES jobs(id), kind TEXT, value TEXT,
 priority INTEGER, source TEXT, done INTEGER DEFAULT 0, tries INTEGER DEFAULT 0,
 UNIQUE(job,kind,value)
);
CREATE INDEX IF NOT EXISTS pending ON tasks(job,done,priority DESC,seq);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, job INTEGER, ts INTEGER, msg TEXT);
CREATE TABLE IF NOT EXISTS hits(job INTEGER, channel INTEGER, PRIMARY KEY(job,channel));
"""
# Only non-authentication fields of the previous profile can cross this boundary.
SAFE_FIELDS = set('seeds phrases keywords subs_min subs_max min_reach min_er max_er '
                  'min_score min_personal max_ad_share max_inactive_days want max_check '
                  'need_admin require_ad_signal require_youth need_chat exclude_bank_ads '
                  'ru_only skip_checked stopwords stopwords_head'.split())


class Store:
    def __init__(self, path=None):
        self.path = Path(path or data_dir()/'channels.sqlite3')
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=8)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript(SCHEMA)
        self.revision = 0
        self.cache = None

    @contextmanager
    def transaction(self):
        with self.lock, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            yield self.db

    def query(self, sql, args=()):
        with self.lock:
            return [dict(x) for x in self.db.execute(sql, args)]

    def get(self, key, default=None):
        rows = self.query('SELECT value FROM meta WHERE key=?', (key,))
        return json.loads(rows[0]['value']) if rows else default

    def put(self, key, value):
        with self.transaction() as con:
            con.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, dump(value)))

    def counts(self):
        return self.query("""SELECT count(*) total,count(raw) cards,
          count(nullif(status,'')) statuses FROM channels""")[0]

    def cards(self):
        with self.lock:
            if self.cache is None:
                self.cache = {}
                for row in self.db.execute('SELECT * FROM channels WHERE raw IS NOT NULL'):
                    self.cache[row['id']] = self._unpack(row)
            return list(self.cache.values())

    @staticmethod
    def _unpack(row):
        return dict(json.loads(row['raw']), status=row['status'], proof=row['proof'],
                    verified=row['verified'], updated=row['updated'])

    def changed(self, cid):
        with self.lock:
            if self.cache is not None:
                row = self.db.execute('SELECT * FROM channels WHERE id=?', (cid,)).fetchone()
                if row and row['raw']:
                    self.cache[cid] = self._unpack(row)
            self.revision += 1

    def annotate(self, cid, status=None, proof=None):
        with self.transaction() as con:
            row = con.execute('SELECT id FROM channels WHERE id=? AND raw IS NOT NULL', (cid,)).fetchone()
            if not row:
                raise KeyError(cid)
            if status is not None:
                con.execute('UPDATE channels SET status=? WHERE id=?', (status, cid))
            if proof is not None:
                con.execute('UPDATE channels SET proof=?, verified=? WHERE id=?',
                            (proof, int(time.time()) if proof else 0, cid))
        self.changed(cid)

    def import_legacy(self, folder):
        """One transaction. Failure leaves even the completion marker untouched."""
        folder = Path(folder)
        if self.get('migration') or not (folder/'memory.json').is_file():
            return False
        mem = json.loads((folder/'memory.json').read_text(encoding='utf-8-sig'))
        settings_path = folder/'settings.json'
        st = json.loads(settings_path.read_text(encoding='utf-8-sig')) if settings_path.is_file() else {}
        pool = mem['pool']
        if not isinstance(pool, dict) or not isinstance(mem['done'], list):
            raise ValueError('Некорректная структура старой базы')
        statuses = {k.lstrip('@').casefold(): str(v) for k,v in st.get('statuses', {}).items() if v}
        archive = {k: v for k,v in st.get('fields', {}).items() if k in SAFE_FIELDS}
        ids = {int(i) for i in mem['done']}
        cards = {int(x['id']): x for x in sorted(pool.values(), key=lambda x:x.get('fetched',''))}
        with self.transaction() as con:
            if con.execute("SELECT 1 FROM meta WHERE key='migration'").fetchone():
                return False
            if con.execute('SELECT 1 FROM channels LIMIT 1').fetchone():
                raise ValueError('Для импорта нужна пустая база')
            con.executemany('INSERT INTO channels(id) VALUES(?)', [(i,) for i in ids|cards.keys()])
            for cid, raw in cards.items():
                name = raw['username']
                if not isinstance(raw['posts'], list) or not name:
                    raise ValueError('Некорректная карточка')
                con.execute('UPDATE channels SET username=?,raw=?,status=? WHERE id=?',
                            (name, dump(raw), statuses.pop(name.casefold(), ''), cid))
            legacy = dict(fields=archive, unmatched=statuses, expanded=mem.get('expanded', []),
                          tried=mem.get('tried', []), done=mem['done'])
            summary = dict(done=len(ids), cards=len(cards), unmatched=len(statuses),
                           imported=int(time.time()))
            con.executemany('INSERT INTO meta VALUES(?,?)',
                            [('legacy', dump(legacy)), ('migration', dump(summary))])
        with self.lock:
            self.cache = None
            self.revision += 1
        return True

    def close(self):
        with self.lock:
            self.db.close()


if __name__ == '__main__':
    db = Store()
    try:
        imported = db.import_legacy(legacy_dir())
        print('Imported:', imported, db.counts(), db.query('PRAGMA integrity_check'))
    finally:
        db.close()
