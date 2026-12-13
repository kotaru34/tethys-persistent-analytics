"""Offline PostgreSQL backup/restore rehearsal and guarded migration.

Use libpq PG* environment (or PGSERVICE / PGPASSFILE). No credentials in
arguments, manifests or logs. Restore is permitted only to a separate empty
database on the selected server. Never replaces or drops an existing DB.
"""
import argparse,json,os,re,subprocess,time
from pathlib import Path
from .sqlite_maintenance import digest,secure_new,sync,write_manifest,manifest_file

def database(name):
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,62}",name):
        raise ValueError("explicit database name required, not a connection string")
    return name

def source_name():
    return database(os.environ.get("PGDATABASE"))

def run(args):
    p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
    if p.returncode:raise RuntimeError(args[0]+" failed; inspect local PostgreSQL/client configuration privately")

def require_client_major(name):
    import psycopg
    with psycopg.connect(dbname=name) as db:
        major=db.info.server_version//10000
    for cmd in ("pg_dump","pg_restore"):
        output=subprocess.check_output([cmd,"--version"],text=True)
        match=re.search(r"PostgreSQL\)\s+(\d+)",output)
        if not match or int(match.group(1))!=major:
            raise RuntimeError(f"{cmd} must match PostgreSQL server major {major}")
    return major

def backup(target):
    name=source_name();target=Path(target)
    major=require_client_major(name)
    if manifest_file(target).exists():raise FileExistsError("manifest already exists")
    secure_new(target)
    try:
        run(["pg_dump","--no-password","--format=custom","--dbname="+name,"--file="+str(target)])
        run(["pg_restore","--list",str(target)])
        sync(target)
        info={"kind":"postgresql-custom","source_database":name,"server_major":major,"sha256":digest(target),
              "bytes":target.stat().st_size,"created_at":int(time.time())}
        write_manifest(target,info)
        return {"format":1,**info}
    except BaseException:
        target.unlink(missing_ok=True)
        raise

def verify(path):
    p=Path(path)
    info=json.loads(manifest_file(p).read_text())
    if info.get("format")!=1 or info.get("kind")!="postgresql-custom" or info.get("sha256")!=digest(p) or info.get("bytes")!=p.stat().st_size:
        raise RuntimeError("archive manifest mismatch")
    database(info.get("source_database"))
    run(["pg_restore","--list",str(p)])
    return info

def restore_test(path,scratch):
    import psycopg
    info=verify(path);scratch=database(scratch)
    if scratch in (source_name(),info["source_database"]):raise ValueError("scratch must differ from source")
    if require_client_major(scratch)!=info.get('server_major'):
        raise RuntimeError('archive and restore server major must match')
    with psycopg.connect(dbname=scratch) as db:
        with db.cursor() as c:
            c.execute("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_%'
                AND c.relkind IN ('r','p','v','m','S','f')""")
            if c.fetchone()[0]:raise RuntimeError("restore target is not empty")
    # Keep restore atomic and avoid changing ownership/ACL in the rehearsal DB.
    run(["pg_restore","--no-password","--exit-on-error","--single-transaction","--no-owner","--no-acl",
         "--dbname="+scratch,str(Path(path))])
    with psycopg.connect(dbname=scratch) as db:
        with db.cursor() as c:
            c.execute("SELECT to_regclass('public.chat'),to_regclass('public.chat_message')")
            if not all(c.fetchone()):raise RuntimeError("restored archive does not contain OWUI chat schema")
            c.execute("SELECT count(*) FROM public.chat");chats=c.fetchone()[0]
            c.execute("SELECT count(*) FROM public.chat_message");messages=c.fetchone()[0]
    return {"restored":True,"chats":chats,"messages":messages}

def migrate(target,scratch):
    import psycopg
    from open_webui_extension.postgres import activate
    # Operator must stop all writers before this sequence.
    info=backup(target)
    counts=restore_test(target,scratch)
    with psycopg.connect(dbname=source_name()) as db:
        with db.cursor() as c:
            c.execute("SELECT count(*) FROM public.chat");chats=c.fetchone()[0]
            c.execute("SELECT count(*) FROM public.chat_message");messages=c.fetchone()[0]
        if (chats,messages)!=(counts["chats"],counts["messages"]):
            raise RuntimeError("restored counts differ; migration refused")
        db.commit()
        activate(db)
    return {"backup":info,"rehearsal":counts,"migrated":True}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    for name in ("backup","verify","restore-test","migrate"):
        a=sub.add_parser(name);a.add_argument("archive",type=Path)
        if name in ("restore-test","migrate"):
            a.add_argument("--scratch",required=True)
            a.add_argument("--scratch-confirmed-empty",action="store_true",required=True)
        if name=="migrate":a.add_argument("--offline-confirmed",action="store_true",required=True)
    a=p.parse_args()
    if a.action=="backup":result=backup(a.archive)
    elif a.action=="verify":result=verify(a.archive)
    elif a.action=="restore-test":result=restore_test(a.archive,a.scratch)
    else:result=migrate(a.archive,a.scratch)
    print(json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
