import unittest
from energy.accounting import Sample, Request, Baseline, measure, allocate

class Energy(unittest.TestCase):
    def test_counter_and_fallback(self):
        self.assertEqual(measure(Sample(0,100,1000),Sample(2,100,201000)),(200,"counter"))
        self.assertEqual(measure(Sample(0,80,9000),Sample(2,120,1000)),(200,"trapezoid"))
        self.assertEqual(measure(Sample(0,80),Sample(11,120)),(None,"gap"))
        self.assertEqual(measure(Sample(0,None),Sample(2,120)),(None,"gap"))
    def test_stalled_counter_with_positive_power(self):
        for counter in (0,123456789):
            self.assertEqual(measure(Sample(0,27.75,counter),Sample(2,28.25,counter)),(56,"trapezoid"))
        self.assertEqual(measure(Sample(0,None,0),Sample(2,None,0)),(None,"gap"))
        self.assertEqual(measure(Sample(0,0,0),Sample(2,0,0)),(None,"gap"))
        self.assertEqual(measure(Sample(0,28,0),Sample(2,28,56000)),(56,"counter"))
    def test_power_only_ignores_counter_jump(self):
        a,b=Sample(0,28,14949),Sample(2,28,99999999)
        self.assertEqual(measure(a,b,prefer_counter=False),(56,"trapezoid"))
        self.assertEqual(measure(Sample(0,None,1),Sample(2,None,1001),prefer_counter=False),(None,"gap"))
    def test_single_user(self):
        a=allocate(0,10,1280,28,[Request("r","u",0,10)])
        self.assertEqual(a["idle_j"],280)
        self.assertEqual(a["users_j"],{"u":1000})
    def test_overlapping(self):
        a=allocate(0,10,1280,28,[Request("a","u",0,10),Request("b","v",5,10)])
        self.assertEqual(a["users_j"],{"u":750,"v":250})
    def test_idle_only(self):
        a=allocate(0,10,200,28,[])
        self.assertEqual(a["idle_j"],200)
        self.assertEqual(a["users_j"],{})
    def test_unknown_background(self):
        a=allocate(0,10,1280,28,[Request("a","u",0,2),Request("b","u",2,4,True),Request("c",None,4,6)])
        self.assertEqual(a["users_j"],{"u":200})
        self.assertEqual(a["background_j"],200)
        self.assertEqual(a["unassigned_j"],600)
        self.assertAlmostEqual(a["total_j"],a["idle_j"]+a["background_j"]+a["unassigned_j"]+sum(a["users_j"].values()))
    def test_duplicate_rejected(self):
        r=Request("a","u",0,2)
        with self.assertRaises(ValueError): allocate(0,10,1280,28,[r,r])
    def test_adaptive_requires_idle(self):
        b=Baseline(adaptive=True,cooldown=10)
        for t in range(25): b.observe(Sample(t,100,None,99),False)
        self.assertEqual(b.watts,28)
        for t in range(25,36): b.observe(Sample(t,30,None,0),True)
        self.assertEqual(b.watts,30)
        b.observe(Sample(36,150,None,70),True)
        self.assertEqual(b.watts,30)
