"""Separate, append-only records and per-user Windows secret storage."""
import ctypes
import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from errors import Problem

SOURCES = {'mock_test', 'model_test', 'user_test', 'operational'}


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def atomic_write(path, value):
    fd, name = tempfile.mkstemp(prefix='.part-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(value)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def dpapi(data, decrypt=False):
    if os.name != 'nt':
        raise Problem('key_storage')
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]

    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    src, dst = Blob(len(data), buffer), Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    description_type = ctypes.c_void_p if decrypt else wintypes.LPCWSTR
    fn.argtypes = [ctypes.POINTER(Blob), description_type, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    description = None if decrypt else 'Hangeoreum 0.4'
    if not fn(ctypes.byref(src), description, None, None, None, 1, ctypes.byref(dst)):
        raise Problem('key_storage')
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        kernel.LocalFree(ctypes.cast(dst.data, ctypes.c_void_p))


class Storage:
    def __init__(self, root, protect=dpapi):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.protect = protect
        self.keyfile = self.root / 'api-key.dpapi'
        with closing(self.device_db()) as db:
            db.execute('CREATE TABLE IF NOT EXISTS devices (token_hash TEXT PRIMARY KEY, owner TEXT NOT NULL, created TEXT)')
            db.commit()

    def get_key(self):
        if not self.keyfile.exists():
            return ''
        try:
            return self.protect(self.keyfile.read_bytes(), True).decode('ascii')
        except (OSError, ValueError) as exc:
            raise Problem('key_storage') from exc

    def put_key(self, key, remember):
        try:
            if remember:
                atomic_write(self.keyfile, self.protect(key.encode('ascii')))
            else:
                self.keyfile.unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            raise Problem('key_storage') from exc

    def device_db(self):
        return sqlite3.connect(self.root / 'devices.sqlite3', timeout=3)

    def grant(self, token_hash, owner):
        with closing(self.device_db()) as db:
            db.execute('INSERT INTO devices VALUES (?, ?, ?)', (token_hash, owner, now()))
            db.commit()

    def owner(self, token_hash):
        with closing(self.device_db()) as db:
            row = db.execute('SELECT owner FROM devices WHERE token_hash = ?', (token_hash,)).fetchone()
        return row[0] if row else None

    def allowed(self, owner):
        with closing(self.device_db()) as db:
            return db.execute('SELECT 1 FROM devices WHERE owner = ?', (owner,)).fetchone() is not None

    def revoke(self):
        with closing(self.device_db()) as db:
            db.execute('DELETE FROM devices')
            db.commit()

    def records_db(self, source):
        if source not in SOURCES:
            raise ValueError('Invalid source')
        directory = self.root / 'records' / source
        directory.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(directory / 'entries.sqlite3', timeout=4)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS records ('
                       'id TEXT NOT NULL, owner TEXT NOT NULL, body TEXT NOT NULL,'
                       'saved_at TEXT NOT NULL, PRIMARY KEY(id, owner))')
            return db
        except Exception:
            db.close()
            raise

    def save(self, source, owner, rid, body):
        encoded = json.dumps(body, ensure_ascii=False, sort_keys=True)
        with closing(self.records_db(source)) as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT body, saved_at FROM records WHERE id = ? AND owner = ?',
                             (rid, owner)).fetchone()
            if old is not None and old[0] != encoded:
                raise Problem('record_conflict', 409)
            saved_at = old[1] if old else now()
            if old is None:
                db.execute('INSERT INTO records VALUES (?, ?, ?, ?)', (rid, owner, encoded, saved_at))
            db.commit()
        return dict(body, id=rid, data_source=source, saved_at=saved_at)

    def export_records(self, path):
        # A single read per group avoids offset shifts while the phone saves records.
        groups = {source: self.records(source, limit=-1) for source in sorted(SOURCES)}
        encoded = json.dumps({'schema': 4, 'groups': groups}, ensure_ascii=False, indent=2).encode('utf-8')
        atomic_write(Path(path), encoded)

    def records(self, source, owner=None, *, limit=500, offset=0):
        with closing(self.records_db(source)) as db:
            if owner is None:
                rows = db.execute('SELECT id, body, saved_at FROM records ORDER BY saved_at DESC, rowid DESC '
                                  'LIMIT ? OFFSET ?', (limit, offset)).fetchall()
            else:
                rows = db.execute('SELECT id, body, saved_at FROM records WHERE owner = ? '
                                  'ORDER BY saved_at DESC, rowid DESC LIMIT ? OFFSET ?',
                                  (owner, limit, offset)).fetchall()
        return [dict(json.loads(body), id=rid, data_source=source, saved_at=saved)
                for rid, body, saved in rows]


def token_hash(token):
    return hashlib.sha256(token.encode('ascii')).hexdigest()
