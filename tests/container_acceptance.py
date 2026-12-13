"""Live HTTP smoke of the candidate, using disposable synthetic accounts only."""
import json,urllib.request,urllib.error
from datetime import datetime,timezone
BASE="http://127.0.0.1:18080"
MODEL="tethys-ci-model"
def call(path,token=None,body=None,expected=200,raw=False):
    headers={"Content-Type":"application/json"}
    if token:headers["Authorization"]="Bearer "+token
    req=urllib.request.Request(BASE+path,headers=headers,data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req,timeout=90) as r:
            assert r.status==expected,(path,r.status,expected)
            data=r.read()
            return data if raw else json.loads(data)
    except urllib.error.HTTPError as e:
        if e.code==expected:return None
        raise AssertionError((path,e.code,e.read().decode(errors="replace"))) from e
def login(email):
    return call("/api/v1/auths/signin",body={"email":email,"password":"Fixture-Only-Password42!"})["token"]
def complete(token,stream):
    data={"model":MODEL,"messages":[{"role":"user","content":"synthetic fixture only"}],"stream":stream}
    res=call("/api/chat/completions",token,data,raw=stream)
    if stream:assert b"fixture answer" in res,res[:500]
    else:assert res["choices"][0]["message"]["content"]=="fixture answer",res
def main():
    admin=login("admin@example.test")
    user=login("user@example.test")
    today=datetime.now(timezone.utc).date().isoformat()
    query="?start="+today+"&end="+today+"&tz=UTC"
    own="/api/v1/tethys-performance/me"+query
    scoped="/api/v1/tethys-performance/admin"+query
    # Auth must be enforced at the actual HTTP boundary.
    call(own,expected=401);call(scoped,user,expected=403)
    call("/api/v1/tethys-energy/admin"+query,user,expected=403)
    call("/api/v1/tethys-usage/me/reset",user,{"confirmation":"wrong"},expected=400)
    call("/api/models",admin);call("/api/models",user)
    complete(admin,False);complete(user,False);complete(user,True)
    ar=call(own,admin)["summary"];ur=call(own,user)["summary"]
    assert ar["metrics"]["input_tokens"]["value"]==12,ar
    assert ur["metrics"]["input_tokens"]["value"]==24,ur
    assert ur["metrics"]["decode_tps"]["value"]==20,ur
    assert ur["metrics"]["cached_tokens"]["value"]==16,ur
    assert ur["metrics"]["reasoning_tokens"]["value"]==4,ur
    assert ur["complete_usage"]==2,ur
    assert call(scoped,admin)["summary"]["metrics"]["input_tokens"]["value"]==36
    u=call("/api/v1/users/usage",user)
    assert u["totals"]["lifetime_tokens"]==32,u
    call("/api/v1/tethys-usage/me/reset",user,{"confirmation":"RESET MY USAGE"})
    assert call(own,user)["summary"]["requests"]==0
    assert call(own,admin)["summary"]["requests"]==1
    assert call("/api/v1/users/usage",user)["totals"]["lifetime_tokens"]==0
    print("PASS: live auth scopes, provider capture, native lifetime totals, and isolated reset")
if __name__=="__main__":main()
