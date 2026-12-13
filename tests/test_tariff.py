import tempfile,unittest
from pathlib import Path
from energy import store

class TariffTests(unittest.TestCase):
    def test_existing_ledger_persistence_and_repricing(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"energy.db";store.init(p)
            t=1767225600
            store.begin(p,"a","gpu","u",False,t)
            store.record(p,"gpu",t,t+10,1280,"counter",28)
            def report(user=None):
                return store.report(p,"2026-01-01","2026-01-01","UTC","day",user,board=user is None)
            old=report("u")
            self.assertIsNone(old["billing"])
            store.set_tariff(p,"0.35","EUR")
            self.assertEqual(store.get_tariff(p)["price_per_kwh"],"0.35")
            new=report("u")
            self.assertAlmostEqual(float(new["billing"]["amount"]),old["total_kwh"]*.35)
            self.assertEqual(new["total_kwh"],old["total_kwh"])
            self.assertAlmostEqual(float(report()["billing"]["amount"]),1280/3600000*.35)
            store.set_tariff(p,"0.70","EUR")
            self.assertAlmostEqual(float(report("u")["billing"]["amount"]),2*float(new["billing"]["amount"]))
    def test_validation(self):
        for price in ("NaN","Infinity","-1","1e3","10001","0.1234567",""):
            with self.assertRaises(ValueError):store.validate_tariff(price,"EUR")
        with self.assertRaises(ValueError):store.validate_tariff("0.3","XXX")
        self.assertEqual(store.validate_tariff("0","EUR"),("0","EUR"))
