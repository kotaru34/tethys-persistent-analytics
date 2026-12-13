"""Offline SQLite cutover to frozen legacy usage + independent generation events.

Run only on a quiescent, backed-up database, before enabling capture.
The snapshot never absorbs subsequent message usage (which would double-count
provider calls). Missing provider counters remain missing, not estimated.
"""
import sqlite3
import time
from .ledger import install, TABLE
from .reset import guard

def activate(conn):
    if conn.in_transaction: raise RuntimeError("offline dedicated connection required")
    install(conn)
    conn.execute("BEGIN IMMEDIATE")
    try:
        cols={r[1] for r in conn.execute("PRAGMA table_info(chat)")}
        if not {"id","user_id","meta","created_at"}<=cols:
            raise RuntimeError("unexpected chat schema")
        conn.execute("""CREATE TABLE IF NOT EXISTS tethys_analytics_chat_record (
          id TEXT PRIMARY KEY NOT NULL, user_id TEXT, internal INTEGER NOT NULL
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS tethys_analytics_chat_record_user ON tethys_analytics_chat_record(user_id)")
        conn.execute("""CREATE TABLE IF NOT EXISTS tethys_legacy_usage (
          id TEXT PRIMARY KEY NOT NULL, user_id TEXT, chat_id TEXT, model_id TEXT,
          created_at INTEGER, usage JSON
        )""")
        for table,field in [("tethys_legacy_usage","created_at"),("tethys_generation_event","started_at")]:
            conn.execute(f"CREATE INDEX IF NOT EXISTS {table}_date ON {table}({field})")
        prior=conn.execute("SELECT value FROM tethys_analytics_state WHERE key='generation_cutover'").fetchone()
        if prior is None:
            if conn.execute("SELECT 1 FROM tethys_generation_event LIMIT 1").fetchone():
                raise RuntimeError("generation events already present; manual reconciliation required")
            conn.execute(f"""INSERT INTO tethys_legacy_usage
              SELECT id,user_id,chat_id,model_id,created_at,usage FROM {TABLE}
              WHERE role='assistant' AND usage IS NOT NULL""")
            # Retained records of chats already deleted during CP01 have no live
            # internal flag; their existence is known, their classification is not.
            conn.execute(f"""INSERT OR IGNORE INTO tethys_analytics_chat_record
              SELECT chat_id,user_id,0 FROM {TABLE} WHERE chat_id IS NOT NULL GROUP BY chat_id""")
            conn.execute("""INSERT INTO tethys_analytics_chat_record
              SELECT id,user_id,CASE WHEN json_valid(meta) THEN coalesce(json_extract(meta,'$.internal')=1,0) ELSE 0 END
              FROM chat WHERE 1 ON CONFLICT(id) DO UPDATE SET user_id=excluded.user_id,internal=excluded.internal""")
            conn.execute("INSERT INTO tethys_analytics_state VALUES('generation_cutover',?)",(str(int(time.time())),))
        for event in ("INSERT","UPDATE"):
            trigger="tethys_analytics_chat_record_"+event.lower()
            conn.execute(f"DROP TRIGGER IF EXISTS {trigger}")
            conn.execute(f"""CREATE TRIGGER {trigger} AFTER {event} ON chat WHEN {guard()} BEGIN
              INSERT INTO tethys_analytics_chat_record VALUES (NEW.id,NEW.user_id,
              CASE WHEN json_valid(NEW.meta) THEN coalesce(json_extract(NEW.meta,'$.internal')=1,0) ELSE 0 END)
              ON CONFLICT(id) DO UPDATE SET user_id=excluded.user_id,internal=excluded.internal;
              END""")
        # No chat/message FK and no delete trigger. Separate source for tokens.
        conn.execute("""CREATE VIEW IF NOT EXISTS tethys_usage_record AS
          SELECT 'legacy:'||id AS id, user_id, chat_id, model_id, created_at, usage
          FROM tethys_legacy_usage
          UNION ALL
          SELECT 'event:'||event_id, user_id, chat_id, model_id, started_at, usage
          FROM tethys_generation_event WHERE status<>'started' AND usage IS NOT NULL""")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise

def main():
    import argparse
    from pathlib import Path
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("database",type=Path);p.add_argument("--backup",type=Path,required=True)
    p.add_argument("--offline-confirmed",action="store_true",required=True)
    a=p.parse_args()
    if not a.database.is_file() or a.backup.exists() or a.database.resolve()==a.backup.resolve():
        p.error("database must exist; backup must be new and separate")
    with sqlite3.connect(a.database) as db:
        with a.backup.open("xb"):pass
        a.backup.chmod(0o600)
        with sqlite3.connect(a.backup) as backup:
            db.backup(backup)
            if backup.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise RuntimeError("backup integrity check failed")
        activate(db)
        print("Cutover schema installed; enable instrumented image before resuming writes.")
if __name__=="__main__":main()
