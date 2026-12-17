"""Run after the mutation suite. Replay one real log and test coordinator failures."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("verify-mutations.py")
spec = importlib.util.spec_from_file_location("mutation_suite", SCRIPT)
suite = importlib.util.module_from_spec(spec)
spec.loader.exec_module(suite)


class Gate(unittest.TestCase):
    def test_events(self):
        first = self.base/suite.RULES[0][0]
        metadata = first/"_build/native/release/test/engine/__whitebox_test_info.json"
        tests = json.loads(metadata.read_bytes())["tests"]
        text = (first/"tests.log").read_text(encoding="utf-8")
        actual = suite.check_results("replayed", tests, text)
        expected = json.loads((self.base/"summary.json").read_bytes())["mutations"][0]["failed_tests"]
        self.assertTrue(actual)
        self.assertEqual(actual, expected)
        rows = [json.loads(x) for x in text.splitlines() if x.startswith("{")]
        changes = {
            "missing start": rows[1:],
            "no result": rows[:-1],
            "duplicate masking missing": rows[:3]+[rows[1]]+rows[4:],
            "out of order": [rows[1],rows[0]]+rows[2:],
            "duplicate start": [rows[0]]+rows,
        }
        for k, v in (("file","other.mbt"),("index",999),("index",False),("index",0.0),("message",None)):
            changes[k+repr(v)] = [rows[0],{**rows[1],k:v}]+rows[2:]
        for name, broken in changes.items():
            with self.subTest(case=name), self.assertRaises(AssertionError):
                suite.check_results(name, tests, "\n".join(map(json.dumps,broken)))
        for meta in ({},{"one.mbt":[{"index":1}]}):
            with self.assertRaises(AssertionError):
                suite.check_results("broken index", meta, "")

    def test_exit(self):
        for name in ("build", "tests"):
            with self.subTest(name=name), self.assertRaises(AssertionError):
                suite.invoke(self.out, os.environ.copy(), name,
                             [sys.executable,"-B","-c","raise SystemExit(5)"], 10)
            self.assertEqual((self.out/(name+".exit")).read_text().strip(), "5")

    def test_jobs(self):
        for invalid in ("0","5","-1","xyz"):
            args = [str(SCRIPT),str(self.out/"invalid"),"--jobs",invalid]
            with self.subTest(invalid=invalid), patch.object(sys,"argv",args), \
                    patch.object(sys,"stderr",io.StringIO()), self.assertRaises(SystemExit) as error:
                suite.main()
            self.assertEqual(error.exception.code, 2)
            self.assertFalse((self.out/"invalid").exists())

    def exercise(self, jobs, cold, survivor=False):
        # Complete worker 3 before worker 2. The reader must still observe
        # the original rule order, even if it stops at a surviving mutant.
        label = f"{jobs}-{cold}-{survivor}"
        home = self.out/("sdk-"+label)
        bundle = home/"lib/core/_build/native/release/bundle/json/json.mi"
        bundle.parent.mkdir(parents=True)
        if not cold:
            bundle.touch()
        done = threading.Event()
        lock = threading.Lock()
        order = []
        def simulate(rule, out, sdk):
            index = suite.RULES.index(rule)+1
            with lock:
                self.assertEqual(sdk,home)
                if not bundle.exists():
                    self.assertEqual(index,1)
                    self.assertTrue(cold)
                    bundle.touch()
            if jobs>1 and index==2:
                self.assertTrue(done.wait(15))
            with lock:
                order.append(index)
                if index==3:
                    done.set()
            status = "survived" if survivor and index==2 else "killed"
            return {"id":rule[0],"status":status,"failed_tests":[]}
        output = self.out/label
        args = [str(SCRIPT),str(output)] + (["--jobs",str(jobs)] if jobs!=1 else [])
        with patch.object(suite,"run_mutant",simulate), patch.object(sys,"argv",args), \
             patch.dict(os.environ,MOON_HOME=str(home)), redirect_stdout(io.StringIO()):
            if survivor:
                with self.assertRaisesRegex(AssertionError,"survived"):
                    suite.main()
            else:
                suite.main()
        if jobs>1:
            self.assertLess(order.index(3),order.index(2))
        rows = json.loads((output/"progress.json").read_bytes())
        count = 2 if survivor else len(suite.RULES)
        self.assertEqual([r["id"] for r in rows],[r[0] for r in suite.RULES[:count]])
        self.assertEqual((output/"summary.json").is_file(), not survivor)

    def test_coordinator(self):
        self.exercise(1,False)
        self.exercise(2,True)
        self.exercise(4,False)
        self.exercise(3,True,True)


if __name__ == "__main__":
    Gate.base = Path(sys.argv.pop(1)).resolve()
    Gate.out = Gate.base/"driver-tests"
    Gate.out.mkdir()
    unittest.main()
