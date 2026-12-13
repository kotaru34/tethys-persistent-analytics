"""Run against the disposable PostgreSQL CI service after native smoke."""
import os,tempfile
from pathlib import Path
import psycopg
from ops.pg_maintenance import backup,verify,restore_test
def main():
    if os.environ.get("TETHYS_DISPOSABLE_PG")!="yes":raise SystemExit("fixture only")
    os.environ.update(PGHOST="127.0.0.1",PGPORT="5432",PGUSER="tethys",PGPASSWORD="fixture",PGDATABASE="tethys_ci")
    with psycopg.connect(autocommit=True) as db:
        db.execute("CREATE DATABASE tethys_ci_restore TEMPLATE template0")
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"backup.dump";info=backup(path)
        assert info==verify(path)
        report=restore_test(path,"tethys_ci_restore")
        assert report["restored"]
        with psycopg.connect(dbname="tethys_ci_restore") as db:
            assert db.execute("SELECT count(*) FROM public.tethys_usage_record").fetchone()[0]==2
            assert db.execute("SELECT count(*) FROM public.tethys_analytics_reset WHERE user_id='u'").fetchone()[0]==1
        try:restore_test(path,"tethys_ci")
        except ValueError:pass
        else:raise AssertionError("restore to source permitted")
        try:restore_test(path,"tethys_ci_restore")
        except RuntimeError:pass
        else:raise AssertionError("restore to populated target permitted")
    print("PASS: actual PostgreSQL archive restore with retained analytics and reset state")
if __name__=="__main__":main()
