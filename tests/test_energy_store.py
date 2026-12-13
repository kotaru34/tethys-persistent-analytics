import tempfile,unittest
from pathlib import Path
from energy import store

class Store(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"energy.db";store.init(self.path)
    def tearDown(self): self.temp.cleanup()
    def test_rollup_and_replay(self):
        t=1767225658 # 2026-01-01 00:00:58 UTC
        store.begin(self.path,"a","gpu","u",False,t)
        store.begin(self.path,"b","gpu","v",False,t+2)
        self.assertTrue(store.record(self.path,"gpu",t,t+4,512,"counter",28))
        self.assertFalse(store.record(self.path,"gpu",t,t+4,512,"counter",28))
        r=store.report(self.path,"2026-01-01","2026-01-01","UTC","day",board=True)
        self.assertAlmostEqual(r["total_kwh"],512/3600000)
        self.assertAlmostEqual(r["buckets"][0]["idle_wh"],112/3600)
        self.assertAlmostEqual(store.report(self.path,"2026-01-01","2026-01-01","UTC","day","u")["total_kwh"],300/3600000)
        self.assertAlmostEqual(store.report(self.path,"2026-01-01","2026-01-01","UTC","day","v")["total_kwh"],100/3600000)
        self.assertEqual(store.accounts(self.path),["u","v"])
        with store.connect(self.path) as db:self.assertEqual(db.execute("SELECT count(*) FROM energy_minute").fetchone()[0],2)
    def test_missing_and_privacy(self):
        t=1767225600
        store.record(self.path,"gpu",t,t+2,56,"counter",28)
        a=store.report(self.path,"2026-01-01","2026-01-02","UTC","day","u")
        self.assertEqual(a["total_kwh"],0)
        self.assertEqual(len(a["buckets"]),1)
        self.assertNotIn("idle_wh",a["buckets"][0])
        self.assertEqual(a["coverage_device_seconds"],2)
    def test_expired_request_not_charged(self):
        t=1767225600;store.begin(self.path,"a","gpu","u",False,t)
        store.record(self.path,"gpu",t+40,t+42,256,"counter",28)
        self.assertEqual(store.accounts(self.path),[])
    def test_background_not_billed(self):
        t=1767225600;store.begin(self.path,"a","gpu","u",True,t)
        store.record(self.path,"gpu",t,t+2,256,"counter",28)
        r=store.report(self.path,"2026-01-01","2026-01-01","UTC","day",board=True)
        self.assertAlmostEqual(r["buckets"][0]["background_wh"],200/3600)
        self.assertEqual(store.accounts(self.path),[])
