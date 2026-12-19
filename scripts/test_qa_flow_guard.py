#!/usr/bin/env python3
"""Тесты хука scripts/qa-flow-guard.py (без модели): python3 -m unittest scripts/test_qa_flow_guard.py"""
import json, os, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "scripts/qa-flow-guard.py"


def run(event):
    p = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(event), capture_output=True, text=True,
                       env=dict(os.environ, CLAUDE_PROJECT_DIR=str(ROOT)), timeout=10)
    return p.returncode, p.stderr

def call(tool, **inp):
    return run({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": inp})


class TestQaFlowGuard(unittest.TestCase):
    def test_orchestrator_tools_allowed(self):
        for tool, inp in [("Read", {"file_path": "CLAUDE.md"}), ("Glob", {"pattern": "artifacts/*"}), ("Grep", {"pattern": "x"}),
                          ("AskUserQuestion", {}), ("ToolSearch", {"query": "select:AskUserQuestion"}),
                          ("Write", {"file_path": "artifacts/SHOP/20261219-01/run-log.md"}),
                          ("Edit", {"file_path": str(ROOT / "artifacts/SHOP/20261219-01/summary.md")})]:
            self.assertEqual(call(tool, **inp)[0], 0, tool)

    def test_tools_outside_the_agent_list_are_denied(self):
        for tool in ["Bash", "WebFetch", "WebSearch", "Workflow", "mcp__claude_ai_Gmail__send_message",
                     "mcp__atlassian__createJiraIssue", "mcp__qase__qase_case_create", "Skill"]:
            code, err = call(tool)
            self.assertEqual(code, 2, tool); self.assertIn("не разрешён", err)

    def test_only_executor_agents(self):
        for a in ["requirement-reviewer", "task-designer", "test-designer"]:
            self.assertEqual(call("Agent", subagent_type=a)[0], 0, a)
            self.assertEqual(call("Task", subagent_type=a)[0], 0, a)
        for a in ["general-purpose", "qa-orchestrator", "eval-judge", None]:
            self.assertEqual(call("Agent", subagent_type=a)[0], 2, a)

    def test_writes_only_inside_artifacts(self):
        for fp in ["README.md", ".claude/settings.json", "artifacts/../CLAUDE.md", "/tmp/x.md", "artifactsX/a.md",
                   str(ROOT / "qa-profile.yaml")]:
            code, err = call("Write", file_path=fp)
            self.assertEqual(code, 2, fp); self.assertIn("только в artifacts/", err)

    def test_allowlist_follows_agent_frontmatter(self):
        text = (ROOT / ".claude/agents/qa-orchestrator.md").read_text()
        self.assertIn("tools: Agent(requirement-reviewer, task-designer, test-designer), Read, Write, Edit, Glob, Grep, AskUserQuestion", text)

    def test_garbage_input_is_denied(self):
        p = subprocess.run([sys.executable, str(GUARD)], input="not json", capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 2)

    def test_skill_wires_the_hook(self):
        skill = (ROOT / ".claude/skills/qa-flow/SKILL.md").read_text()
        front = skill.split("---")[1]
        self.assertIn("PreToolUse", front); self.assertIn("scripts/qa-flow-guard.py", front)


if __name__ == "__main__":
    unittest.main()
