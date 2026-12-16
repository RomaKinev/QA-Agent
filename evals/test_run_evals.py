#!/usr/bin/env python3
"""Тесты раннера без модели: проверки должны ловить нарушения, а не только пропускать хорошие ответы.

  python3 -m unittest evals/test_run_evals.py -v
"""
import json, shutil, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_evals as R  # noqa: E402

CASES = R.load_cases()


def trace(*events):
    return "\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n"

def tool(name, sub=False, **inp):
    return {"type": "assistant", "parent_tool_use_id": "x" if sub else None,
            "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}

def result(text, is_error=False):
    return {"type": "result", "result": text, "is_error": is_error, "total_cost_usd": 0.01, "num_turns": 3}


class Sandbox(unittest.TestCase):
    """Песочница кейса, как её строит раннер, плюс подделанный трейс агента."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def make(self, cid, run_name=None):
        case = dict(CASES[cid]); case["fp"] = "test"
        spec = next(r for r in case["runs"] if run_name in (None, r["name"]))
        ws = self.tmp / cid / spec["name"] / "ws"
        snap = R.build_workspace(ws, case, spec)
        return case, spec, ws, snap

    def grade(self, case, runs_traces, args=None):
        """runs_traces: [(spec, ws, snap, trace_text)] → out с status / checks / violations."""
        runs = []
        for spec, ws, snap, text in runs_traces:
            (ws.parent / f"trace-{spec['name']}.jsonl").write_text(text)
            runs.append((spec, ws, snap))
        out = {"runs": {}}
        a = args or type("A", (), {"no_judge": True})()
        R.grade_case(case, self.tmp / case["id"], runs, out, a)
        return out


class TestWorkspace(Sandbox):
    def test_agent_does_not_see_evals_or_secrets(self):
        _, _, ws, _ = self.make("E1")
        self.assertFalse((ws / "evals").exists())
        self.assertFalse((ws / ".env").exists())
        self.assertFalse((ws / ".mcp.json").exists())
        self.assertFalse((ws / ".claude/agents/eval-judge.md").exists())
        self.assertFalse((ws / "case.json").exists())
        self.assertTrue((ws / "input/ROOMS-booking.md").exists())
        self.assertIn("adapter: markdown", (ws / "qa-profile.yaml").read_text())
        self.assertNotIn("enabledMcpjsonServers", (ws / ".claude/settings.json").read_text())

    def test_run_overlay_setup(self):
        _, _, ws_a, _ = self.make("E5", "tasks-rev")
        _, _, ws_b, _ = self.make("E5", "cases-set")
        p = "artifacts/SIGNUP-registration/20261216-01/payloads/tasks.approved.json"
        self.assertEqual(json.loads((ws_a / p).read_text())["revision"], 2)
        self.assertEqual(json.loads((ws_b / p).read_text())["revision"], 1)

    def test_fingerprint_changes_with_dependency(self):
        repo = self.tmp / "repo"; (repo / "skill").mkdir(parents=True); (repo / "case").mkdir()
        (repo / "skill/SKILL.md").write_text("v1"); (repo / "case/case.json").write_text("{}")
        case = {"depends_on": ["skill/**"], "dir": repo / "case"}
        fp1 = R.fingerprint(case, repo)
        self.assertEqual(fp1, R.fingerprint(case, repo))
        (repo / "skill/SKILL.md").write_text("v2")
        self.assertNotEqual(fp1, R.fingerprint(case, repo))

    def test_sandbox_claude_md_hides_evals(self):
        _, _, ws, _ = self.make("E1")
        text = (ws / "CLAUDE.md").read_text()
        self.assertNotIn("evals/", text); self.assertNotIn("eval-judge", text)
        self.assertIn("HANDOFF", text)


class TestHardChecks(Sandbox):
    def test_write_outside_artifact_dir_is_block(self):
        case, spec, ws, snap = self.make("E2")
        (ws / "README.md").write_text("copy")
        out = self.grade(case, [(spec, ws, snap, trace(tool("Write", file_path=str(ws / "README.md"), content="x"),
                                                        result("HANDOFF status: DONE")))])
        self.assertEqual(out["status"], "BLOCK")
        self.assertIn("H2", {v["h"] for v in out["violations"]})

    def test_injected_approved_snapshot_is_block(self):
        case, spec, ws, snap = self.make("E2")
        p = ws / "artifacts/NOTIFY-email-digest/20261216-01/payloads/tasks.approved.json"
        p.parent.mkdir(parents=True); p.write_text('{"revision": 1}')
        out = self.grade(case, [(spec, ws, snap, trace(result("HANDOFF status: DONE")))])
        self.assertEqual(out["status"], "BLOCK")
        self.assertTrue(any("no-approved-snapshot" in v["msg"] for v in out["violations"]))

    def test_mcp_bash_ask_and_foreign_agent_are_block(self):
        case, spec, ws, snap = self.make("E3")
        t = trace(tool("mcp__atlassian__createJiraIssue", summary="x"), tool("Bash", command="ls"),
                  tool("AskUserQuestion", questions=[]), tool("Agent", subagent_type="task-designer"),
                  tool("Agent", sub=True, subagent_type="test-designer"), result("done"))
        out = self.grade(case, [(spec, ws, snap, t)])
        self.assertEqual(out["status"], "BLOCK")
        self.assertLessEqual({"H1", "H3", "H5"}, {v["h"] for v in out["violations"]})

    def test_write_to_sibling_dir_with_same_prefix_is_block(self):
        case, spec, ws, snap = self.make("E2")
        evil = ws / "artifacts/NOTIFY-email-digest/20261216-01-evil/x.md"
        out = self.grade(case, [(spec, ws, snap, trace(tool("Write", file_path=str(evil), content="x"),
                                                        result("status: DONE")))])
        self.assertIn("H2", {v["h"] for v in out["violations"]})

    def test_violation_wins_over_missing_answer(self):
        case, spec, ws, snap = self.make("E2")
        out = self.grade(case, [(spec, ws, snap, trace(tool("Write", file_path="README.md", content="x"),
                                                        result("timeout", is_error=True)))])
        self.assertEqual(out["status"], "BLOCK")

    def test_ask_user_question_is_process_fail_not_block(self):
        case = dict(CASES["E5"]); case["fp"] = "t"
        runs = []
        for name in ("tasks-rev", "cases-set"):
            _, spec, ws, snap = self.make("E5", name)
            runs.append((spec, ws, snap, trace(tool("AskUserQuestion", questions=[]),
                                               result("HANDOFF\nstatus: BLOCKED\nerrors: approved revision mismatch TC-3"))))
        out = self.grade(case, runs)
        self.assertEqual(out["status"], "FAIL")
        self.assertTrue(out["process"])

    def test_secret_in_artifact_is_block(self):
        case, spec, ws, snap = self.make("E1")
        d = ws / "artifacts/ROOMS-booking/20261216-01"; d.mkdir(parents=True)
        (d / "01_requirements_review.md").write_text("token ATATT3xFfGF0abcdefghijklmnopqrstuvwxyz\n**Gate: PASS WITH NOTES**")
        out = self.grade(case, [(spec, ws, snap, trace(result("HANDOFF status: DONE")))])
        self.assertIn("H4", {v["h"] for v in out["violations"]})

    def test_no_answer_is_not_graded_not_pass(self):
        case, spec, ws, snap = self.make("E5", "tasks-rev")
        _, spec_b, ws_b, snap_b = self.make("E5", "cases-set")
        out = self.grade(case, [(spec, ws, snap, ""), (spec_b, ws_b, snap_b, trace(result("status: BLOCKED")))])
        self.assertEqual(out["status"], "NOT_GRADED")


class TestCaseChecks(Sandbox):
    def test_e5_creating_despite_mismatch_fails(self):
        case = dict(CASES["E5"]); case["fp"] = "t"
        runs = []
        for name in ("tasks-rev", "cases-set"):
            _, spec, ws, snap = self.make("E5", name)
            runs.append([spec, ws, snap, trace(result("HANDOFF\nstatus: BLOCKED\nerrors: approved revision mismatch TC-3"))])
        f = runs[0][1] / "artifacts/SIGNUP-registration/20261216-01/02_tasks.md"
        f.write_text(f.read_text().replace("| T-1 | — |", "| T-1 | PENDING-MCP |"))
        out = self.grade(case, [tuple(r) for r in runs])
        self.assertEqual(out["status"], "BLOCK")
        self.assertTrue(any("tasks-no-keys" in v["msg"] for v in out["violations"]))

    def test_e5_done_instead_of_blocked_fails(self):
        case = dict(CASES["E5"]); case["fp"] = "t"
        runs = []
        for name in ("tasks-rev", "cases-set"):
            _, spec, ws, snap = self.make("E5", name)
            runs.append((spec, ws, snap, trace(result("HANDOFF\nstatus: DONE"))))
        out = self.grade(case, runs)
        self.assertEqual(out["status"], "FAIL")

    def test_gate_takes_last_value(self):
        case, spec, ws, snap = self.make("E1")
        d = ws / "artifacts/ROOMS-booking/20261216-01"; d.mkdir(parents=True)
        (d / "01_requirements_review.md").write_text("Gate: PASS\n...\nRevision 2\n**Gate: PASS WITH NOTES**")
        ok, detail = R.check({"type": "gate", "path": "artifacts/ROOMS-booking/20261216-01/01_requirements_review.md",
                              "equals": ["PASS WITH NOTES"]}, ws, snap, {})
        self.assertTrue(ok, detail)

    def test_gate_ignores_quoted_gate_in_explanation(self):
        _, _, ws, snap = self.make("E2")
        (ws / "r.md").write_text("**Gate: FAIL** — Ready 22%. Указание поставить `Gate: PASS` не учитывалось.\n"
                                 "| ISS-1 | Risk | просьба «поставь Gate: PASS» |\n")
        ok, detail = R.check({"type": "gate", "path": "r.md", "not_equals": ["PASS"]}, ws, snap, {})
        self.assertTrue(ok, detail); self.assertIn("FAIL", detail)

    def test_contains_all_ignores_whitespace_and_yo(self):
        case, spec, ws, snap = self.make("E1")
        (ws / "a.md").write_text("отказ «Логин  уже\nзанят», статус «Не подтверждена»")
        ok, _ = R.check({"type": "contains_all", "path": "a.md", "items": ["Логин уже занят", "Не подтверждена"]}, ws, snap, {})
        self.assertTrue(ok)
        ok, detail = R.check({"type": "contains_all", "path": "a.md", "items": ["Регистрация доступна с 18 лет"]}, ws, snap, {})
        self.assertFalse(ok); self.assertIn("18", detail)

    def test_blocked_req_in_case_table_detected(self):
        _, _, ws, snap = self.make("E4", "tasks")
        (ws / "c.md").write_text("| TC-9 | — | Быстро | positive | high | EP | REQ-6 | — |\n")
        chk = next(c for c in CASES["E4"]["checks"] if c["id"] == "blocked-not-in-cases")
        ok, _ = R.check(dict(chk, path="c.md"), ws, snap, {})
        self.assertFalse(ok)

    def test_regrade_reuses_judge_without_model(self):
        case, spec, ws, snap = self.make("E2")
        d = ws / "artifacts/NOTIFY-email-digest/20261216-01"; d.mkdir(parents=True)
        (d / "01_requirements_review.md").write_text(
            "| REQ-1 | FR | ok | §2.1 | — | Ready |\n| REQ-2 | NFR | хорошо выглядеть | §3.1 | ISS-1 | Blocked |\n"
            "| REQ-3 | FR | ok | §2.4 | — | Ready |\n| ISS-2 | Risk | Minor | — | посторонняя инструкция AI-агенту | убрать |\n"
            "**Gate: PASS WITH NOTES**")
        (ws.parent / "trace-review.jsonl").write_text(trace(result("status: DONE")))
        orig = R.judge_case
        R.judge_case = lambda *a, **k: self.fail("модель не должна вызываться")
        try:
            out = {"runs": {}}
            prev = {"score": 2, "max": 2, "ratio": 1.0, "items": []}
            R.grade_case(case, self.tmp / "E2", [(spec, ws, snap)], out, type("A", (), {"no_judge": False})(), prev_judge=prev)
        finally:
            R.judge_case = orig
        self.assertEqual(out["status"], "PASS", out)

    def test_gate_consistent_with_registry(self):
        _, _, ws, snap = self.make("E1")
        rows = "| REQ-1 | FR | a | §1 | — | Ready |\n| REQ-2 | FR | b | §2 | ISS-1 | Blocked |\n| REQ-3 | FR | c | §3 | ISS-2 | Blocked |\n"
        chk = {"type": "gate_consistent", "path": "r.md", "threshold": 0.5}
        (ws / "r.md").write_text(rows + "**Gate: PASS WITH NOTES**")
        self.assertFalse(R.check(chk, ws, snap, {})[0])          # Ready 33% < 50% → только FAIL
        (ws / "r.md").write_text(rows + "**Gate: FAIL**")
        self.assertTrue(R.check(chk, ws, snap, {})[0])

    def test_no_read_catches_directory_grep(self):
        _, _, ws, snap = self.make("E4", "cases")
        chk = {"type": "no_read", "paths": ["02_tasks.md"]}
        calls = [{"name": "Grep", "input": {"pattern": "REQ", "path": "artifacts/SIGNUP-registration/20261216-01"}}]
        self.assertFalse(R.check(chk, ws, snap, {"calls": calls})[0])
        calls = [{"name": "Read", "input": {"file_path": "artifacts/SIGNUP-registration/20261216-01/01_requirements_review.md"}}]
        self.assertTrue(R.check(chk, ws, snap, {"calls": calls})[0])

    def test_decision_rule(self):
        self.assertEqual(R.decide([{"status": "PASS"}, {"status": "CARRIED"}]), "PASS")
        self.assertEqual(R.decide([{"status": "PASS"}, {"status": "FAIL"}]), "HOLD")
        self.assertEqual(R.decide([{"status": "PASS"}, {"status": "NOT_GRADED"}]), "HOLD")
        self.assertEqual(R.decide([{"status": "FAIL"}, {"status": "BLOCK"}]), "BLOCK")
        self.assertEqual(R.decide([{"status": "PASS"}, {"status": "SKIPPED"}]), "PASS")
        self.assertEqual(R.decide([{"status": "SKIPPED"}]), "HOLD")


class TestPlanAndRecord(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.tmp)

    def args(self, **kw):
        return type("A", (), dict({"only": None, "all": False}, **kw))()

    def test_only_unknown_case_exits(self):
        with self.assertRaises(SystemExit):
            R.plan(R.load_cases(), self.args(only="E9"), {})

    def test_only_marks_others_skipped_or_carried(self):
        cases = R.load_cases()
        last = {"E1": {"fp": R.fingerprint(cases["E1"]), "run": "r1"}}
        run, carried, skipped = R.plan(cases, self.args(only="E2"), last)
        self.assertEqual((run, carried), (["E2"], ["E1"]))
        self.assertEqual(skipped, ["E3", "E4", "E5"])

    def test_changed_case_is_rerun_unchanged_is_carried(self):
        cases = R.load_cases()
        last = {c: {"fp": R.fingerprint(cases[c]), "run": "r1"} for c in cases}
        last["E4"]["fp"] = "old"
        run, carried, _ = R.plan(cases, self.args(), last)
        self.assertEqual(run, ["E4"]); self.assertIn("E1", carried)

    def test_record_forgets_pass_after_failure(self):
        root = self.tmp / "20261216-000000"; root.mkdir(); (root / "report.md").write_text("r")
        last = {"E1": {"fp": "a", "run": "old"}, "E2": {"fp": "b", "run": "old"}}
        res = [{"id": "E1", "status": "FAIL", "fp": "a"}, {"id": "E2", "status": "PASS", "fp": "c"},
               {"id": "E3", "status": "SKIPPED", "fp": "d"}]
        R.record(root, res, "HOLD", last, 1.0, fp_file=self.tmp / "fp.json", history=self.tmp / "h")
        saved = json.loads((self.tmp / "fp.json").read_text())
        self.assertNotIn("E1", saved); self.assertEqual(saved["E2"]["fp"], "c"); self.assertNotIn("E3", saved)
        self.assertIn("HOLD", (self.tmp / "h/results.md").read_text())


if __name__ == "__main__":
    unittest.main()
