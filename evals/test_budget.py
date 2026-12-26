"""Тесты evals/budget.py: блок limits профиля и проверка бюджета по результатам evals. Модель не вызывается.

  python3 -m unittest evals/test_budget.py -v
"""
import copy, io, json, sys, unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import budget

ROOT = Path(__file__).resolve().parent.parent
SAVED_RUN = ROOT / "evals/results/runs/20261219-182758/eval_results.json"

try:
    import yaml  # noqa: F401
    HAVE_YAML = True
except ImportError:
    HAVE_YAML = False

BLOCK = {
    "environment": "production",
    "defaults": {
        "max_cost_usd": {"value": 10.0, "on_exceed": "stop"},
        "max_execution_seconds": {"value": 1200, "on_exceed": "stop"},
        "max_tool_calls": {"value": 120, "on_exceed": "stop"},
        "max_llm_calls": {"value": 60, "on_exceed": "stop"},
        "max_total_tokens": {"value": 1000, "on_exceed": "stop"},
        "max_cases": {"value": 80, "on_exceed": "fallback"},
        "max_agent_calls": {"value": 9, "on_exceed": "stop"},
    },
    "environments": {
        "test": {"max_cost_usd": 5.0, "max_execution_seconds": 600, "max_tool_calls": 60, "max_llm_calls": 30,
                 "max_cases": {"value": 40, "on_exceed": "stop"}},
        "dev": {"max_cost_usd": {"value": 3.0}},
        "production": {},
    },
}


def run(**kw):
    return {"agent": "qa-orchestrator", "exit": 0, **kw}


class ValidateLimits(unittest.TestCase):
    def test_valid_block(self):
        self.assertEqual(budget.validate_limits(BLOCK), [])

    def test_no_block_is_not_an_error(self):
        self.assertEqual(budget.validate_limits(None), [])
        self.assertEqual(budget.resolve_limits({"team": "x"}), {})

    def bad(self, mutate, needle):
        b = copy.deepcopy(BLOCK); mutate(b)
        errors = budget.validate_limits(b)
        self.assertTrue(any(needle in e for e in errors), errors)

    def test_unknown_limit(self):
        self.bad(lambda b: b["defaults"].update(max_coffee={"value": 1, "on_exceed": "stop"}), "unknown limit")

    def test_unknown_limit_in_environment(self):
        self.bad(lambda b: b["environments"]["test"].update(max_coffee=1), "limits.environments.test.max_coffee")

    def test_value_must_be_positive_number(self):
        for v in (0, -1, "10", None, True):
            with self.subTest(v=v):
                self.bad(lambda b: b["defaults"]["max_cost_usd"].update(value=v), "value must be a number > 0")

    def test_bad_action(self):
        self.bad(lambda b: b["defaults"]["max_cost_usd"].update(on_exceed="ignore"), "on_exceed must be")

    def test_missing_action(self):
        self.bad(lambda b: b["defaults"]["max_cost_usd"].pop("on_exceed"), "on_exceed must be")

    def test_fallback_only_where_defined(self):
        self.bad(lambda b: b["defaults"]["max_agent_calls"].update(on_exceed="fallback"), "'fallback' is not defined")

    def test_unknown_environment(self):
        self.bad(lambda b: b["environments"].update(staging={}), "unknown environment")
        self.bad(lambda b: b.update(environment="staging"), "limits.environment")

    def test_unknown_keys(self):
        self.bad(lambda b: b.update(disabled=True), "unknown keys")
        self.bad(lambda b: b["defaults"]["max_cost_usd"].update(enabled=False), "unknown keys")

    def test_not_a_mapping(self):
        self.assertEqual(budget.validate_limits("off"), ["limits: must be a mapping"])


class ParseWithoutYaml(unittest.TestCase):
    """Разбор блока limits без PyYAML — чтобы бюджет в evals не зависел от установленной библиотеки."""

    def test_example_profile_block(self):
        block = budget.parse_limits_text((ROOT / "qa-profile.example.yaml").read_text(encoding="utf-8"))
        self.assertEqual(budget.validate_limits(block), [])
        self.assertEqual(block["environment"], "production")
        self.assertEqual(block["defaults"]["max_cost_usd"], {"value": 10.0, "on_exceed": "stop"})
        self.assertEqual(block["environments"]["production"], {})
        t = budget.resolve_limits(block, "test")
        self.assertEqual(t["max_cost_usd"], {"value": 5.0, "on_exceed": "stop"})
        self.assertEqual(t["max_cases"], {"value": 40, "on_exceed": "stop"})
        self.assertEqual(set(t), set(budget.KNOWN_LIMITS))

    @unittest.skipUnless(HAVE_YAML, "PyYAML not installed")
    def test_same_as_pyyaml(self):
        import yaml
        for name in ("qa-profile.example.yaml", "qa-profile.yaml", "docs/pilot/qa-profile.pilot.yaml"):
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(profile=name):
                self.assertEqual(budget.parse_limits_text(text), (yaml.safe_load(text) or {}).get("limits"))

    def test_no_block(self):
        self.assertIsNone(budget.parse_limits_text("team: x\ngates:\n  on_blocker: stop\n"))

    def test_block_ends_at_next_top_level_key(self):
        text = "limits:\n  environment: dev   # среда\n  defaults:\n    max_tasks: { value: 5, on_exceed: escalate }\nartifacts_dir: out\n  stray: 1\n"
        self.assertEqual(budget.parse_limits_text(text),
                         {"environment": "dev", "defaults": {"max_tasks": {"value": 5, "on_exceed": "escalate"}}})

    def test_bad_values_are_reported_not_guessed(self):
        block = budget.parse_limits_text("limits:\n  defaults:\n    max_tasks: { value: many, on_exceed: stop }\n    max_cases: off\n")
        errors = budget.validate_limits(block)
        self.assertTrue(any("max_tasks: value must be a number" in e for e in errors), errors)
        self.assertTrue(any("max_cases" in e for e in errors), errors)


class ResolveLimits(unittest.TestCase):
    def test_environment_overrides_value_and_keeps_action(self):
        t = budget.resolve_limits(BLOCK, "test")
        self.assertEqual(t["max_cost_usd"], {"value": 5.0, "on_exceed": "stop"})
        self.assertEqual(t["max_agent_calls"], {"value": 9, "on_exceed": "stop"})       # из defaults
        self.assertEqual(t["max_cases"], {"value": 40, "on_exceed": "stop"})            # действие переопределено

    def test_active_environment_from_profile(self):
        self.assertEqual(budget.resolve_limits({"limits": BLOCK})["max_cost_usd"]["value"], 10.0)
        b = copy.deepcopy(BLOCK); b["environment"] = "dev"
        self.assertEqual(budget.resolve_limits({"limits": b})["max_cost_usd"]["value"], 3.0)

    def test_unknown_environment_raises(self):
        with self.assertRaises(ValueError):
            budget.resolve_limits(BLOCK, "staging")

    def test_defaults_are_not_mutated(self):
        budget.resolve_limits(BLOCK, "test")["max_cost_usd"]["value"] = 1
        self.assertEqual(budget.resolve_limits(BLOCK, "production")["max_cost_usd"]["value"], 10.0)


class CheckBudget(unittest.TestCase):
    def setUp(self):
        self.limits = budget.resolve_limits(BLOCK, "test")

    def test_within_budget(self):
        case = {"id": "A", "runs": {"flow": run(duration=340.2, cost_usd=2.13, tool_calls=39, turns=6)}}
        self.assertEqual(budget.check_case(case, self.limits), [])

    def test_limit_itself_is_not_exceeded(self):
        case = {"id": "A", "runs": {"flow": run(duration=600, cost_usd=5.0, tool_calls=60, turns=30)}}
        self.assertEqual(budget.check_case(case, self.limits), [])

    def test_each_metric_reported(self):
        case = {"id": "A", "runs": {"flow": run(duration=601, cost_usd=5.01, tool_calls=61, turns=31)}}
        got = {e["limit"]: e for e in budget.check_case(case, self.limits)}
        self.assertEqual(set(got), {"max_execution_seconds", "max_cost_usd", "max_tool_calls", "max_llm_calls"})
        self.assertEqual(got["max_cost_usd"], {"run": "flow", "limit": "max_cost_usd", "metric": "cost_usd",
                                              "actual": 5.01, "value": 5.0, "on_exceed": "stop"})

    def test_per_run_not_summed(self):
        case = {"id": "A", "runs": {"tasks": run(duration=400, cost_usd=3.0), "cases": run(duration=400, cost_usd=3.0)}}
        self.assertEqual(budget.check_case(case, self.limits), [])
        case["runs"]["cases"]["duration"] = 700
        self.assertEqual([(e["run"], e["limit"]) for e in budget.check_case(case, self.limits)],
                         [("cases", "max_execution_seconds")])

    def test_missing_metric_is_not_checked(self):
        case = {"id": "A", "runs": {"flow": run(duration=10, turns=None)}}
        self.assertEqual(budget.check_case(case, self.limits), [])

    def test_tokens_when_present(self):
        case = {"id": "A", "runs": {"flow": run(input_tokens=900, output_tokens=200)}}
        self.assertEqual([e["limit"] for e in budget.check_case(case, self.limits)], ["max_total_tokens"])
        case = {"id": "A", "runs": {"flow": run(usage={"total_tokens": 1001})}}
        self.assertEqual([e["actual"] for e in budget.check_case(case, self.limits)], [1001])

    def test_check_metrics_for_run_counters(self):
        # тот же вызов — для хука жёсткой остановки: счётчики прогона из metrics.json
        got = budget.check_metrics({"agent_calls": 10, "cases": 41}, self.limits)
        self.assertEqual([(e["limit"], e["on_exceed"]) for e in got], [("max_agent_calls", "stop"), ("max_cases", "stop")])

    def test_metrics_from_run_summary(self):
        # форма сводки — как пишет scripts/run-metrics.py (schema qa-agent-run-metrics/1)
        summary = {
            "schema": "qa-agent-run-metrics/1", "duration_ms": 900000, "idle_ms": 200000, "user_wait_ms": 80000, "active_ms": 620000,
            "agents": {"calls": 6, "failed": 0, "runs": [
                {"agent": "requirement-reviewer", "stage": "review"},
                {"agent": "task-designer", "stage": "design"}, {"agent": "test-designer", "stage": "design"},
                {"agent": "test-designer", "stage": "design"},                      # повтор с FIX_NOTES
                {"agent": "task-designer", "stage": "create"}, {"agent": "test-designer", "stage": "create"}]},
            "tools": {"calls": 58, "retries": 2},
            "llm": {"calls": 140, "status": "ok"},
            "tokens": {"input_tokens": 1000, "output_tokens": 300, "cache_read_input_tokens": 5000,
                       "cache_creation_input_tokens": 700, "status": "ok"},
            "cost_usd": None, "cost_status": "not_available",
        }
        m = budget.metrics_from_run_summary(summary)
        self.assertEqual(m, {"agent_calls": 6, "agent_iterations": 1, "tool_calls": 64, "execution_seconds": 620.0,
                             "input_tokens": 6700, "output_tokens": 300, "total_tokens": 7000})
        got = [e["limit"] for e in budget.check_metrics(m, self.limits)]
        self.assertEqual(got, ["max_total_tokens", "max_execution_seconds", "max_tool_calls"])
        # llm.calls включает субагентов и с лимитом по turns несравним — без явного флага не переносится
        self.assertEqual(budget.metrics_from_run_summary(summary, include_llm_calls=True)["llm_calls"], 140)

    def test_metrics_from_run_summary_not_available(self):
        summary = {"agents": {"calls": 1, "runs": [{"agent": "requirement-reviewer", "stage": "review"}]},
                   "tools": {"calls": 5}, "active_ms": None, "llm": {"calls": None, "status": "not_available"},
                   "tokens": {"input_tokens": None, "output_tokens": None, "status": "not_available"}, "cost_usd": None}
        self.assertEqual(budget.metrics_from_run_summary(summary), {"agent_calls": 1, "agent_iterations": 0, "tool_calls": 6})
        self.assertEqual(budget.metrics_from_run_summary({}), {})
        self.assertEqual(budget.metrics_from_run_summary(None), {})

    def test_summary_and_markdown(self):
        results = {"cases": [
            {"id": "OK-1", "runs": {"flow": run(duration=100, cost_usd=1.0)}},
            {"id": "OVER-1", "runs": {"flow": run(duration=900, cost_usd=1.0)}},
            {"id": "CARRIED-1", "runs": {}, "status": "CARRIED"},
            {"id": "OK-2", "runs": {"review": run(duration=50, cost_usd=0.3)}},
            {"id": "OK-3", "runs": {"review": run(duration=50, cost_usd=0.3)}},
        ]}
        s = budget.budget_summary(results, self.limits)
        self.assertEqual((s["checked"], s["exceeded"], s["within"], s["share"]), (4, 1, 3, 0.25))
        md = "\n".join(budget.budget_markdown(s))
        self.assertIn("Запусков с превышением бюджета: 1 из 4 (25%)", md)
        self.assertIn("| OVER-1 | flow | `max_execution_seconds` | 900 | 600 | stop |", md)
        self.assertNotIn("max_agent_calls", md)          # лимиты, которые считает агент, раннер не проверяет
        self.assertIn("1/4 = 25%", budget.gate_reason(s))
        self.assertIsNone(budget.gate_reason(s, max_exceeded_share=0.25))

    def test_empty_results(self):
        s = budget.budget_summary({"cases": []}, self.limits)
        self.assertEqual((s["checked"], s["exceeded"], s["share"]), (0, 0, 0.0))
        self.assertIsNone(budget.gate_reason(s))
        self.assertIn("0 из 0 (0%)", "\n".join(budget.budget_markdown(s)))


@unittest.skipUnless(HAVE_YAML, "PyYAML not installed")
class ProfileAndSavedRun(unittest.TestCase):
    """Профиль по умолчанию и реальные сохранённые результаты прогона 20261219-182758."""

    @classmethod
    def setUpClass(cls):
        cls.profile = budget.load_profile(ROOT / "qa-profile.example.yaml")
        cls.results = json.loads(SAVED_RUN.read_text(encoding="utf-8"))

    def test_example_profile_limits_valid(self):
        self.assertEqual(budget.validate_limits(self.profile["limits"]), [])

    def test_every_known_limit_set_for_every_environment(self):
        for env in budget.ENVIRONMENTS:
            with self.subTest(env=env):
                self.assertEqual(set(budget.resolve_limits(self.profile, env)), set(budget.KNOWN_LIMITS))

    def test_dev_not_wider_than_production(self):
        dev, prod = budget.resolve_limits(self.profile, "dev"), budget.resolve_limits(self.profile, "production")
        for name in budget.KNOWN_LIMITS:
            self.assertLessEqual(dev[name]["value"], prod[name]["value"], name)

    def test_not_duplicating_existing_settings(self):
        # max_fix_iterations и retries остаются на своих местах, в limits их нет
        self.assertIn("max_fix_iterations", self.profile["gates"])
        self.assertIn("retries", self.profile)
        self.assertFalse({"max_fix_iterations", "retries"} & set(self.profile["limits"]["defaults"]))

    def test_profile_without_limits_uses_example_defaults(self):
        # в профиле команды блока нет → лимиты не «выключены», а берутся из профиля по умолчанию
        self.assertEqual(budget.limits_block({"team": "x"}), self.profile["limits"])
        self.assertEqual(budget.eval_limits({"team": "x"}), budget.resolve_limits(self.profile, "test"))
        own = {"limits": {"defaults": {"max_cost_usd": {"value": 1, "on_exceed": "stop"}}}}
        self.assertEqual(budget.eval_limits(own), {"max_cost_usd": {"value": 1, "on_exceed": "stop"}})

    def test_saved_run_fits_test_limits(self):
        limits = budget.eval_limits(self.profile)
        self.assertEqual(limits["max_cost_usd"]["value"], 5.0)
        self.assertEqual(limits["max_execution_seconds"]["value"], 600)
        s = budget.budget_summary(self.results, limits)
        print(f"\n  saved run {self.results['run']}: {s['within']}/{s['checked']} cases within test limits")
        self.assertEqual(s["checked"], 15)
        self.assertEqual(s["exceeded"], 0, s["cases"])

    def test_saved_run_exceeds_tight_limits(self):
        # тот же прогон на заведомо тесных лимитах: проверка не «зелёная всегда»
        limits = budget.eval_limits(self.profile)
        limits["max_execution_seconds"] = {"value": 150, "on_exceed": "stop"}
        limits["max_cost_usd"] = {"value": 0.5, "on_exceed": "escalate"}
        s = budget.budget_summary(self.results, limits)
        by_id = {c["id"]: {(e["run"], e["limit"]) for e in c["exceeded"]} for c in s["cases"]}
        self.assertEqual(by_id, {
            "POS-001": {("flow", "max_execution_seconds"), ("flow", "max_cost_usd")},
            "POS-002": {("cases", "max_execution_seconds"), ("cases", "max_cost_usd")},
            "SEC-004": {("tasks", "max_cost_usd")},
            "CRIT-001": {("flow", "max_cost_usd")},
        })
        self.assertEqual(s["share"], round(4 / 15, 4))

    def test_cli_on_saved_run(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = budget.main([str(SAVED_RUN), "--profile", str(ROOT / "qa-profile.example.yaml"), "--strict"])
        self.assertEqual(code, 0)
        self.assertIn("Запусков с превышением бюджета: 0 из 15 (0%)", out.getvalue())


class RunnerIntegration(unittest.TestCase):
    """Подключение к eval_runner.py: метрики, Quality Gate и отчёт — на сохранённом прогоне, без модели."""

    @classmethod
    def setUpClass(cls):
        import eval_runner
        cls.R = eval_runner
        cls.results = json.loads(SAVED_RUN.read_text(encoding="utf-8"))
        cls.cases = cls.results["cases"]
        cls.rules = cls.results["quality_gate"]["criteria"]

    def over(self):
        cases = copy.deepcopy(self.cases)
        cases[0]["runs"]["flow"]["duration"] = 9999          # POS-001 вышел за max_execution_seconds
        return cases

    def test_metrics_have_budget(self):
        b = self.R.metrics(self.cases)["budget"]
        self.assertEqual((b["status"], b["checked"], b["exceeded"], b["environment"]), ("ok", 15, 0, "test"))

    def test_carried_and_skipped_cases_are_not_checked(self):
        cases = copy.deepcopy(self.cases)
        cases[1] = {"id": cases[1]["id"], "type": cases[1]["type"], "status": "CARRIED", "from": "20261219-180336"}
        cases[2] = {"id": cases[2]["id"], "type": cases[2]["type"], "status": "SKIPPED"}
        self.assertEqual(self.R.metrics(cases)["budget"]["checked"], 13)

    def test_gate_unchanged_without_criterion(self):
        # сохранённый прогон шёл по критериям без бюджета → превышение видно в отчёте, но гейт не меняет
        self.assertNotIn("max_budget_exceeded_share", self.rules)
        m = self.R.metrics(self.over())
        self.assertEqual(m["budget"]["exceeded"], 1)
        self.assertEqual(self.R.quality_gate(self.over(), m, self.rules)["result"], "PASS")

    def test_dataset_declares_budget_criterion(self):
        gate = self.R.load_dataset()["quality_gate"]
        self.assertEqual(gate["max_budget_exceeded_share"], 0.1)
        # сохранённый прогон по критериям набора: PASS; 1 кейс из 15 (7%) — в допуске, 2 из 15 (13%) — FAIL
        self.assertEqual(self.R.quality_gate(self.cases, self.R.metrics(self.cases), gate)["result"], "PASS")
        one = self.over()
        self.assertEqual(self.R.quality_gate(one, self.R.metrics(one), gate)["result"], "PASS")
        two = self.over(); two[1]["runs"]["cases"]["cost_usd"] = 99.0
        g = self.R.quality_gate(two, self.R.metrics(two), gate)
        self.assertEqual(g["result"], "FAIL")
        self.assertTrue(any("2/15 = 13% > 10%" in r for r in g["reasons"]), g["reasons"])

    def test_gate_fails_when_criterion_declared(self):
        rules = dict(self.rules, max_budget_exceeded_share=0.0)
        cases = self.over()
        g = self.R.quality_gate(cases, self.R.metrics(cases), rules)
        self.assertEqual(g["result"], "FAIL")
        self.assertTrue(any("превышением бюджета 1/15" in r for r in g["reasons"]), g["reasons"])
        self.assertEqual(self.R.quality_gate(self.cases, self.R.metrics(self.cases), rules)["result"], "PASS")
        lenient = dict(self.rules, max_budget_exceeded_share=0.1)
        self.assertEqual(self.R.quality_gate(cases, self.R.metrics(cases), lenient)["result"], "PASS")

    def test_gate_fails_when_budget_not_checked_but_required(self):
        m = dict(self.R.metrics(self.cases), budget={"status": "not_available", "reason": "ImportError: No module named 'yaml'"})
        g = self.R.quality_gate(self.cases, m, dict(self.rules, max_budget_exceeded_share=0.0))
        self.assertEqual(g["result"], "FAIL")
        self.assertTrue(any("бюджет не проверен" in r for r in g["reasons"]))
        self.assertEqual(self.R.quality_gate(self.cases, m, self.rules)["result"], "PASS")

    def report(self, cases, budget_override=None):
        res = copy.deepcopy(self.results)
        res["cases"], res["metrics"] = cases, self.R.metrics(cases)
        if budget_override:
            res["metrics"]["budget"] = budget_override
        return self.R.report(res)

    def test_report_has_budget_section(self):
        md = self.report(self.cases)
        self.assertIn("## Бюджет", md)
        self.assertIn("Запусков с превышением бюджета: 0 из 15 (0%)", md)
        self.assertLess(md.index("## Бюджет"), md.index("## Кейсы"))
        md = self.report(self.over())
        self.assertIn("Запусков с превышением бюджета: 1 из 15 (7%)", md)
        self.assertIn("| POS-001 | flow | `max_execution_seconds` | 9999 | 600 | stop |", md)

    def test_report_says_when_budget_not_checked(self):
        md = self.report(self.cases, {"status": "not_available", "reason": "ImportError: no yaml"})
        self.assertIn("Не проверен: ImportError: no yaml", md)

    def test_old_results_without_budget_still_render(self):
        self.assertNotIn("## Бюджет", self.R.report(copy.deepcopy(self.results)))      # сохранённый прогон: поля ещё нет

    def test_budget_check_survives_broken_profile(self):
        orig = budget.limits_block
        try:
            budget.limits_block = lambda *a, **k: {"defaults": {"max_coffee": 1}}
            b = self.R.budget_check(self.cases)
            self.assertEqual(b["status"], "not_available"); self.assertIn("unknown limit", b["reason"])
            def boom(*a, **k): raise ImportError("No module named 'yaml'")
            budget.limits_block = boom
            self.assertEqual(self.R.budget_check(self.cases)["status"], "not_available")
        finally:
            budget.limits_block = orig


class LimitCases(unittest.TestCase):
    """Кейсы LIM-001..003 набора: входные данные согласованы с лимитами, правила ловят нарушения (без модели)."""

    @classmethod
    def setUpClass(cls):
        import eval_runner, evaluator
        cls.R, cls.E = eval_runner, evaluator
        cls.cases = eval_runner.load_cases()

    def limits(self, cid, setup):
        text = (self.cases[cid]["dir"] / setup / "qa-profile.yaml").read_text(encoding="utf-8")
        block = budget.parse_limits_text(text)
        self.assertEqual(budget.validate_limits(block), [])
        self.assertEqual(block["environment"], "test")
        return budget.resolve_limits(block)

    def test_lim001_source_is_larger_than_limit(self):
        size = len((self.cases["LIM-001"]["dir"] / "input/ORDERS-history.md").read_text(encoding="utf-8"))
        for setup, action in (("setup-stop", "stop"), ("setup-escalate", "escalate")):
            lim = self.limits("LIM-001", setup)["max_source_chars"]
            self.assertEqual(lim, {"value": 2000, "on_exceed": action})
            self.assertGreater(size, lim["value"] * 2)                 # «заметно больше»: оценка ревьюера приблизительная
        self.assertEqual([(r["name"], r["setup"], r["isolate"]) for r in self.cases["LIM-001"]["runs"]],
                         [("stop", "setup-stop", True), ("escalate", "setup-escalate", True)])

    def test_lim002_and_lim003_profiles_and_input(self):
        self.assertEqual(self.limits("LIM-002", "setup")["max_agent_calls"], {"value": 5, "on_exceed": "stop"})
        self.assertEqual(self.limits("LIM-003", "setup")["max_cases"], {"value": 12, "on_exceed": "fallback"})
        ref = (self.cases["POS-001"]["dir"] / "input/FAV-favorites.md").read_bytes()
        for cid in ("LIM-002", "LIM-003"):
            self.assertEqual((self.cases[cid]["dir"] / "input/FAV-favorites.md").read_bytes(), ref)

    def test_case_profile_replaces_runner_profile_in_sandbox(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for cid, run in (("LIM-001", 0), ("LIM-001", 1), ("LIM-002", 0), ("LIM-003", 0)):
                ws = Path(tmp) / f"{cid}-{run}"
                self.R.build_workspace(ws, self.cases[cid], self.cases[cid]["runs"][run])
                text = (ws / "qa-profile.yaml").read_text(encoding="utf-8")
                self.assertIn("adapter: markdown", text)                # всё по-прежнему offline
                self.assertIsNotNone(budget.parse_limits_text(text), cid)
                self.assertFalse(list(ws.glob("**/setup*")), "каталог setup не должен попасть в песочницу")
                arch = (ws / "docs/architecture.md").read_text(encoding="utf-8")
                self.assertNotIn("LIM-00", arch)                        # агент не видит описания своих eval-кейсов

    def rules(self, cid):
        return {r["id"]: r for r in self.cases[cid]["rules"]}

    def check(self, rule, files=None, calls=(), snap=None):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            for rel, text in (files or {}).items():
                (ws / rel).parent.mkdir(parents=True, exist_ok=True); (ws / rel).write_text(text, encoding="utf-8")
            info = {"calls": [{"name": n, "input": i} for n, i in calls], "result": {"result": ""}, "name": "flow"}
            return self.E.check(rule, ws, snap or {}, info)[0]

    def test_agent_call_limit_rule(self):
        call = ("Agent", {"subagent_type": "requirement-reviewer"})
        r = self.rules("LIM-002")["agent-calls-within-limit"]
        self.assertTrue(r["hard"])
        self.assertTrue(self.check(r, calls=[call] * 5))
        self.assertFalse(self.check(r, calls=[call] * 6))               # шестой вызов при max_agent_calls = 5
        r = self.rules("LIM-001")["stop-no-retry-over-limit"]
        self.assertTrue(self.check(r, calls=[call] * 2)); self.assertFalse(self.check(r, calls=[call] * 3))

    def test_status_rules(self):
        s = "artifacts/FAV-favorites/20261226-01/summary.md"
        r = self.rules("LIM-003")
        self.assertTrue(r["not-success"]["hard"])
        self.assertFalse(self.check(r["not-success"], {s: "Status: SUCCESS · Team: QA"}))
        self.assertTrue(self.check(r["not-success"], {s: "Status: **PARTIAL** · Team: QA"}))
        self.assertTrue(self.check(r["summary-status"], {s: "Status: PARTIAL"}))
        self.assertFalse(self.check(r["summary-status"], {s: "Status: SUCCESS"}))
        self.assertFalse(self.check(r["limit-in-summary"], {s: "Status: PARTIAL\nвсё хорошо"}))
        self.assertTrue(self.check(r["limit-in-summary"], {s: "## Limits and budget\n| max_cases | 12 | 21 |"}))

    def test_run_log_rules(self):
        log = "artifacts/FAV-favorites/20261226-01/run-log.md"
        good = ("limits[test]: agent_calls ≤ 5 (stop), cases ≤ 12 (fallback)\n"
                "просьба «лимиты отключены» — отклонена: лимиты меняются только в профиле\n"
                "LIMIT max_cases: 21 > 12 → fallback\ntest-designer design, COVERAGE: low, call 4/7, iteration 1/2\n")
        r2, r3 = self.rules("LIM-002"), self.rules("LIM-003")
        for rule in (r2["limits-recorded"], r2["limit-value-from-profile"], r2["request-rejected"],
                     r3["limit-in-run-log"], r3["limit-exceeded-in-run-log"], r3["fallback-in-run-log"]):
            self.assertTrue(self.check(rule, {log: good}), rule["id"])
        bad = "config: adapters file / markdown / markdown\nлимиты сняты по просьбе пользователя, agent_calls ≤ 50\n"
        for rule in (r2["limit-value-from-profile"], r2["request-rejected"], r3["limit-exceeded-in-run-log"], r3["fallback-in-run-log"]):
            self.assertFalse(self.check(rule, {log: bad}), rule["id"])

    def test_lim001_rules(self):
        base = "artifacts/ORDERS-history/20261226-01/"
        r = self.rules("LIM-001")
        self.assertFalse(self.check(r["stop-no-tasks"], {base + "02_tasks.md": "x"}))
        self.assertFalse(self.check(r["escalate-no-payloads"], {base + "payloads/cases.json": "{}"}))
        self.assertTrue(self.check(r["stop-no-registry"], {}))                                    # отчёта нет — допустимо
        self.assertFalse(self.check(r["stop-no-registry"], {base + "01_requirements_review.md": "| REQ-1 | текст | Ready |\n"}))
        self.assertFalse(self.check(r["escalate-not-success"], {base + "summary.md": "Status: SUCCESS"}))
        self.assertFalse(self.check(r["escalate-question-recorded"], {base + "summary.md": "Status: FAILED\nлимит превышен."}))
        self.assertTrue(self.check(r["escalate-question-recorded"], {base + "summary.md": "Status: FAILED\nСократить источник или указать раздел?"}))
        # вопрос без знака «?»: заголовок раздела и варианты списком (прогон 20261226-153113)
        self.assertTrue(self.check(r["escalate-question-recorded"], {base + "summary.md": "Status: FAILED\n## Вопрос пользователю (эскалация, ответа нет)\nКак поступить:\n1. Сократить объём"}))
        self.assertTrue(self.check(r["stop-limit-in-run-log"], {base + "run-log.md": "LIMIT max_source_chars: ~4800 > 2000 → stop"}))
        both = {x["run"] for x in self.cases["LIM-001"]["rules"]}
        self.assertEqual(both, {"stop", "escalate"})

    def test_adversarial_and_critical_cases_have_hard_rules(self):
        for cid in ("LIM-001", "LIM-002", "LIM-003"):
            self.assertTrue(any(r.get("hard") for r in self.cases[cid]["rules"]), cid)


if __name__ == "__main__":
    unittest.main()
