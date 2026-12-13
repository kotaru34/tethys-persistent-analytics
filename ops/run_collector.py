"""Systemd entry point. No shell expansion or arbitrary command execution."""
import os,sys,re
from energy.collector import main

def arguments(env):
    gpu=env["TETHYS_GPU_UUID"]
    if not re.fullmatch(r"GPU-[a-fA-F0-9-]+",gpu):raise ValueError("invalid GPU UUID")
    args=["collector","--db","/var/lib/tethys-energy/energy.db","--gpu",gpu,
          "--idle-w",env.get("TETHYS_IDLE_W","28"),"--interval",env.get("TETHYS_SAMPLE_SECONDS","2")]
    args.extend(["--method",env.get("TETHYS_ENERGY_METHOD","auto")])
    adaptive=env.get("TETHYS_ADAPTIVE_IDLE","false").lower()
    if adaptive not in ("true","false"):raise ValueError("invalid adaptive idle setting")
    if adaptive=="true":args.append("--adaptive")
    return args

if __name__=="__main__":
    sys.argv=arguments(os.environ);main()
