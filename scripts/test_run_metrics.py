#!/usr/bin/env python3
"""Тесты хука scripts/run-metrics.py (без модели): python3 -m unittest scripts/test_run_metrics.py

События подаются хуку на stdin так же, как это делает Claude Code; часы задаёт QA_METRICS_NOW_MS.
"""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "scripts/run-metrics.py"
T0 = 1_800_000_000_000
LEVELS = ("INFO", "WARN", "ERROR")
HEX = set("0123456789abcdef")

def load_hook():
    import importlib.util
    spec = importlib.util.spec_from_file_location("qa_run_metrics_under_test", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

MESSAGES = set(load_hook().MESSAGES.values())
SECRET_TEXT = "TOP-SECRET-PROMPT-TEXT"          # маркер: не должен попасть в журнал ни из какого поля


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="run-metrics-test-")).resolve()
        self.ws, self.state = self.tmp / "ws", self.tmp / "state"
        self.run_dir = self.ws / "artifacts/SHOP-promo/20261226-01"
        self.ws.mkdir()
        self.t = T0
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def hook(self, raw, dt=1000):
        self.t += dt
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.ws), QA_METRICS_STATE_DIR=str(self.state), QA_METRICS_NOW_MS=str(self.t))
        p = subprocess.run([sys.executable, str(HOOK)], input=raw if isinstance(raw, str) else json.dumps(raw),
                           capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), "хук не блокирует и ничего не печатает")

    def ev(self, name, dt=1000, **fields):
        self.hook(dict({"hook_event_name": name, "session_id": "sess-1", "cwd": str(self.ws),
                        "transcript_path": str(self.tmp / "transcript.jsonl")}, **fields), dt)

    def tool(self, name, tid, inp=None, resp=None, dt=1000, fail=None, **common):
        self.ev("PreToolUse", tool_name=name, tool_use_id=tid, tool_input=inp or {}, **common)
        if fail is None:
            self.ev("PostToolUse", dt, tool_name=name, tool_use_id=tid, tool_input=inp or {}, tool_response=resp or {"content": SECRET_TEXT}, **common)
        else:
            self.ev("PostToolUseFailure", dt, tool_name=name, tool_use_id=tid, tool_input=inp or {}, **dict(common, **fail))

    def write(self, rel, tid, text="x"):
        """Агент пишет файл: Pre → сама запись → Post."""
        p = self.ws / rel
        self.ev("PreToolUse", tool_name="Write", tool_use_id=tid, tool_input={"file_path": str(p), "content": SECRET_TEXT})
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
        self.ev("PostToolUse", tool_name="Write", tool_use_id=tid, tool_input={"file_path": str(p), "content": SECRET_TEXT},
                tool_response={"filePath": str(p)})

    def transcript(self):
        """Транскрипт сессии в формате Claude Code: главный файл + subagents/; один ответ модели — несколько строк."""
        import datetime as dt
        ts = lambda ms: dt.datetime.fromtimestamp(ms / 1000, tz=dt.timezone.utc).isoformat().replace("+00:00", "Z")
        row = lambda mid, t, i, o, block="text": json.dumps({"type": "assistant", "timestamp": ts(t), "message": {
            "id": mid, "model": "claude-test-1", "content": [{"type": block, "text": SECRET_TEXT}],
            "usage": {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 10}}})
        main = self.tmp / "transcript.jsonl"
        main.write_text("\n".join([row("m0", T0 - 3_600_000, 999, 999),            # до прогона — не считается
                                   row("m1", T0 + 5000, 5, 50), row("m1", T0 + 5000, 5, 70, "tool_use"),   # один ответ, две строки
                                   "not json", json.dumps({"type": "user", "message": {"usage": {}}}),
                                   row("m2", T0 + 9000, 7, 30)]) + "\n")
        sub = self.tmp / "transcript" / "subagents"; sub.mkdir(parents=True)
        (sub / "agent-ag-1.jsonl").write_text(row("s1", T0 + 12000, 3, 20, "tool_use") + "\n")

    def journal(self):
        return [json.loads(l) for l in (self.run_dir / "metrics.jsonl").read_text().splitlines()]

    def summary(self):
        return json.loads((self.run_dir / "metrics.json").read_text())

    def cli(self, *args):
        return subprocess.run([sys.executable, str(HOOK), *args], capture_output=True, text=True, timeout=20,
                              env=dict(os.environ, CLAUDE_PROJECT_DIR=str(self.ws)))

    def flow(self):
        """Короткий прогон: оркестратор → reviewer (успех) → task-designer (сбой), ошибки и повтор инструмента."""
        brief = f"STAGE: review\nSOURCE: input/x.md\nARTIFACT_DIR: artifacts/SHOP-promo/20261226-01/\n{SECRET_TEXT}"
        self.ev("SessionStart", source="startup")
        self.ev("UserPromptSubmit", prompt=f"/qa-flow input/x.md {SECRET_TEXT}")
        self.tool("Read", "t1", {"file_path": "qa-profile.yaml"})
        self.write("artifacts/SHOP-promo/20261226-01/run-log.md", "t2")
        self.ev("PreToolUse", tool_name="Agent", tool_use_id="a1", tool_input={"subagent_type": "requirement-reviewer", "prompt": brief})
        sub = {"agent_id": "ag-1", "agent_type": "requirement-reviewer"}
        self.ev("SubagentStart", **sub)
        self.tool("mcp__atlassian__getConfluenceContent", "t3", {"id": "196610"}, fail={"error": f"Request timed out after 30s {SECRET_TEXT}"}, **sub)
        self.tool("mcp__atlassian__getConfluenceContent", "t4", {"id": "196610"}, dt=2500, **sub)
        self.tool("Grep", "t5", {"pattern": SECRET_TEXT}, fail={"error": "boom", "is_interrupt": False}, **sub)
        self.ev("SubagentStop", agent_transcript_path="/x/agent-ag-1.jsonl", last_assistant_message=SECRET_TEXT, **sub)
        self.ev("PostToolUse", tool_name="Agent", tool_use_id="a1", tool_input={"subagent_type": "requirement-reviewer", "prompt": brief},
                tool_response={"status": "completed", "totalDurationMs": 42000, "totalTokens": 12345, "totalToolUseCount": 3,
                               "content": [{"type": "text", "text": f"HANDOFF\nagent: requirement-reviewer  stage: review  status: DONE  mode: offline\n"
                                                                    f"artifact: x\ngate: PASS WITH NOTES\n{SECRET_TEXT}"}]})
        self.tool("Agent", "a2", {"subagent_type": "task-designer", "prompt": "STAGE: design\n"}, fail={"error": "agent crashed"})
        self.tool("AskUserQuestion", "t6", {"questions": [SECRET_TEXT]}, dt=60000)
        self.ev("PreToolUse", tool_name="Bash", tool_use_id="t7", tool_input={"command": SECRET_TEXT})     # отклонён другим хуком
        self.write("artifacts/SHOP-promo/20261226-01/summary.md", "t8", "# Summary\nStatus: PARTIAL · Team: QA\n")
        self.ev("Stop", last_assistant_message=SECRET_TEXT)


class TestHook(Sandbox):
    def test_journal_and_summary(self):
        self.flow()
        j, s = self.journal(), self.summary()
        self.assertEqual(j[0]["event"], "prompt", "журнал начинается с запроса, который привёл к прогону")
        self.assertEqual(j[-1]["event"], "stop")
        self.assertEqual((s["schema"], s["run_id"], s["source_id"]), ("qa-agent-run-metrics/2", "20261226-01", "SHOP-promo"))
        self.assertEqual((s["status"], s["flow_status"]), ("error", "PARTIAL"), "сбой агента → error; итог флоу — из summary.md")
        self.assertEqual(s["duration_ms"], j[-1]["t"] - j[0]["t"])
        self.assertEqual(s["user_wait_ms"], 60000)
        self.assertEqual(s["active_ms"], s["duration_ms"] - 60000)
        a = s["agents"]
        self.assertEqual((a["calls"], a["failed"]), (2, 1))
        r = a["runs"][0]
        self.assertEqual((r["agent"], r["stage"], r["duration_ms"], r["ok"], r["handoff_status"], r["gate"], r["mode"], r["tool_uses"], r["total_tokens"]),
                         ("requirement-reviewer", "review", 42000, True, "DONE", "PASS WITH NOTES", "offline", 3, 12345))
        self.assertEqual((a["runs"][1]["agent"], a["runs"][1]["ok"], a["runs"][1]["stage"]), ("task-designer", False, "design"))
        self.assertEqual(a["by_agent"]["requirement-reviewer"]["tool_calls"], 3)
        t = s["tools"]
        self.assertEqual((t["calls"], t["failed"], t["retries"], t["timeouts"], t["unfinished"]), (7, 2, 1, 1, 1))
        self.assertEqual((t["failure_rate"], t["retries_per_call"]), (round(2 / 7, 4), round(1 / 7, 4)))
        self.assertEqual(s["operations"], {"total": 9, "timeouts": 1, "timeout_rate": round(1 / 9, 4)}, "операции = инструменты + агенты")
        self.assertTrue(s["has_retries"])
        m = t["by_tool"]["mcp__atlassian__getConfluenceContent"]
        self.assertEqual((m["calls"], m["failed"], m["timeouts"], m["retries"], m["duration_max_ms"]), (2, 1, 1, 1, 2500))
        self.assertEqual(t["by_actor"]["requirement-reviewer"], {"calls": 3, "failed": 2})

    def test_no_prompts_arguments_or_responses_in_journal(self):
        self.flow()
        raw = (self.run_dir / "metrics.jsonl").read_text() + (self.run_dir / "metrics.json").read_text()
        for leak in (SECRET_TEXT, "196610", "qa-profile.yaml", "transcript", str(self.tmp), "boom", "crashed", "timed out"):
            self.assertNotIn(leak, raw, leak)
        allowed = {"ts", "t", "event", "session", "actor", "agent_id", "tool", "tool_use_id", "ok", "duration_ms", "error_kind",
                   "subagent", "stage", "handoff_status", "gate", "mode", "total_tokens", "tool_uses", "source", "reason", "background",
                   "level", "trace_id", "span_id", "parent_span_id", "step", "message", "artifact", "retry", "attempt", "status",
                   "gate_name", "agent", "limit", "on_exceed"}
        for e in self.journal():
            self.assertLessEqual(set(e), allowed, e)
            self.assertIn(e["message"], MESSAGES, "сообщение — только из фиксированного набора шаблонов")
        for fmt in ("text", "log"):
            out = self.cli("--trace", str(self.run_dir), "--format", fmt).stdout
            for leak in (SECRET_TEXT, "196610", "qa-profile.yaml", str(self.tmp), "boom", "crashed", "timed out"):
                self.assertNotIn(leak, out, (fmt, leak))

    def test_tokens_and_cost_not_available_without_transcript(self):
        self.flow()
        s = self.summary()
        self.assertEqual((s["tokens"]["status"], s["tokens"]["input_tokens"], s["tokens"]["output_tokens"]), ("not_available", None, None))
        self.assertEqual((s["llm"]["calls"], s["llm"]["agent_iterations"], s["llm"]["status"]), (None, None, "not_available"))
        self.assertEqual((s["llm"]["latency_avg_ms"], s["llm"]["latency_status"]), (None, "not_available"))
        self.assertEqual((s["cost_usd"], s["cost_status"]), (None, "not_available"))

    def test_tokens_from_transcript(self):
        self.transcript()
        self.flow()
        s = self.summary()
        by_model = s["tokens"].pop("by_model")
        self.assertEqual(s["tokens"], {"input_tokens": 15, "output_tokens": 120, "cache_read_input_tokens": 300,
                                       "cache_creation_input_tokens": 30, "status": "ok", "source": "transcript"})
        self.assertEqual(by_model, {"claude-test-1": {"input_tokens": 15, "output_tokens": 120, "cache_read_input_tokens": 300,
                                                      "cache_creation_input_tokens": 30, "llm_calls": 3}})
        self.assertEqual((s["llm"]["calls"], s["llm"]["agent_iterations"], s["llm"]["models"]), (3, 2, ["claude-test-1"]),
                         "итерация = ответ модели с вызовом инструмента; финальный ответ — LLM-вызов, но не итерация")
        self.assertEqual((s["cost_usd"], s["cost_status"]), (None, "not_available"), "нет цен в профиле — стоимость не выдумывается")
        self.assertNotIn(SECRET_TEXT, (self.run_dir / "metrics.jsonl").read_text())

    def test_cost_from_profile_pricing(self):
        (self.ws / "qa-profile.yaml").write_text(
            "team: QA\nartifacts_dir: artifacts\n"
            "pricing:                 # цены команды\n  currency: USD\n  per_tokens: 1000\n  models:\n"
            "    claude-test: { input: 3, output: 15, cache_read: 0.3, cache_write: 3.75 }   # префикс имени модели\n"
            "    default:\n      input: 100\n      output: 100\n"
            "limits:\n  models: 5\n")
        self.transcript()
        self.flow()
        s = self.summary()
        # Cost = Input × Price_in + Output × Price_out (+ кэш по своим ценам): (15×3 + 120×15 + 300×0.3 + 30×3.75) / 1000
        self.assertEqual((s["cost_usd"], s["cost_status"], s["cost_by_model"], s["cost_unpriced"]),
                         (2.0475, "ok", {"claude-test-1": 2.0475}, []))
        self.assertIn("qa-profile.yaml", s["cost_source"])
        agg = json.loads(self.cli("--report", str(self.ws / "artifacts"), "--json").stdout)["aggregate"]
        self.assertEqual((agg["cost_usd"], agg["cost_avg_per_run_usd"], agg["runs_with_cost"], agg["cost_status"]), (2.0475, 2.0475, 1, "ok"))
        self.assertIn("2.0475", self.cli("--report", str(self.ws / "artifacts")).stdout)

    def test_cost_is_recomputed_from_journal_and_partial_without_some_prices(self):
        self.transcript()
        self.flow()
        self.assertEqual(self.summary()["cost_status"], "not_available")
        prof = self.ws / "qa-profile.yaml"
        prof.write_text("pricing:\n  per_tokens: 1000\n  models:\n    claude-test-1: { input: 3, output: 15 }\n")
        self.assertEqual(self.cli("--summarize", str(self.run_dir)).returncode, 0)        # цены появились позже прогона
        s = self.summary()
        self.assertEqual((s["cost_usd"], s["cost_status"]), (1.845, "partial"), "токены кэша без цены не оцениваются молча")
        self.assertEqual(s["cost_unpriced"], ["claude-test-1:cache_read", "claude-test-1:cache_write"])
        prof.write_text("pricing:\n  models:\n    other-model: { input: 3, output: 15 }\n")
        self.cli("--summarize", str(self.run_dir))
        s = self.summary()
        self.assertEqual((s["cost_usd"], s["cost_status"], s["cost_unpriced"]), (None, "not_available", ["claude-test-1"]))
        for broken in ("pricing: 5\n", "pricing:\n  models: [1, 2]\n", "pricing:\n  models:\n    m: { input: abc, output: -1 }\n", "pricing:\n\t{{{\n"):
            prof.write_text(broken)
            self.assertEqual(self.cli("--summarize", str(self.run_dir)).returncode, 0, broken)
            self.assertEqual(self.summary()["cost_status"], "not_available", broken)

    def test_bind_by_agent_brief_and_never_creates_run_dir(self):
        self.ev("UserPromptSubmit", prompt="go")
        self.ev("PreToolUse", tool_name="Agent", tool_use_id="a1",
                tool_input={"subagent_type": "requirement-reviewer", "prompt": "STAGE: review\nARTIFACT_DIR: artifacts/SRC/20261226-02/\n"})
        run = self.ws / "artifacts/SRC/20261226-02"
        self.assertFalse(run.exists(), "каталог прогона создаёт агент, а не хук")
        run.mkdir(parents=True)
        self.ev("PreToolUse", tool_name="Read", tool_use_id="t1", tool_input={"file_path": "x"}, agent_type="requirement-reviewer", agent_id="ag")
        self.assertEqual([e["event"] for e in map(json.loads, (run / "metrics.jsonl").read_text().splitlines())],
                         ["prompt", "step_start", "tool_start", "tool_start"])

    def test_requests_without_a_run_leave_no_files(self):
        self.ev("SessionStart", source="startup")
        self.ev("UserPromptSubmit", prompt="поправь README")
        self.tool("Read", "t1", {"file_path": "artifacts/SHOP-promo/20261226-01/run-log.md"})     # чтение прошлого прогона не привязывает
        self.write("README.md", "t2")
        self.write("artifacts/legacy-without-run-id/01_requirements_review.md", "t3")
        self.ev("Stop")
        self.assertEqual(sorted(p.name for p in self.ws.rglob("metrics.json*")), [])
        self.ev("SessionEnd", reason="other")
        self.assertEqual([p.name for p in self.state.iterdir()], [], "состояние сессии удаляется на SessionEnd")

    def test_next_request_binds_again_and_idle_time_is_excluded(self):
        self.flow()
        before = len(self.journal())
        self.ev("UserPromptSubmit", prompt="а теперь другое")                # не про прогон → в метрики не попадает
        self.tool("Read", "u1", {"file_path": "README.md"})
        self.ev("Stop")
        self.assertEqual(len(self.journal()), before)
        self.ev("UserPromptSubmit", dt=300000, prompt="да, создавай")
        self.write("artifacts/SHOP-promo/20261226-01/02_tasks.md", "u2")
        self.ev("Stop")
        s = self.summary()
        self.assertEqual(s["prompts"], 2)
        self.assertGreaterEqual(s["idle_ms"], 300000)
        self.assertEqual(s["active_ms"], s["duration_ms"] - s["idle_ms"] - s["user_wait_ms"])

    def test_garbage_input_never_blocks(self):
        for raw in ["", "not json", "[]", "null", "42", '{"hook_event_name": 5}', '{"hook_event_name": "PreToolUse"}',
                    json.dumps({"hook_event_name": "PostToolUse", "session_id": {"a": 1}, "tool_name": ["x"], "tool_input": "str",
                                "tool_response": 7, "tool_use_id": None, "duration_ms": "fast"}),
                    json.dumps({"hook_event_name": "PreToolUse", "session_id": "../../etc/passwd", "tool_name": "Write",
                                "tool_input": {"file_path": "\u0000bad\npath" * 2000}}),
                    json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": {"prompt": "ARTIFACT_DIR: ../../outside/20261226-01/"}}),
                    json.dumps({"hook_event_name": "UnknownEvent", "session_id": "s"})]:
            self.hook(raw)
        self.assertFalse(any(self.tmp.parent.glob("outside")))
        for p in self.state.iterdir():                               # имя файла состояния — из очищенного session_id
            self.assertEqual(p.parent, self.state)

    def test_broken_state_and_unwritable_run_dir_do_not_block(self):
        self.state.mkdir()
        (self.state / "sess-1.json").write_text("{broken")
        self.flow()
        self.assertEqual(self.summary()["agents"]["calls"], 2)
        (self.run_dir / "metrics.jsonl").unlink(); (self.run_dir / "metrics.jsonl").mkdir()      # запись невозможна
        self.ev("PreToolUse", tool_name="Read", tool_use_id="z1", tool_input={})

    def test_writes_only_inside_run_dir(self):
        self.flow()
        created = sorted(str(p.relative_to(self.ws)) for p in self.ws.rglob("*") if p.is_file())
        self.cli("--trace", str(self.run_dir))                       # просмотр трассы файлов не создаёт
        created = sorted(str(p.relative_to(self.ws)) for p in self.ws.rglob("*") if p.is_file())
        self.assertEqual(created, ["artifacts/SHOP-promo/20261226-01/metrics.json", "artifacts/SHOP-promo/20261226-01/metrics.jsonl",
                                   "artifacts/SHOP-promo/20261226-01/run-log.md", "artifacts/SHOP-promo/20261226-01/summary.md"])


class TestTrace(Sandbox):
    """Структурированный лог и трассировка: уровни, trace / span, этапы, гейты, просмотр и экспорт."""
    DIR = "artifacts/SHOP-promo/20261226-01"

    def agent(self, tid, name, stage, handoff, inner=(), aid=None, extra=""):
        """Вызов агента целиком: Pre Agent → SubagentStart → его инструменты → SubagentStop → Post Agent с HANDOFF."""
        brief = f"STAGE: {stage}\nARTIFACT_DIR: {self.DIR}/\n{SECRET_TEXT}"
        sub = {"agent_id": aid or f"ag-{tid}", "agent_type": name}
        self.ev("PreToolUse", tool_name="Agent", tool_use_id=tid, tool_input={"subagent_type": name, "prompt": brief})
        self.ev("SubagentStart", **sub)
        for i, tool in enumerate(inner):
            self.tool(tool, f"{tid}-{i}", {"q": SECRET_TEXT}, **sub)
        self.ev("SubagentStop", **sub)
        self.agent_end(tid, name, brief, handoff, extra)

    def agent_end(self, tid, name, brief, handoff, extra=""):
        status, gate = handoff
        text = f"HANDOFF\nagent: {name}  status: {status}  mode: offline\ngate: {gate}\nerrors: {extra or '-'}\n{SECRET_TEXT}"
        self.ev("PostToolUse", tool_name="Agent", tool_use_id=tid, tool_input={"subagent_type": name, "prompt": brief},
                tool_response={"status": "completed", "content": [{"type": "text", "text": text}]})

    def full_flow(self):
        """review → Gate 1 → design 2a ‖ 2b → create tracker → create TMS → summary с таблицей гейтов."""
        self.ev("UserPromptSubmit", prompt=f"/qa-flow x {SECRET_TEXT}")
        self.write(f"{self.DIR}/run-log.md", "w1")
        self.agent("a1", "requirement-reviewer", "review", ("DONE", "PASS WITH NOTES"), ["Read", "Write"])
        brief = f"STAGE: design\nARTIFACT_DIR: {self.DIR}/\n"
        for tid, name in (("a2", "task-designer"), ("a3", "test-designer")):                    # параллельно: оба Pre, затем оба Post
            self.ev("PreToolUse", tool_name="Agent", tool_use_id=tid, tool_input={"subagent_type": name, "prompt": brief})
        for aid, name in (("ag-t", "task-designer"), ("ag-c", "test-designer")):
            self.ev("SubagentStart", agent_id=aid, agent_type=name)
        self.tool("Write", "d1", {"file_path": str(self.ws / self.DIR / "03_test_model.md")}, agent_id="ag-c", agent_type="test-designer")
        self.tool("Write", "d2", {"file_path": str(self.ws / self.DIR / "02_tasks.md")}, agent_id="ag-t", agent_type="task-designer")
        self.agent_end("a3", "test-designer", brief, ("DONE", "PASS"))
        self.agent_end("a2", "task-designer", brief, ("DONE", "PASS"))
        self.tool("AskUserQuestion", "q1", {"questions": [SECRET_TEXT]}, dt=30000)
        self.agent("a4", "task-designer", "create", ("DONE", "PASS"), ["mcp__atlassian__createJiraIssue"])
        self.agent("a5", "test-designer", "create", ("DONE", "PASS"), ["mcp__qase__qase_case_create"])
        self.write(f"{self.DIR}/summary.md", "w2", "# Summary\nStatus: SUCCESS · Team: QA\n## 6. Quality gates\n"
                   "| Gate | Result | Проверено оркестратором | Комментарий |\n|---|---|---|---|\n"
                   f"| Gate 1 | PASS WITH NOTES | да | {SECRET_TEXT} |\n| Gate 2a | PASS | да | ok |\n| Gate 2b | PASS | да | ok |\n"
                   f"| Final Gate | PASS | да | {SECRET_TEXT} |\n")
        self.ev("Stop")

    def gate1_stop(self):
        self.ev("UserPromptSubmit", prompt="/qa-flow x")
        self.write(f"{self.DIR}/run-log.md", "w1")
        self.agent("a1", "requirement-reviewer", "review", ("DONE", "FAIL"), ["Read", "Write"])
        self.write(f"{self.DIR}/summary.md", "w2", "# Summary\nStatus: FAILED · Team: QA\n| Gate | Result | x | y |\n|---|---|---|---|\n"
                   f"| Gate 1 | FAIL | да | Blocker ISS-1 {SECRET_TEXT} |\n| Gate 2a | — | — | не выполнялся |\n| Final Gate | — | — | — |\n")
        self.ev("Stop")

    def test_every_record_has_level_trace_span_and_message(self):
        self.flow()
        j, hook = self.journal(), load_hook()
        tid = hook.trace_id_of(self.run_dir)
        self.assertEqual((len(tid), set(tid) <= HEX), (32, True))
        for e in j:
            self.assertIn(e["level"], LEVELS, e)
            self.assertEqual(e["trace_id"], tid, "один Trace ID на прогон, выводится из source-id и run_id")
            self.assertTrue(len(e["span_id"]) == 16 and set(e["span_id"]) <= HEX, e)
            self.assertIn(e["message"], MESSAGES)
        self.assertNotEqual(tid, hook.trace_id_of(self.ws / "artifacts/SHOP-promo/20261226-02"))

    def test_levels_by_event_kind(self):
        self.flow()
        self.ev("StopFailure", error="rate_limit")
        lv = lambda **want: [e["level"] for e in self.journal() if all(e.get(k) == v for k, v in want.items())]
        self.assertEqual(lv(event="prompt"), ["INFO"])
        self.assertEqual(lv(event="tool_end", tool_use_id="t1"), ["INFO"], "штатный вызов")
        self.assertEqual(lv(event="tool_end", tool_use_id="t3"), ["WARN"], "таймаут")
        self.assertEqual(lv(event="tool_start", tool_use_id="t4"), ["WARN"], "повтор после ошибки того же инструмента")
        self.assertEqual(lv(event="tool_end", tool_use_id="t4"), ["INFO"])
        self.assertEqual(lv(event="tool_end", tool_use_id="t5"), ["ERROR"], "сбой инструмента")
        self.assertEqual(lv(event="tool_end", tool_use_id="a1"), ["INFO"])
        self.assertEqual(lv(event="tool_end", tool_use_id="a2"), ["ERROR"], "сбой агента")
        self.assertEqual(lv(event="step_finish", stage="review"), ["INFO"])
        self.assertEqual(lv(event="step_finish", stage="design"), ["ERROR"])
        self.assertEqual(lv(event="tool_unfinished", tool_use_id="t7"), ["WARN"], "вызов, отклонённый хуком: нет события завершения")
        self.assertEqual(lv(event="stop"), ["INFO"])
        self.assertEqual(lv(event="stop_failure"), ["ERROR"])
        self.assertTrue(all(e.get("retry") for e in self.journal() if e.get("tool_use_id") == "t4"))
        s = self.summary()
        self.assertEqual(s["log_levels"], {lvl: sum(e["level"] == lvl for e in self.journal()) for lvl in LEVELS})
        self.assertEqual([(a["level"], a["event"], a.get("tool"), a.get("error_kind")) for a in s["alerts"]][:3],
                         [("WARN", "tool_end", "mcp__atlassian__getConfluenceContent", "timeout"),
                          ("WARN", "tool_start", "mcp__atlassian__getConfluenceContent", None), ("ERROR", "tool_end", "Grep", "error")])
        self.assertEqual(s["alerts"][-1]["event"], "stop_failure")

    def test_failed_and_blocked_handoff_levels(self):
        self.ev("UserPromptSubmit", prompt="x")
        self.write(f"{self.DIR}/run-log.md", "w1")
        self.agent("a1", "requirement-reviewer", "review", ("BLOCKED", "FAIL"))
        self.agent("a2", "requirement-reviewer", "review", ("FAILED", "FAIL"))
        self.ev("Stop")
        ends = [e for e in self.journal() if e["event"] == "tool_end" and e["tool"] == "Agent"]
        self.assertEqual([(e["level"], e["handoff_status"]) for e in ends], [("WARN", "BLOCKED"), ("ERROR", "FAILED")])
        fin = [e for e in self.journal() if e["event"] == "step_finish"]
        self.assertEqual([(e["attempt"], e["status"], e["gate"], e["level"]) for e in fin], [(1, "BLOCKED", "FAIL", "WARN"), (2, "FAILED", "FAIL", "ERROR")])

    def test_span_tree_is_connected(self):
        self.full_flow()
        j, s = self.journal(), self.summary()
        spans = {sp["span_id"]: sp for sp in s["spans"]}
        roots = [sp for sp in s["spans"] if sp["parent_span_id"] is None]
        self.assertEqual([r["kind"] for r in roots], ["run"], "родителя нет только у корня")
        for sp in s["spans"]:
            if sp["parent_span_id"] is not None:
                self.assertIn(sp["parent_span_id"], spans, sp)
        for e in j:                                             # записи журнала ссылаются на те же spans
            self.assertIn(e["span_id"], spans, e)
            if e["span_id"] != roots[0]["span_id"]:
                self.assertEqual(e["parent_span_id"], spans[e["span_id"]]["parent_span_id"], e)
        kind = lambda sid: spans[sid]["kind"]
        for sp in s["spans"]:
            parent = sp["parent_span_id"]
            if sp["kind"] == "agent":
                self.assertEqual((kind(parent), spans[parent]["name"]), ("step", sp["step"]), "вызов агента лежит в span своего этапа")
            if sp["kind"] == "tool" and sp["actor"] != "main":
                self.assertEqual((kind(parent), spans[parent]["name"]), ("agent", sp["actor"]), "инструмент субагента вложен в его span")
            if sp["kind"] == "tool" and sp["actor"] == "main":
                self.assertEqual(kind(parent), "run")
            if sp["kind"] == "step":
                self.assertEqual(kind(parent), "run")
        by_artifact = {sp["artifact"]: spans[sp["parent_span_id"]]["name"] for sp in s["spans"] if sp.get("artifact", "").startswith("0")}
        self.assertEqual(by_artifact, {"02_tasks": "task-designer", "03_test_model": "test-designer"}, "параллельные агенты не перепутаны")

    def test_steps_and_gates_of_full_flow(self):
        self.full_flow()
        j, s = self.journal(), self.summary()
        marks = [(e["event"], e["stage"]) for e in j if e["event"] in ("step_start", "step_finish")]
        self.assertEqual(marks, [("step_start", "review"), ("step_finish", "review"), ("step_start", "design"), ("step_finish", "design"),
                                 ("step_start", "create"), ("step_finish", "create"), ("step_start", "create"), ("step_finish", "create")])
        self.assertEqual([(x["step"], x["attempt"], x["status"], x["gate"], x["agents"]) for x in s["steps"]],
                         [("review", 1, "DONE", "PASS WITH NOTES", ["requirement-reviewer"]),
                          ("design", 1, "DONE", "PASS", ["task-designer", "test-designer"]),
                          ("create", 1, "DONE", "PASS", ["task-designer"]), ("create", 2, "DONE", "PASS", ["test-designer"])])
        for e in j:
            if e["event"] == "step_finish":
                self.assertGreater(e["duration_ms"], 0)
        design = next(x for x in s["steps"] if x["step"] == "design")
        self.assertEqual(design["duration_ms"], 9000, "этап — от первого вызова агента до завершения последнего")
        handoff = [(g["gate_name"], g["gate"], g["agent"]) for g in s["gates"] if g["source"] == "handoff"]
        self.assertEqual(handoff, [("Gate 1", "PASS WITH NOTES", "requirement-reviewer"), ("Gate 2b", "PASS", "test-designer"),
                                   ("Gate 2a", "PASS", "task-designer"), (None, "PASS", "task-designer"), (None, "PASS", "test-designer")])
        final = [(g["gate_name"], g["gate"], g["agent"]) for g in s["gates"] if g["source"] == "summary"]
        self.assertEqual(final, [("Gate 1", "PASS WITH NOTES", "main"), ("Gate 2a", "PASS", "main"), ("Gate 2b", "PASS", "main"), ("Final Gate", "PASS", "main")])
        for e in j:
            if e["event"] == "quality_gate":
                self.assertEqual((e["step"], e["reason"]), ("gate", None), "причины гейта в событиях нет — поле null")
        self.assertEqual((s["status"], s["flow_status"], s["log_levels"]["ERROR"], s["log_levels"]["WARN"]), ("ok", "SUCCESS", 0, 0))
        self.assertEqual({e.get("step") for e in j if e.get("agent_id")}, {"review", "design", "create"}, "step субагента — STAGE из брифа")

    def test_stop_on_gate_1(self):
        self.gate1_stop()
        j, s = self.journal(), self.summary()
        self.assertEqual([(x["step"], x["status"], x["gate"], x["level"]) for x in s["steps"]], [("review", "DONE", "FAIL", "WARN")])
        self.assertEqual([(g["gate_name"], g["gate"], g["source"]) for g in s["gates"]], [("Gate 1", "FAIL", "handoff"), ("Gate 1", "FAIL", "summary")])
        self.assertEqual({e["level"] for e in j if e["event"] == "quality_gate"}, {"WARN"}, "FAIL гейта — WARN: система отработала как задумано")
        self.assertEqual((s["status"], s["flow_status"], s["log_levels"]["ERROR"]), ("ok", "FAILED", 0))
        self.assertFalse([e for e in j if e.get("stage") in ("design", "create")], "после FAIL на Gate 1 этапов design / create нет")
        text = self.cli("--trace", str(self.run_dir)).stdout
        self.assertIn("Quality Gate Gate 1: FAIL", text)
        self.assertNotIn("Design", text)

    def test_summary_is_rewritten_without_duplicate_gates(self):
        self.gate1_stop()
        self.ev("UserPromptSubmit", prompt="поправь summary")
        p = self.ws / self.DIR / "summary.md"
        self.ev("PreToolUse", tool_name="Edit", tool_use_id="w3", tool_input={"file_path": str(p), "old_string": "a", "new_string": "b"})
        self.ev("PostToolUse", tool_name="Edit", tool_use_id="w3", tool_input={"file_path": str(p)}, tool_response={})
        self.ev("Stop")
        j = self.journal()
        self.assertEqual(len([e for e in j if e["event"] == "quality_gate" and e["source"] == "summary"]), 1, "тот же гейт дважды не пишется")
        self.assertEqual(len({e["trace_id"] for e in j}), 1, "следующий запрос того же прогона — та же трасса")

    def test_step_attempt_continues_in_next_request(self):
        self.gate1_stop()
        self.ev("UserPromptSubmit", prompt="ещё раз")
        self.agent("b1", "requirement-reviewer", "review", ("DONE", "PASS"))
        self.ev("Stop")
        starts = [e for e in self.journal() if e["event"] == "step_start"]
        self.assertEqual([e["attempt"] for e in starts], [1, 2])
        self.assertEqual(len({e["span_id"] for e in starts}), 2)

    def test_limit_events(self):
        self.ev("UserPromptSubmit", prompt="x")
        self.write(f"{self.DIR}/run-log.md", "w1")
        self.agent("a1", "test-designer", "design", ("BLOCKED", "FAIL"), extra="limit exceeded: max_cases 80 > 60")
        self.tool("mcp__qase__qase_case_create", "m1", fail={"error": "LIMIT EXCEEDED: max_tool_calls 41 > 40; on_exceed=stop\nВызовы остановлены"})
        self.write(f"{self.DIR}/summary.md", "w2", "Status: PARTIAL\n## Limits and budget\n| Limit | Value | Actual | Checked by | Result |\n|---|---|---|---|---|\n"
                   "| max_agent_calls | 9 | 4 | agent | ok |\n| max_cases | 60 | 80 | agent | exceeded → fallback |\n| `max_execution_seconds` | 900 | 950 | external | exceeded → escalate |\n")
        self.ev("Stop")
        got = [(e["limit"], e.get("on_exceed"), e["source"], e["level"]) for e in self.journal() if e["event"] == "limit_exceeded"]
        self.assertEqual(got, [("max_cases", None, "handoff", "WARN"), ("max_tool_calls", "stop", "tool_error", "ERROR"),
                               ("max_cases", "fallback", "summary", "WARN"), ("max_execution_seconds", "escalate", "summary", "WARN")])
        self.assertNotIn("80 > 60", (self.run_dir / "metrics.jsonl").read_text())
        self.assertIn("max_execution_seconds → escalate", self.cli("--trace", str(self.run_dir)).stdout)

    def test_old_format_journal_is_read(self):
        """Журнал схемы /1 (без level / trace_id / span_id) читается: поля достраиваются при чтении, файл не меняется."""
        self.full_flow()
        new = self.summary()
        derived = ("step_start", "step_finish", "quality_gate", "limit_exceeded", "tool_unfinished")
        drop = ("level", "trace_id", "span_id", "parent_span_id", "step", "message", "artifact", "retry")
        old = [{k: v for k, v in e.items() if k not in drop} for e in self.journal() if e["event"] not in derived]
        raw = "\n".join(map(json.dumps, old)) + "\n"
        (self.run_dir / "metrics.jsonl").write_text(raw)
        self.assertEqual(self.cli("--summarize", str(self.run_dir)).returncode, 0)
        s = self.summary()
        self.assertEqual((self.run_dir / "metrics.jsonl").read_text(), raw, "старый журнал не переписывается")
        for key in ("status", "duration_ms", "active_ms", "agents", "tools", "operations", "tokens", "trace_id"):
            self.assertEqual(s[key], new[key], key)
        self.assertEqual([(x["step"], x["status"], x["gate"]) for x in s["steps"]], [(x["step"], x["status"], x["gate"]) for x in new["steps"]])
        self.assertEqual([g["gate_name"] for g in s["gates"]], ["Gate 1", "Gate 2b", "Gate 2a", None, None], "гейты из HANDOFF; таблицу summary.md старый журнал не хранил")
        ids = {sp["span_id"] for sp in s["spans"]}
        self.assertTrue(all(sp["parent_span_id"] in ids for sp in s["spans"] if sp["kind"] != "run"))
        self.assertIn("S2 Review", self.cli("--trace", str(self.run_dir)).stdout)
        self.assertEqual(self.cli("--report", str(self.ws / "artifacts"), "--json").returncode, 0)

    def test_trace_text_output(self):
        self.flow()
        p = self.cli("--trace", str(self.run_dir))
        self.assertEqual(p.returncode, 0, p.stderr)
        text = p.stdout
        self.assertIn(f"Trace {self.summary()['trace_id']} · SHOP-promo/20261226-01", text)
        self.assertIn("S1 Старт → S2 Review (10.5 с) → S3 Quality Gate Gate 1: PASS WITH NOTES → S4 Design (1.0 с) → S5 Конец (PARTIAL)", text)
        lines = text.splitlines()
        row = lambda needle: next(l for l in lines if needle in l)
        self.assertTrue(row("Review (10.5 с) — DONE").startswith("S2"))
        self.assertIn("requirement-reviewer (42.0 с) — DONE · offline", text)
        self.assertIn("[WARN timeout]", row("mcp__atlassian__getConfluenceContent (1.0 с)"))
        self.assertIn("[WARN retry]", row("mcp__atlassian__getConfluenceContent (2.5 с)"))
        self.assertIn("[ERROR error]", row("Grep (1.0 с)"))
        self.assertIn("[WARN unfinished]", row("Bash"))
        self.assertIn("Write → summary", text)
        self.assertGreater(row("Grep (1.0 с)").index("Grep"), row("requirement-reviewer (42.0 с)").index("requirement-reviewer"), "инструменты вложены в агента")
        self.assertGreater(row("requirement-reviewer (42.0 с)").index("requirement-reviewer"), row("Review (10.5 с) — DONE").index("Review"))
        self.assertEqual(self.cli("--trace", str(self.ws)).returncode, 1)
        self.assertEqual(self.cli("--trace", str(self.run_dir), "--format", "xml").returncode, 1)

    def test_trace_log_output(self):
        self.flow()
        lines = self.cli("--trace", str(self.run_dir), "--format", "log").stdout.splitlines()
        self.assertEqual(len(lines), len(self.journal()))
        cells = [[c.strip() for c in l.split(" | ")] for l in lines]
        self.assertIn(["INFO", "step_start", "review"], [c[1:4] for c in cells], "строка как на слайде: INFO | step_start | review")
        self.assertIn(["ERROR", "tool_end", "review", "requirement-reviewer", "Grep", "error"], [c[1:7] for c in cells])
        self.assertTrue(all(len(c) == 9 for c in cells))

    def test_otlp_export(self):
        self.full_flow()
        before = sorted(p.name for p in self.run_dir.iterdir())
        p = self.cli("--trace", str(self.run_dir), "--format", "otlp-json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sorted(x.name for x in self.run_dir.iterdir()), sorted(before + ["trace.otlp.json"]), "экспорт — один файл в каталоге прогона")
        raw = (self.run_dir / "trace.otlp.json").read_text()
        self.assertEqual(raw.count("\n"), 1, "один объект TracesData на строку (подходит и как JSON Lines)")
        data = json.loads(raw)
        self.assertEqual(list(data), ["resourceSpans"])
        rs = data["resourceSpans"][0]
        self.assertIn({"key": "service.name", "value": {"stringValue": "qa-agent"}}, rs["resource"]["attributes"])
        scope = rs["scopeSpans"][0]
        self.assertEqual(set(scope["scope"]), {"name", "version"})
        spans, s = scope["spans"], self.summary()
        self.assertEqual(len(spans), len(s["spans"]))
        ids = {sp["spanId"] for sp in spans}
        self.assertEqual(len(ids), len(spans))
        for sp in spans:
            self.assertLessEqual(set(sp), {"traceId", "spanId", "parentSpanId", "name", "kind", "startTimeUnixNano", "endTimeUnixNano",
                                           "attributes", "events", "status"}, "только поля Span из trace.proto, lowerCamelCase")
            self.assertEqual(sp["traceId"], s["trace_id"])
            self.assertTrue(len(sp["traceId"]) == 32 and set(sp["traceId"]) <= HEX and set(sp["traceId"]) != {"0"}, "hex, 16 байт, не нули")
            self.assertTrue(len(sp["spanId"]) == 16 and set(sp["spanId"]) <= HEX and set(sp["spanId"]) != {"0"})
            self.assertIn(sp["kind"], (1, 3), "enum — числом")
            self.assertIn(sp["status"]["code"], (0, 1, 2))
            for key in ("startTimeUnixNano", "endTimeUnixNano"):
                self.assertTrue(isinstance(sp[key], str) and sp[key].isdigit() and len(sp[key]) == 19, "64-битное число — десятичной строкой, наносекунды")
            self.assertLessEqual(int(sp["startTimeUnixNano"]), int(sp["endTimeUnixNano"]))
            for a in sp["attributes"] + [a for ev in sp["events"] for a in ev["attributes"]]:
                self.assertEqual(set(a), {"key", "value"})
                (kind, value), = a["value"].items()
                self.assertIn(kind, ("stringValue", "intValue", "boolValue"))
                self.assertIsInstance(value, bool if kind == "boolValue" else str)
            if "parentSpanId" in sp:
                self.assertIn(sp["parentSpanId"], ids)
        self.assertEqual([sp["name"] for sp in spans if "parentSpanId" not in sp], ["qa-flow"], "у корня нет parentSpanId")
        self.assertEqual(int(spans[0]["startTimeUnixNano"]), self.journal()[0]["t"] * 1_000_000)
        self.assertNotIn(SECRET_TEXT, raw)
        out = self.tmp / "export" / "t.json"
        out.parent.mkdir()
        self.assertEqual(self.cli("--trace", str(self.run_dir), "--format", "otlp-json", "--out", str(out)).returncode, 0)
        self.assertEqual(out.read_text(), raw)

    def test_otlp_marks_errors(self):
        self.flow()
        self.cli("--trace", str(self.run_dir), "--format", "otlp-json")
        spans = json.loads((self.run_dir / "trace.otlp.json").read_text())["resourceSpans"][0]["scopeSpans"][0]["spans"]
        code = {sp["name"]: sp["status"]["code"] for sp in spans}
        self.assertEqual((code["Grep"], code["task-designer"], code["Bash"], code["Read"]), (2, 2, 0, 1), "2 ERROR · 0 UNSET (нет завершения) · 1 OK")
        bash = next(sp for sp in spans if sp["name"] == "Bash")
        self.assertEqual([ev["name"] for ev in bash["events"]], ["tool_unfinished"])


class TestCli(Sandbox):
    def test_summarize_rebuilds_summary(self):
        self.flow()
        first = self.summary()
        (self.run_dir / "metrics.json").unlink()
        p = self.cli("--summarize", str(self.run_dir))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.summary(), first)
        self.assertEqual(self.cli("--summarize", str(self.ws)).returncode, 1)

    def test_incomplete_run(self):
        self.ev("UserPromptSubmit", prompt="x")
        self.write("artifacts/SHOP-promo/20261226-01/run-log.md", "t1")
        self.assertFalse((self.run_dir / "metrics.json").exists(), "сводку пишет событие завершения")
        self.cli("--summarize", str(self.run_dir))
        self.assertEqual(self.summary()["status"], "incomplete")

    def test_report_over_period(self):
        self.flow()                                                   # прогон 1: error
        ok = self.ws / "artifacts/SHOP-promo/20261226-02"
        ok.mkdir()
        rows = [{"t": T0, "event": "prompt", "session": "s2"},
                {"t": T0 + 1000, "event": "tool_start", "session": "s2", "actor": "main", "tool": "Read", "tool_use_id": "x1"},
                {"t": T0 + 1500, "event": "tool_end", "session": "s2", "actor": "main", "tool": "Read", "tool_use_id": "x1", "ok": True},
                {"t": T0 + 2000, "event": "tool_end", "session": "s2", "actor": "main", "tool": "Agent", "tool_use_id": "x2", "ok": True,
                 "subagent": "requirement-reviewer", "duration_ms": 900, "handoff_status": "DONE"},
                {"t": T0 + 11000, "event": "stop", "session": "s2"}]
        (ok / "metrics.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\ngarbage line\n")
        (ok / "summary.md").write_text("# Summary\nStatus: SUCCESS · Team: QA\n")
        p = self.cli("--report", str(self.ws / "artifacts"), "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        agg = json.loads(p.stdout)["aggregate"]
        self.assertEqual((agg["runs"], agg["runs_ok"], agg["runs_error"]), (2, 1, 1))
        self.assertEqual((agg["success_rate"], agg["error_rate"]), (0.5, 0.5))
        self.assertEqual((agg["tool_calls"], agg["tool_failures"], agg["retries"], agg["timeouts"]), (8, 2, 1, 1))
        self.assertEqual(agg["tool_failure_rate"], 0.25, "неуспешные вызовы инструментов / все вызовы инструментов")
        self.assertEqual((agg["runs_with_retries"], agg["retry_rate"]), (1, 0.5), "запуски с повторными попытками / все запуски")
        self.assertEqual((agg["operations"], agg["timeout_rate"]), (11, round(1 / 11, 4)), "операции с таймаутом / все операции")
        self.assertEqual(agg["flow_status"], {"PARTIAL": 1, "SUCCESS": 1})
        self.assertEqual((agg["cost_usd"], agg["cost_status"], agg["tokens_status"]), (None, "not_available", "not_available"))
        text = self.cli("--report", str(self.ws / "artifacts")).stdout
        for word in ("Success Rate", "Error Rate", "Retry Rate", "Tool Failure Rate", "Timeout Rate", "End-to-End Latency", "SHOP-promo/20261226-02"):
            self.assertIn(word, text)
        self.assertIn("Нет данных", self.cli("--report", str(self.tmp / "empty")).stdout)


class TestWiring(unittest.TestCase):
    def test_settings_register_the_hook_without_touching_guards(self):
        hooks = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]
        for event in ("UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "SubagentStop", "Stop", "SessionEnd"):
            cmds = [h["command"] for g in hooks.get(event, []) for h in g["hooks"] if "run-metrics.py" in h.get("command", "")]
            self.assertEqual(len(cmds), 1, event)
            self.assertTrue(cmds[0].rstrip().endswith("|| true"), "команда не может завершиться ошибкой (нет файла в песочнице evals)")
            self.assertIn(">/dev/null", cmds[0], "вывод хука не попадает в контекст модели")
        self.assertIn("privacy-guard.py", hooks["PreToolUse"][0]["hooks"][0]["command"])
        self.assertTrue(hooks["PreToolUse"][0]["matcher"].startswith("Write|Edit"))

    def test_registered_command_survives_missing_script(self):
        cmd = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["Stop"][0]["hooks"][0]["command"]
        with tempfile.TemporaryDirectory() as empty:
            p = subprocess.run(["bash", "-c", cmd], input="{}", capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=empty), timeout=20)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
