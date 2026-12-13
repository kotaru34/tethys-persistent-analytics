"""Version-guarded OWUI source overlay. Does not modify checkout."""
import argparse,hashlib,shutil
from pathlib import Path

TARGETS={
"backend/open_webui/utils/chat.py":("e05c7ee110aba5b50e6e591b854b8292032413bc","async def generate_chat_completion(","from open_webui.tethys_energy.owui_capture import capture_energy\n\n\n@capture_energy\nasync def generate_chat_completion("),
"backend/open_webui/main.py":("6fd8bd9ef82fcb4d0411219e86725dd0beb8bb0d","app.include_router(users.router, prefix='/api/v1/users', tags=['users'])","from open_webui.tethys_energy.owui_router import router as tethys_energy_router\napp.include_router(tethys_energy_router, prefix='/api/v1/tethys-energy', tags=['tethys-energy'])\napp.include_router(users.router, prefix='/api/v1/users', tags=['users'])"),
"src/lib/components/chat/Settings/Usage.svelte":("cb04eba95466578a37181ff516f64581d3f1df4f",'<div class="scrollbar-hover min-h-0 flex-1 overflow-y-auto pe-1.5">','<div class="scrollbar-hover min-h-0 flex-1 overflow-y-auto pe-1.5">\n\t\t\t<NativeEnergy />'),
"src/lib/components/admin/Analytics/Dashboard.svelte":("bb0c696f6ec8b57018f45c0df498fc6f05218a1e","<!-- Model Details Modal -->","<NativeEnergy admin={true} />\n\t<!-- Model Details Modal -->"),
}
def blob(data):return hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()
def patch(checkout,out):
    edits={}
    for file,(sha,anchor,replacement) in TARGETS.items():
        raw=(checkout/file).read_bytes()
        if blob(raw)!=sha: raise ValueError("unsupported source: "+file)
        s=raw.decode()
        if s.count(anchor)!=1: raise ValueError("changed anchor: "+file)
        s=s.replace(anchor,replacement)
        if file.endswith(".svelte"):
            s=s.replace('<script lang="ts">','<script lang="ts">\n\timport NativeEnergy from \'$lib/components/tethys/NativeEnergy.svelte\';',1)
        if file.endswith(".py"): compile(s,file,"exec")
        edits[file]=s
    if out.exists():raise ValueError("output must not exist")
    for file,s in edits.items():
        dst=out/file;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_text(s)
    root=Path(__file__).parent
    dst=out/"backend/open_webui/tethys_energy";dst.mkdir(parents=True)
    for name in ("__init__.py","accounting.py","store.py","owui_capture.py","owui_router.py"):
        shutil.copyfile(root/name,dst/name)
    dst=out/"src/lib/components/tethys/NativeEnergy.svelte";dst.parent.mkdir(parents=True)
    shutil.copyfile(root/"NativeEnergy.svelte",dst)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("checkout",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args();patch(a.checkout,a.output)
