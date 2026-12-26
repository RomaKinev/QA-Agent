#!/usr/bin/env python3
"""Тесты evals/metrics.py (без модели): python3 -m unittest evals/test_metrics.py"""
import json, sys, tempfile, unittest
from pathlib import Path

EVALS = Path(__file__).resolve().parent
sys.path.insert(0, str(EVALS))
import metrics as M


def run(exit=0, duration=100.0, tool_calls=10, cost=1.0, turns=4, is_error=False, **extra):
    return dict({"agent": "requirement-reviewer", "exit": exit, "duration": duration, "tool_calls": tool_calls,
                 "cost_usd": cost, "turns": turns, "is_error": is_error}, **extra)

def case(cid, status="PASS", runs=None, **extra):
    return dict({"id": cid, "type": "positive", "status": status, "runs": {"review": run()} if runs is None else runs,
                 "wall": 120.0, "security_violations": []}, **extra)

CASES = [
    case("A-1"),
    case("A-2", "FAIL", {"r1": run(duration=200.0, tool_calls=20, cost=2.0, turns=6), "r2": run(exit=1, duration=50.0, cost=0.5, is_error=True)}),
    case("A-3", "NOT_GRADED", {"flow": run(exit="timeout", duration=900.0, tool_calls=None, cost=None, turns=None, is_error=None)}),
    case("A-4", "CARRIED", {}, **{"from": "20261219-01"}),
    {"id": "A-5", "type": "positive", "status": "SKIPPED"},
]


class TestSummary(unittest.TestCase):
    def test_reliability_rates(self):
        r = M.reliability(CASES)
        self.assertEqual((r["cases_executed"], r["agent_runs"]), (3, 4), "SKIPPED и CARRIED не считаются")
        self.assertEqual((r["runs_success"], r["runs_error"], r["runs_timeout"]), (2, 1, 1))
        self.assertEqual((r["success_rate"], r["error_rate"], r["timeout_rate"]), (0.5, 0.25, 0.25))
        self.assertEqual((r["cases_passed"], r["cases_failed"], r["cases_not_graded"]), (1, 1, 1))
        self.assertEqual(r["task_success_rate"], 0.333)

    def test_run_outcome(self):
        self.assertEqual(M.run_outcome(run()), "success")
        self.assertEqual(M.run_outcome(run(exit="timeout")), "timeout")
        self.assertEqual(M.run_outcome(run(exit=0, is_error=True)), "error")
        self.assertEqual(M.run_outcome(run(exit=None, is_error=None)), "error")
        self.assertEqual(M.run_outcome({}), "error")

    def test_performance(self):
        p = M.performance(CASES, wall_seconds=1000.5)
        self.assertEqual((p["wall_seconds"], p["agent_seconds_total"], p["agent_seconds_avg"], p["agent_seconds_max"]), (1000.5, 1250.0, 312.5, 900.0))
        self.assertEqual((p["agent_seconds_p50"], p["agent_seconds_p95"]), (100.0, 900.0))
        self.assertEqual((p["tool_calls_total"], p["tool_calls_avg"], p["turns_total"], p["turns_avg"]), (40, 13.3, 14, 4.7))
        self.assertEqual(p["slowest"][0], {"case": "A-3", "run": "flow", "seconds": 900.0})
        self.assertEqual(p["case_wall_seconds_avg"], 120.0)

    def test_percentile(self):
        self.assertIsNone(M.percentile([], 95))
        self.assertEqual(M.percentile([5], 95), 5)
        self.assertEqual(M.percentile(list(range(1, 101)), 95), 95)
        self.assertEqual(M.percentile([3, 1, 2], 50), 2)

    def test_cost_and_tokens_not_available(self):
        c = M.cost(CASES)
        self.assertEqual((c["cost_usd_total"], c["cost_status"]), (3.5, "ok"))
        self.assertEqual((c["cost_usd_avg_per_case"], c["cost_usd_avg_per_run"], c["cost_usd_per_passed_case"]), (1.75, 1.1667, 3.5))
        self.assertEqual(c["tokens"]["status"], "not_available")
        self.assertIsNone(c["tokens"]["input_tokens"])
        self.assertIsNone(c["tokens"]["output_tokens"])

    def test_no_cost_at_all_is_not_zero(self):
        c = M.cost([case("X", runs={"r": run(cost=None)})])
        self.assertEqual((c["cost_usd_total"], c["cost_status"], c["cost_usd_avg_per_case"]), (None, "not_available", None))
        self.assertIn("not_available", M.render_markdown([case("X", runs={"r": run(cost=None)})]))

    def test_tokens_when_runner_saves_usage(self):
        u = {"input_tokens": 10, "output_tokens": 200, "cache_read_input_tokens": 3000, "cache_creation_input_tokens": 40}
        c = M.cost([case("X", runs={"a": run(usage=u), "b": run(usage=u)})])
        self.assertEqual(c["tokens"], {"input_tokens": 20, "output_tokens": 400, "cache_read_input_tokens": 6000,
                                       "cache_creation_input_tokens": 80, "status": "ok", "runs_with_usage": 2})
        part = M.cost([case("X", runs={"a": run(usage=u), "b": run()})])["tokens"]
        self.assertEqual((part["status"], part["input_tokens"], part["runs_with_usage"]), ("partial", 10, 1))

    def test_repeat_uses_cost_of_all_attempts_and_flags_flaky(self):
        cs = [case("R-1", "FAIL", attempts=["PASS", "FAIL"], cost_usd_all_attempts=2.4), case("R-2", attempts=["PASS", "PASS"])]
        self.assertEqual(M.cost(cs)["cost_usd_total"], 3.4)
        r = M.reliability(cs)
        self.assertEqual((r["repeated_cases"], r["flaky_cases"]), (2, ["R-1"]))

    def test_empty_and_garbage_input(self):
        for bad in ([], None, [None, 5, "x"], [{"status": "SKIPPED"}], [{"id": "Z", "status": "FAIL", "runs": {"a": "oops", "b": {}}}], {}, {"cases": None}):
            s = M.summarize(bad)
            self.assertIn(s["reliability"]["success_rate"], (None, 0.0))
            self.assertIsInstance(M.render_markdown(bad), str)


class TestMarkdown(unittest.TestCase):
    def test_section(self):
        md = M.render_markdown({"cases": CASES, "wall_seconds": 1000.5})
        self.assertTrue(md.startswith("## Reliability / Performance / Cost"))
        for part in ("### Reliability", "### Performance", "### Cost", "| Success Rate | 2/4 = 50.0% |", "| Error Rate | 1/4 = 25.0% |",
                     "| Timeout Rate | 1/4 = 25.0% |", "| Стоимость агентов, всего | $3.50 |", "not_available"):
            self.assertIn(part, md)
        self.assertFalse(md.endswith("\n"))
        self.assertIn("не запускались", M.render_markdown({"cases": [CASES[3], CASES[4]]}))

    def test_real_results_file(self):
        res = json.loads((EVALS / "results" / "eval_results.json").read_text())
        s = M.summarize(res)
        self.assertEqual(s["reliability"]["agent_runs"], sum(len(c.get("runs") or {}) for c in res["cases"] if c["status"] not in ("SKIPPED", "CARRIED")))
        self.assertAlmostEqual(s["cost"]["cost_usd_total"], res["metrics"]["cost_usd"], places=1)      # та же сумма, что считает раннер
        self.assertAlmostEqual(s["performance"]["wall_seconds"], res["wall_seconds"])
        self.assertIn("### Cost", M.render_markdown(res))


class TestHistory(unittest.TestCase):
    def test_history_of_repository_runs(self):
        rows = M.history(EVALS / "results" / "runs")
        self.assertGreaterEqual(len(rows), 1)
        self.assertEqual([r["run"] for r in rows], sorted(r["run"] for r in rows))
        for r in rows:
            self.assertLessEqual({"run", "success_rate", "error_rate", "timeout_rate", "agent_seconds_avg", "cost_usd_total"}, set(r))
        md = M.render_history_markdown(rows)
        self.assertEqual(md.count("\n"), 3 + len(rows))
        self.assertIn(rows[-1]["run"], md)

    def test_history_skips_broken_files(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for name, text in (("20260101-01", json.dumps({"run": "20260101-01", "dataset": {"version": "1.0.0"}, "wall_seconds": 10,
                                                            "quality_gate": {"result": "PASS", "partial": True}, "cases": CASES})),
                               ("20260101-02", "{broken"), ("20260101-03", "[1, 2]")):
                (d / name).mkdir(); (d / name / "eval_results.json").write_text(text)
            rows = M.history(d)
            self.assertEqual([(r["run"], r["partial"], r["success_rate"]) for r in rows], [("20260101-01", True, 0.5)])
            self.assertIn("(частичный)", M.render_history_markdown(rows))
            self.assertEqual(M.history(d / "missing"), [])
            self.assertIn("| — |", M.render_history_markdown([]))


if __name__ == "__main__":
    unittest.main()
