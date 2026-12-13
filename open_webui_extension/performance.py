"""Content-free generation telemetry aggregates. Missing values are not zeros."""
import json
from datetime import datetime
from math import isfinite
from collections import Counter

COUNTERS=("input_tokens","output_tokens","cached_tokens","reasoning_tokens","draft_n","draft_n_accepted")
AVERAGES=("ttft_ms","elapsed_ms","prefill_ms","decode_ms","prefill_tps","decode_tps","end_to_end_tps")
def valid(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and isfinite(x) and 0<=x<=2**63-1
class Accumulator:
    def __init__(self):
        self.status=Counter();self.n=0;self.background=0
        self.sums=Counter();self.counts=Counter()
    def add(self,row):
        self.n+=1;self.status[row["status"]]+=1
        self.background+=bool(row.get("task"))
        if row["status"]=="started":return
        raw=row.get("usage")
        try:u=json.loads(raw) if isinstance(raw,str) else raw
        except ValueError:u={}
        if not isinstance(u,dict):u={}
        def add(k,v):
            if valid(v):self.sums[k]+=v;self.counts[k]+=1
        for k in COUNTERS:add(k,u.get(k))
        add("elapsed_ms",row.get("elapsed_ms"));add("ttft_ms",row.get("ttft_ms"))
        for phase,ms,ns,speed in [("prefill","prompt_ms","prompt_eval_duration","prompt_per_second"),("decode","predicted_ms","eval_duration","predicted_per_second")]:
            duration=u.get(ms)
            if not valid(duration) and valid(u.get(ns)):duration=u[ns]/1e6
            add(phase+"_ms",duration)
            rate=u.get(speed)
            # NInfer/llama.cpp rates are supplied by the backend; Ollama durations are ns.
            # Only derive Ollama rate where duration units and count are known.
            if not valid(rate) and valid(u.get(ns)) and u[ns]>0:
                count=u.get("output_tokens" if phase=="decode" else "input_tokens")
                if valid(count):rate=count/(u[ns]/1e9)
            add(phase+"_tps",rate)
        elapsed=row.get("elapsed_ms");out=u.get("output_tokens")
        if valid(elapsed) and elapsed>0 and valid(out):add("end_to_end_tps",1000*out/elapsed)
        if valid(u.get("input_tokens")) and valid(u.get("output_tokens")):self.counts["complete_usage"]+=1
    def result(self):
        return {"requests":self.n,"status":dict(self.status),"background_requests":self.background,
                "complete_usage":self.counts["complete_usage"],
                "metrics":{k:{"value":(self.sums[k]/self.counts[k] if k in AVERAGES else self.sums[k]) if self.counts[k] else None,
                              "samples":self.counts[k]} for k in COUNTERS+AVERAGES}}

class Report:
    def __init__(self,zone):
        self.zone=zone;self.total=Accumulator();self.days={}
    def add(self,row):
        self.total.add(row)
        day=datetime.fromtimestamp(row["started_at"],self.zone).date().isoformat()
        self.days.setdefault(day,Accumulator()).add(row)
    def result(self):
        return {"summary":self.total.result(),"days":[{"date":d,**a.result()} for d,a in sorted(self.days.items())]}
