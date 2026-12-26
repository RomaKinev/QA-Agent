#!/usr/bin/env python3
"""PreToolUse-хук жёсткой остановки по лимитам прогона QA-флоу (блок `limits` профиля).

Что делает. Перед вызовом агента (`Agent` / `Task`) или MCP-инструмента сравнивает счётчики текущего
прогона с действующим набором лимитов (`limits.environment`) и при превышении отклоняет вызов:
код выхода 2 и строка `LIMIT EXCEEDED: <limit> <actual> > <value>; on_exceed=<action>` в stderr —
её видит модель и выполняет действие из `on_exceed` (`.claude/agents/qa-orchestrator.md` → «Лимиты и бюджеты»).

Откуда счётчики. Сам хук ничего не измеряет: он читает живой журнал `metrics.jsonl`, который ведёт хук
метрик `scripts/run-metrics.py`, и его состояние сессии (каталог прогона, ещё не сброшенный буфер).
  - `agent_calls`, `agent_iterations`, `tool_calls` — по начатым вызовам в журнале + текущий вызов;
  - `execution_seconds` — активное время прогона на момент последнего события журнала;
  - токены — только из снимка, который хук метрик пишет в конце запроса: внутри одного прогона без пауз
    они не проверяются;
  - стоимость, число обращений к модели, размер источника, число требований, задач и кейсов, повторы
    внешних вызовов — здесь не проверяются (нет данных в журнале или несравнимые единицы — docs/architecture.md).

Действия.
  - `stop` — вызов отклоняется, и все следующие вызовы агентов и MCP тоже;
  - `escalate` / `fallback` — отклоняется один раз на лимит (модель получает сигнал и выполняет действие),
    дальше вызовы проходят до жёсткого потолка `HARD_FACTOR` × значение — после него как `stop`.
Запись файлов, чтение и вопрос пользователю не блокируются никогда: `run-log.md` и `summary.md` должны
быть дописаны и после превышения.

Когда хук молчит (код 0): сессия не привязана к каталогу прогона (обычная работа, не /qa-flow); нет
`scripts/run-metrics.py`; любая собственная ошибка (профиль не читается, битый журнал). Ограничитель
бюджета не должен ломать прогон — и не должен считаться гарантией там, где у него нет данных.
Два параллельных вызова агента видят один и тот же журнал, поэтому превышение на 1 вызов возможно.
"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

HARD_FACTOR = 2                    # потолок для escalate / fallback: значение лимита × HARD_FACTOR
AGENT_TOOLS = {"Agent", "Task"}
SCRIPTS = Path(__file__).resolve().parent


def project_dir():
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or SCRIPTS.parent)

def guarded(tool):
    """Вызовы, которые тратят бюджет и могут писать во внешние системы; остальное не блокируется."""
    return tool in AGENT_TOOLS or (isinstance(tool, str) and tool.startswith("mcp__"))

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def metrics_module():
    """Хук метрик (scripts/run-metrics.py) как модуль или None, если его нет."""
    path = Path(os.environ.get("QA_LIMITS_METRICS_SCRIPT") or SCRIPTS / "run-metrics.py")   # переменная — только для тестов
    return load("qa_run_metrics", path) if path.is_file() else None

def budget_module(root):
    path = root / "evals" / "budget.py"
    return load("qa_budget", path if path.is_file() else SCRIPTS.parent / "evals" / "budget.py")

def load_limits(budget, root):
    """Действующий набор лимитов профиля проекта; профиля нет → блок по умолчанию (как у оркестратора)."""
    for name in ("qa-profile.yaml", "qa-profile.example.yaml"):
        if (root / name).is_file():
            return budget.resolve_limits(budget.limits_block(budget.load_profile(root / name)))
    return budget.resolve_limits(budget.limits_block())


# ── счётчики ─────────────────────────────────────────────────────────────────
def counters(events, event):
    """Счётчики прогона с учётом текущего вызова: начатые вызовы из журнала + этот. Чистая функция.

    `events` — записи журнала метрик (`event: tool_start`, `tool`, `tool_use_id`, `subagent`, `stage`).
    """
    cur = event.get("tool_use_id")
    tool, inp = event.get("tool_name"), event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    starts = [e for e in events if isinstance(e, dict) and e.get("event") == "tool_start"
              and not (cur and e.get("tool_use_id") == cur)]            # хук метрик мог уже записать этот вызов
    agents = [e for e in starts if e.get("tool") in AGENT_TOOLS]
    seen = {}
    for e in agents:
        key = (e.get("subagent"), e.get("stage"))
        seen[key] = seen.get(key, 0) + 1
    out = {"tool_calls": len(starts) + 1,
           "agent_calls": len(agents), "agent_iterations": sum(n - 1 for n in seen.values())}
    if tool in AGENT_TOOLS:
        out["agent_calls"] += 1
        if (inp.get("subagent_type"), stage_of(inp.get("prompt"))) in seen:
            out["agent_iterations"] += 1
    return out

def stage_of(prompt):
    if not isinstance(prompt, str):
        return None
    for line in prompt.splitlines():
        s = line.strip()
        if s.startswith("STAGE:"):
            word = s[len("STAGE:"):].split()
            return word[0] if word and word[0] in ("review", "design", "create") else None
    return None


# ── решение ──────────────────────────────────────────────────────────────────
def decide(exceeded, notified):
    """Список превышений (budget.check_metrics) → (отклонить?, сообщение, лимиты для отметки «сообщено»).

    stop — всегда отказ; escalate / fallback — отказ один раз на лимит, затем только выше жёсткого потолка.
    """
    blocking, notify = [], []
    for e in exceeded:
        hard = e["on_exceed"] == "stop" or e["actual"] > e["value"] * HARD_FACTOR
        if hard:
            blocking.append(dict(e, hard=True))
        elif e["limit"] not in notified:
            blocking.append(dict(e, hard=False)); notify.append(e["limit"])
    if not blocking:
        return False, "", []
    lines = []
    for e in blocking:
        line = f"LIMIT EXCEEDED: {e['limit']} {num(e['actual'])} > {num(e['value'])}; on_exceed={e['on_exceed']}"
        if e["hard"] and e["on_exceed"] != "stop":
            line += f" (жёсткий потолок {num(e['value'] * HARD_FACTOR)} — как stop)"
        lines.append(line)
    if any(e["hard"] for e in blocking):
        lines.append("Вызовы агентов и внешних систем остановлены. Запиши превышение в run-log.md и раздел "
                     "«Limits and budget» в summary.md (что сделано, что не сделано); статус прогона не SUCCESS.")
    else:
        lines.append("Этот вызов отклонён один раз. Выполни действие on_exceed по разделу «Лимиты и бюджеты» "
                     "(escalate — вопрос пользователю, fallback — упрощённый режим) и запиши его в run-log.md.")
    return True, "\n".join(lines), notify

def num(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


# ── состояние «уже сообщено» (на сессию и каталог прогона) ────────────────────
def state_path(sid):
    base = Path(os.environ.get("QA_LIMITS_STATE_DIR") or Path(tempfile.gettempdir()) / "qa-agent-run-limits")
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{sid}.json"

def read_notified(sid, run_dir):
    try:
        st = json.loads(state_path(sid).read_text(encoding="utf-8"))
        return set(st.get("notified") or []) if st.get("run_dir") == str(run_dir) else set()
    except (OSError, ValueError, AttributeError):
        return set()

def write_notified(sid, run_dir, notified):
    p = state_path(sid)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"run_dir": str(run_dir), "notified": sorted(notified)}), encoding="utf-8")
    os.replace(tmp, p)


# ── хук ──────────────────────────────────────────────────────────────────────
def session_run(rm, event, root):
    """(каталог прогона, события журнала + несброшенный буфер сессии) или (None, [])."""
    sid = rm.safe(event.get("session_id")) or "no-session"
    try:
        state = json.loads((rm.state_dir() / f"{sid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    state = state if isinstance(state, dict) else {}
    target = rm.bind_target(event, root)                    # первый бриф с ARTIFACT_DIR привязывает сессию сам
    run_dir = Path(target) if target is not None else (Path(state["run_dir"]) if state.get("run_dir") else None)
    if run_dir is None:
        return None, []
    buffer = [e for e in (state.get("buffer") or []) if isinstance(e, dict)]
    return run_dir, rm.read_journal(run_dir) + buffer

def check(event, root):
    """→ (код выхода, сообщение). Чтение журнала и профиля; запись — только отметка «сообщено»."""
    if event.get("hook_event_name") not in (None, "PreToolUse") or not guarded(event.get("tool_name")):
        return 0, ""
    rm = metrics_module()
    if rm is None:
        return 0, ""
    run_dir, events = session_run(rm, event, root)
    if run_dir is None:
        return 0, ""
    budget = budget_module(root)
    limits = load_limits(budget, root)
    if not limits:
        return 0, ""
    metrics = budget.metrics_from_run_summary(rm.summarize(events, run_dir))    # время и токены
    metrics.update(counters(events, event))                                     # вызовы — с учётом текущего
    sid = rm.safe(event.get("session_id")) or "no-session"
    notified = read_notified(sid, run_dir)
    deny, message, notify = decide(budget.check_metrics(metrics, limits), notified)
    if notify:
        write_notified(sid, run_dir, notified | set(notify))
    return (2, message) if deny else (0, "")

def main():
    try:
        code, message = check(json.load(sys.stdin), project_dir())
    except Exception:                                       # своя ошибка (битый профиль или журнал) не ломает прогон
        code, message = 0, ""
    if message:
        print(message, file=sys.stderr)
    sys.exit(code)

if __name__ == "__main__":
    main()
