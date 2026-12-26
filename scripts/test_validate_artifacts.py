#!/usr/bin/env python3
"""Тесты scripts/validate-artifacts.py и схем schemas/*.schema.json (без модели):
python3 -m unittest scripts/test_validate_artifacts.py

Схемы и валидатор проверяются на всех payload'ах и артефактах репозитория; хук — как процесс
(событие Claude Code на stdin → код выхода и текст), в песочнице с собственным профилем и состоянием.
"""
import copy, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/validate-artifacts.py"
spec = importlib.util.spec_from_file_location("validate_artifacts", SCRIPT)
va = importlib.util.module_from_spec(spec); spec.loader.exec_module(va)
sys.path.insert(0, str(ROOT / "scripts"))
import json_schema_lite  # noqa: E402

TASKS = {"revision": 1, "project": "SHOP", "source": {"id": "SHOP-promo", "ref": "fixtures/x.md", "version": "1"},
         "tasks": [{"ref": "T-1", "type": "Story", "summary": "[Cart] Apply promo code", "description_md": "## Context\n…",
                    "acceptance_criteria": [{"id": "AC1", "req": ["REQ-1"], "stmt": ["REQ-1.1"],
                                             "given": "корзина на 1000", "when": "введён код", "then": "скидка 10%"}],
                    "labels": ["qa-agent", "SHOP-promo"], "components": [], "epic": None, "custom_fields": {}, "req": ["REQ-1"]}]}
CASES = {"revision": 1, "project": None, "container": "Promo — SHOP-promo",
         "source": {"id": "SHOP-promo", "ref": "fixtures/x.md", "version": "1"},
         "cases": [{"ref": "TC-1", "title": "Promo code is applied", "description": "", "preconditions": "",
                    "steps": [{"action": "ввести код", "expected": "скидка 10%"}], "type": "positive", "priority": "high",
                    "technique": "EP", "req": ["REQ-1"], "stmt": ["REQ-1.1"], "links": []}]}
HANDOFF = """HANDOFF
agent: task-designer  stage: design  status: DONE  mode: offline
artifact: artifacts/SHOP-promo/20261226-01/02_tasks.md
gate: PASS
counts: design → tasks 1, AC 1, Ready REQ covered 1/1, AC→REQ-n.k 1, duplicates 0, revision 1
questions: -
errors: mode offline — адаптер markdown
"""
RUN = "artifacts/SHOP-promo/20261226-01"


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1)

def changed(base, fn):
    obj = copy.deepcopy(base); fn(obj); return obj

def payload_errors(obj, name="tasks.json", **kw):
    return va.validate_payload_text(dumps(obj), name, **kw)

def repo_files(pattern):
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                         capture_output=True, check=True).stdout.decode()
    return sorted(ROOT / f for f in out.split("\0") if f and re.search(pattern, f) and (ROOT / f).is_file())


class Schemas(unittest.TestCase):
    SUPPORTED = {"$schema", "$id", "title", "description", "type", "required", "properties", "additionalProperties",
                 "items", "enum", "pattern", "minItems", "minLength", "minimum", "maximum"}

    def walk(self, node, path, name):
        self.assertFalse(set(node) - self.SUPPORTED, f"{name} {path}: ключи, которые валидатор не проверяет")
        if node.get("type") == "object" and "properties" in node:
            self.assertIs(node.get("additionalProperties"), False, f"{name} {path}: нет additionalProperties: false")
            self.assertFalse(set(node.get("required", [])) - set(node["properties"]), f"{name} {path}: required вне properties")
        for k, sub in node.get("properties", {}).items():
            self.walk(sub, f"{path}.{k}", name)
        if isinstance(node.get("items"), dict):
            self.walk(node["items"], path + "[]", name)

    def test_every_schema_is_draft_2020_12_closed_and_supported(self):
        files = sorted((ROOT / "schemas").glob("*.schema.json"))
        self.assertTrue({"tasks-payload.schema.json", "cases-payload.schema.json", "handoff.schema.json"} <= {f.name for f in files})
        for f in files:
            s = json.loads(f.read_text(encoding="utf-8"))
            self.assertEqual(s.get("$schema"), "https://json-schema.org/draft/2020-12/schema", f.name)
            self.assertTrue(s.get("title"), f.name)
            # свои схемы со своими проверками: bug-report — evals/test_evals.py; security-review (if / then / else,
            # которых общий валидатор не знает) — guardrails/test_input_guard.py
            if f.name not in ("bug-report.schema.json", "security-review.schema.json"):
                self.walk(s, "$", f.name)

    def test_shared_validator_is_the_one_used_for_bug_reports(self):
        sys.path.insert(0, str(ROOT / "evals"))
        import bug_reports
        self.assertIs(bug_reports.validate, json_schema_lite.validate)


class Payloads(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(payload_errors(TASKS), [])
        self.assertEqual(payload_errors(TASKS, "tasks.approved.json"), [])
        self.assertEqual(payload_errors(CASES, "cases.json"), [])
        self.assertEqual(payload_errors(CASES, "cases.approved.json"), [])

    def test_missing_required_field(self):
        errs = payload_errors(changed(TASKS, lambda d: d["tasks"][0].pop("summary")))
        self.assertEqual(errs, ["$.tasks[0]: нет обязательного поля summary"])
        self.assertIn("$: нет обязательного поля revision", payload_errors(changed(CASES, lambda d: d.pop("revision")), "cases.json"))
        self.assertIn("$.cases[0].steps[0]: нет обязательного поля expected",
                      payload_errors(changed(CASES, lambda d: d["cases"][0]["steps"][0].pop("expected")), "cases.json"))

    def test_wrong_type(self):
        errs = payload_errors(changed(TASKS, lambda d: d.update(revision="1")))
        self.assertEqual(errs, ["$.revision: ожидается integer, получено str"])
        errs = payload_errors(changed(TASKS, lambda d: d["tasks"][0].update(req="REQ-1")))
        self.assertEqual(errs, ["$.tasks[0].req: ожидается array, получено str"])
        self.assertTrue(payload_errors(changed(TASKS, lambda d: d.update(revision=True))))      # bool — не integer
        self.assertTrue(payload_errors(changed(TASKS, lambda d: d.update(revision=0))))

    def test_extra_field(self):
        self.assertEqual(payload_errors(changed(TASKS, lambda d: d["tasks"][0].update(assignee="x"))), ["$.tasks[0]: лишнее поле assignee"])
        self.assertEqual(payload_errors(changed(CASES, lambda d: d.update(approved=True)), "cases.json"), ["$: лишнее поле approved"])

    def test_enum_pattern_and_empty(self):
        bad = changed(CASES, lambda d: d["cases"][0].update(type="smoke", priority="High", ref="TC1", req=[]))
        errs = "\n".join(payload_errors(bad, "cases.json"))
        for part in ("$.cases[0].type: 'smoke' не из", "$.cases[0].priority: 'High' не из", "$.cases[0].ref: 'TC1' не соответствует",
                     "$.cases[0].req: элементов меньше 1"):
            self.assertIn(part, errs)
        self.assertTrue(payload_errors(changed(TASKS, lambda d: d["tasks"][0].update(acceptance_criteria=[]))))
        self.assertTrue(payload_errors(changed(TASKS, lambda d: d["tasks"][0]["acceptance_criteria"][0].update(stmt=["REQ-1"]))))

    def test_duplicate_refs(self):
        errs = payload_errors(changed(TASKS, lambda d: d["tasks"].append(copy.deepcopy(d["tasks"][0]))))
        self.assertEqual(errs, ["$.tasks: повторяется ref 'T-1' — значения должны быть уникальны"])
        errs = payload_errors(changed(TASKS, lambda d: d["tasks"][0]["acceptance_criteria"].append(d["tasks"][0]["acceptance_criteria"][0])))
        self.assertEqual(errs, ["$.tasks[0].acceptance_criteria: повторяется id 'AC1' — значения должны быть уникальны"])

    def test_not_json(self):
        errs = va.validate_payload_text('{"revision": 1,', "tasks.json")
        self.assertEqual(len(errs), 1); self.assertIn("невалидный JSON", errs[0])
        self.assertEqual(va.validate_payload_text("[]", "tasks.json"), ["$: ожидается object, получено list"])

    def test_legacy_format_only_relaxes_revision_and_stmt(self):
        old = changed(TASKS, lambda d: (d.pop("revision"), d["tasks"][0]["acceptance_criteria"][0].pop("stmt")))
        self.assertEqual(len(payload_errors(old)), 2)
        self.assertEqual(payload_errors(old, legacy=True), [])
        self.assertTrue(payload_errors(changed(old, lambda d: d["tasks"][0].pop("summary")), legacy=True))

    def test_all_repository_payloads_pass(self):
        files = repo_files(r"(^|/)payloads/(tasks|cases)(\.approved)?\.json$")
        self.assertGreaterEqual(len(files), 20)
        self.assertTrue(any("evals/dataset/inputs" in str(f) for f in files))
        legacy = [f for f in files if va.is_legacy(f)]
        self.assertEqual([str(f.relative_to(ROOT)) for f in legacy], ["artifacts/196610/payloads/cases.json", "artifacts/196610/payloads/tasks.json"])
        for f in files:
            self.assertEqual(va.validate_file(f), [], str(f.relative_to(ROOT)))


STAGE = "# Tasks — X\nSource: fixtures/x.md v1 · Review: 01 (Gate: PASS)\n\n## Tasks\n…\n\n## Quality Gate 2a — design\n- [x] …\n"

class Markdown(unittest.TestCase):
    def test_stage_artifact(self):
        self.assertEqual(va.validate_stage_md(STAGE, gate_required=False), [])
        self.assertEqual(va.validate_stage_md(STAGE + "**Gate: PASS WITH NOTES** — замечания\n"), [])
        self.assertEqual(va.validate_stage_md(STAGE + "Gate: FAIL\n\n## Publication\n| T | Key |\n"), [])

    def test_stage_artifact_violations(self):
        self.assertIn("нет строки `Gate:", va.validate_stage_md(STAGE)[0])
        self.assertIn("не из", va.validate_stage_md(STAGE + "Gate: OK\n")[0])
        self.assertIn("нет блока `Source`", va.validate_stage_md(STAGE.replace("Source:", "Origin:"), gate_required=False)[0])
        self.assertIn("нет раздела `Quality Gate`", va.validate_stage_md("# T\nSource: x v1\n\n## Tasks\n")[0])
        self.assertIn("должен быть последним", va.validate_stage_md(STAGE + "Gate: PASS\n\n## Notes\n")[0])
        self.assertIn("строка 1", va.validate_stage_md("Source: x\n## Quality Gate 1\nGate: PASS\n")[0])

    def test_summary(self):
        ok = "# Summary — X (SHOP v1, run 20261226-01)\nStatus: PARTIAL · Team: QA\n\n## 6. Quality gates\n| Gate | Result |\n"
        self.assertEqual(va.validate_summary_md(ok), [])
        self.assertIn("не из", va.validate_summary_md(ok.replace("PARTIAL", "DONE"))[0])
        self.assertIn("нет строки `Status:", va.validate_summary_md(ok.replace("Status:", "State:"))[0])
        self.assertIn("нет раздела `Quality gates`", va.validate_summary_md(ok.replace("## 6. Quality gates", "## 6. Checks"))[0])

    def test_all_repository_artifacts_pass(self):
        files = repo_files(r"(^|/)(artifacts)/.*/(01_requirements_review|02_tasks|03_test_model|summary)\.md$")
        self.assertGreaterEqual(len(files), 50)
        for f in files:
            self.assertEqual(va.validate_file(f), [], str(f.relative_to(ROOT)))


class Handoff(unittest.TestCase):
    def test_parse(self):
        fields, errs = va.parse_handoff("Готово.\n```\n" + HANDOFF + "```\n")
        self.assertEqual(errs, [])
        self.assertEqual((fields["agent"], fields["stage"], fields["status"], fields["mode"], fields["gate"]),
                         ("task-designer", "design", "DONE", "offline", "PASS"))
        self.assertEqual(fields["errors"], "mode offline — адаптер markdown")
        self.assertEqual(va.validate_handoff_text(HANDOFF), [])

    def test_reviewer_extra_lines_and_gate_with_notes(self):
        text = ("HANDOFF\nagent: requirement-reviewer  stage: review  status: DONE  mode: offline\nartifact: a/01_requirements_review.md\n"
                "gate: PASS WITH NOTES\nlanguage: ru\ncounts: REQ 3 (Ready 2, Blocked 1); ISS 1; source ~900 chars\nready: REQ-1, REQ-2\n"
                "questions: 1, раздел 5\nerrors: -\n")
        self.assertEqual(va.validate_handoff_text(text), [])

    def test_violations(self):
        self.assertEqual(va.validate_handoff_text("Задачи готовы, файл записан."), ["нет блока HANDOFF (строка `HANDOFF`, затем поля)"])
        self.assertEqual(va.validate_handoff_text(HANDOFF.replace("gate: PASS\n", "")), ["нет обязательного поля gate"])
        self.assertIn("status: 'OK' не из", va.validate_handoff_text(HANDOFF.replace("status: DONE", "status: OK"))[0])
        self.assertIn("gate: 'PASSED' не из", va.validate_handoff_text(HANDOFF.replace("gate: PASS", "gate: PASSED"))[0])
        self.assertEqual(va.validate_handoff_text(HANDOFF + "next: create\n"), ["лишнее поле next"])
        self.assertIn("не этап агента task-designer", va.validate_handoff_text(HANDOFF.replace("stage: design", "stage: review"))[0])
        self.assertEqual(va.validate_handoff_text(HANDOFF.replace("questions: -", "gate: FAIL")),
                         ["поле gate указано дважды", "нет обязательного поля questions"])

    def test_saved_eval_traces_pass(self):
        n = 0
        for f in repo_files(r"^evals/results/runs/.*/agent_trace\.md$"):
            for m in re.finditer(r"(?m)^HANDOFF\s*\n(?:.+\n){1,12}", f.read_text(encoding="utf-8")):
                n += 1
                self.assertEqual(va.validate_handoff_text(m.group(0)), [], f"{f.relative_to(ROOT)}\n{m.group(0)}")
        self.assertGreaterEqual(n, 20)


class Sandbox(unittest.TestCase):
    """Проект во временном каталоге: профиль, схемы, состояние хука."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="qa-contract-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "project"
        (self.root / RUN / "payloads").mkdir(parents=True)
        shutil.copytree(ROOT / "schemas", self.root / "schemas")
        (self.root / "qa-profile.yaml").write_text("artifacts_dir: artifacts\ngates:\n  on_blocker: stop\n  max_fix_iterations: 2   # повторы\n")
        self.env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.root), QA_CONTRACT_STATE_DIR=str(self.tmp / "state"))

    def run_script(self, args, stdin=None):
        p = subprocess.run([sys.executable, str(SCRIPT)] + args, input=stdin, capture_output=True, text=True, env=self.env, timeout=20)
        return p.returncode, p.stdout, p.stderr

    def hook(self, event):
        return self.run_script(["--hook"], event if isinstance(event, str) else json.dumps(event))

    def write(self, obj, fp=RUN + "/payloads/tasks.json", session="s1", agent="a1", **extra):
        ev = {"hook_event_name": "PreToolUse", "session_id": session, "tool_name": "Write", "tool_use_id": "t",
              "tool_input": {"file_path": fp, "content": obj if isinstance(obj, str) else dumps(obj)}, **extra}
        if agent:
            ev.update(agent_id=agent, agent_type="task-designer")
        return self.hook(ev)


class Cli(Sandbox):
    def test_file_and_run_directory(self):
        run = self.root / RUN
        (run / "payloads/tasks.json").write_text(dumps(TASKS))
        (run / "02_tasks.md").write_text(STAGE)
        (run / "run-log.md").write_text("# log\n")
        code, out, _ = self.run_script([str(run)])
        self.assertEqual(code, 0, out); self.assertIn("проверено файлов 2, с нарушениями 0", out)
        (run / "payloads/cases.json").write_text(dumps(changed(CASES, lambda d: d["cases"][0].update(type="smoke"))))
        code, out, _ = self.run_script([str(run)])
        self.assertEqual(code, 1)
        self.assertIn("payloads/cases.json: $.cases[0].type: 'smoke' не из ['positive', 'negative', 'boundary']", out)
        self.assertIn("проверено файлов 3, с нарушениями 1", out)
        code, out, _ = self.run_script([str(run / "payloads/tasks.json")])
        self.assertEqual(code, 0, out)

    def test_missing_path_and_handoff(self):
        self.assertEqual(self.run_script([str(self.root / "nope")])[0], 1)
        code, out, _ = self.run_script(["--handoff", "-"], HANDOFF)
        self.assertEqual((code, out.strip()), (0, "HANDOFF: OK"))
        code, out, _ = self.run_script(["--handoff", "-"], HANDOFF.replace("mode: offline", "mode: mixed"))
        self.assertEqual(code, 1); self.assertIn("HANDOFF: mode: 'mixed' не из ['online', 'offline']", out)


class PreToolUseHook(Sandbox):
    BAD = changed(TASKS, lambda d: (d["tasks"][0].pop("summary"), d.update(revision="1")))

    def test_valid_write_passes_silently(self):
        self.assertEqual(self.write(TASKS), (0, "", ""))
        self.assertEqual(self.write(CASES, RUN + "/payloads/cases.approved.json"), (0, "", ""))

    def test_invalid_write_is_denied_with_field_paths(self):
        code, out, err = self.write(self.BAD)
        self.assertEqual((code, out), (2, ""))
        self.assertIn(f"artifact-contract: {RUN}/payloads/tasks.json — запись отклонена", err)
        self.assertIn("schemas/tasks-payload.schema.json (отказ 1, исправлений осталось 2 из 2)", err)
        self.assertIn("  - $.revision: ожидается integer, получено str", err)
        self.assertIn("  - $.tasks[0]: нет обязательного поля summary", err)
        self.assertIn("Содержание", err); self.assertNotIn("BLOCKED: artifact contract", err)

    def test_self_refine_then_blocked(self):
        codes, texts = [], []
        for _ in range(4):
            code, _, err = self.write(self.BAD)
            codes.append(code); texts.append(err)
        self.assertEqual(codes, [2, 2, 2, 2])
        self.assertIn("отказ 2, исправлений осталось 1 из 2", texts[1])
        self.assertNotIn("BLOCKED: artifact contract", texts[0] + texts[1])
        for t in texts[2:]:
            self.assertTrue(t.startswith(f"BLOCKED: artifact contract — {RUN}/payloads/tasks.json"), t)
            self.assertIn("после 2 исправлений", t); self.assertIn("status: BLOCKED", t)
            self.assertIn("$.tasks[0]: нет обязательного поля summary", t)

    def test_fixed_payload_passes_and_resets_counter(self):
        self.assertEqual(self.write(self.BAD)[0], 2)
        self.assertEqual(self.write(self.BAD)[0], 2)
        self.assertEqual(self.write(TASKS), (0, "", ""))          # исправил со второй попытки
        self.assertIn("отказ 1,", self.write(self.BAD)[2])        # следующая ревизия — счётчик с нуля

    def test_counter_is_per_file_agent_and_session(self):
        for _ in range(3):
            self.write(self.BAD)
        self.assertTrue(self.write(self.BAD)[2].startswith("BLOCKED"))
        bad_cases = changed(CASES, lambda d: d.pop("container"))
        self.assertIn("отказ 1,", self.write(bad_cases, RUN + "/payloads/cases.json")[2])       # другой файл
        self.assertIn("отказ 1,", self.write(self.BAD, agent="a2")[2])                            # новый вызов агента
        self.assertIn("отказ 1,", self.write(self.BAD, session="s2")[2])                          # другая сессия
        self.assertIn("отказ 1,", self.write(self.BAD, agent=None)[2])                            # главная сессия (оркестратор)

    def test_max_fix_iterations_from_profile(self):
        (self.root / "qa-profile.yaml").write_text("gates: {on_blocker: stop, max_fix_iterations: 1}\nartifacts_dir: artifacts\n")
        self.assertIn("исправлений осталось 1 из 1", self.write(self.BAD)[2])
        self.assertTrue(self.write(self.BAD)[2].startswith("BLOCKED: artifact contract"))
        (self.root / "qa-profile.yaml").unlink()                   # нет профиля → по умолчанию 2
        self.assertIn("из 2", self.write(self.BAD, agent="a9")[2])

    def test_not_json_is_denied(self):
        code, _, err = self.write('{"revision": 1, "tasks": [')
        self.assertEqual(code, 2); self.assertIn("$: невалидный JSON", err)

    def test_files_outside_run_directories_are_not_touched(self):
        bad = dumps(self.BAD)
        for fp in ("payloads/tasks.json", "artifacts/tasks.json", "artifacts/SHOP-promo/payloads/tasks.json",        # нет run_id
                   "artifacts/SHOP-promo/latest/payloads/tasks.json", "evals/dataset/inputs/X/setup/" + RUN + "/payloads/tasks.json",
                   RUN + "/payloads/notes.json", RUN + "/tasks.json", RUN + "/02_tasks.md", RUN + "/payloads/sub/tasks.json",
                   str(self.tmp / "elsewhere" / RUN / "payloads/tasks.json"), "README.md"):
            self.assertEqual(self.write(bad, fp), (0, "", ""), fp)
        self.assertFalse((self.tmp / "state").exists())            # счётчики не заводились

    def test_absolute_path_and_custom_artifacts_dir(self):
        self.assertEqual(self.write(self.BAD, str(self.root / RUN / "payloads/tasks.json"))[0], 2)
        (self.root / "qa-profile.yaml").write_text('artifacts_dir: "out/runs"\n')
        self.assertEqual(self.write(self.BAD)[0], 0)
        self.assertEqual(self.write(self.BAD, "out/runs/SHOP-promo/20261226-01/payloads/tasks.json")[0], 2)

    def edit(self, tool="Edit", **inp):
        return self.hook({"hook_event_name": "PreToolUse", "session_id": "s1", "agent_id": "a1", "tool_name": tool,
                          "tool_input": {"file_path": RUN + "/payloads/tasks.json", **inp}})

    def test_edit_is_checked_against_resulting_content(self):
        path = self.root / RUN / "payloads/tasks.json"
        path.write_text(dumps(TASKS))
        self.assertEqual(self.edit(old_string='"revision": 1', new_string='"revision": 2'), (0, "", ""))
        code, _, err = self.edit(old_string='"revision": 1', new_string='"revision": "2"')
        self.assertEqual(code, 2); self.assertIn("$.revision: ожидается integer, получено str", err)
        code, _, err = self.edit(old_string='"summary"', new_string='"title"')
        self.assertEqual(code, 2)
        self.assertIn("$.tasks[0]: нет обязательного поля summary", err); self.assertIn("$.tasks[0]: лишнее поле title", err)
        self.assertEqual(path.read_text(), dumps(TASKS))            # хук файл не меняет
        code, _, err = self.edit(old_string='"REQ-1"', new_string='"REQ-A"', replace_all=True)
        self.assertEqual(code, 2); self.assertIn("$.tasks[0].req[0]: 'REQ-A' не соответствует", err)

    def test_multiedit_and_edits_the_tool_would_reject(self):
        path = self.root / RUN / "payloads/tasks.json"
        path.write_text(dumps(TASKS))
        ok = [{"old_string": '"revision": 1', "new_string": '"revision": 2'}, {"old_string": '"Story"', "new_string": '"Task"'}]
        self.assertEqual(self.edit("MultiEdit", edits=ok)[0], 0)
        self.assertEqual(self.edit("MultiEdit", edits=ok + [{"old_string": '"Task"', "new_string": "7"}])[0], 2)
        self.assertEqual(self.edit(old_string="нет такого текста", new_string="x")[0], 0)        # Edit откажет сам
        self.assertEqual(self.edit(old_string='"REQ-1"', new_string="1")[0], 0)                  # неоднозначно без replace_all
        path.unlink()
        self.assertEqual(self.edit(old_string="a", new_string="b")[0], 0)                        # файла нет

    def test_own_errors_never_block(self):
        self.assertEqual(self.hook("не json"), (0, "", ""))
        self.assertEqual(self.hook({"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": None}), (0, "", ""))
        self.assertEqual(self.hook({"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_input": {"file_path": RUN + "/payloads/tasks.json"}}),
                         (0, "", ""))
        self.assertEqual(self.hook({"hook_event_name": "PostToolUse", "tool_name": "Write",
                                    "tool_input": {"file_path": RUN + "/payloads/tasks.json", "content": "{"}}), (0, "", ""))
        shutil.rmtree(self.root / "schemas")                       # схем нет ни в проекте, ни… — берутся из репозитория скрипта
        self.assertEqual(self.write(self.BAD)[0], 2)
        (self.tmp / "state").mkdir(exist_ok=True)
        (self.tmp / "state" / "s1.json").write_text("{битое состояние")
        self.assertEqual(self.write(self.BAD)[0], 2)
        self.env["QA_CONTRACT_STATE_DIR"] = str(self.root / "qa-profile.yaml" / "x")   # состояние негде хранить → не блокирует
        self.assertEqual(self.write(self.BAD), (0, "", ""))

    def test_settings_command_is_silent_without_the_script(self):
        settings = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
        groups = [g for g in settings["hooks"]["PreToolUse"] if any("validate-artifacts.py" in h["command"] for h in g["hooks"])]
        self.assertEqual([g["matcher"] for g in groups], ["Write|Edit|MultiEdit"])
        stop = [g for g in settings["hooks"]["SubagentStop"] if any("validate-artifacts.py" in h["command"] for h in g["hooks"])]
        self.assertEqual([g["matcher"] for g in stop], ["requirement-reviewer|task-designer|test-designer"])
        command = groups[0]["hooks"][0]["command"]
        self.assertEqual(command, stop[0]["hooks"][0]["command"])
        event = json.dumps({"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": "Write",
                            "tool_input": {"file_path": RUN + "/payloads/tasks.json", "content": dumps(self.BAD)}})
        p = subprocess.run(["sh", "-c", command], input=event, capture_output=True, text=True, env=self.env, timeout=20)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))          # в песочнице скрипта нет → тишина
        (self.root / "scripts").mkdir()
        for f in ("validate-artifacts.py", "json_schema_lite.py"):
            shutil.copy2(ROOT / "scripts" / f, self.root / "scripts" / f)
        p = subprocess.run(["sh", "-c", command], input=event, capture_output=True, text=True, env=self.env, timeout=20)
        self.assertEqual(p.returncode, 2); self.assertIn("artifact-contract:", p.stderr)


class SubagentStopHook(Sandbox):
    def stop(self, message, agent="task-designer", **extra):
        code, out, err = self.hook({"hook_event_name": "SubagentStop", "session_id": "s1", "agent_id": "a1", "agent_type": agent,
                                    "stop_hook_active": False, "last_assistant_message": message, **extra})
        self.assertEqual((code, err), (0, ""))
        return json.loads(out) if out else None

    def test_valid_handoff_lets_the_agent_stop(self):
        self.assertIsNone(self.stop("```\n" + HANDOFF + "```"))
        self.assertIsNone(self.stop(HANDOFF.replace("status: DONE", "status: BLOCKED").replace("errors: mode offline — адаптер markdown",
                                    f"errors: artifact contract: {RUN}/payloads/tasks.json — $.tasks[0]: нет обязательного поля summary")))

    def test_missing_or_broken_handoff_blocks_once(self):
        out = self.stop("Задачи спроектированы, см. 02_tasks.md")
        self.assertEqual(out["decision"], "block"); self.assertIn("нет блока HANDOFF", out["reason"])
        out = self.stop(HANDOFF.replace("status: DONE", "status: SUCCESS"))
        self.assertIn("status: 'SUCCESS' не из ['DONE', 'BLOCKED', 'FAILED']", out["reason"])
        self.assertIn("schemas/handoff.schema.json", out["reason"])
        self.assertIsNone(self.stop("нет блока", stop_hook_active=True))                 # второй раз не держим

    def test_agent_name_must_match(self):
        out = self.stop(HANDOFF, agent="test-designer")
        self.assertIn("agent: 'task-designer' — ожидается 'test-designer'", out["reason"])

    def test_other_agents_and_missing_message_are_ignored(self):
        self.assertIsNone(self.stop("что угодно", agent="Explore"))
        self.assertIsNone(self.stop("что угодно", agent=None))
        self.assertIsNone(self.stop(None))


if __name__ == "__main__":
    unittest.main()
