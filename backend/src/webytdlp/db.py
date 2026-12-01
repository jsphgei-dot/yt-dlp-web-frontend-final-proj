"""History Entries and settings in one sqlite file"""

import json
import sqlite3
from datetime import datetime, timezone

DEFAULT_SETTINGS = {
    'destination': 'Music',
    'concurrency': 2,
    'argv': None,
}


class Store:
    def __init__(self, path):
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                source TEXT NOT NULL,
                status TEXT NOT NULL,
                path TEXT,
                error TEXT,
                finished_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL);
        ''')

    def add_history(self, title, source, status, path=None, error=None):
        self.conn.execute(
            'INSERT INTO history (title, source, status, path, error, finished_at) VALUES (?, ?, ?, ?, ?, ?)',
            (title, source, status, path, error, datetime.now(timezone.utc).isoformat()),
        )

    def list_history(self, query=''):
        cleaned = (query or '').strip().lower()
        if cleaned:
            rows = self.conn.execute(
                'SELECT * FROM history WHERE LOWER(title) LIKE ? ORDER BY id DESC',
                (f'%{cleaned}%',),
            )
        else:
            rows = self.conn.execute('SELECT * FROM history ORDER BY id DESC')
        return [dict(row) for row in rows]

    def get_history(self, entry_id):
        row = self.conn.execute('SELECT * FROM history WHERE id = ?', (entry_id,)).fetchone()
        return dict(row) if row else None

    def delete_history(self, entry_id):
        self.conn.execute('DELETE FROM history WHERE id = ?', (entry_id,))

    def get_settings(self):
        row = self.conn.execute('SELECT value FROM settings WHERE id = 1').fetchone()
        return {**DEFAULT_SETTINGS, **json.loads(row['value'])} if row else dict(DEFAULT_SETTINGS)

    def put_settings(self, settings):
        self.conn.execute('INSERT OR REPLACE INTO settings (id, value) VALUES (1, ?)', (json.dumps(settings),))
