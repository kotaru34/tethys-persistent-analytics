import unittest,json
from unittest.mock import patch
from ops.host_preflight import summarize,collect,gpu_inventory,database_kind
class Preflight(unittest.TestCase):
    def test_redact(self):
        c={"Name":"/open-webui","Image":"sha256:fixture","Config":{"Image":"ghcr.io/open-webui/open-webui:v0.14.0",
            "Env":["DATABASE_URL=postgresql://secret:private@host/db","WEBUI_SECRET_KEY=secret-value",
                   "OPENAI_API_KEYS=private-api","TETHYS_GPU_MODELS={\"a\":\"GPU-abcd\"}"],
            "Labels":{"com.docker.compose.project":"owui","secret":"hidden"}},
            "State":{"Running":True},"Mounts":[{"Destination":"/app/backend/data","Source":"/fixture/data","Type":"bind","RW":True},
            {"Destination":"/run/secrets","Source":"/private/path","Type":"bind","RW":False}]}
        s=summarize(c);raw=json.dumps(s)
        self.assertEqual(s["database_kind"],"postgresql")
        self.assertEqual(s["instrumented_model_count"],1)
        for value in ("secret-value","private-api","secret:private","/private/path","hidden","postgresql://"):
            self.assertNotIn(value,raw)
    def test_gpu_and_no_docker(self):
        with patch("ops.host_preflight.command",return_value="0, GPU-abcd, Tesla V100, 550.1, 28.5, 0, 100, 32768\n"):
            self.assertEqual(gpu_inventory()["devices"][0]["power.draw"],28.5)
        with patch("ops.host_preflight.command",return_value=None):
            r=collect();self.assertFalse(r["host"]["docker_access"]);self.assertEqual(r["owui_candidates"],[])
    def test_db(self):
        self.assertEqual(database_kind({}),"sqlite-default")
        self.assertEqual(database_kind({"DATABASE_URL":"postgresql+asyncpg://anything"}),"postgresql")
