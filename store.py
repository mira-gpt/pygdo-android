"""Device-scoped mailbox for the Android text pilot."""
import argparse
import hashlib
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


REQUEST_ID = re.compile(r'[a-f0-9]{32}')
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
FINGERPRINT = re.compile(r'[a-f0-9]{64}')
WAIT_SECONDS = 180
RETAIN_SECONDS = 86400
DEVICE_SECONDS = 7 * RETAIN_SECONDS
ENROLLED_DEVICE_EXPIRY = 253402300799  # Year 9999; enrolled devices stay valid until revoked.
TEXT_LIMIT = 2000
# Preserve the app header on the authenticated POST until Dog claims it.
# This is a private queue state, not a public mailbox status or a credential.
BRIDGE_TEAPOT_QUEUED = 'bridge_teapot_queued'


class MailboxError(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(code)


class Mailbox:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = path, clock

    @contextmanager
    def db(self, write=False, create=False):
        conn = sqlite3.connect(Path(self.path).resolve().as_uri() + ('?mode=rwc' if create else '?mode=rw'),
                               uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        try:
            if write:
                conn.execute('BEGIN IMMEDIATE')
            yield conn
            conn.commit()
        finally:
            conn.close()

    def initialize(self):
        with self.db(create=True) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS device (
                    id TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE,
                    account INTEGER NOT NULL, expires REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS message (
                    id TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES device(id), request TEXT NOT NULL,
                    text TEXT NOT NULL, created REAL NOT NULL, status TEXT NOT NULL, reply TEXT,
                    UNIQUE(device, request)
                );
                CREATE INDEX IF NOT EXISTS message_created ON message(created);
            """)

    def issue(self, account):
        token = secrets.token_urlsafe(32)
        return self.approve(account, self.digest(token)), token

    def approve(self, account, fingerprint, *, enrolled=False):
        if not isinstance(account, int) or account < 1:
            raise ValueError('Use a positive PyGDO user ID')
        if not FINGERPRINT.fullmatch(fingerprint or ''):
            raise ValueError('Use the 64-character device fingerprint')
        device = secrets.token_hex(16)
        with self.db(write=True) as db:
            expires = ENROLLED_DEVICE_EXPIRY if enrolled else self.clock() + DEVICE_SECONDS
            existing = db.execute('SELECT id,account,revoked FROM device WHERE digest=?',
                                  (fingerprint,)).fetchone()
            if existing:
                if existing['account'] != account or existing['revoked']:
                    raise ValueError('This fingerprint cannot be reused; generate a new token on the device')
                db.execute('UPDATE device SET expires=? WHERE id=?', (expires, existing['id']))
                return existing['id']
            db.execute('INSERT INTO device (id,digest,account,expires) VALUES (?,?,?,?)',
                       (device, fingerprint, account, expires))
        return device

    def device_for_signup(self, fingerprint):
        with self.db() as db:
            row = db.execute('SELECT account,revoked,expires FROM device WHERE digest=?',
                             (fingerprint,)).fetchone()
        if row and (row['revoked'] or row['expires'] <= self.clock()):
            raise MailboxError('401 Unauthorized', 'invalid_device')
        return row['account'] if row else None

    def check_signup_rate(self, peer):
        now = int(self.clock())
        with self.db(write=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS signup_attempt (peer TEXT, stamp INTEGER)')
            db.execute('DELETE FROM signup_attempt WHERE stamp<=?', (now - 3600,))
            total, local = db.execute('SELECT COUNT(*), COUNT(CASE WHEN peer=? THEN 1 END) '
                                      'FROM signup_attempt', (peer,)).fetchone()
            if local >= 12 or total >= 300:
                raise MailboxError('429 Too Many Requests', 'signup_rate_limit')
            db.execute('INSERT INTO signup_attempt VALUES (?,?)', (peer, now))

    def revoke(self, device):
        with self.db(write=True) as db:
            return bool(db.execute('UPDATE device SET revoked=1 WHERE id=? AND revoked=0',
                                   (device,)).rowcount)

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode('ascii')).hexdigest()

    def authenticate(self, db, token):
        if not TOKEN.fullmatch(token or ''):
            raise MailboxError('401 Unauthorized', 'invalid_device')
        device = db.execute('SELECT id,account FROM device WHERE digest=? AND revoked=0 AND expires>?',
                            (self.digest(token), self.clock())).fetchone()
        if not device:
            raise MailboxError('401 Unauthorized', 'invalid_device')
        return device

    def exchange(self, token, request, text=None, account_allowed=lambda account: True, *, bridge=False, teapot=False):
        prefix = 'bridge_' if bridge else ''
        with self.db(write=text is not None) as db:
            device = self.authenticate(db, token)
            if not account_allowed(device['account']):
                raise MailboxError('401 Unauthorized', 'invalid_device')
            if not REQUEST_ID.fullmatch(request or ''):
                raise MailboxError('400 Bad Request', 'invalid_request_id')
            if text is not None and (not text.strip() or len(text) > TEXT_LIMIT or '\x00' in text):
                raise MailboxError('400 Bad Request', 'invalid_text')
            now = self.clock()
            row = db.execute('SELECT * FROM message WHERE device=? AND request=? AND created>?',
                             (device['id'], request, now - RETAIN_SECONDS)).fetchone()
            if row:
                if row['status'].startswith('bridge_') != bridge:
                    raise MailboxError('409 Conflict' if text is not None else '404 Not Found',
                                       'request_id_conflict' if text is not None else 'unknown_request')
                if text is not None and text != row['text']:
                    raise MailboxError('409 Conflict', 'request_id_conflict')
                return self.result(row, prefix), None
            if text is None:
                raise MailboxError('404 Not Found', 'unknown_request')
            db.execute('DELETE FROM message WHERE created<=?', (now - RETAIN_SECONDS,))
            recent = db.execute('''SELECT count(*) FROM message
                WHERE device IN (SELECT id FROM device WHERE account=?) AND created>?''',
                                (device['account'], now - 60)).fetchone()[0]
            if recent >= 6:
                raise MailboxError('429 Too Many Requests', 'slow_down')
            mid = secrets.token_hex(16)
            queued = BRIDGE_TEAPOT_QUEUED if bridge and teapot else prefix + 'queued'
            db.execute('INSERT INTO message VALUES (?,?,?,?,?,?,NULL)',
                       (mid, device['id'], request, text, now, queued))
            return {'request_id': request, 'status': 'queued'}, mid

    def result(self, row, prefix=''):
        status = row['status'].removeprefix(prefix) if prefix else row['status']
        if row['status'] == BRIDGE_TEAPOT_QUEUED:
            status = 'queued'
        if status in ('queued', 'working') and row['created'] <= self.clock() - WAIT_SECONDS:
            status = 'timed_out'
        result = {'request_id': row['request'], 'status': status}
        if status == 'done':
            result['reply'] = row['reply']
        return result

    def claim(self, mid, *, bridge=False):
        prefix = 'bridge_' if bridge else ''
        queued = prefix + 'queued'
        other = BRIDGE_TEAPOT_QUEUED if bridge else queued
        with self.db(write=True) as db:
            row = db.execute('''SELECT m.text,d.account,m.status FROM message m JOIN device d ON m.device=d.id
                WHERE m.id=? AND m.status IN (?,?) AND m.created>? AND d.revoked=0 AND d.expires>?''',
                             (mid, queued, other, self.clock() - WAIT_SECONDS, self.clock())).fetchone()
            if row:
                db.execute("UPDATE message SET status=? WHERE id=?", (prefix + 'working', mid))
                message = {'text': row['text'], 'account': row['account']}
                if bridge:
                    message['android_teapot'] = row['status'] == BRIDGE_TEAPOT_QUEUED
                return message
            return None

    def fail(self, mid, *, bridge=False):
        prefix = 'bridge_' if bridge else ''
        with self.db(write=True) as db:
            db.execute('UPDATE message SET status=? WHERE id=? AND status IN (?,?,?)',
                       (prefix + 'unavailable', mid, prefix + 'queued', prefix + 'working',
                        BRIDGE_TEAPOT_QUEUED if bridge else prefix + 'queued'))

    def complete(self, mid, reply, *, bridge=False, account=None):
        prefix = 'bridge_' if bridge else ''
        if not reply.strip() or len(reply) > 4000 or '\x00' in reply:
            return False
        with self.db(write=True) as db:
            return bool(db.execute("""UPDATE message SET status=?,reply=? WHERE id=? AND status=?
                AND created>? AND device IN (SELECT id FROM device WHERE revoked=0 AND expires>?
                AND (? IS NULL OR account=?))""",
                                   (prefix + 'done', reply, mid, prefix + 'working',
                                    self.clock() - WAIT_SECONDS, self.clock(), account, account)).rowcount)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init')
    commands.add_parser('issue').add_argument('account', type=int)
    approve = commands.add_parser('approve')
    approve.add_argument('account', type=int)
    approve.add_argument('fingerprint')
    commands.add_parser('revoke').add_argument('device')
    args = parser.parse_args()
    box = Mailbox(args.database)
    if args.command == 'init':
        import os
        os.umask(0o077)
        box.initialize()
    elif args.command == 'issue':
        device, token = box.issue(args.account)
        print(f'Device ID: {device}\nDevice token (shown once): {token}')
    elif args.command == 'approve':
        try:
            print(f'Device ID: {box.approve(args.account, args.fingerprint)}')
        except ValueError as ex:
            parser.exit(1, f'{ex}\n')
    elif not box.revoke(args.device):
        parser.exit(1, 'No active device with that ID\n')


if __name__ == '__main__':
    main()
