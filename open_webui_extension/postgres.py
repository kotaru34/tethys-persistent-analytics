"""Offline transactional cutover for an existing PostgreSQL OWUI database.

Requires psycopg 3, a verified backup and stopped OWUI writers. Uses the public
schema only. Never creates or alters an upstream chat table.
"""
import os
import time
from .ledger import COUNTERS

TABLES=(
"""CREATE TABLE IF NOT EXISTS public.tethys_analytics_message (
 id TEXT PRIMARY KEY, chat_id TEXT NOT NULL,user_id TEXT,role TEXT NOT NULL,
 model_id TEXT,created_at BIGINT,usage JSON,meta JSON,output JSON)""",
"""CREATE TABLE IF NOT EXISTS public.tethys_analytics_state(key TEXT PRIMARY KEY,value TEXT NOT NULL)""",
"""CREATE TABLE IF NOT EXISTS public.tethys_analytics_reset(user_id TEXT PRIMARY KEY,cutoff BIGINT NOT NULL)""",
"""CREATE TABLE IF NOT EXISTS public.tethys_analytics_chat_record(id TEXT PRIMARY KEY,user_id TEXT,internal INTEGER NOT NULL)""",
"""CREATE TABLE IF NOT EXISTS public.tethys_legacy_usage(id TEXT PRIMARY KEY,user_id TEXT,chat_id TEXT,model_id TEXT,created_at BIGINT,usage JSON)""",
"""CREATE TABLE IF NOT EXISTS public.tethys_generation_event(event_id TEXT PRIMARY KEY,user_id TEXT,model_id TEXT,chat_id TEXT,
 task TEXT,started_at BIGINT NOT NULL,status TEXT NOT NULL,elapsed_ms BIGINT,ttft_ms BIGINT,usage JSON)""",
)
FUNCTIONS=(
"""CREATE OR REPLACE FUNCTION public.tethys_safe_usage(v jsonb) RETURNS json
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
 SELECT json_object_agg(key,value) FROM jsonb_each(CASE WHEN jsonb_typeof(v)='object' THEN v ELSE '{}'::jsonb END)
 WHERE key IN (COUNTERS_PLACEHOLDER) AND CASE WHEN jsonb_typeof(value)='number'
 THEN (value#>>'{}')::numeric BETWEEN 0 AND 9223372036854775807 ELSE false END
$$""".replace("COUNTERS_PLACEHOLDER",",".join("'"+k+"'" for k in COUNTERS)),
"""CREATE OR REPLACE FUNCTION public.tethys_safe_meta(v jsonb) RETURNS json
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
 SELECT CASE WHEN jsonb_typeof(v->'model_name')='string'
 THEN json_build_object('model_name',left(v->>'model_name',256)) END
$$""",
"""CREATE OR REPLACE FUNCTION public.tethys_safe_tools(o jsonb,m jsonb) RETURNS json
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
 WITH RECURSIVE walk(j) AS (
   SELECT x FROM (VALUES(o),(m)) AS root(x)
   UNION ALL
   SELECT child.v FROM walk CROSS JOIN LATERAL (
     SELECT value AS v FROM jsonb_array_elements(CASE WHEN jsonb_typeof(j)='array' THEN j ELSE '[]'::jsonb END)
     UNION ALL SELECT value AS v FROM jsonb_each(CASE WHEN jsonb_typeof(j)='object' THEN j ELSE '{}'::jsonb END)
        WHERE key IN ('tool_calls','tools','output','meta')
   ) child WHERE jsonb_typeof(child.v) IN ('array','object')
 ), names(n) AS (
   SELECT CASE WHEN jsonb_typeof(j->'name')='string' THEN j->>'name'
          WHEN jsonb_typeof(j->'tool_name')='string' THEN j->>'tool_name' END
   FROM walk WHERE j->>'type' LIKE '%tool%' OR j->>'type' IN ('function_call','function_call_output')
   UNION ALL SELECT j#>>'{function,name}' FROM walk
   WHERE jsonb_typeof(j#>'{function,name}')='string' AND
         (j->>'type' LIKE '%tool%' OR j->>'type' IN ('function_call','function_call_output'))
 ) SELECT coalesce(json_agg(json_build_object('type','tool_call','name',btrim(n))),'[]'::json)
 FROM names WHERE length(btrim(n)) BETWEEN 1 AND 128
$$""",
"""CREATE OR REPLACE FUNCTION public.tethys_reset_allows(uid text,stamp bigint) RETURNS boolean
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,public AS $$
BEGIN
 IF uid IS NULL THEN RETURN true; END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('tethys-usage:'||uid,0));
 RETURN NOT EXISTS(SELECT 1 FROM public.tethys_analytics_reset
  WHERE user_id=uid AND (CASE WHEN stamp>10000000000 THEN stamp/1000.0 ELSE coalesce(stamp,0) END)<cutoff);
END $$""",
"""CREATE OR REPLACE FUNCTION public.tethys_capture_message() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
BEGIN
 IF public.tethys_reset_allows(NEW.user_id,NEW.created_at) THEN
 INSERT INTO public.tethys_analytics_message AS retained(id,chat_id,user_id,role,model_id,created_at,usage,meta,output)
 VALUES(NEW.id,NEW.chat_id,NEW.user_id,NEW.role,NEW.model_id,NEW.created_at,
 public.tethys_safe_usage(NEW.usage::jsonb),public.tethys_safe_meta(NEW.meta::jsonb),
 public.tethys_safe_tools(NEW.output::jsonb,NEW.meta::jsonb))
 ON CONFLICT(id) DO UPDATE SET model_id=coalesce(excluded.model_id,retained.model_id),
 usage=coalesce(excluded.usage,retained.usage),meta=coalesce(excluded.meta,retained.meta),
 output=CASE WHEN excluded.output::jsonb='[]'::jsonb THEN retained.output ELSE excluded.output END;
 END IF;
 RETURN NEW;
END $$""",
"""CREATE OR REPLACE FUNCTION public.tethys_capture_chat() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
BEGIN
 IF public.tethys_reset_allows(NEW.user_id,NEW.created_at) THEN
 INSERT INTO public.tethys_analytics_chat_record(id,user_id,internal)
 VALUES(NEW.id,NEW.user_id,CASE WHEN NEW.meta::jsonb->'internal'='true'::jsonb THEN 1 ELSE 0 END)
 ON CONFLICT(id) DO UPDATE SET user_id=excluded.user_id,internal=excluded.internal;
 END IF;
 RETURN NEW;
END $$""",
)

def activate(conn):
    """Call on an idle psycopg connection. All changes rollback on failure."""
    with conn.transaction():
        with conn.cursor() as c:
            c.execute("SET LOCAL search_path=public,pg_catalog")
            c.execute("LOCK TABLE public.chat,public.chat_message IN SHARE ROW EXCLUSIVE MODE")
            for sql in TABLES+FUNCTIONS:c.execute(sql)
            c.execute("SELECT value FROM public.tethys_analytics_state WHERE key='schema_version'")
            version=c.fetchone()
            if version and version[0]!="1":raise RuntimeError("unsupported schema version")
            c.execute("SELECT value FROM public.tethys_analytics_state WHERE key='generation_cutover'")
            if c.fetchone() is None:
                c.execute("SELECT 1 FROM public.tethys_generation_event LIMIT 1")
                if c.fetchone():raise RuntimeError("preexisting generation records require reconciliation")
                c.execute("""INSERT INTO public.tethys_analytics_message
                 SELECT id,chat_id,user_id,role,model_id,created_at,public.tethys_safe_usage(usage::jsonb),
                 public.tethys_safe_meta(meta::jsonb),public.tethys_safe_tools(output::jsonb,meta::jsonb)
                 FROM public.chat_message ON CONFLICT(id) DO NOTHING""")
                c.execute("""INSERT INTO public.tethys_legacy_usage
                  SELECT id,user_id,chat_id,model_id,created_at,usage FROM public.tethys_analytics_message
                  WHERE role='assistant' AND usage IS NOT NULL""")
                c.execute("""INSERT INTO public.tethys_analytics_chat_record
                  SELECT chat_id,min(user_id),0 FROM public.tethys_analytics_message GROUP BY chat_id
                  ON CONFLICT(id) DO NOTHING""")
                c.execute("""INSERT INTO public.tethys_analytics_chat_record
                  SELECT id,user_id,CASE WHEN meta::jsonb->'internal'='true'::jsonb THEN 1 ELSE 0 END FROM public.chat
                  ON CONFLICT(id) DO UPDATE SET user_id=excluded.user_id,internal=excluded.internal""")
                c.execute("INSERT INTO public.tethys_analytics_state VALUES('generation_cutover',%s)",(str(int(time.time())),))
            c.execute("INSERT INTO public.tethys_analytics_state VALUES('schema_version','1') ON CONFLICT(key) DO NOTHING")
            c.execute("""CREATE OR REPLACE VIEW public.tethys_usage_record AS
              SELECT 'legacy:'||id AS id,user_id,chat_id,model_id,created_at,usage FROM public.tethys_legacy_usage
              UNION ALL SELECT 'event:'||event_id,user_id,chat_id,model_id,started_at,usage
                FROM public.tethys_generation_event WHERE status<>'started' AND usage IS NOT NULL""")
            for table,trigger,fn in [("chat_message","tethys_capture_message_trigger","tethys_capture_message"),("chat","tethys_capture_chat_trigger","tethys_capture_chat")]:
                c.execute(f"DROP TRIGGER IF EXISTS {trigger} ON public.{table}")
                c.execute(f"CREATE TRIGGER {trigger} AFTER INSERT OR UPDATE ON public.{table} FOR EACH ROW EXECUTE FUNCTION public.{fn}()")
            for table,suffix,cols in [("tethys_analytics_message","user_date","user_id,created_at"),("tethys_analytics_message","model_date","model_id,created_at"),
                ("tethys_analytics_message","chat","chat_id"),("tethys_analytics_chat_record","user","user_id"),
                ("tethys_legacy_usage","date","created_at"),("tethys_generation_event","date","started_at"),("tethys_generation_event","user_date","user_id,started_at")]:
                c.execute(f"CREATE INDEX IF NOT EXISTS {table}_{suffix} ON public.{table}({cols})")

def main():
    import argparse
    import psycopg
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--offline-confirmed",action="store_true",required=True)
    p.add_argument("--backup-verified",action="store_true",required=True)
    p.parse_args()
    dsn=os.environ.get("TETHYS_MIGRATION_DSN")
    if not dsn:p.error("TETHYS_MIGRATION_DSN required (do not put credentials in command line)")
    with psycopg.connect(dsn) as conn:activate(conn)
    print("PostgreSQL cutover committed; no upstream chat rows modified.")
if __name__=="__main__":main()
