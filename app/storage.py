import sqlite3
from typing import List

class TweaksCache:
    def __init__(self, db_path: str):
        self.conn = sqlite3.connect(db_path)
        self.create_tables()

    def create_tables(self):
        with self.conn:
            self.conn.execute("CREATE TABLE IF NOT EXISTS tweaks (tx_hash TEXT PRIMARY KEY, block_hash TEXT, height INTEGER, tweak TEXT)")
            self.conn.execute("CREATE TABLE IF NOT EXISTS scanned_blocks (height INTEGER PRIMARY KEY, block_hash TEXT)")
            self.conn.execute("CREATE TABLE IF NOT EXISTS utxos (tx_hash TEXT, vout INTEGER, value INTEGER, script_pubkey TEXT, height INTEGER, PRIMARY KEY (tx_hash, vout))")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_tweaks_height ON tweaks(height)")

    def get_scanned_ranges(self, start: int, end: int) -> List[int]:
        cur = self.conn.execute("SELECT height FROM scanned_blocks WHERE height BETWEEN ? AND ?", (start, end))
        return [row[0] for row in cur.fetchall()]

    def get_tweaks(self, start: int, end: int) -> List[dict]:
        cur = self.conn.execute("SELECT height, block_hash, tx_hash, tweak FROM tweaks WHERE height BETWEEN ? AND ? ORDER BY height, tx_hash", (start, end))
        return [{"height": r[0], "block_hash": r[1], "tx_hash": r[2], "tweak": r[3]} for r in cur.fetchall()]

    def get_tweak(self, tx_hash: str) -> str:
        cur = self.conn.execute("SELECT tweak FROM tweaks WHERE tx_hash = ?", (tx_hash,))
        row = cur.fetchone()
        return row[0] if row else None

    def save_tweaks(self, tweaks: List[dict]):
        if not tweaks: return
        data = [(t['tx_hash'], t['block_hash'], t['height'], t['tweak']) for t in tweaks]
        with self.conn:
            self.conn.executemany("INSERT OR IGNORE INTO tweaks (tx_hash, block_hash, height, tweak) VALUES (?, ?, ?, ?)", data)

    def mark_blocks_scanned(self, heights: List[int]):
        if not heights: return
        data = [(h, "") for h in heights]
        with self.conn:
            self.conn.executemany("INSERT OR IGNORE INTO scanned_blocks (height, block_hash) VALUES (?, ?)", data)

    def save_utxo(self, tx_hash, vout, value, script_pubkey, height):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO utxos (tx_hash, vout, value, script_pubkey, height) VALUES (?, ?, ?, ?, ?)", (tx_hash, vout, value, script_pubkey, height))

    def get_utxos(self):
        cur = self.conn.execute("SELECT tx_hash, vout, value, script_pubkey, height FROM utxos")
        return [{"tx_hash": r[0], "vout": r[1], "value": r[2], "script_pubkey": r[3], "height": r[4]} for r in cur.fetchall()]

    def wipe(self):
        with self.conn:
            self.conn.execute("DELETE FROM tweaks")
            self.conn.execute("DELETE FROM scanned_blocks")
            self.conn.execute("DELETE FROM utxos")
