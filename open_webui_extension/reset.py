"""Explicit per-account reset; caller owns a single DB transaction.

No chat rows are modified. A cutoff prevents updates to pre-reset records
from reintroducing history. Second-resolution source timestamps at the
reset boundary are intentionally excluded; fresh activity starts next second.
"""
import time
RESET_SCHEMA="""CREATE TABLE IF NOT EXISTS tethys_analytics_reset (
 user_id TEXT PRIMARY KEY NOT NULL, cutoff INTEGER NOT NULL
)"""
TABLES=("tethys_analytics_message","tethys_legacy_usage","tethys_generation_event","tethys_analytics_chat_record")

def guard(prefix="NEW"):
    return f"""NOT EXISTS (SELECT 1 FROM tethys_analytics_reset r
       WHERE r.user_id={prefix}.user_id AND
       (CASE WHEN {prefix}.created_at>10000000000 THEN {prefix}.created_at/1000.0
       ELSE coalesce({prefix}.created_at,0) END)<r.cutoff)"""

def reset_statements(dialect='sqlite'):
    if dialect=='postgresql':
        yield "SELECT pg_advisory_xact_lock(hashtextextended('tethys-usage:'||CAST(:user_id AS text),0))"
    elif dialect!='sqlite':raise ValueError('unsupported dialect')
    yield """INSERT INTO tethys_analytics_reset(user_id,cutoff) VALUES (:user_id,:cutoff)
      ON CONFLICT(user_id) DO UPDATE SET cutoff=max(cutoff,excluded.cutoff)""".replace("max(cutoff,", "greatest(tethys_analytics_reset.cutoff,") if dialect=="postgresql" else """INSERT INTO tethys_analytics_reset(user_id,cutoff) VALUES (:user_id,:cutoff)
      ON CONFLICT(user_id) DO UPDATE SET cutoff=max(cutoff,excluded.cutoff)"""
    for table in TABLES:
        yield f"DELETE FROM {table} WHERE user_id=:user_id"

def reset_account(conn,user_id,now=None):
    if not user_id or conn.in_transaction:raise ValueError("account and dedicated connection required")
    cutoff=int(time.time() if now is None else now)+1
    conn.execute("BEGIN IMMEDIATE")
    try:
        for stmt in reset_statements():conn.execute(stmt,{"user_id":user_id,"cutoff":cutoff})
        conn.commit()
    except BaseException:
        conn.rollback();raise
    return cutoff
