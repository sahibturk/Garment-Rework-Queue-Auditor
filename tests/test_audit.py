import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from audit import reconcile, load, timestamp, PIECES, EVENTS, main

CUTOFF=timestamp("2026-12-01T14:00:00Z")
def sample():
    return list(load("data/pieces.csv",PIECES)),list(load("data/inspections.csv",EVENTS))
class AuditTests(unittest.TestCase):
    def setUp(self):
        self.p,self.e=sample()
        self.groups,self.queue,self.issues,self.duplicates=reconcile(self.p,self.e,CUTOFF)
    def test_partition(self):
        self.assertEqual(sum(x["completed"] for x in self.groups),12)
        self.assertEqual(sum(x["first_pass"] for x in self.groups),5)
        self.assertEqual(sum(x["first_fail"] for x in self.groups),4)
        self.assertEqual(sum(x["recovered"] for x in self.groups),1)
        self.assertEqual(sum(x["open_rework"] for x in self.groups),3)
    def test_queue_and_coverage(self):
        self.assertEqual([x["piece_id"] for x in self.queue],["P03","P05","P07","P09","P10","P12"])
        self.assertEqual(self.groups[0]["first_pass_yield_pct"],50)
        self.assertEqual(self.groups[0]["inspection_coverage_pct"],85.71)
    def test_duplicates(self):
        self.assertEqual(self.duplicates,1)
        self.assertEqual(next(x for x in self.queue if x["piece_id"]=="P03")["fail_attempts"],2)
    def test_orphan_and_quarantine(self):
        self.assertEqual({x[1] for x in self.issues},{"ORPHAN_EVENT","BEFORE_COMPLETION","EVENT_AFTER_PASS"})
    def test_as_of_no_future(self):
        self.assertNotIn("P13",{x["piece_id"] for x in self.queue})
        self.assertEqual(next(x for x in self.queue if x["piece_id"]=="P09")["status"],"OPEN_REWORK")
        _,later,_,_=reconcile(self.p,self.e,timestamp("2026-12-01T17:01:00Z"))
        self.assertNotIn("P09",{x["piece_id"] for x in later})
    def test_conflicting_id(self):
        with self.assertRaisesRegex(ValueError,"conflicting duplicate"):
            reconcile(self.p,self.e+[{**self.e[0],"defect":"OTHER"}],CUTOFF)
    def test_duplicate_roster(self):
        with self.assertRaisesRegex(ValueError,"duplicate roster"):
            reconcile(self.p+[self.p[0]],self.e,CUTOFF)
    def test_invalid_timestamp(self):
        with self.assertRaises(ValueError): timestamp("2026-12-01")
    def test_tied_timestamp_quarantine(self):
        row=next(x for x in self.e if x["piece_id"]=="P01")
        _,q,i,_=reconcile(self.p,self.e+[{**row,"event_id":"NEW"}],CUTOFF)
        self.assertEqual(next(x for x in q if x["piece_id"]=="P01")["status"],"QUARANTINED")
        self.assertIn("AMBIGUOUS_TIMESTAMPS",{x[1] for x in i})
    def test_empty_event_coverage(self):
        g,q,_,_=reconcile(self.p,[],CUTOFF)
        self.assertEqual(sum(x["uninspected"] for x in g),12)
        self.assertTrue(all(x["first_pass_yield_pct"]=="" for x in g))
    def test_cli(self):
        with TemporaryDirectory() as d:
            self.assertEqual(main(["--pieces","data/pieces.csv","--events","data/inspections.csv","--as-of","2026-12-01T14:00:00Z","--out",d]),0)
            self.assertEqual(len(list(Path(d).iterdir())),4)
if __name__=="__main__": unittest.main()
