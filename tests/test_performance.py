import unittest
from zoneinfo import ZoneInfo
from open_webui_extension.performance import Accumulator,Report
from open_webui_extension.generation import clean_usage,Capture

class Performance(unittest.TestCase):
    def row(self,usage=None,**kw):
        return dict(started_at=1767225600,status="completed",task=None,usage=usage,ttft_ms=500,elapsed_ms=2000,**kw)
    def test_ninfer_rates_and_coverage(self):
        a=Accumulator()
        a.add(self.row({"input_tokens":100,"output_tokens":20,"cached_tokens":90,"reasoning_tokens":8,"prompt_ms":100,"predicted_ms":1000,"prompt_per_second":100,"predicted_per_second":19}))
        a.add(self.row({}))
        r=a.result();self.assertEqual(r["requests"],2);self.assertEqual(r["complete_usage"],1)
        self.assertEqual(r["metrics"]["decode_tps"],{"value":19,"samples":1})
        self.assertEqual(r["metrics"]["cached_tokens"],{"value":90,"samples":1})
        self.assertEqual(r["metrics"]["end_to_end_tps"],{"value":10,"samples":1})
        self.assertEqual(r["metrics"]["draft_n"],{"value":None,"samples":0})
    def test_ollama_and_measured_zero(self):
        a=Accumulator();a.add(self.row({"input_tokens":0,"output_tokens":5,"eval_duration":500000000,"cached_tokens":0}))
        self.assertEqual(a.result()["metrics"]["decode_tps"]["value"],10)
        self.assertEqual(a.result()["metrics"]["cached_tokens"],{"value":0,"samples":1})
    def test_started_and_timezone(self):
        r=Report(ZoneInfo("America/New_York"));row=self.row({});row["status"]="started";r.add(row)
        out=r.result();self.assertEqual(out["days"][0]["date"],"2025-12-31")
        self.assertEqual(out["summary"]["metrics"]["elapsed_ms"]["samples"],0)
    def test_ninfer_payload(self):
        c=Capture("u","m")
        c.observe({"timings":{"cache_n":90,"prompt_n":10,"predicted_n":20,"prompt_per_second":100,"predicted_per_second":19,"draft_n":12,"draft_n_accepted":8},"usage":{"prompt_tokens":100,"completion_tokens":20,"prompt_tokens_details":{"cached_tokens":90},"completion_tokens_details":{"reasoning_tokens":8}}})
        self.assertEqual(c.usage["input_tokens"],100);self.assertEqual(c.usage["predicted_per_second"],19)
        self.assertEqual(c.usage["draft_n_accepted"],8)
    def test_responses_aliases(self):
        self.assertEqual(clean_usage({"input_tokens_details":{"cached_tokens":0},"output_tokens_details":{"reasoning_tokens":2}}),{"cached_tokens":0,"reasoning_tokens":2})
