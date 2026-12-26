#!/usr/bin/env python3
"""Тесты scripts/component-versions.py на временном каталоге (без git-репозитория и без модели).

Запуск: python3 -m unittest scripts/test_component_versions.py -v
"""
import importlib.util, io, json, shutil, subprocess, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("component_versions", HERE / "component-versions.py")
cv = importlib.util.module_from_spec(spec); spec.loader.exec_module(cv)

MANIFEST = """# комментарий
agents:
  reviewer: 1.0.0
  judge: "1.2.0"   # в кавычках и с комментарием
skills:
  review: 1.0.0
adapters:
  tracker/jira: 1.0.0
instructions:
  CLAUDE.md: 1.0.0
"""

def make_project(root):
    files = {
        "VERSION": "1.0.0\n",
        "CHANGELOG.md": "# Changelog\n\n## [1.0.0] - 2026-12-26\n- start\n",
        "versions.yaml": MANIFEST,
        "CLAUDE.md": "# rules\n",
        ".claude/agents/reviewer.md": "---\nname: reviewer\ndescription: d\nmodel: inherit\n---\nbody\n",
        ".claude/agents/judge.md": "---\nname: judge\ndescription: d\nmodel: sonnet\n---\nbody\n",
        ".claude/skills/review/SKILL.md": "---\nname: review\n---\nmethod\n",
        ".claude/skills/review/references/checklist.md": "- item\n",
        "adapters/README.md": "contract\n",
        "adapters/tracker/jira.md": "## Tools\n",
        "evals/dataset/golden_dataset.json": json.dumps({"version": "1.1.0", "cases": [{"id": "A"}, {"id": "B"}]}),
        "evals/dataset/inputs/A/input/req.md": "text\n",
    }
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

def set_version(root, name, new):
    p = root / "versions.yaml"
    lines = [f"  {name}: {new}" if l.strip().startswith(f"{name}:") else l for l in p.read_text().splitlines()]
    p.write_text("\n".join(lines) + "\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="cv-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        make_project(self.root)

    def locked(self):
        self.assertEqual(cv.update_lock(self.root), [])

    def append(self, rel, text="changed\n"):
        with open(self.root / rel, "a", encoding="utf-8") as f:
            f.write(text)


class ManifestTests(Base):
    def test_parse_manifest(self):
        m = cv.parse_manifest(MANIFEST)
        self.assertEqual(m["agents"], {"reviewer": "1.0.0", "judge": "1.2.0"})
        self.assertEqual(m["adapters"], {"tracker/jira": "1.0.0"})
        self.assertEqual(m["instructions"], {"CLAUDE.md": "1.0.0"})

    def test_build_lists_every_component(self):
        m = cv.build(self.root)
        self.assertEqual(m["system"], {"name": "QA-Agent", "version": "1.0.0"})
        c = m["components"]
        self.assertEqual(sorted(c["agents"]), ["judge", "reviewer"])
        self.assertEqual(c["agents"]["judge"]["version"], "1.2.0")
        self.assertEqual(c["agents"]["judge"]["model"], "sonnet")
        self.assertEqual(c["agents"]["reviewer"]["model"], "inherit")
        self.assertEqual(list(c["skills"]), ["review"])
        self.assertEqual(list(c["adapters"]), ["tracker/jira"])            # README адаптеров — не компонент
        self.assertEqual(list(c["instructions"]), ["CLAUDE.md"])
        self.assertEqual(c["schemas"], {})
        self.assertEqual(m["eval_dataset"]["version"], "1.1.0")
        self.assertEqual(m["eval_dataset"]["cases"], 2)
        for kind in c.values():
            for e in kind.values():
                self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$")

    def test_no_git_gives_null_commit(self):
        code = cv.build(self.root)["code"]
        self.assertIsNone(code["commit"])
        self.assertIsNone(code["dirty"])

    def test_hash_ignores_line_endings_and_ds_store(self):
        before = cv.build(self.root)["components"]
        p = self.root / ".claude/agents/reviewer.md"
        p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
        (self.root / ".claude/skills/review/.DS_Store").write_text("x")
        after = cv.build(self.root)["components"]
        self.assertEqual(before["agents"]["reviewer"]["sha256"], after["agents"]["reviewer"]["sha256"])
        self.assertEqual(before["skills"]["review"]["sha256"], after["skills"]["review"]["sha256"])

    def test_skill_hash_covers_references(self):
        before = cv.build(self.root)["components"]["skills"]["review"]["sha256"]
        self.append(".claude/skills/review/references/checklist.md")
        self.assertNotEqual(before, cv.build(self.root)["components"]["skills"]["review"]["sha256"])

    def test_schemas_are_discovered(self):
        (self.root / "schemas").mkdir()
        (self.root / "schemas/handoff.schema.json").write_text("{}")
        self.assertIn("handoff.schema.json", cv.build(self.root)["components"]["schemas"])
        self.assertTrue(any("schemas/handoff.schema.json: нет версии" in p for p in cv.check(self.root)))


class CheckTests(Base):
    def test_clean_project_passes(self):
        self.locked()
        self.assertEqual(cv.check(self.root), [])

    def test_missing_lock_fails(self):
        self.assertTrue(any("versions.lock.json" in p for p in cv.check(self.root)))

    def test_changed_agent_without_bump_fails(self):
        self.locked()
        self.append(".claude/agents/reviewer.md")
        problems = cv.check(self.root)
        self.assertEqual(len(problems), 1)
        self.assertIn("agents/reviewer: содержимое изменилось, а версия осталась 1.0.0", problems[0])

    def test_update_lock_refuses_unbumped_change(self):
        self.locked()
        lock_before = (self.root / "versions.lock.json").read_text()
        self.append("adapters/tracker/jira.md")
        self.assertTrue(cv.update_lock(self.root))
        self.assertEqual(lock_before, (self.root / "versions.lock.json").read_text())

    def test_bump_then_update_lock_passes(self):
        self.locked()
        self.append(".claude/skills/review/SKILL.md")
        set_version(self.root, "review", "1.1.0")
        self.assertTrue(any("устарел" in p for p in cv.check(self.root)))    # версия повышена, эталон ещё старый
        self.locked()
        self.assertEqual(cv.check(self.root), [])
        lock = json.loads((self.root / "versions.lock.json").read_text())
        self.assertEqual(lock["components"]["skills/review"]["version"], "1.1.0")

    def test_version_downgrade_fails(self):
        self.locked()
        set_version(self.root, "judge", "1.1.9")
        self.assertTrue(any("версия понижена" in p for p in cv.check(self.root)))

    def test_claude_md_is_versioned(self):
        self.locked()
        self.append("CLAUDE.md")
        self.assertTrue(any(p.startswith("instructions/CLAUDE.md: содержимое изменилось") for p in cv.check(self.root)))

    def test_dataset_change_needs_dataset_version(self):
        self.locked()
        self.append("evals/dataset/inputs/A/input/req.md")
        self.assertTrue(any(p.startswith("eval_dataset: содержимое изменилось") for p in cv.check(self.root)))
        d = self.root / "evals/dataset/golden_dataset.json"
        d.write_text(json.dumps({"version": "1.2.0", "cases": [{"id": "A"}, {"id": "B"}]}))
        self.locked()
        self.assertEqual(cv.check(self.root), [])

    def test_new_component_without_version_fails(self):
        self.locked()
        (self.root / "adapters/tracker/youtrack.md").write_text("## Tools\n")
        problems = cv.check(self.root)
        self.assertTrue(any("adapters/tracker/youtrack: нет версии" in p for p in problems))

    def test_new_component_with_version_needs_lock(self):
        self.locked()
        (self.root / "adapters/tracker/youtrack.md").write_text("## Tools\n")
        with open(self.root / "versions.yaml", "a") as f:
            f.write("adapters:\n  tracker/youtrack: 1.0.0\n")
        self.assertTrue(any("нового компонента нет" in p for p in cv.check(self.root)))
        self.locked()
        self.assertEqual(cv.check(self.root), [])

    def test_removed_component_and_orphan_entry(self):
        self.locked()
        (self.root / ".claude/agents/judge.md").unlink()
        problems = cv.check(self.root)
        self.assertTrue(any("запись agents/judge есть, а компонента нет" in p for p in problems))
        self.assertTrue(any("agents/judge: компонент удалён" in p for p in problems))

    def test_bad_semver_fails(self):
        set_version(self.root, "reviewer", "v1")
        self.assertTrue(any("agents/reviewer: версия «v1» не в формате" in p for p in cv.check(self.root)))

    def test_system_version_needs_changelog_section(self):
        self.locked()
        (self.root / "VERSION").write_text("1.1.0\n")
        problems = cv.check(self.root)
        self.assertTrue(any("нет раздела «## [1.1.0]»" in p for p in problems))
        with open(self.root / "CHANGELOG.md", "a") as f:
            f.write("\n## [1.1.0] - 2026-12-27\n- x\n")
        self.locked()
        self.assertEqual(cv.check(self.root), [])


class CliAndHookTests(Base):
    def run_main(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cv.main(["--root", str(self.root), *args])
        return code, buf.getvalue()

    def test_print_json(self):
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["system"]["version"], "1.0.0")

    def test_write(self):
        target = self.root / "artifacts/SRC/20261226-01/versions.json"
        code, _ = self.run_main("--write", str(target))
        self.assertEqual(code, 0)
        self.assertIn("agents", json.loads(target.read_text())["components"])

    def test_check_exit_codes(self):
        self.assertEqual(self.run_main("--update-lock")[0], 0)
        self.assertEqual(self.run_main("--check")[0], 0)
        self.append(".claude/agents/reviewer.md")
        code, out = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("FAIL agents/reviewer", out)

    def test_hook_writes_versions_next_to_run_log(self):
        run = self.root / "artifacts/SRC/20261226-01"
        run.mkdir(parents=True)
        (run / "run-log.md").write_text("config\n")
        out = cv.hook(self.root, {"tool_name": "Write", "tool_input": {"file_path": str(run / "run-log.md")}})
        self.assertEqual(out, run / "versions.json")
        self.assertEqual(json.loads(out.read_text())["system"]["version"], "1.0.0")
        out.write_text("{}")                                  # повторная запись run-log не перезаписывает манифест
        self.assertIsNone(cv.hook(self.root, {"tool_input": {"file_path": str(run / "run-log.md")}}))
        self.assertEqual(out.read_text(), "{}")

    def test_hook_ignores_other_files_and_outside_paths(self):
        run = self.root / "artifacts/SRC/20261226-01"
        run.mkdir(parents=True)
        self.assertIsNone(cv.hook(self.root, {"tool_input": {"file_path": str(run / "summary.md")}}))
        self.assertIsNone(cv.hook(self.root, {"tool_input": {}}))
        outside = Path(tempfile.mkdtemp(prefix="cv-out-")).resolve()
        self.addCleanup(shutil.rmtree, outside, True)
        self.assertIsNone(cv.hook(self.root, {"tool_input": {"file_path": str(outside / "run-log.md")}}))
        self.assertFalse((outside / "versions.json").exists())

    def test_hook_cli_never_fails(self):
        r = subprocess.run([sys.executable, str(HERE / "component-versions.py"), "--root", str(self.root), "--hook"],
                           input="not json", capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout + r.stderr, "")


@unittest.skipUnless(shutil.which("git"), "git не установлен")
class GitTests(Base):
    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

    def test_commit_dirty_and_base(self):
        self.locked()
        self.git("init", "-q"); self.git("add", "-A"); self.git("commit", "-qm", "init")
        code = cv.build(self.root)["code"]
        self.assertRegex(code["commit"], r"^[0-9a-f]{40}$")
        self.assertFalse(code["dirty"])
        (self.root / "artifacts/SRC/20261226-01").mkdir(parents=True)        # артефакты прогона — не «грязь»
        (self.root / "artifacts/SRC/20261226-01/run-log.md").write_text("x")
        self.assertFalse(cv.build(self.root)["code"]["dirty"])
        self.append(".claude/agents/reviewer.md")
        self.assertTrue(cv.build(self.root)["code"]["dirty"])
        # эталон в рабочем дереве подправили руками, но эталон базовой ветки ловит изменение без версии
        m = cv.build(self.root)
        (self.root / "versions.lock.json").write_text(json.dumps(cv.lock_data(m)))
        self.assertEqual(cv.check(self.root), [])
        self.assertTrue(any("HEAD:versions.lock.json" in p for p in cv.check(self.root, base="HEAD")))


if __name__ == "__main__":
    unittest.main()
