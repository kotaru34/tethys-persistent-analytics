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
    def test_runtime_cache_filter(self):
        a=fixture()
        entries=["C /app/backend/open_webui","C /app/backend/open_webui/socket",
                 "A /app/backend/open_webui/socket/__pycache__",
                 "A /app/backend/open_webui/socket/__pycache__/main.cpython-312.pyc"]
        r=inventory(a,entries)
        self.assertEqual(r["problems"],[])
        self.assertEqual(r["ignored_runtime_cache_count"],4)
        for edit in ["C /app/backend/open_webui/socket/main.py",
                     "A /app/build/custom.js",
                     "A /app/backend/open_webui/socket/__pycache__/custom.js",
                     "D /app/backend/open_webui/socket/__pycache__/main.cpython-312.pyc"]:
            r=inventory(a,entries+[edit])
            self.assertIn(edit,r["app_layer_changes"])
            self.assertTrue(r["problems"])
        self.assertTrue(inventory(a,["C /app/backend/open_webui/socket"])["problems"])
    def test_static_and_system_cache(self):
        a=fixture()
        r=inventory(a,["C /app/backend/open_webui","C /app/backend/open_webui/static","C /app/backend/open_webui/static/custom.css",
                      "C /usr/local/lib","A /usr/local/lib/__pycache__","A /usr/local/lib/__pycache__/x.cpython-312.pyc"])
        self.assertEqual(r["problems"],[])
        self.assertEqual(r["static_assets"],["custom.css"])
        self.assertEqual(r["system_layer_changes"],[])
        self.assertTrue(inventory(a,["C /app/backend/open_webui/static"])["problems"])
        for edit in ["A /app/backend/open_webui/static/unknown.js","D /app/backend/open_webui/static/custom.css","C /usr/local/lib/python.py"]:
            self.assertTrue(inventory(a,[edit])["problems"])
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
