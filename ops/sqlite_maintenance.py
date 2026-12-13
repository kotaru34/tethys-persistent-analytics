"""Verified SQLite snapshots, offline migration and non-destructive restore.

No Docker or service manipulation. The operator must stop every writer for
cutover and must not overwrite live files with a historical snapshot.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path
from contextlib import closing
from open_webui_extension.cutover import activate

def digest(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def readonly(path):
    p=Path(path).resolve(strict=True)
    return sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=30)

def integrity(db):
    result=db.execute("PRAGMA integrity_check").fetchall()
    if result!=[("ok",)]:raise RuntimeError("SQLite integrity check failed")

def secure_new(path):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    os.close(fd)

def sync(path):
    with open(path,"rb") as f:os.fsync(f.fileno())
    fd=os.open(Path(path).parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def snapshot(source,target):
    source=Path(source).resolve(strict=True);target=Path(target).absolute()
    if not source.is_file() or source==target.resolve():raise ValueError("separate backup required")
    secure_new(target)
    try:
        with closing(readonly(source)) as src,closing(sqlite3.connect(target)) as dst:
            src.backup(dst);integrity(dst)
            # Ensure the backup is a standalone DB, not dependent on WAL files.
            if dst.execute("PRAGMA journal_mode=DELETE").fetchone()[0]!="delete":
                raise RuntimeError("backup journal mode not standalone")
        sync(target)
        return {"sha256":digest(target),"bytes":target.stat().st_size,"created_at":int(time.time())}
    except BaseException:
        target.unlink(missing_ok=True)
        raise

def manifest_file(path):
    return Path(str(path)+".json")

def write_manifest(path,data):
    manifest=manifest_file(path)
    fd=os.open(manifest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:
        json.dump({"format":1,**data},f,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
    sync(manifest)

def backup(source,target):
    if manifest_file(target).exists():raise FileExistsError("manifest already exists")
    info=snapshot(source,target)
    write_manifest(target,info)
    return {"format":1,**info}

def verify(path):
    p=Path(path)
    info=json.loads(manifest_file(p).read_text())
    if info.get("format")!=1 or info.get("sha256")!=digest(p) or info.get("bytes")!=p.stat().st_size:
        raise RuntimeError("backup manifest mismatch")
    with closing(readonly(p)) as db:integrity(db)
    return info

def migrate(source,target):
    # Backup first; retain it even if a later migration fails. CP01 install
    # and CP03 cutover use separate transactions: failure requires inspection
    # and must not be followed by a production restart.
    info=backup(source,target)
    verify(target)
    with closing(sqlite3.connect(Path(source).resolve(strict=True),timeout=30)) as db:
        integrity(db);activate(db);integrity(db)
    return info

def restore(backup_path,new_path):
    verify(backup_path)
    # Never overwrite any existing DB or sidecar. Restore to a new path only.
    for suffix in ("","-wal","-shm","-journal"):
        if Path(str(new_path)+suffix).exists():raise FileExistsError("restore target or sidecar exists")
    return snapshot(backup_path,new_path)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    for name in ("backup","migrate","restore"):
        a=sub.add_parser(name);a.add_argument("source",type=Path);a.add_argument("target",type=Path)
        if name=="migrate":a.add_argument("--offline-confirmed",action="store_true",required=True)
    a=sub.add_parser("verify");a.add_argument("source",type=Path)
    args=p.parse_args()
    fn={"backup":backup,"migrate":migrate,"restore":restore,"verify":verify}[args.action]
    data=fn(args.source) if args.action=="verify" else fn(args.source,args.target)
    print(json.dumps(data,sort_keys=True))
if __name__=="__main__":main()
