"""Only the REST service imports this module. One local transaction per change."""
import json
import sqlite3
from contextlib import closing

from contracts import Job, Reply


class JobStore:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, request TEXT NOT NULL, result TEXT);
              CREATE TABLE IF NOT EXISTS outbox(
                id TEXT PRIMARY KEY, body TEXT NOT NULL);
            """)

    def add(self, job: Job):
        # Transactional outbox. Both inserts succeed or neither becomes visible.
        row = (str(job.id), job.model_dump_json())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO jobs(id, request) VALUES (?, ?)", row)
            db.execute("INSERT INTO outbox(id, body) VALUES (?, ?)", row)

    def pending(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT body FROM outbox ORDER BY rowid LIMIT 20").fetchall()
            return [Job.model_validate_json(body) for (body,) in rows]

    def sent(self, key):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM outbox WHERE id=?", (str(key),))

    def finish(self, reply: Reply):
        with closing(sqlite3.connect(self.path)) as db, db:
            update = db.execute("UPDATE jobs SET result=? WHERE id=? AND result IS NULL",
                                (reply.model_dump_json(), str(reply.id)))
            return update.rowcount == 1

    def get(self, key):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT request, result FROM jobs WHERE id=?", (str(key),)).fetchone()
            if row is None:
                return None
            result = json.loads(row[1]) if row[1] else {"status": "queued"}
            return {**json.loads(row[0]), **result}
