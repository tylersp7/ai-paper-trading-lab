import json
import subprocess
import sys
import unittest
from pathlib import Path

from forecast_compare import compare


def snapshot():
    sessions = ["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23"]
    def row(i, a, b, outcome):
        return dict(day=sessions[i], entry=sessions[i+1], due=sessions[i+2],
                    answers={"a": a, "b": b}, change=outcome)
    return dict(series="DEMO", mode="replay", horizon=1, sessions=sessions,
                agents=["a", "b"], rows=[row(0, .75, .25, .1), row(1, None, .5, 0),
                                          row(2, .5, .5, -.1)])


def dated():
    data = snapshot()
    data.update(mode="dated", sessions=data["sessions"][:3], rows=data["rows"][:1])
    data["rows"][0].update(vintage="archive-v1", published="2026-12-17T21:01:00Z",
                           seen="2026-12-17T21:02:00Z", issued="2026-12-17T22:00:00Z",
                           resolved="2026-12-21T21:05:00Z")
    return data


class Comparison(unittest.TestCase):
    def test_prior_counts_each_outcome_once_and_only_when_available(self):
        d = snapshot()
        old = compare(d)
        self.assertEqual([r["prior"] for r in old["rows"]], [.5, .5, 2/3])
        d["rows"][-1]["change"] = .8
        self.assertEqual(old["rows"][:2], compare(d)["rows"][:2])
        self.assertEqual(old["agents"]["a"]["brier"], (.0625+.25)/2)
        self.assertAlmostEqual(old["agents"]["a"]["vs_prior"], (.0625+.25-.25-4/9)/2)
        self.assertEqual(old["agents"]["b"]["non_rises"], 2)
        self.assertEqual(old["agents"]["a"]["abstained"], 1)
        self.assertEqual(old["agents"]["a"]["neutral"], 1)
        self.assertEqual(old["independent_mean"]["scored"], 2)

    def test_missing_questions_and_answers_stay_visible(self):
        d = snapshot()
        del d["rows"][0]["answers"]["a"]
        d["rows"].pop(1)
        d["rows"][-1].update(change=None, status="held")
        result = compare(d)
        self.assertEqual(result["expected"], 3)
        self.assertEqual(result["status"], {"missing": 1, "held": 1, "resolved": 1})
        self.assertEqual(result["agents"]["a"]["missing"], 2)
        self.assertIsNone(result["agents"]["a"]["brier"])
        self.assertEqual(result["agents"]["b"]["scored"], 1)

    def test_longer_horizon_uses_calendar(self):
        d = snapshot()
        d.update(horizon=2, rows=d["rows"][:1])
        d["rows"][0]["due"] = "2026-12-22"
        self.assertEqual(compare(d)["expected"], 2)

    def test_reject_bad_snapshot(self):
        for field, value in [("agents", ["a","a"]), ("sessions", []), ("series","DGS10"),
                             ("horizon", True), ("rows", []), ("mode", "unknown")]:
            d = snapshot()
            d[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare(d)
        for key, value in [("entry","2026-12-19"), ("due","2026-12-22"),
                           ("change",float("nan")), ("answers",{"a": True}),
                           ("answers",{"other": .4}), ("status","held")]:
            d = snapshot()
            d["rows"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(d)
        d = snapshot()
        d["rows"].append(d["rows"][0])
        with self.assertRaises(ValueError):
            compare(d)

    def test_clock_and_revision(self):
        d = dated()
        r = d["rows"][0]
        r.update(revision=dict(at="2026-12-17T23:00:00Z", p=.8, evidence="new filing"))
        before = json.dumps(d)
        report = compare(d)
        self.assertEqual(json.dumps(d), before)
        self.assertAlmostEqual(report["revision"]["vs_mean"], .04-.25)
        self.assertEqual(report["rows"][0]["spread"], .5)
        for when in ("2026-12-17T21:59:59Z", "2026-12-21T23:59:59Z"):
            r["revision"]["at"] = when
            with self.assertRaises(ValueError):
                compare(d)

    def test_refuse_late_or_missing_evidence(self):
        for key,value in [("published","2026-12-17T22:30:00Z"), ("vintage",""),
                          ("seen",None), ("issued","2026-12-18T23:00:00Z"),
                          ("resolved","2026-12-21T01:00:00Z")]:
            d = dated()
            d["rows"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(d)

    def test_cli(self):
        def run(s):
            return subprocess.run([sys.executable, "-IB", str(Path(__file__).with_name("forecast_compare.py"))],
                                  input=s, text=True, capture_output=True)
        success = run(json.dumps(snapshot()))
        self.assertEqual(success.returncode, 0, success.stderr)
        self.assertEqual(json.loads(success.stdout)["expected"], 3)
        for bad in ['{"series":"x","series":"y"}', '{}', 'null']:
            failure = run(bad)
            self.assertNotEqual(failure.returncode, 0)
            self.assertEqual(failure.stdout, "")
            self.assertNotIn("Traceback", failure.stderr)

    def test_delayed_outcomes_and_unknowns(self):
        d = snapshot()
        d["mode"] = "dated"
        for i,r in enumerate(d["rows"]):
            r.update(vintage=str(i), published=r["day"]+"T21:01:00Z", seen=r["day"]+"T21:02:00Z",
                     issued=r["day"]+"T22:00:00Z", resolved=r["due"]+"T22:01:00Z")
        self.assertEqual(compare(d)["rows"][-1]["prior_n"], 0)
        d["rows"][0]["resolved"] = "2026-12-21T21:59:59Z"
        self.assertEqual(compare(d)["rows"][-1]["prior_n"], 1)
        for status in ("held", "missed", "pending"):
            d["rows"][0].update(status=status, resolved=None, change=None)
            self.assertEqual(compare(d)["rows"][-1]["prior_n"], 0)

    def test_calibration_and_missing_revision(self):
        d = dated()
        d["rows"][0]["answers"] = {"a": 1, "b": 0}
        report = compare(d)
        self.assertEqual(report["agents"]["a"]["calibration"][0]["lower"], .8)
        self.assertEqual(report["agents"]["b"]["misses"], 1)
        self.assertIsNone(report["revision"]["vs_mean"])
        d["rows"][0]["answers"]["b"] = None
        d["rows"][0]["revision"] = dict(at="2026-12-17T23:00:00Z",p=.7,evidence="filing")
        with self.assertRaises(ValueError):
            compare(d)

    def test_decimal_boundaries(self):
        for middle, expected in [(.57, (0,1,0)), (.5699999999999998, (0,0,1)),
                                 (.5700000000000001, (1,0,0))]:
            d = dated()
            d['agents'].append('c')
            row = d['rows'][0]
            row['answers'] = {'a': .11, 'b': middle, 'c': .82}
            row['revision'] = dict(p=.5, at="2026-12-17T23:00:00Z", evidence="filing")
            report = compare(d)
            summary = report['independent_mean']
            self.assertEqual(tuple(summary[k] for k in ('hits','neutral','misses')), expected)
            self.assertEqual(report['revision']['vs_mean'] == 0, middle == .57)
        for x, lower in [(.7,.4), (.6999999999999998,.2), (.7000000000000001,.4)]:
            d = dated()
            d['rows'][0]['answers'] = {'a': .1, 'b': x}
            self.assertEqual(compare(d)['independent_mean']['calibration'][0]['lower'], lower)

    def test_cli_keeps_input_precision(self):
        doc = json.dumps(dated()).replace('"a": 0.75', '"a": 0.500000000000000000001')
        out = subprocess.run([sys.executable, "-IB", str(Path(__file__).with_name("forecast_compare.py"))],
                             input=doc, text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(out.stdout)['agents']['a']['hits'], 1)
