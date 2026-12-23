"""Application checkpoint after validated tool results. Never persist temporary file paths."""
import json
import os
import re
from pathlib import Path
from uuid import uuid4
import psycopg
import time


class Store:
    def __init__(self, root, db=None):
        self.root = Path(root)
        self.db = db

    def access(self, key, value=None):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", key):
            raise ValueError("invalid key")
        if self.db:
            # Reads and key-based upserts are safe to retry after a connection failure.
            for delay in (0.0, 0.10, 0.25):
                time.sleep(delay)
                try:
                    return self._postgres(key, value)
                except psycopg.OperationalError:
                    if delay == 0.25:
                        raise
        self.root.mkdir(parents=True,exist_ok=True)
        path = self.root/(key+".json")
        if value is None:
            return json.loads(path.read_text(encoding="utf8")) if path.exists() else None
        tmp = self.root/(uuid4().hex+".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False),encoding="utf8")
        os.replace(tmp,path)

    def save(self,s):
        keys = ("task_id","thread_id","digest","question","targets","history","results","steps","tokens","retries")
        self.access("task_"+s["task_id"], {k:s[k] for k in keys})

    def _postgres(self, key, value):
        with psycopg.connect(self.db, connect_timeout=3) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS omni_runs(id text primary key, events jsonb)")
            if value is None:
                row = conn.execute("SELECT events FROM omni_runs WHERE id=%s",(key,)).fetchone()
                return row[0] if row else None
            conn.execute("INSERT INTO omni_runs VALUES (%s,%s::jsonb) ON CONFLICT(id) DO UPDATE SET events=excluded.events",
                         (key,json.dumps(value)))
        return
