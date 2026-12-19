#!/usr/bin/env python3
"""PreToolUse-хук оркестратора QA-флоу: разрешает только инструменты из `tools:` агента qa-orchestrator.

Зачем. При запуске `claude --agent qa-orchestrator` список инструментов ограничивает сам Claude Code.
При запуске `/qa-flow` оркестратор работает в главной сессии, где доступно всё, что подключено у
пользователя: Bash, веб-поиск, почта, чужие MCP. Скилл qa-flow подключает этот хук на время прогона,
и тогда ограничение то же, что у агента, — уже не просьбой в промпте, а отказом до вызова.

Правила (детерминированные, без модели):
  - инструмент — из `tools:` в `.claude/agents/qa-orchestrator.md` (+ служебный ToolSearch);
  - Agent / Task — только requirement-reviewer, task-designer, test-designer;
  - Write / Edit — только внутри каталога артефактов (`artifacts_dir` профиля, по умолчанию artifacts/).
Хук действует только на вызовы главной сессии: у субагентов свои списки `tools:`.
Отказ — код выхода 2 и причина в stderr (её видит модель). Только стандартная библиотека.
"""
import json, os, re, sys
from pathlib import Path

EXECUTORS = {"requirement-reviewer", "task-designer", "test-designer"}
SERVICE = {"ToolSearch"}          # только подгружает схемы инструментов, сам ничего не делает
AGENT_TOOLS = {"Agent", "Task"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


def project_dir():
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parent.parent)

def allowed_tools(root):
    """Имена инструментов из frontmatter qa-orchestrator: `Agent(a, b)` → Agent."""
    text = (root / ".claude/agents/qa-orchestrator.md").read_text(encoding="utf-8")
    m = re.search(r"(?m)^tools:\s*(.+)$", text)
    names = set()
    for part in re.split(r",(?![^(]*\))", m.group(1) if m else ""):
        name = part.strip().split("(")[0].strip()
        if name:
            names.add(name)
    if "Agent" in names:
        names.add("Task")             # старое имя того же инструмента
    return names | SERVICE

def artifacts_dir(root):
    for name in ("qa-profile.yaml", "qa-profile.example.yaml"):
        p = root / name
        if p.exists():
            m = re.search(r"(?m)^artifacts_dir:\s*[\"']?([^\"'#\s]+)", p.read_text(encoding="utf-8"))
            if m:
                return (root / m.group(1)).resolve()
    return (root / "artifacts").resolve()

def decide(event, root):
    """→ None (разрешить) или причина отказа."""
    tool, inp = event.get("tool_name") or "", event.get("tool_input") or {}
    if tool not in allowed_tools(root):
        return (f"qa-flow: инструмент {tool} оркестратору не разрешён (разрешены: "
                f"{', '.join(sorted(allowed_tools(root)))}). Файлы ищи через Read / Glob; "
                "для другой работы начни новую сессию.")
    if tool in AGENT_TOOLS and inp.get("subagent_type") not in EXECUTORS:
        return f"qa-flow: оркестратор вызывает только {', '.join(sorted(EXECUTORS))}, а не {inp.get('subagent_type')}."
    if tool in WRITE_TOOLS:
        fp = inp.get("file_path") or inp.get("notebook_path") or ""
        full = (Path(fp) if os.path.isabs(fp) else root / fp).resolve()
        art = artifacts_dir(root)
        if full != art and art not in full.parents:
            return f"qa-flow: запись разрешена только в {art.relative_to(root)}/, а не в {fp}."
    return None

def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        print("qa-flow: хук не получил данных вызова — вызов отклонён", file=sys.stderr)
        sys.exit(2)
    reason = decide(event, project_dir())
    if reason:
        print(reason, file=sys.stderr)
        sys.exit(2)
    sys.exit(0)

if __name__ == "__main__":
    main()
