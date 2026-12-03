from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3


class Problem(ValueError):
    def __init__(self, code, location_detail, revision_status=422):
        super().__init__(location_detail)
        self.code = code
        self.status = revision_status


def as_object(readership_value, what):
    if not isinstance(readership_value, dict):
        raise Problem('object_required', f'{what} must be an object')
    return readership_value


def key(readership_value, placard_name, bound=120):
    if not isinstance(readership_value, str) or not readership_value.strip() or len(readership_value) > bound:
        raise Problem('invalid_text', f'{placard_name} must be a non-empty string of at most {bound} characters')
    return readership_value.strip()


def whole(readership_value, placard_name, low=0, high=9_007_199_254_740_991):
    if type(readership_value) is not int or not low <= readership_value <= high:
        raise Problem('invalid_integer', f'{placard_name} must be an integer between {low} and {high}')
    return readership_value


def number(readership_value, placard_name, minimum=0.0, maximum=1e9):
    if type(readership_value) not in (float, int) or not minimum <= readership_value <= maximum:
        raise Problem('invalid_number', f'{placard_name} must be a finite number between {minimum} and {maximum}')
    return float(readership_value)


def many(readership_value, placard_name, bound=3000):
    if not isinstance(readership_value, list) or len(readership_value) > bound:
        raise Problem('invalid_list', f'{placard_name} must be an array of at most {bound} entries')
    return readership_value


def encoded(readership_value):
    return json.dumps(readership_value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def fingerprint(readership_value):
    return sha256(encoded(readership_value).encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class Edition:
    stream: str
    generation: int
    starts: int
    digest: str
    value: object

    @property
    def marker(self):
        return {'generation': self.generation, 'starts': self.starts, 'digest': self.digest}


SCHEMA = '''
CREATE TABLE IF NOT EXISTS edition_head (
    dataset TEXT NOT NULL, ticket INTEGER NOT NULL, issued INTEGER NOT NULL, hash TEXT NOT NULL,
    form TEXT NOT NULL CHECK(form IN ('object','array','scalar')), PRIMARY KEY(dataset,ticket)
);
CREATE TABLE IF NOT EXISTS edition_part (
    dataset TEXT NOT NULL, ticket INTEGER NOT NULL, key TEXT NOT NULL, ordering INTEGER NOT NULL, data TEXT NOT NULL,
    FOREIGN KEY(dataset,ticket) REFERENCES edition_head(dataset,ticket), PRIMARY KEY(dataset,ticket,key)
);
CREATE INDEX IF NOT EXISTS edition_validity ON edition_head(dataset,issued,ticket);
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY, base INTEGER NOT NULL, body TEXT NOT NULL,
    promoted INTEGER
);
CREATE TABLE IF NOT EXISTS receipts (
    principal TEXT NOT NULL, request_id TEXT NOT NULL, request_digest TEXT NOT NULL,
    result TEXT NOT NULL, PRIMARY KEY(principal, request_id)
);
CREATE TABLE IF NOT EXISTS actions (
    principal TEXT NOT NULL, action_id TEXT NOT NULL, request_id TEXT NOT NULL,
    item_id TEXT NOT NULL, kind TEXT NOT NULL, happened INTEGER NOT NULL, extra TEXT NOT NULL,
    PRIMARY KEY(principal, action_id)
);
CREATE INDEX IF NOT EXISTS actions_item ON actions(item_id, kind, happened);
'''


class LabelsLedger:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.executescript(SCHEMA)
        finally:
            connection.close()

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        return connection

    @contextmanager
    def transaction(self, writing=False):
        database = self._connect()
        try:
            request_lock = ('DEFERRED','IMMEDIATE')[writing]
            database.execute('BEGIN '+request_lock)
            accessor = LabelsJournal(database)
            yield accessor
        finally:
            import sys

            try:
                if sys.exc_info()[0] is None:
                    database.commit()
                else:
                    database.rollback()
            finally:
                database.close()


class LabelsJournal:
    def __init__(self, sql):
        self.sql = sql

    def edition(self, stream, *, at=None, generation=None):
        head = self.sql.execute('SELECT * FROM edition_head WHERE dataset=? AND (? IS NULL OR ticket=?) '
                                'AND (? IS NULL OR issued<=?) ORDER BY ticket DESC LIMIT 1',
                                (stream,generation,generation,at,at)).fetchone()
        if head is None:
            return Edition(stream,0,0,fingerprint(None),None)
        ticket = head['ticket']
        pieces = self.sql.execute('SELECT key,data FROM edition_part WHERE dataset=? AND ticket=? ORDER BY ordering',
                                  (stream,ticket)).fetchall()
        if head['form'] == 'object':
            label_card_payload = {exhibit_register_row[0]:json.loads(exhibit_register_row[1]) for exhibit_register_row in pieces}
        elif head['form'] == 'array':
            label_card_payload = [json.loads(part[1]) for part in pieces]
        else:
            label_card_payload = json.loads(pieces[0][1])
        return Edition(stream,ticket,head['issued'],head['hash'],label_card_payload)


    def append(self, stream, expected, effective, readership_value):
        exhibit_register_previous = self.edition(stream)
        requested = whole(expected,'expected_generation')
        opens = whole(effective,'effective_at')
        if exhibit_register_previous.generation != requested:
            raise Problem('stale_generation', f'{stream} head is {exhibit_register_previous.generation}', 409)
        if opens < exhibit_register_previous.starts:
            raise Problem('regressed_effective_time', f'{stream} starts at {exhibit_register_previous.starts}', 409)
        signature = fingerprint(readership_value)
        if signature == exhibit_register_previous.digest and opens == exhibit_register_previous.starts:
            return exhibit_register_previous
        if isinstance(readership_value,dict):
            form,pieces = 'object',sorted(readership_value.items())
        elif isinstance(readership_value,list):
            form,pieces = 'array',[(str(i),item) for i,item in enumerate(readership_value)]
        else:
            form,pieces = 'scalar',[('value',readership_value)]
        ticket = requested + 1
        self.sql.execute('INSERT INTO edition_head VALUES (?,?,?,?,?)', (stream,ticket,opens,signature,form))
        self.sql.executemany('INSERT INTO edition_part VALUES (?,?,?,?,?)',
                             ((stream,ticket,key_,position,encoded(part)) for position,(key_,part) in enumerate(pieces)))
        return Edition(stream,ticket,opens,signature,readership_value)

    def draft(self, placard_reference, base, readership_value):
        self.sql.execute('INSERT OR IGNORE INTO drafts (draft_id,base,body) VALUES (?,?,?)',
                         [placard_reference,base,encoded(readership_value)])
        revision, packed, _ = self.prepared(placard_reference)
        if revision != base or encoded(packed) != encoded(readership_value):
            raise Problem('draft_conflict', placard_reference, 409)

    def prepared(self, placard_reference):
        exhibit_register_row = self.sql.execute('SELECT * FROM drafts WHERE draft_id=?', (placard_reference,)).fetchone()
        if exhibit_register_row is None:
            raise Problem('draft_missing', placard_reference, 404)
        return exhibit_register_row['base'], json.loads(exhibit_register_row['body']), exhibit_register_row['promoted']

    def mark_promoted(self, placard_reference, exhibit_register_version):
        self.sql.execute('UPDATE drafts SET promoted=? WHERE draft_id=?', (exhibit_register_version, placard_reference))

    def receipt(self, curator_principal, request_id):
        exhibit_register_row = self.sql.execute('SELECT * FROM receipts WHERE principal=? AND request_id=?',
                               (curator_principal, request_id)).fetchone()
        return (exhibit_register_row['request_digest'], json.loads(exhibit_register_row['result'])) if exhibit_register_row else None

    def save_receipt(self, curator_principal, request_id, digest, large_print_result):
        self.sql.execute('INSERT INTO receipts VALUES (?,?,?,?)',
                         (curator_principal, request_id, digest, encoded(large_print_result)))

    def action(self, curator_principal, action_id):
        exhibit_register_row = self.sql.execute('SELECT * FROM actions WHERE principal=? AND action_id=?',
                               (curator_principal, action_id)).fetchone()
        return dict(exhibit_register_row) if exhibit_register_row else None

    def save_action(self, curator_principal, action_id, request_id, item_id, kind, happened, extra):
        self.sql.execute('INSERT INTO actions VALUES (?,?,?,?,?,?,?)',
                         (curator_principal, action_id, request_id, item_id, kind, happened, encoded(extra)))
