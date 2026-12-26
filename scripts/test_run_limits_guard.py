#!/usr/bin/env python3
"""Тесты хука scripts/run-limits-guard.py (без модели): python3 -m unittest scripts/test_run_limits_guard.py

Чистые функции (счётчики, решение) проверяются всегда. Сквозные тесты запускают хук как процесс на журнале
`metrics.jsonl` и требуют хук метрик `scripts/run-metrics.py` и PyYAML; нет их — тесты пропускаются
(до сведения с веткой метрик путь к скрипту можно задать переменной QA_LIMITS_METRICS_SCRIPT).
"""
import importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "scripts/run-limits-guard.py"
METRICS = Path(os.environ.get("QA_LIMITS_METRICS_SCRIPT") or ROOT / "scripts/run-metrics.py")

spec = importlib.util.spec_from_file_location("run_limits_guard", GUARD)
guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)

try:
    import yaml  # noqa: F401
    HAVE_YAML = True
except ImportError:
    HAVE_YAML = False

PROFILE = """\
artifacts_dir: artifacts
limits:
  environment: test
  defaults:
    max_agent_calls:       { value: 3,   on_exceed: stop }
    max_agent_iterations:  { value: 1,   on_exceed: escalate }
    max_tool_calls:        { value: 10,  on_exceed: stop }
    max_execution_seconds: { value: 100, on_exceed: stop }
    max_total_tokens:      { value: 500, on_exceed: stop }
    max_cost_usd:          { value: 1.0, on_exceed: stop }
  environments:
    production: { max_agent_calls: 100 }
"""


def start(t, tool, uid, **kw):
    return {"t": t, "event": "tool_start", "session": "s1", "actor": "main", "tool": tool, "tool_use_id": uid, **kw}

def end(t, tool, uid, **kw):
    return {"t": t, "event": "tool_end", "session": "s1", "actor": "main", "tool": tool, "tool_use_id": uid, "ok": True, **kw}

def agent(t, uid, sub, stage):
    return [start(t, "Agent", uid, subagent=sub, stage=stage), end(t + 1000, "Agent", uid, subagent=sub, stage=stage)]

def brief(stage, run="artifacts/SHOP/20261226-01/"):
    return f"STAGE: {stage}\nSOURCE: fixtures/x.md\nARTIFACT_DIR: {run}\n"

def agent_call(sub, stage, uid="cur"):
    return {"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": "Agent", "tool_use_id": uid,
            "tool_input": {"subagent_type": sub, "prompt": brief(stage)}}

def ex(limit, actual, value, action):
    return {"limit": limit, "metric": limit[4:], "actual": actual, "value": value, "on_exceed": action}


class Counters(unittest.TestCase):
    def test_current_agent_call_is_counted(self):
        events = agent(0, "a1", "requirement-reviewer", "review") + [start(3000, "Read", "r1"), end(3010, "Read", "r1")]
        c = guard.counters(events, agent_call("task-designer", "design"))
        self.assertEqual(c, {"tool_calls": 3, "agent_calls": 2, "agent_iterations": 0})

    def test_repeat_of_same_agent_and_stage_is_an_iteration(self):
        events = agent(0, "a1", "requirement-reviewer", "review") + agent(5000, "a2", "test-designer", "design")
        c = guard.counters(events, agent_call("test-designer", "design"))
        self.assertEqual((c["agent_calls"], c["agent_iterations"]), (3, 1))
        c = guard.counters(events, agent_call("test-designer", "create"))       # другой этап — не повтор
        self.assertEqual((c["agent_calls"], c["agent_iterations"]), (3, 0))

    def test_current_call_already_in_journal_is_not_counted_twice(self):
        events = agent(0, "a1", "requirement-reviewer", "review") + [start(5000, "Agent", "cur", subagent="task-designer", stage="design")]
        c = guard.counters(events, agent_call("task-designer", "design", uid="cur"))
        self.assertEqual(c, {"tool_calls": 2, "agent_calls": 2, "agent_iterations": 0})

    def test_mcp_call_counts_as_tool_call_only(self):
        events = agent(0, "a1", "requirement-reviewer", "review")
        c = guard.counters(events, {"tool_name": "mcp__atlassian__createJiraIssue", "tool_use_id": "m1", "tool_input": {}})
        self.assertEqual(c, {"tool_calls": 2, "agent_calls": 1, "agent_iterations": 0})

    def test_only_agents_and_mcp_are_guarded(self):
        for tool in ("Agent", "Task", "mcp__qase__qase_case_create", "mcp__atlassian__getJiraIssue"):
            self.assertTrue(guard.guarded(tool), tool)
        for tool in ("Write", "Edit", "Read", "Glob", "Grep", "AskUserQuestion", "ToolSearch", None):
            self.assertFalse(guard.guarded(tool), tool)


class Decide(unittest.TestCase):
    def test_nothing_exceeded(self):
        self.assertEqual(guard.decide([], set()), (False, "", []))

    def test_stop_always_denies(self):
        for notified in (set(), {"max_agent_calls"}):
            deny, msg, notify = guard.decide([ex("max_agent_calls", 10, 9, "stop")], notified)
            self.assertTrue(deny)
            self.assertIn("LIMIT EXCEEDED: max_agent_calls 10 > 9; on_exceed=stop", msg)
            self.assertIn("summary.md", msg)
            self.assertEqual(notify, [])

    def test_escalate_denies_once(self):
        e = [ex("max_agent_iterations", 5, 4, "escalate")]
        deny, msg, notify = guard.decide(e, set())
        self.assertTrue(deny)
        self.assertIn("LIMIT EXCEEDED: max_agent_iterations 5 > 4; on_exceed=escalate", msg)
        self.assertIn("отклонён один раз", msg)
        self.assertEqual(notify, ["max_agent_iterations"])
        self.assertEqual(guard.decide(e, {"max_agent_iterations"}), (False, "", []))

    def test_hard_ceiling_for_escalate_and_fallback(self):
        for action in ("escalate", "fallback"):
            self.assertFalse(guard.decide([ex("max_tool_calls", 20, 10, action)], {"max_tool_calls"})[0])   # ровно ×2 — ещё нет
            deny, msg, notify = guard.decide([ex("max_tool_calls", 21, 10, action)], {"max_tool_calls"})
            self.assertTrue(deny)
            self.assertIn("жёсткий потолок 20", msg)
            self.assertEqual(notify, [])

    def test_several_limits_in_one_message(self):
        deny, msg, notify = guard.decide([ex("max_agent_iterations", 2, 1, "escalate"), ex("max_cost_usd", 5.5, 5.0, "stop")], set())
        self.assertTrue(deny)
        self.assertIn("max_agent_iterations 2 > 1", msg)
        self.assertIn("max_cost_usd 5.5 > 5", msg)
        self.assertIn("остановлены", msg)


@unittest.skipUnless(METRICS.is_file() and HAVE_YAML, "needs scripts/run-metrics.py (metrics branch) and PyYAML")
class Hook(unittest.TestCase):
    """Хук как процесс: временный проект с профилем, журнал метрик в каталоге прогона."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "project"
        self.run_dir = self.root / "artifacts/SHOP/20261226-01"
        self.run_dir.mkdir(parents=True)
        (self.root / "qa-profile.yaml").write_text(PROFILE, encoding="utf-8")
        self.state = Path(self.tmp.name) / "metrics-state"; self.state.mkdir()
        self.env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.root), QA_METRICS_STATE_DIR=str(self.state),
                        QA_LIMITS_STATE_DIR=str(Path(self.tmp.name) / "limits-state"), QA_LIMITS_METRICS_SCRIPT=str(METRICS))

    def tearDown(self):
        self.tmp.cleanup()

    def journal(self, events):
        (self.run_dir / "metrics.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")

    def bind(self, buffer=()):
        (self.state / "s1.json").write_text(json.dumps({"run_dir": str(self.run_dir), "buffer": list(buffer)}), encoding="utf-8")

    def hook(self, event, env=None):
        p = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(event), capture_output=True, text=True,
                           env=env or self.env, timeout=20)
        return p.returncode, p.stderr

    def three_agents(self):
        return (agent(0, "a1", "requirement-reviewer", "review") + agent(2000, "a2", "task-designer", "design")
                + agent(4000, "a3", "test-designer", "design"))

    def test_within_limits(self):
        self.journal(agent(0, "a1", "requirement-reviewer", "review")); self.bind()
        self.assertEqual(self.hook(agent_call("task-designer", "design")), (0, ""))

    def test_agent_calls_limit_stops_the_run(self):
        self.journal(self.three_agents()); self.bind()
        code, err = self.hook(agent_call("task-designer", "create"))
        self.assertEqual(code, 2)
        self.assertIn("LIMIT EXCEEDED: max_agent_calls 4 > 3; on_exceed=stop", err)
        self.assertEqual(self.hook(agent_call("task-designer", "create"))[0], 2)          # повтор не проходит

    def test_report_files_can_still_be_written_after_stop(self):
        self.journal(self.three_agents()); self.bind()
        for tool, inp in [("Write", {"file_path": str(self.run_dir / "summary.md")}), ("Edit", {"file_path": str(self.run_dir / "run-log.md")}),
                          ("Read", {"file_path": "CLAUDE.md"}), ("AskUserQuestion", {})]:
            self.assertEqual(self.hook({"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": tool, "tool_input": inp}), (0, ""), tool)

    def test_first_brief_binds_the_session_itself(self):
        self.journal(self.three_agents())                    # состояния сессии ещё нет: каталог — из ARTIFACT_DIR брифа
        self.assertEqual(self.hook(agent_call("task-designer", "create"))[0], 2)

    def test_events_still_in_session_buffer_are_counted(self):
        self.bind(buffer=self.three_agents())                # журнал ещё не сброшен на диск
        self.assertEqual(self.hook(agent_call("task-designer", "create"))[0], 2)

    def test_escalate_once_then_pass(self):
        self.journal(agent(0, "a1", "requirement-reviewer", "review")); self.bind()
        code, err = self.hook(agent_call("requirement-reviewer", "review"))                # 1-й повтор: в лимите
        self.assertEqual(code, 0)
        self.journal(agent(0, "a1", "requirement-reviewer", "review") + agent(2000, "a2", "requirement-reviewer", "review"))
        code, err = self.hook(agent_call("requirement-reviewer", "review"))                # 2-й повтор: 2 > 1
        self.assertEqual(code, 2)
        self.assertIn("LIMIT EXCEEDED: max_agent_iterations 2 > 1; on_exceed=escalate", err)
        self.assertEqual(self.hook(agent_call("requirement-reviewer", "review")), (0, ""))  # сообщено — дальше проходит

    def test_mcp_tool_calls_limit_applies_to_subagents(self):
        events = [x for i in range(10) for x in (start(i * 10, "Read", f"r{i}"), end(i * 10 + 5, "Read", f"r{i}"))]
        self.journal(events); self.bind()
        code, err = self.hook({"hook_event_name": "PreToolUse", "session_id": "s1", "agent_type": "task-designer",
                               "tool_name": "mcp__atlassian__createJiraIssue", "tool_use_id": "m1", "tool_input": {}})
        self.assertEqual(code, 2)
        self.assertIn("max_tool_calls 11 > 10", err)

    def test_execution_time_limit(self):
        self.journal([{"t": 0, "event": "prompt", "session": "s1"}, start(10, "Read", "r1"), end(150000, "Read", "r1")]); self.bind()
        code, err = self.hook(agent_call("requirement-reviewer", "review"))
        self.assertEqual(code, 2)
        self.assertIn("LIMIT EXCEEDED: max_execution_seconds 150 > 100; on_exceed=stop", err)

    def test_tokens_from_usage_snapshot(self):
        self.journal([{"t": 0, "event": "prompt", "session": "s1"}, {"t": 50, "event": "stop", "session": "s1"},
                      {"t": 50, "event": "usage", "input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 400,
                       "cache_creation_input_tokens": 0, "llm_calls": 3}]); self.bind()
        code, err = self.hook(agent_call("requirement-reviewer", "review"))
        self.assertEqual(code, 2)
        self.assertIn("max_total_tokens 550 > 500", err)

    def test_environment_from_profile(self):
        (self.root / "qa-profile.yaml").write_text(PROFILE.replace("environment: test", "environment: production"), encoding="utf-8")
        self.journal(self.three_agents()); self.bind()
        self.assertEqual(self.hook(agent_call("task-designer", "create")), (0, ""))        # production: 100 вызовов

    def test_silent_when_session_has_no_run(self):
        self.assertEqual(self.hook({"hook_event_name": "PreToolUse", "session_id": "other", "tool_name": "mcp__qase__qase_get",
                                    "tool_input": {}}), (0, ""))
        self.assertEqual(self.hook({"hook_event_name": "PreToolUse", "session_id": "other", "tool_name": "Agent",
                                    "tool_input": {"subagent_type": "Explore", "prompt": "find files"}}), (0, ""))

    def test_silent_without_metrics_hook_or_on_bad_input(self):
        self.journal(self.three_agents()); self.bind()
        env = dict(self.env, QA_LIMITS_METRICS_SCRIPT=str(self.root / "missing.py"))
        self.assertEqual(self.hook(agent_call("task-designer", "create"), env), (0, ""))
        p = subprocess.run([sys.executable, str(GUARD)], input="not json", capture_output=True, text=True, env=self.env, timeout=20)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        (self.root / "qa-profile.yaml").write_text("limits: [broken", encoding="utf-8")
        self.assertEqual(self.hook(agent_call("task-designer", "create")), (0, ""))


if __name__ == "__main__":
    unittest.main()
