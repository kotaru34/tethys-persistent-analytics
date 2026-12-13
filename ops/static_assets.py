"""Local-only preservation of known OWUI static assets on the same upstream.
Never copies the old compiled JS bundle, backend, or configuration/secrets.
"""
import argparse,hashlib,os,stat,subprocess,tempfile
from pathlib import Path
STATIC="/app/backend/open_webui/static"
SOURCE="/app/build/static"
NAMES=frozenset("""BRANDING.md favicon.ico favicon.png logo.png splash-dark.png
README.md custom.css favicon-96x96.png favicon.svg splash.png user.png
web-app-manifest-512x512.png apple-touch-icon.png site.webmanifest user-import.csv
loader.js web-app-manifest-192x192.png""".split())
def split_static(changes):
    assets=[];other=[]
    for line in changes:
        action,_,path=line.partition(" ")
        if action in ("A","C") and path.startswith(STATIC+"/") and path[len(STATIC)+1:] in NAMES:
            assets.append(path[len(STATIC)+1:])
        else:other.append(line)
    # Docker marks all existing parent directories C when a child changes.
    # Only suppress these markers when a known asset actually exists in diff.
    if assets:
        other=[line for line in other if not (line.startswith("C ") and
            (line[2:]==STATIC or STATIC.startswith(line[2:]+"/")))]
    return sorted(set(assets)),other

def run(args):
    p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False,text=True)
    if p.returncode:raise RuntimeError(args[0]+" failed during static asset preservation")
    return p.stdout.strip()
def copy_asset(cid,base,name,directory):
    if name not in NAMES:raise ValueError("unapproved static path")
    target=Path(directory)/name
    if target.exists() or target.is_symlink():raise FileExistsError(name)
    run(["docker","cp",cid+":"+base+"/"+name,str(target)])
    st=target.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_size>32*1024*1024:raise RuntimeError("unexpected static asset: "+name)
    return target
def hashes(cid,base,names):
    with tempfile.TemporaryDirectory() as d:
        return {name:hashlib.sha256(copy_asset(cid,base,name,d).read_bytes()).hexdigest() for name in names}
def verify_assets(old,new,names):
    if names and hashes(old,STATIC,names)!=hashes(new,SOURCE,names):
        raise RuntimeError("static asset content differs; prepare local static overlay before activation")

def build(container,base,tag):
    from .docker_standalone import inventory
    from .compose_activate import inspect,UPSTREAM
    old=inspect("container",container)
    report=inventory(old,run(["docker","diff",old["Id"]]).splitlines())
    if report["problems"]:raise RuntimeError("; ".join(report["problems"]))
    names=report["static_assets"]
    candidate=inspect("image",base)
    labels=candidate["Config"].get("Labels") or {}
    if labels.get("org.tethys.openwebui.revision")!=UPSTREAM:
        raise ValueError("candidate is not the pinned upstream")
    if not names:
        print("No static changes to preserve.")
        run(["docker","tag",candidate["Id"],tag]);return
    cid=run(["docker","create",candidate["Id"]])
    try:
        baseline=hashes(cid,SOURCE,names)
        with tempfile.TemporaryDirectory(prefix="tethys-static-") as d:
            root=Path(d);assets=root/"assets";assets.mkdir()
            changed=[]
            for name in names:
                file=copy_asset(old["Id"],STATIC,name,assets)
                if hashlib.sha256(file.read_bytes()).hexdigest()!=baseline[name]:
                    changed.append(name)
                else:file.unlink()
            if changed:
                # Fixed paths, no user-generated Dockerfile instructions.
                # Docker FROM accepts a local tag, not a bare content ID reliably.
                # Pin the base by a temporary local tag and verify before build.
                temporary="tethys-static-base:"+candidate["Id"].split(":")[-1]
                run(["docker","tag",candidate["Id"],temporary])
                try:
                    (root/"Dockerfile").write_text("FROM "+temporary+"\nCOPY assets/ /app/build/static/\n")
                    subprocess.run(["docker","build","--network=none","--pull=false","-t",tag,str(root)],check=True)
                finally:run(["docker","image","rm",temporary])
            else:run(["docker","tag",candidate["Id"],tag])
        check=run(["docker","create",tag])
        try:verify_assets(old["Id"],check,names)
        finally:run(["docker","rm","-v",check])
        print("STATIC_ASSETS_VERIFIED="+str(len(names))+" LOCAL_OVERLAY_FILES="+str(len(changed)))
    finally:run(["docker","rm","-v",cid])
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--container",default="open-webui");p.add_argument("--base",required=True);p.add_argument("--tag",required=True)
    a=p.parse_args();build(a.container,a.base,a.tag)
