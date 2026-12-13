"""Content-free usage event observer. No provider payloads are persisted."""
import json
import time
import uuid
from math import isfinite

ALIASES={
    'input_tokens':('input_tokens','prompt_tokens','prompt_eval_count'),
    'output_tokens':('output_tokens','completion_tokens','eval_count','predicted_n'),
    'total_tokens':('total_tokens',),
    'cached_tokens':('cached_tokens','cache_read_input_tokens','cache_n'),
    'reasoning_tokens':('reasoning_tokens',),
    'eval_duration':('eval_duration',),
    'prompt_eval_duration':('prompt_eval_duration',),
    'total_duration':('total_duration',),
    'predicted_ms':('predicted_ms',),
    'prompt_ms':('prompt_ms',),
    'prompt_per_second':('prompt_per_second',),
    'predicted_per_second':('predicted_per_second',),
    'prompt_n':('prompt_n',),
    'predicted_n':('predicted_n',),
    'draft_n':('draft_n',),
    'draft_n_accepted':('draft_n_accepted',),
}

def number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or v<0 or v>2**63-1 or not isfinite(v):return None
    return v

def clean_usage(raw):
    if not isinstance(raw,dict):return {}
    result={}
    for key,aliases in ALIASES.items():
        for alias in aliases:
            n=number(raw.get(alias))
            if n is not None:
                if 'tokens' in key and int(n)!=n:continue
                result[key]=int(n) if 'tokens' in key else n;break
    for group,key in [('prompt_tokens_details','cached_tokens'),('completion_tokens_details','reasoning_tokens'),('input_tokens_details','cached_tokens'),('output_tokens_details','reasoning_tokens')]:
        details=raw.get(group)
        n=number(details.get(key)) if isinstance(details,dict) else None
        if n is not None and int(n)==n:result[key]=int(n)
    if 'input_tokens' not in result and number(raw.get('prompt_n')) is not None:
        result['input_tokens']=int(raw['prompt_n']+(number(raw.get('cache_n')) or 0))
    return result

class Capture:
    def __init__(self,user_id,model_id,chat_id=None,task=None,clock=time.monotonic):
        self.id=uuid.uuid4().hex; self.user_id=user_id;self.model_id=model_id;self.chat_id=chat_id
        self.task=task if isinstance(task,str) and len(task)<=80 else None
        self.started_at=int(time.time());self.clock=clock;self.start=clock();self.first=None;self.usage={}
        self.buffer=b'';self.discard=False;self.done=False;self.saw_error=False
    def observe(self,response):
        if not isinstance(response,dict):return
        selected=response.get('selected_model_id')
        if isinstance(selected,str) and len(selected)<=512:self.model_id=selected
        if response.get('error'):self.saw_error=True
        for key in ('timings','usage'):
            self.usage.update(clean_usage(response.get(key)))
        choices=response.get('choices')
        if not isinstance(choices,list):return
        for choice in choices:
            if not isinstance(choice,dict):continue
            # Time to first content/reasoning/tool delta, not the initial role chunk.
            delta=choice.get('delta') or {}
            if self.first is None and isinstance(delta,dict) and any(delta.get(k) for k in ('content','reasoning_content','reasoning','tool_calls')):
                self.first=self.clock()-self.start
    def feed(self,chunk):
        if isinstance(chunk,str):chunk=chunk.encode()
        if not isinstance(chunk,bytes):return
        # OpenAI-style SSE normally uses a single data line. Bounded buffer;
        # oversized or invalid events are ignored, never logged or stored.
        for i,part in enumerate(chunk.split(b'\n')):
            if i:
                if not self.discard:self._line(self.buffer.rstrip(b'\r'))
                self.buffer=b'';self.discard=False
            if not self.discard:
                if len(self.buffer)+len(part)>2**20:self.buffer=b'';self.discard=True
                else:self.buffer+=part
    def flush(self):
        if not self.discard:self._line(self.buffer.rstrip(b'\r'))
        self.buffer=b'';self.discard=False
    def _line(self,line):
        if not line.startswith(b'data:'):return
        payload=line[5:].strip()
        if payload==b'[DONE]':self.done=True;return
        try:self.observe(json.loads(payload))
        except (ValueError,TypeError,UnicodeError):pass
    def record(self,status):
        u=dict(self.usage)
        if 'total_tokens' not in u and 'input_tokens' in u and 'output_tokens' in u:u['total_tokens']=u['input_tokens']+u['output_tokens']
        return {'event_id':self.id,'user_id':self.user_id,'model_id':self.model_id,'chat_id':self.chat_id,'task':self.task,
                'started_at':self.started_at,'status':status,'elapsed_ms':round((self.clock()-self.start)*1000),
                'ttft_ms':None if self.first is None else round(self.first*1000),
                'usage':json.dumps(u,separators=(',',':')) if u else None}

EVENT_SCHEMA='''CREATE TABLE IF NOT EXISTS tethys_generation_event (
 event_id TEXT PRIMARY KEY NOT NULL, user_id TEXT, model_id TEXT, chat_id TEXT,
 task TEXT, started_at INTEGER NOT NULL, status TEXT NOT NULL, elapsed_ms INTEGER,
 ttft_ms INTEGER, usage JSON
)'''
WRITE_SQL='''INSERT INTO tethys_generation_event(event_id,user_id,model_id,chat_id,task,started_at,status,elapsed_ms,ttft_ms,usage)
 VALUES (:event_id,:user_id,:model_id,:chat_id,:task,:started_at,:status,:elapsed_ms,:ttft_ms,:usage)
 ON CONFLICT(event_id) DO UPDATE SET model_id=excluded.model_id,status=excluded.status,elapsed_ms=excluded.elapsed_ms,
 ttft_ms=excluded.ttft_ms,usage=excluded.usage
 WHERE tethys_generation_event.status='started' '''

# Runtime lifecycle deliberately uses separate start/finalize statements.
# A late finalize after an explicit reset cannot recreate a deleted event.
START_SQL="""INSERT INTO tethys_generation_event(event_id,user_id,model_id,chat_id,task,started_at,status,elapsed_ms,ttft_ms,usage)
 SELECT :event_id,:user_id,:model_id,:chat_id,:task,:started_at,'started',NULL,NULL,NULL
 WHERE NOT EXISTS (SELECT 1 FROM tethys_analytics_reset r WHERE r.user_id=:user_id AND :started_at<r.cutoff)
 ON CONFLICT(event_id) DO NOTHING"""
FINISH_SQL="""UPDATE tethys_generation_event SET model_id=:model_id,status=:status,
 elapsed_ms=:elapsed_ms,ttft_ms=:ttft_ms,usage=:usage
 WHERE event_id=:event_id AND status='started'"""
