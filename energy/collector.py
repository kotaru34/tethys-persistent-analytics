"""Run one local sampler per GPU. Local SQLite only (no network filesystem)."""
import argparse,fcntl,hashlib,time,logging
from pathlib import Path
from .accounting import Baseline,measure
from .nvml_source import NvidiaSource
from . import store

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",required=True)
    p.add_argument("--gpu",required=True,help="NVML GPU UUID")
    p.add_argument("--idle-w",type=float,default=28)
    p.add_argument("--interval",type=float,default=2)
    p.add_argument("--adaptive",action="store_true",help="Only on a dedicated GPU with verified idle")
    p.add_argument("--method",choices=("auto","power"),default="auto",help="Power-only mode for unreliable NVML energy counters")
    p.add_argument("--init",action="store_true")
    args=p.parse_args()
    if args.init:
        store.init(args.db);return
    if not 0.25<=args.interval<=5: p.error("interval must be 0.25–5 seconds")
    if not Path(args.db).is_file(): p.error("initialize ledger first")
    logging.basicConfig(level=logging.INFO)
    logging.info('GPU energy measurement method: %s',args.method)
    lock=Path(args.db).resolve().with_name(Path(args.db).name+"."+hashlib.sha256(args.gpu.encode()).hexdigest()[:16]+".lock")
    with lock.open("a") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        baseline=Baseline(args.idle_w,args.adaptive)
        source=NvidiaSource(args.gpu)
        previous=None
        try:
            while True:
                try:
                    current=source.read()
                    if previous is not None:
                        joules,method=measure(previous,current,prefer_counter=args.method=="auto")
                        if joules is not None:
                            store.record(args.db,args.gpu,previous.ts,current.ts,joules,method,baseline.watts)
                        if args.adaptive:
                            idle=(current.utilization==0 and previous.utilization==0 and
                                  not store.has_activity(args.db,args.gpu,previous.ts,current.ts))
                            baseline.observe(current,idle)
                    previous=current
                except Exception:
                    logging.exception("energy sampling failed; interval not extrapolated")
                    previous=None
                time.sleep(args.interval)
        finally: source.close()
if __name__=="__main__": main()
