"""Local, versioned observations and verified compiler repairs across projects."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
import core


class History:
    def __init__(self, backend, revision, target, game, folder=None):
        self.scope=(backend,revision,target,game)
        self.path=Path(folder or core.APP_DIR)/"compatibility.sqlite3"

    def query(self, sql, args):
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with closing(sqlite3.connect(self.path,timeout=2)) as db, db:
                db.execute("""CREATE TABLE IF NOT EXISTS events(
                    id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
                    backend TEXT, revision TEXT, target TEXT, game TEXT,
                    kind TEXT, signature TEXT, value TEXT, outcome TEXT)""")
                db.execute("""CREATE INDEX IF NOT EXISTS repairs ON events
                    (backend,revision,target,kind,signature,id)""")
                return db.execute(sql,args).fetchall()
        except (OSError,sqlite3.Error):
            return []

    def record(self,kind,signature,value,outcome):
        self.query("""INSERT INTO events(backend,revision,target,game,kind,signature,value,outcome)
                     VALUES(?,?,?,?,?,?,?,?)""",(*self.scope,kind,signature,json.dumps(value),outcome))

    def prior(self,kind,signature,shared=False):
        rows=self.query("""SELECT value,outcome FROM events WHERE backend=? AND revision=?
            AND target=? AND (? OR game=?) AND kind=? AND signature=? ORDER BY id DESC LIMIT 1""",
            (*self.scope[:3],int(shared),self.scope[3],kind,signature))
        if rows and rows[0][1]=="passed":
            try:return json.loads(rows[0][0])
            except (TypeError,ValueError):pass
        return None

    def recent(self):
        return self.query("""SELECT created,target,kind,signature,outcome,
            CASE WHEN kind='diagnosis' OR kind='slice' OR kind='header' OR kind='workers' THEN value ELSE '' END FROM events
            WHERE backend=? AND revision=? AND game=? ORDER BY id DESC LIMIT 20""",
            (self.scope[0],self.scope[1],self.scope[3]))
