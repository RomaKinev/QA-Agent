#!/usr/bin/env python3
"""Тесты scripts/privacy-guard.py (без модели): python3 -m unittest scripts/test_privacy_guard.py
Поддельные секреты и адреса собраны из частей, чтобы проверка репозитория не срабатывала на сам тест."""
import json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "scripts/privacy-guard.py"
MAIL = "ivan.petrov" + "@" + "realmail.ru"
FAKE = {
    "Atlassian": "ATATT" + "3xFfGF0" + "a" * 20, "GitHub": "ghp_" + "a1" * 18, "GitLab": "glpat-" + "a1" * 10,
    "AWS": "AKIA" + "ABCDEFGH12345678", "ключ": "-----BEGIN RSA " + "PRIVATE KEY-----",
    "JWT": "eyJ" + "a" * 12 + ".eyJ" + "b" * 12 + "." + "c" * 12,
    "URL": "postgres://" + "user:pa55" + "@db/app", "Qase": "QASE_API_TOKEN" + "=" + "0f" * 32,
}


def run(event, root=ROOT):
    p = subprocess.run([sys.executable, str(GUARD)], input=event if isinstance(event, str) else json.dumps(event),
                       capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=str(root)), timeout=10)
    return p.returncode, p.stderr

def call(tool, **inp):
    return run({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": inp})

def write(text, fp="artifacts/X/20261223-01/01.md"):
    return call("Write", file_path=fp, content=text)


class TestPrivacyGuard(unittest.TestCase):
    def test_real_email_denied_and_not_echoed(self):
        code, err = write("a\nКонтакт: " + MAIL)
        self.assertEqual(code, 2); self.assertIn("email (строка 2)", err); self.assertNotIn(MAIL, err)

    def test_secrets_denied_and_not_echoed(self):
        for name, value in FAKE.items():
            code, err = write("x " + value)
            self.assertEqual(code, 2, name); self.assertNotIn(value, err)

    def test_synthetic_and_lookalikes_allowed(self):
        for text in ["qa@example.test, a@example.com, b@mail.example.org", "<EMAIL_1> <SECRET>", "npx @qase/mcp-server@4",
                     "logo@2x.png", "git" + "@github.com:org/repo.git", "https://mcp.atlassian.com/v2/mcp", "пароль Passw0rd!",
                     "QASE_API_TOKEN=<токен>", "sha256 " + "0f" * 32, "1+user@users.noreply.github.com"]:
            self.assertEqual(write(text)[0], 0, text)

    def test_reserved_name_inside_real_domain_is_not_safe(self):
        for domain in ["example.com.realmail.ru", "myexample.com", "test.realmail.ru"]:
            self.assertEqual(write("a" + "@" + domain)[0], 2, domain)

    def test_edits_check_new_text_only(self):
        self.assertEqual(call("Edit", file_path="README.md", old_string="x", new_string=MAIL)[0], 2)
        self.assertEqual(call("Edit", file_path="README.md", old_string=MAIL, new_string="<EMAIL_1>")[0], 0)
        self.assertEqual(call("MultiEdit", file_path="README.md", edits=[{"old_string": "a", "new_string": MAIL}])[0], 2)

    def test_mcp_create_checked_read_not(self):
        for tool in ["mcp__atlassian__createJiraIssue", "mcp__qase__qase_case_create", "mcp__testrail__add_case"]:
            self.assertEqual(call(tool, title="t", steps=[{"action": "войти как " + MAIL}])[0], 2, tool)
            self.assertEqual(call(tool, title="t", steps=[{"action": "войти как qa@example.test"}])[0], 0, tool)
        self.assertEqual(call("mcp__atlassian__searchJiraIssuesUsingJql", jql=MAIL)[0], 0)

    def test_local_and_outside_files_are_not_checked(self):
        for fp in [".env", ".mcp.json", "/tmp/note.md"]:
            self.assertEqual(write(MAIL, fp)[0], 0, fp)

    def test_garbage_input_is_denied(self):
        self.assertEqual(run("not json")[0], 2); self.assertEqual(run("[]")[0], 2)

    def test_repo_scan(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            (Path(d) / ".gitignore").write_text(".env\n"); (Path(d) / ".env").write_text(MAIL)
            def scan():
                return subprocess.run([sys.executable, str(GUARD), "--scan"], capture_output=True, text=True,
                                      env=dict(os.environ, CLAUDE_PROJECT_DIR=d))
            self.assertEqual(scan().returncode, 0)
            (Path(d) / "a.md").write_text("ok\n" + MAIL)
            p = scan()
            self.assertEqual(p.returncode, 1); self.assertIn("a.md:2: email", p.stdout); self.assertNotIn(MAIL, p.stdout)

    def test_settings_wire_the_hook(self):
        s = json.loads((ROOT / ".claude/settings.json").read_text())
        hooks = [h for h in s["hooks"]["PreToolUse"] if "privacy-guard.py" in json.dumps(h)]
        self.assertEqual(len(hooks), 1)
        for tool in ["Write", "Edit", "mcp__atlassian__createJiraIssue", "mcp__qase__qase_suite_create",
                     "mcp__qase__qase_case_create", "mcp__testrail__add_case"]:
            self.assertTrue(re.fullmatch(hooks[0]["matcher"], tool), tool)
        self.assertIn("Read(./.mcp.json)", s["permissions"]["deny"])


if __name__ == "__main__":
    unittest.main()
