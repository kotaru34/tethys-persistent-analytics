import unittest,copy
from pathlib import Path
from ops.docker_standalone import inventory,payload,verify_created,DATA,ENERGY

def fixture():
    return {"Id":"a"*64,"Name":"/open-webui","Image":"sha256:old",
        "Config":{"Hostname":"a"*12,"Env":["SECRET=fixture","A=1"],"Labels":{"source":"old","custom":"kept"},
                  "Image":"old","Cmd":["bash","start.sh"],"User":"0:0"},
        "HostConfig":{"NetworkMode":"bridge","Binds":["open-webui:"+DATA],"RestartPolicy":{"Name":"always"},"PortBindings":{"8080/tcp":[{"HostIp":"","HostPort":"3000"}]}},
        "Mounts":[{"Type":"volume","Source":"/var/lib/docker/volumes/open-webui/_data","Destination":DATA,"RW":True,"Name":"open-webui"}],
        "State":{"Running":True},"NetworkSettings":{"Networks":{"bridge":{"IPAMConfig":None}}}}
class Standalone(unittest.TestCase):
    def test_inventory(self):
        a=fixture();self.assertEqual(inventory(a,["C /app","C /app/backend","C "+DATA])["problems"],[])
        self.assertIn("application writable-layer changes require review",inventory(a,["A /app/build/custom.js"])["problems"])
        a["HostConfig"]["NetworkMode"]="custom";self.assertIn("custom network requires explicit review",inventory(a,[])["problems"])
    def test_payload_and_mount_guard(self):
        a=fixture();p=payload(a,{"Config":{"Labels":{"source":"old"}}},{"Id":"sha256:new","Config":{"Labels":{"source":"new"}}},Path("/energy"),{"a":"GPU-abcd"},["a"])
        self.assertIn("SECRET=fixture",p["Env"])
        self.assertEqual(p["Labels"],{"source":"new","custom":"kept"})
        self.assertEqual(p["HostConfig"]["PortBindings"],a["HostConfig"]["PortBindings"])
        self.assertEqual(p["Hostname"],"")
        b=copy.deepcopy(a);b["Image"]="sha256:new";b["Config"]=p;b["HostConfig"]=p["HostConfig"]
        b["Mounts"].append({"Type":"bind","Source":"/energy","Destination":ENERGY,"RW":True})
        verify_created(a,b,Path("/energy"),"sha256:new")
        b["Mounts"][0]["Source"]="/other"
        with self.assertRaises(RuntimeError):verify_created(a,b,Path("/energy"),"sha256:new")
