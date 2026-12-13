"""SQLite retention migration for Open WebUI 0.14.0 (offline maintenance only).

Stores a strictly reduced message projection. No prompts, answers, titles,
attachments, error bodies, tool arguments or tool results are copied.
"""
import argparse
import sqlite3
from pathlib import Path

TABLE = 'tethys_analytics_message'
FIELDS = ('id', 'chat_id', 'user_id', 'role', 'model_id', 'created_at', 'usage', 'meta', 'output')
COUNTERS = ('input_tokens', 'output_tokens', 'total_tokens', 'prompt_tokens', 'completion_tokens',
            'prompt_eval_count', 'eval_count', 'cache_read_input_tokens', 'cache_creation_input_tokens',
            'reasoning_tokens', 'cached_tokens', 'total_duration', 'load_duration', 'prompt_eval_duration',
            'eval_duration', 'prompt_ms', 'predicted_ms', 'prompt_per_second', 'predicted_per_second')


def valid_json(expr):
    return f"CASE WHEN json_valid({expr}) THEN {expr} ELSE '{{}}' END"


def numeric_json(expr):
    # json_group_object omits unknown fields and preserves measured zeros.
    keys = ','.join("'" + k + "'" for k in COUNTERS)
    return f"(SELECT CASE WHEN count(*)=0 THEN NULL ELSE json_group_object(key,value) END FROM json_each({valid_json(expr)}) WHERE key IN ({keys}) AND type IN ('integer','real') AND value>=0)"


def model_meta(expr):
    safe = valid_json(expr)
    return f"CASE WHEN json_type({safe},'$.model_name')='text' THEN json_object('model_name',substr(json_extract({safe},'$.model_name'),1,256)) ELSE NULL END"


def tools(output, meta):
    # Match the upstream walk's allowed branches; only tool names, never payloads.
    # Recursive CTE walks arrays and the specific child keys used by OWUI.
    return f"""(WITH RECURSIVE walk(j) AS (
        SELECT {valid_json(output)} UNION ALL SELECT {valid_json(meta)}
        UNION ALL SELECT e.value FROM walk, json_each(walk.j) e
        WHERE e.type IN ('array','object') AND (json_type(walk.j)='array' OR e.key IN ('tool_calls','tools','output','meta'))
    ), names(n) AS (
        SELECT coalesce(json_extract(j,'$.name'),json_extract(j,'$.tool_name')) FROM walk
        WHERE json_type(j)='object' AND (instr(coalesce(json_extract(j,'$.type'),''),'tool')>0 OR json_extract(j,'$.type') IN ('function_call','function_call_output'))
        UNION ALL SELECT json_extract(j,'$.function.name') FROM walk
        WHERE json_type(j)='object' AND (instr(coalesce(json_extract(j,'$.type'),''),'tool')>0 OR json_extract(j,'$.type') IN ('function_call','function_call_output'))
    ) SELECT json_group_array(json_object('type','tool_call','name',trim(n))) FROM names WHERE typeof(n)='text' AND length(trim(n)) BETWEEN 1 AND 128)"""


def projection(prefix):
    p = lambda k: prefix + '.' + k
    return ', '.join([*(p(k) for k in FIELDS[:6]), numeric_json(p('usage')), model_meta(p('meta')), tools(p('output'),p('meta'))])


def install(conn):
    """Transactional, repeatable migration; requires no active OWUI writers."""
    if conn.in_transaction:
        raise RuntimeError('use a dedicated connection outside a transaction')
    from open_webui_extension.generation import EVENT_SCHEMA
    from open_webui_extension.reset import RESET_SCHEMA, guard
    conn.execute('BEGIN IMMEDIATE')
    try:
        cols = {r[1] for r in conn.execute('PRAGMA table_info(chat_message)')}
        if not set(FIELDS) <= cols:
            raise RuntimeError('unexpected OWUI chat_message schema; refusing migration')
        conn.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
            id TEXT PRIMARY KEY NOT NULL, chat_id TEXT NOT NULL, user_id TEXT, role TEXT NOT NULL,
            model_id TEXT, created_at INTEGER, usage JSON, meta JSON, output JSON
        )''')
        conn.execute('CREATE TABLE IF NOT EXISTS tethys_analytics_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        version=conn.execute("SELECT value FROM tethys_analytics_state WHERE key='schema_version'").fetchone()
        if version and version[0]!='1':
            raise RuntimeError('unsupported analytics schema version')
        for name, keys in [('user_date','user_id,created_at'),('model_date','model_id,created_at'),('chat','chat_id')]:
            conn.execute(f'CREATE INDEX IF NOT EXISTS tethys_analytics_{name} ON {TABLE} ({keys})')
        conn.execute(EVENT_SCHEMA)
        conn.execute(RESET_SCHEMA)
        conn.execute('CREATE INDEX IF NOT EXISTS tethys_generation_user_date ON tethys_generation_event(user_id,started_at)')
        # Seed only once. Running the installer again must not resurrect a reset.
        if version is None:
            conn.execute(f'INSERT INTO {TABLE} ({",".join(FIELDS)}) SELECT {projection("m")} FROM chat_message m')
            conn.execute("INSERT INTO tethys_analytics_state VALUES ('schema_version','1')")
        # Preserve the last recorded usage across transient null updates. No DELETE trigger.
        # Explicit reset is not implemented in this first package; do not delete the ledger manually.
        for event in ('INSERT','UPDATE'):
            name=f'tethys_analytics_after_{event.lower()}'
            conn.execute(f'DROP TRIGGER IF EXISTS {name}')
            conn.execute(f'''CREATE TRIGGER {name} AFTER {event} ON chat_message WHEN {guard()} BEGIN
                INSERT INTO {TABLE} ({','.join(FIELDS)}) VALUES ({projection('NEW')})
                ON CONFLICT(id) DO UPDATE SET
                model_id=coalesce(excluded.model_id,{TABLE}.model_id),
                usage=coalesce(excluded.usage,{TABLE}.usage),
                meta=coalesce(excluded.meta,{TABLE}.meta),
                output=CASE WHEN excluded.output='[]' THEN {TABLE}.output ELSE excluded.output END;
            END''')
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('database',type=Path)
    p.add_argument('--backup',type=Path,required=True,help='new backup file; must not exist')
    p.add_argument('--offline-confirmed',action='store_true',required=True)
    a=p.parse_args()
    if not a.database.is_file() or a.backup.exists() or a.database.resolve()==a.backup.resolve():
        p.error('database must exist and backup must be a new separate path')
    # SQLite backup API preserves committed WAL data.
    with sqlite3.connect(a.database) as source:
        fd=a.backup.open('xb');fd.close();a.backup.chmod(0o600)
        with sqlite3.connect(a.backup) as backup:
            source.backup(backup)
            if backup.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise RuntimeError('backup failed integrity check')
        install(source)
        print('retained message records:',source.execute(f'SELECT count(*) FROM {TABLE}').fetchone()[0])

if __name__=='__main__': main()
