#!/usr/bin/env python3
"""Наблюдаемость рабочего прогона QA-флоу: журнал событий `metrics.jsonl` и сводка `metrics.json`.

Режимы:
  1. Хук Claude Code (`hooks` в `.claude/settings.json`; событие приходит JSON-ом на stdin): дописывает
     событие в журнал прогона. Ничего не блокирует и ничего не печатает: при любой собственной ошибке
     код выхода 0. Действует и на субагентов (в их событиях есть `agent_type`).
  2. `run-metrics.py --summarize <каталог прогона>` — пересобрать `metrics.json` из `metrics.jsonl`.
  3. `run-metrics.py --report [<artifacts_dir>] [--json]` — метрики стабильности и производительности
     по всем прогонам: Success / Error / Retry / Tool Failure / Timeout Rate и средние длительности.
     Формулы — слайд «Метрики стабильности»: Success = успешные запуски / все; Error = запуски с ошибкой / все;
     Retry = запуски с повторными попытками / все; Tool Failure = неуспешные вызовы инструментов / все вызовы;
     Timeout = операции с таймаутом / все операции (операция — вызов инструмента или агента).
  4. `run-metrics.py --trace <каталог прогона> [--format text|log|otlp-json] [--out <файл>]` — трасса прогона:
     `text` — дерево шагов (S1 Старт → S2 Review → S3 Quality Gate → …) с вложенными вызовами инструментов и
     отметками WARN / ERROR; `log` — журнал строками `время | INFO | step_start | review | …`; `otlp-json` —
     экспорт в файл OTLP/JSON (`resourceSpans`; по умолчанию `<каталог прогона>/trace.otlp.json`). Сети нет.

Журнал — структурированный лог с трассировкой. У каждой записи: `level` (INFO / WARN / ERROR), `trace_id`
(один на прогон), `span_id` и `parent_span_id` (прогон → этап → вызов агента → вызов инструмента), `step`
(этап Workflow) и `message` из фиксированного набора шаблонов. `trace_id` и `span_id` не случайные, а
вычисляются: trace_id = sha256("qa-agent-run/<source-id>/<run_id>")[:32], span_id = sha256(trace_id + ключ)[:16].
Поэтому продолжение прогона в другой сессии попадает в ту же трассу, а журнал старого формата (без этих
полей) достраивается при чтении теми же правилами (`traced()`).

Что попадает в журнал: время, имя события, имя инструмента и агента, длительность, успех / ошибка,
вид ошибки (timeout / interrupt / error / limit), статус и гейт из HANDOFF, имя артефакта и имя лимита из
закрытых списков, уровень, идентификаторы трассы, шаблонное сообщение, счётчики токенов. Тексты промптов,
аргументы и ответы инструментов, сообщения об ошибках, пути к файлам и транскрипту НЕ записываются:
запись собирается из фиксированного набора полей, строки проходят через `safe()`.

Каталог прогона хук узнаёт сам: по первой записи файла (Write / Edit) в `<artifacts_dir>/…/<run_id>/`
или по строке `ARTIFACT_DIR:` в брифе агента. До этого события текущего запроса лежат в буфере сессии
во временном каталоге; запрос, который не писал в каталог прогона, в метрики не попадает.

Ограничения (подробнее — docs/architecture.md → «Наблюдаемость и метрики»):
  - Bash и запись в обход Write / Edit каталог прогона не определяют; прогоны без `run_id` не учитываются;
  - токены и число LLM-вызовов берутся из транскрипта сессии, формат которого не документирован: не удалось
    прочитать → `null` и `not_available`;
  - стоимость — оценка: токены × цены модели из блока `pricing` профиля (Cost = Input × Price_in + Output ×
    Price_out, плюс токены кэша по своим ценам). Нет блока, цен или токенов → `not_available`; цены в коде нет;
  - длительность инструмента без `duration_ms` в событии считается по часам хука (включает работу хуков).
Только стандартная библиотека, Python 3.9+.
"""
import hashlib, json, os, re, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "qa-agent-run-metrics/2"      # /2: + trace_id, spans, steps, gates, log_levels, alerts; поля /1 не менялись
NOT_AVAILABLE = "not_available"
JOURNAL, SUMMARY, OTLP_FILE = "metrics.jsonl", "metrics.json", "trace.otlp.json"
RUN_ID = re.compile(r"^\d{8}-\d{2}$")
AGENT_TOOLS = {"Agent", "Task"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
USER_WAIT_TOOLS = {"AskUserQuestion"}
TERMINAL = {"stop", "stop_failure", "session_end"}
SAFE = re.compile(r"[^A-Za-z0-9_.:\-]")
TIMEOUT = re.compile(r"(?i)time[d]?[ _-]?out|ETIMEDOUT|deadline exceeded")
ARTIFACT_DIR = re.compile(r"(?m)^\s*ARTIFACT_DIR:\s*(\S+)")
STAGE = re.compile(r"(?m)^\s*STAGE:\s*(review|design|create)\b")
HANDOFF_STATUS = re.compile(r"\bstatus:\s*(DONE|BLOCKED|FAILED)\b")
HANDOFF_GATE = re.compile(r"\bgate:\s*(PASS WITH NOTES|PASS|FAIL)\b")
HANDOFF_MODE = re.compile(r"\bmode:\s*(online|offline)\b")
FLOW_STATUS = re.compile(r"(?m)^Status:\s*(SUCCESS|PARTIAL|FAILED)\b")
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
MAX_BUFFER = 5000
LEVELS = ("INFO", "WARN", "ERROR")
ARTIFACTS = {"01_requirements_review.md": "01_requirements_review", "02_tasks.md": "02_tasks", "03_test_model.md": "03_test_model",
             "summary.md": "summary", "run-log.md": "run-log", "tasks.json": "payloads/tasks", "cases.json": "payloads/cases",
             "tasks.approved.json": "payloads/tasks.approved", "cases.approved.json": "payloads/cases.approved"}
GATE_ROW = re.compile(r"(?m)^\|\s*(Gate 1|Gate 2a|Gate 2b|Final Gate)\s*\|\s*(PASS WITH NOTES|PASS|FAIL)\b")
LIMIT_ROW = re.compile(r"(?m)^\|\s*`?(max_[a-z_]{1,40})`?\s*\|.*\bexceeded\b.*?\b(stop|fallback|escalate)\b")
LIMIT_HANDOFF = re.compile(r"(?i)\blimit exceeded:\s*`?(max_[a-z_]{1,40})")
LIMIT_DENY = re.compile(r"LIMIT EXCEEDED:\s*(max_[a-z_]{1,40})\b[^\n]*?on_exceed=(stop|fallback|escalate)")
DERIVED = {"step_start", "step_finish", "tool_unfinished"}   # выводятся из остальных записей; при достройке пересоздаются
# Шаблоны сообщений: только эти строки попадают в `message`; подстановок из данных пользователя нет.
MESSAGES = {
    "prompt": "user request received", "session_start": "session started", "session_end": "session ended",
    "stop": "response finished", "stop_failure": "response failed: API error", "usage": "token usage snapshot",
    "agent_start": "subagent started", "agent_stop": "subagent stopped",
    "tool_start": "tool call started", "tool_retry": "retry of a failed tool call",
    "tool_end": "tool call finished", "tool_error": "tool call failed", "tool_timeout": "tool call timeout",
    "tool_interrupt": "tool call interrupted", "tool_limit": "tool call denied: limit exceeded", "artifact": "artifact written",
    "tool_unfinished": "tool call has no completion event: denied by a hook or permissions, or interrupted",
    "agent_call": "agent call started", "agent_done": "agent call finished", "agent_error": "agent call failed",
    "agent_timeout": "agent call timeout", "agent_failed": "agent returned FAILED", "agent_blocked": "agent returned BLOCKED",
    "step_start": "workflow step started", "step_finish": "workflow step finished",
    "step_failed": "workflow step failed", "step_incomplete": "workflow step ended without agent completion",
    "gate_pass": "quality gate passed", "gate_notes": "quality gate passed with notes", "gate_fail": "quality gate failed",
    "limit_soft": "limit exceeded: escalate or fallback", "limit_stop": "limit exceeded: run stopped", "other": "event recorded",
}
EVENTS = {"SessionStart": "session_start", "SessionEnd": "session_end", "UserPromptSubmit": "prompt",
          "PreToolUse": "tool_start", "PostToolUse": "tool_end", "PostToolUseFailure": "tool_end",
          "SubagentStart": "agent_start", "SubagentStop": "agent_stop", "Stop": "stop", "StopFailure": "stop_failure"}


# ── общее ────────────────────────────────────────────────────────────────────
def now_ms():
    fixed = os.environ.get("QA_METRICS_NOW_MS")          # только для тестов: детерминированные часы
    return int(fixed) if fixed and fixed.isdigit() else int(time.time() * 1000)

def iso(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"

def safe(value, limit=120):
    """Имя (инструмента, агента, id) → строка из безопасных символов; всё остальное отбрасывается."""
    return SAFE.sub("_", value)[:limit] if isinstance(value, str) and value else None

def num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 else None

def project_dir():
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parent.parent)

def artifacts_dir(root):
    for name in ("qa-profile.yaml", "qa-profile.example.yaml"):
        p = root / name
        if p.exists():
            m = re.search(r"(?m)^artifacts_dir:\s*[\"']?([^\"'#\s]+)", p.read_text(encoding="utf-8", errors="replace"))
            if m:
                return (root / m.group(1)).resolve()
    return (root / "artifacts").resolve()

def run_dir_of(path, root):
    """Путь внутри `<artifacts_dir>/…/<run_id>/…` → каталог прогона, иначе None."""
    if not isinstance(path, str) or not path or len(path) > 4096:
        return None
    art = artifacts_dir(root)
    full = (Path(path) if os.path.isabs(path) else root / path).resolve()
    try:
        parts = full.relative_to(art).parts
    except ValueError:
        return None
    for i, part in enumerate(parts):
        if i >= 1 and RUN_ID.match(part):
            return art.joinpath(*parts[:i + 1])
    return None


# ── хук: событие → запись журнала ────────────────────────────────────────────
def as_text(value, limit=200000):
    """Текст ответа инструмента — только чтобы достать из него статусы HANDOFF; в журнал не пишется."""
    if isinstance(value, str):
        return value[:limit]
    if isinstance(value, list):
        return "\n".join(as_text(v, limit) for v in value[:50])[:limit]
    if isinstance(value, dict):
        return "\n".join(as_text(value.get(k), limit) for k in ("content", "text", "result") if k in value)[:limit]
    return ""

def summary_hints(path):
    """Строки таблиц «Quality gates» и «Limits and budget» из summary.md → ([имя гейта, значение], [лимит, действие]).
    Берутся только значения из закрытых списков; колонка с комментарием (причина) не читается."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")[:200000]
    except (OSError, ValueError):
        return [], []
    return [list(m.groups()) for m in GATE_ROW.finditer(text)], [list(m.groups()) for m in LIMIT_ROW.finditer(text)]

def record(event, t, root=None):
    """→ запись журнала (только имена, времена, статусы, счётчики) или None, если событие не учитывается.
    Ключи с `_` — подсказки для annotate(): в журнал не пишутся."""
    kind = EVENTS.get(event.get("hook_event_name"))
    if not kind:
        return None
    rec = {"ts": iso(t), "t": t, "event": kind, "session": safe(event.get("session_id")),
           "actor": safe(event.get("agent_type")) or "main", "agent_id": safe(event.get("agent_id"))}
    hook, inp = event["hook_event_name"], event.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    if kind in ("tool_start", "tool_end"):
        tool = safe(event.get("tool_name")) or "unknown"
        rec.update(tool=tool, tool_use_id=safe(event.get("tool_use_id")))
        path = inp.get("file_path") or inp.get("notebook_path")
        if tool in WRITE_TOOLS and root is not None and run_dir_of(path, root) is not None:
            rec["artifact"] = ARTIFACTS.get(Path(path).name)       # имя из закрытого списка, не путь
        if tool in AGENT_TOOLS:
            rec["subagent"] = safe(inp.get("subagent_type"))
            m = STAGE.search(inp.get("prompt")) if isinstance(inp.get("prompt"), str) else None
            rec["stage"] = m.group(1) if m else None
        if kind == "tool_end":
            resp = event.get("tool_response")
            failed = hook == "PostToolUseFailure" or (isinstance(resp, dict) and (resp.get("is_error") is True or resp.get("isError") is True))
            rec.update(ok=not failed, duration_ms=num(event.get("duration_ms")))
            if failed:
                err = event.get("error")
                err = err if isinstance(err, str) else as_text(resp, 2000)
                deny = LIMIT_DENY.search(err or "")
                rec["error_kind"] = ("interrupt" if event.get("is_interrupt") is True else "limit" if deny
                                     else "timeout" if TIMEOUT.search(err or "") else "error")
                if deny:
                    rec["_limits"] = [list(deny.groups())]
            elif rec.get("artifact") == "summary":
                gates, limits = summary_hints(path if os.path.isabs(path) else root / path)
                rec["_gates"], rec["_limits"] = gates or None, limits or None
            if tool in AGENT_TOOLS and isinstance(resp, dict):
                text = as_text(resp)
                for key, rx in (("handoff_status", HANDOFF_STATUS), ("gate", HANDOFF_GATE), ("mode", HANDOFF_MODE)):
                    m = rx.search(text)
                    rec[key] = m.group(1) if m else None
                lim = sorted({m.group(1).lower() for m in LIMIT_HANDOFF.finditer(text)})
                if lim:
                    rec["_limits"] = [[name, None] for name in lim]
                if resp.get("status") == "async_launched":
                    rec["background"] = True
                rec.update(duration_ms=num(resp.get("totalDurationMs")) or rec["duration_ms"],
                           total_tokens=num(resp.get("totalTokens")), tool_uses=num(resp.get("totalToolUseCount")))
    elif kind == "session_start":
        rec["source"] = safe(event.get("source"))
    elif kind == "session_end":
        rec["reason"] = safe(event.get("reason"))
    return {k: v for k, v in rec.items() if v is not None}

def bind_target(event, root):
    """Каталог прогона, на который указывает событие: запись файла или бриф агента. Чтение не считается —
    оркестратор читает прошлые прогоны, когда ищет свободный run_id."""
    if event.get("hook_event_name") not in ("PreToolUse", "PostToolUse"):
        return None
    tool, inp = event.get("tool_name"), event.get("tool_input")
    if not isinstance(inp, dict):
        return None
    if tool in WRITE_TOOLS:
        return run_dir_of(inp.get("file_path") or inp.get("notebook_path"), root)
    if tool in AGENT_TOOLS and isinstance(inp.get("prompt"), str):
        m = ARTIFACT_DIR.search(inp["prompt"])
        return run_dir_of(m.group(1), root) if m else None
    return None


# ── трассировка: уровень, trace / span, этапы и гейты ────────────────────────
def trace_id_of(run_dir):
    """Trace ID прогона: sha256("qa-agent-run/<source-id>/<run_id>")[:32]. Не случайный: продолжение прогона в
    другой сессии и достройка старого журнала дают ту же трассу, а в состоянии сессии хранить нечего."""
    rd = Path(run_dir) if run_dir else None
    key = f"{rd.parent.name}/{rd.name}" if rd else "unbound"
    return hashlib.sha256(("qa-agent-run/" + key).encode("utf-8")).hexdigest()[:32]

def span_id_of(trace_id, key):
    return hashlib.sha256(f"{trace_id}/{key}".encode("utf-8")).hexdigest()[:16]

def new_ctx(trace_id):
    """Состояние разметки между событиями (хранится в состоянии сессии, только имена и идентификаторы)."""
    return {"trace_id": trace_id, "agents": {}, "agent_ids": {}, "steps": {}, "step_seq": {}, "tools": {}, "last": {}, "seen": []}

def gate_name(stage, subagent):
    if stage == "review":
        return "Gate 1"
    if stage == "design" and subagent:
        return "Gate 2a" if "task" in subagent else "Gate 2b" if "test" in subagent else None
    return None

def worst(values, order):
    found = [v for v in values if v in order]
    return max(found, key=order.index) if found else None

def annotate(records, ctx):
    """Сырые записи хука → записи журнала с level / trace_id / span_id / parent_span_id / step / message и
    выведенными событиями step_start, step_finish, quality_gate, limit_exceeded, tool_unfinished.
    Одна и та же функция размечает события в хуке и достраивает журнал старого формата при чтении."""
    tid, out = ctx["trace_id"], []
    root = span_id_of(tid, "run")

    def stamp(r, level, msg, span, parent=None, step=None):
        r.update(level=level, trace_id=tid, span_id=span, message=MESSAGES[msg])
        if "ts" not in r:
            r["ts"] = iso(int(r["t"]))
        for key, value in (("parent_span_id", parent), ("step", step)):
            if value is not None:
                r[key] = value
            else:
                r.pop(key, None)
        out.append(r)
        return r

    def derived(base, event, **fields):
        r = {k: base[k] for k in ("ts", "t", "session", "actor", "agent_id") if k in base}
        r["event"] = event
        r.update({k: v for k, v in fields.items() if v is not None})
        return r

    def enclosing(r):
        """Вызов агента, внутри которого работает субагент этой записи (по agent_id; первый раз — по типу агента)."""
        aid = r.get("agent_id")
        if not aid:
            return None
        key = ctx["agent_ids"].get(aid)
        if key is None:
            key = next((k for k, a in ctx["agents"].items() if not a.get("claimed") and a.get("subagent") == r.get("actor")), None)
            if key is None:
                return None
            ctx["agent_ids"][aid] = key
            ctx["agents"][key]["claimed"] = aid
        return ctx["agents"].get(key)

    def close_step(base, stage):
        st = ctx["steps"].get(stage)
        if not st:
            return
        st["open"] -= 1
        if st["open"] > 0:
            return
        del ctx["steps"][stage]
        status = "ERROR" if st["failed"] else worst(st["statuses"], ("DONE", "BLOCKED", "FAILED"))
        level = LEVELS[st["level"]]
        msg = "step_incomplete" if st["incomplete"] else "step_failed" if level == "ERROR" else "step_finish"
        stamp(derived(base, "step_finish", stage=stage, attempt=st["seq"], status=status,
                      gate=worst(st["gates"], ("PASS", "PASS WITH NOTES", "FAIL")), duration_ms=max(0, base["t"] - st["t"])),
              level, msg, st["span"], root, stage)

    def unfinished(base, owners):
        """Начатые вызовы без события завершения: отклонены хуком / правами или прерваны."""
        for key in [k for k, v in ctx["tools"].items() if owners is None or v["owner"] in owners]:
            v = ctx["tools"].pop(key)
            stamp(derived(base, "tool_unfinished", tool=v["tool"], tool_use_id=v.get("id")), "WARN", "tool_unfinished", v["span"], v["parent"], v["step"])
        for key in [k for k, a in ctx["agents"].items() if owners is None or a["owner"] in owners]:
            a = ctx["agents"].pop(key)
            ctx["agent_ids"] = {i: k for i, k in ctx["agent_ids"].items() if k != key}
            stamp(derived(base, "tool_unfinished", tool=a["tool"], tool_use_id=a.get("id"), subagent=a.get("subagent"), stage=a.get("stage")),
                  "WARN", "tool_unfinished", a["span"], a["parent"], a.get("stage"))
            if a.get("stage") in ctx["steps"]:
                st = ctx["steps"][a["stage"]]
                st["incomplete"], st["level"] = True, max(st["level"], 1)
                close_step(base, a["stage"])

    def gate(base, name, value, agent, stage, status, source, span, parent):
        level = "WARN" if value == "FAIL" else "INFO"
        g = derived(base, "quality_gate", gate_name=name, gate=value, agent=agent, stage=stage, status=status, source=source)
        g["reason"] = None                                  # причину гейта хук не видит: она в свободном тексте артефакта
        stamp(g, level, {"PASS": "gate_pass", "PASS WITH NOTES": "gate_notes"}.get(value, "gate_fail"), span, parent, "gate")

    def limits(base, items, source, span, parent):
        for name, action in items or []:
            key = f"limit:{name}:{action}"
            if key in ctx["seen"]:
                continue
            ctx["seen"].append(key)
            stamp(derived(base, "limit_exceeded", limit=name, on_exceed=action, source=source),
                  "ERROR" if action == "stop" else "WARN", "limit_stop" if action == "stop" else "limit_soft", span, parent)

    for raw in records:
        if not isinstance(raw, dict) or num(raw.get("t")) is None or not isinstance(raw.get("event"), str):
            continue
        r = dict(raw)
        hint_gates, hint_limits = r.pop("_gates", None), r.pop("_limits", None)
        ev, tool, who = r["event"], r.get("tool"), r.get("agent_id") or "main"
        key = r.get("tool_use_id") or f"t{int(r['t'])}"
        if ev in ("tool_start", "tool_end") and tool in AGENT_TOOLS:
            stage = r.get("stage")
            if ev == "tool_start":
                enc = enclosing(r)
                parent = enc["span"] if enc else root
                if stage:
                    st = ctx["steps"].get(stage)
                    if not st:
                        seq = ctx["step_seq"][stage] = ctx["step_seq"].get(stage, 0) + 1
                        st = ctx["steps"][stage] = {"span": span_id_of(tid, f"step/{stage}/{seq}"), "t": r["t"], "seq": seq, "open": 0,
                                                    "statuses": [], "gates": [], "failed": False, "incomplete": False, "level": 0}
                        stamp(derived(r, "step_start", stage=stage, attempt=seq), "INFO", "step_start", st["span"], root, stage)
                    st["open"] += 1
                    parent = st["span"]
                a = ctx["agents"][key] = {"span": span_id_of(tid, f"agent/{key}"), "parent": parent, "stage": stage, "tool": tool,
                                          "subagent": r.get("subagent"), "owner": who, "id": r.get("tool_use_id")}
                stamp(r, "INFO", "agent_call", a["span"], parent, stage)
                continue
            a = ctx["agents"].pop(key, None) or {"span": span_id_of(tid, f"agent/{key}"), "parent": root, "stage": None}
            ctx["agent_ids"] = {i: k for i, k in ctx["agent_ids"].items() if k != key}
            if a.get("claimed"):
                unfinished(r, {a["claimed"]})
            failed, kind, hs = r.get("ok") is False, r.get("error_kind"), r.get("handoff_status")
            if failed:
                level, msg = ("WARN", "agent_timeout") if kind == "timeout" else ("WARN", "tool_interrupt") if kind == "interrupt" \
                    else ("WARN", "tool_limit") if kind == "limit" else ("ERROR", "agent_error")
            else:
                level, msg = ("ERROR", "agent_failed") if hs == "FAILED" else ("WARN", "agent_blocked") if hs == "BLOCKED" else ("INFO", "agent_done")
            stamp(r, level, msg, a["span"], a["parent"], a.get("stage"))
            if r.get("gate"):
                gate(r, gate_name(stage or a.get("stage"), r.get("subagent")), r["gate"], r.get("subagent"), stage or a.get("stage"), hs,
                     "handoff", span_id_of(tid, f"gate/{key}"), a["parent"])
            limits(r, hint_limits, "tool_error" if failed else "handoff", a["span"], a["parent"])
            st = ctx["steps"].get(a.get("stage"))
            if st:
                st["failed"] = st["failed"] or failed
                st["statuses"].append(hs); st["gates"].append(r.get("gate"))
                st["level"] = max(st["level"], LEVELS.index(level), 1 if r.get("gate") == "FAIL" else 0)
                close_step(r, a["stage"])
        elif ev == "tool_start":
            enc = enclosing(r)
            parent = enc["span"] if enc else root
            step = enc.get("stage") if enc else ("summary" if r.get("artifact") == "summary" else None)
            retry = ctx["last"].get(who) == tool
            ctx["tools"][key] = {"span": span_id_of(tid, f"tool/{key}"), "parent": parent, "step": step, "owner": who, "tool": tool,
                                 "retry": retry, "id": r.get("tool_use_id")}
            if retry:
                r["retry"] = True
            stamp(r, "WARN" if retry else "INFO", "tool_retry" if retry else "tool_start", ctx["tools"][key]["span"], parent, step)
        elif ev == "tool_end":
            v = ctx["tools"].pop(key, None)
            if v is None:
                enc = enclosing(r)
                v = {"span": span_id_of(tid, f"tool/{key}"), "parent": enc["span"] if enc else root,
                     "step": enc.get("stage") if enc else ("summary" if r.get("artifact") == "summary" else None),
                     "retry": ctx["last"].get(who) == tool}
            failed, kind = r.get("ok") is False, r.get("error_kind")
            ctx["last"][who] = tool if failed else None
            if v["retry"]:
                r["retry"] = True
            if failed:
                level, msg = ("WARN", "tool_timeout") if kind == "timeout" else ("WARN", "tool_interrupt") if kind == "interrupt" \
                    else ("WARN", "tool_limit") if kind == "limit" else ("ERROR", "tool_error")
            else:
                level, msg = "INFO", ("artifact" if r.get("artifact") else "tool_end")
            stamp(r, level, msg, v["span"], v["parent"], v["step"])
            for n, (name, value) in enumerate(hint_gates or []):
                if f"gate:{name}:{value}" not in ctx["seen"]:
                    ctx["seen"].append(f"gate:{name}:{value}")
                    gate(r, name, value, r.get("actor"), None, None, "summary", span_id_of(tid, f"gate/summary/{name}/{value}"), root)
            limits(r, hint_limits, "tool_error" if failed else "summary", v["span"] if failed else root, v["parent"] if failed else None)
        elif ev in ("agent_start", "agent_stop"):
            enc = enclosing(r)
            if ev == "agent_stop":
                unfinished(r, {who})
            stamp(r, "INFO", ev, enc["span"] if enc else root, enc["parent"] if enc else None, enc.get("stage") if enc else None)
        elif ev in ("quality_gate", "limit_exceeded"):          # записаны хуком по summary.md / отказу: переносятся как есть
            seen = f"gate:{r.get('gate_name')}:{r.get('gate')}" if ev == "quality_gate" else f"limit:{r.get('limit')}:{r.get('on_exceed')}"
            if seen not in ctx["seen"]:
                ctx["seen"].append(seen)
            r.update(trace_id=tid, span_id=r.get("span_id") or root)
            r.setdefault("level", "INFO"); r.setdefault("message", MESSAGES["other"])
            out.append(r)
        else:
            if ev in TERMINAL or ev == "prompt":                # main закончил ход: его незавершённые вызовы уже не завершатся
                unfinished(r, None if ev == "session_end" else {"main"})
                ctx["last"].pop("main", None)
            stamp(r, "ERROR" if ev == "stop_failure" else "INFO", ev if ev in MESSAGES else "other", root)
    return out

def source_events(events):
    """Журнал без выведенных записей — вход для повторной разметки."""
    return [e for e in events if e.get("event") not in DERIVED
            and not (e.get("event") in ("quality_gate", "limit_exceeded") and e.get("source") == "handoff")]

def replay_ctx(run_dir):
    """Состояние разметки для каталога прогона, в котором уже есть журнал (следующий запрос того же прогона)."""
    ctx = new_ctx(trace_id_of(run_dir))
    annotate(source_events(read_journal(run_dir)), ctx)
    return ctx

def traced(events, run_dir=None):
    """Журнал → журнал, в котором у каждой записи есть level / trace_id / span_id. Журнал старого формата (схема /1)
    и записи из буфера сессии достраиваются теми же правилами, что в хуке; полный журнал возвращается как есть."""
    if events and all(e.get("trace_id") and e.get("span_id") and e.get("level") in LEVELS for e in events):
        return events
    tid = next((e["trace_id"] for e in events if isinstance(e.get("trace_id"), str)), None) if run_dir is None else trace_id_of(run_dir)
    return annotate(source_events(events), new_ctx(tid or trace_id_of(None)))

def build_spans(events):
    """Размеченный журнал → плоский список spans (корень первым): прогон → этап → вызов агента → инструмент."""
    if not events:
        return []
    tid = events[0]["trace_id"]
    root_id = span_id_of(tid, "run")
    spans = {root_id: {"span_id": root_id, "parent_span_id": None, "kind": "run", "name": "qa-flow", "t0": events[0]["t"], "t1": events[-1]["t"]}}
    for e in events:
        sp = spans.setdefault(e["span_id"], {"span_id": e["span_id"], "parent_span_id": e.get("parent_span_id") or root_id})
        sp.setdefault("level", 0); sp.setdefault("events", []); sp.setdefault("order", e["t"])
        sp["level"] = max(sp["level"], LEVELS.index(e["level"]))
        ev, agent = e["event"], e.get("tool") in AGENT_TOOLS
        if e.get("step") and e["span_id"] != root_id:
            sp.setdefault("step", e["step"])
        if ev == "step_start":
            sp.update(kind="step", name=e.get("stage") or "step", t0=e["t"], attempt=e.get("attempt"))
        elif ev == "step_finish":
            sp.update(kind="step", name=e.get("stage") or "step", t1=e["t"], status=e.get("status"), gate=e.get("gate"))
            sp.setdefault("t0", e["t"] - (e.get("duration_ms") or 0))
        elif ev == "tool_start":
            sp.update(kind="agent" if agent else "tool", name=(e.get("subagent") or "agent") if agent else e.get("tool", "unknown"), t0=e["t"],
                      actor=e.get("actor"), tool=e.get("tool"), artifact=e.get("artifact"), retry=e.get("retry"))
        elif ev == "tool_end":
            sp.update(kind="agent" if agent else "tool", name=(e.get("subagent") or "agent") if agent else e.get("tool", "unknown"),
                      actor=e.get("actor"), tool=e.get("tool"), ok=e.get("ok"), error_kind=e.get("error_kind"),
                      artifact=e.get("artifact") or sp.get("artifact"), retry=e.get("retry") or sp.get("retry"),
                      status=e.get("handoff_status"), gate=e.get("gate"), mode=e.get("mode"))
            d = e["duration_ms"] if num(e.get("duration_ms")) is not None else (e["t"] - sp["t0"] if "t0" in sp else None)
            sp.setdefault("t0", e["t"] - d if d is not None else e["t"])
            sp["t1"] = sp["t0"] + d if d is not None else e["t"]
        elif ev == "quality_gate":
            sp.update(kind="gate", name=e.get("gate_name") or "Quality Gate", t0=e["t"], t1=e["t"], gate=e.get("gate"),
                      status=e.get("status"), actor=e.get("agent"), stage=e.get("stage"), source=e.get("source"))
        else:
            sp["events"].append({"t": e["t"], "name": ev, "level": e["level"], "limit": e.get("limit"), "on_exceed": e.get("on_exceed")})
    out = []
    for sp in spans.values():
        if "kind" not in sp:                                    # события без своего span (не должно быть) — в корень
            spans[root_id]["events"] += sp.get("events", [])
            continue
        if sp["parent_span_id"] not in spans or "kind" not in spans[sp["parent_span_id"]]:
            sp["parent_span_id"] = None if sp["span_id"] == root_id else root_id
        sp.setdefault("t0", sp.get("t1", events[0]["t"]))
        sp["level"] = LEVELS[sp.get("level", 0)]
        sp["duration_ms"] = round(sp["t1"] - sp["t0"]) if "t1" in sp else None
        sp["state"] = "unfinished" if "t1" not in sp else "error" if sp["level"] == "ERROR" or sp.get("ok") is False else "ok"
        out.append(sp)
    out.sort(key=lambda s: (s["span_id"] != root_id, s.get("order", 0)))
    return out

def public_span(sp):
    keep = ("span_id", "parent_span_id", "kind", "name", "step", "actor", "artifact", "attempt", "status", "gate", "error_kind", "retry")
    d = {k: sp[k] for k in keep if sp.get(k) is not None or k == "parent_span_id"}
    d.update(started_at=iso(int(sp["t0"])), duration_ms=sp["duration_ms"], state=sp["state"], level=sp["level"],
             events=[{"ts": iso(int(x["t"])), "name": x["name"], "level": x["level"]} for x in sp.get("events", []) if x["level"] != "INFO"])
    return d

def trace_summary(events):
    """Часть сводки про лог и трассу: trace_id, spans, этапы, гейты, счётчики уровней, список WARN / ERROR."""
    spans = build_spans(events)
    by_id = {s["span_id"]: s for s in spans}
    steps = [{"step": s["name"], "attempt": s.get("attempt"), "started_at": iso(int(s["t0"])), "duration_ms": s["duration_ms"],
              "status": s.get("status"), "gate": s.get("gate"), "level": s["level"],
              "agents": [c["name"] for c in spans if c["parent_span_id"] == s["span_id"] and c["kind"] == "agent"]}
             for s in spans if s["kind"] == "step"]
    gates = [{"gate_name": e.get("gate_name"), "gate": e.get("gate"), "agent": e.get("agent"), "stage": e.get("stage"),
              "source": e.get("source"), "reason": None, "ts": e.get("ts")} for e in events if e["event"] == "quality_gate"]
    levels = {lv: sum(e["level"] == lv for e in events) for lv in LEVELS}
    alerts = [{k: v for k, v in (("ts", e.get("ts")), ("level", e["level"]), ("event", e["event"]), ("step", e.get("step")),
                                 ("actor", e.get("actor")), ("tool", e.get("tool")), ("subagent", e.get("subagent")),
                                 ("error_kind", e.get("error_kind")), ("retry", e.get("retry")), ("gate_name", e.get("gate_name")),
                                 ("limit", e.get("limit")), ("on_exceed", e.get("on_exceed")), ("span_id", e["span_id"])) if v is not None}
              for e in events if e["level"] != "INFO"]
    return {"trace_id": events[0]["trace_id"] if events else None, "log_levels": levels, "alerts": alerts,
            "steps": steps, "gates": gates, "spans": [public_span(s) for s in spans]}, spans, by_id


# ── просмотр трассы и экспорт ────────────────────────────────────────────────
def sec(ms):
    return "—" if ms is None else f"{ms / 1000:.1f} с"

def span_label(sp):
    mark = "" if sp["level"] == "INFO" else f"  [{sp['level']}" + "".join(f" {x}" for x in (sp.get("error_kind"), "retry" if sp.get("retry") else None) if x) + "]"
    if sp["state"] == "unfinished":
        mark = "  [WARN unfinished]"
    if sp["kind"] == "gate":
        who = f" ({sp['actor']})" if sp.get("actor") else ""
        return f"Quality Gate · {sp['name']}: {sp.get('gate')}{who}" + ("  [WARN]" if sp["level"] != "INFO" else "")
    if sp["kind"] == "step":
        tail = " · ".join(x for x in (sp.get("status"), f"gate {sp['gate']}" if sp.get("gate") else None) if x)
        return f"{sp['name'].capitalize()} ({sec(sp['duration_ms'])})" + (f" — {tail}" if tail else "") + mark
    if sp["kind"] == "agent":
        tail = " · ".join(x for x in (sp.get("status"), sp.get("mode")) if x)
        return f"{sp['name']} ({sec(sp['duration_ms'])})" + (f" — {tail}" if tail else "") + mark
    name = sp["name"] + (f" → {sp['artifact']}" if sp.get("artifact") else "")
    return f"{name} ({sec(sp['duration_ms'])})" + mark

def render_trace(summary, spans):
    """Трасса текстом: цепочка шагов (как на слайде «Пример Trace») и дерево с вызовами инструментов."""
    if not spans:
        return "Trace: журнал пуст"
    root, kids = spans[0], {}
    for sp in spans[1:]:
        kids.setdefault(sp["parent_span_id"], []).append(sp)
    lv = summary["log_levels"]
    L = [f"Trace {summary['trace_id']} · {summary.get('source_id')}/{summary.get('run_id')}",
         f"status {summary.get('status')} · flow {summary.get('flow_status') or '-'} · {sec(root['duration_ms'])} · "
         f"spans {len(spans)} · INFO {lv['INFO']} / WARN {lv['WARN']} / ERROR {lv['ERROR']}", ""]
    chain, n, numbers = ["S1 Старт"], 1, {}
    def milestones(sp):
        nonlocal n
        for c in kids.get(sp["span_id"], []):
            if c["kind"] in ("step", "gate"):
                n += 1; numbers[c["span_id"]] = n
                chain.append(f"S{n} " + (f"{c['name'].capitalize()} ({sec(c['duration_ms'])})" if c["kind"] == "step"
                                         else f"Quality Gate {c['name']}: {c.get('gate')}"))
            if c["kind"] in ("step", "agent"):
                milestones(c)
    milestones(root)
    chain.append(f"S{n + 1} Конец ({summary.get('flow_status') or summary.get('status')})")
    L += [" → ".join(chain), "", "S1  Старт"]
    def walk(sp, prefix):
        children = kids.get(sp["span_id"], [])
        for i, c in enumerate(children):
            last = i == len(children) - 1
            num_ = f"S{numbers[c['span_id']]}".ljust(4) if c["span_id"] in numbers else "    "
            L.append(f"{num_}{prefix}{'└─ ' if last else '├─ '}{span_label(c)}")
            for x in c.get("events", []):
                if x["level"] != "INFO":
                    extra = f" {x['limit']} → {x['on_exceed'] or '?'}" if x.get("limit") else ""
                    L.append(f"    {prefix}{'   ' if last else '│  '}   ! {x['level']} {x['name']}{extra}")
            walk(c, prefix + ("   " if last else "│  "))
    walk(root, "")
    for x in root.get("events", []):
        if x["level"] != "INFO":
            L.append(f"    ! {x['level']} {x['name']}" + (f" {x['limit']} → {x['on_exceed'] or '?'}" if x.get("limit") else ""))
    L.append(f"S{n + 1}".ljust(4) + f"Конец ({summary.get('flow_status') or summary.get('status')})")
    return "\n".join(L)

def render_log(events):
    """Журнал строками, как на слайде «Логирование действий агента»: время | уровень | событие | шаг | …"""
    L = []
    for e in events:
        what = e.get("subagent") or e.get("tool") or e.get("gate_name") or e.get("limit") or "-"
        status = e.get("gate") if e["event"] == "quality_gate" else e.get("status") or e.get("handoff_status") or e.get("error_kind") or \
            ("ok" if e.get("ok") is True else "-")
        dur = f"{e['duration_ms']} ms" if num(e.get("duration_ms")) is not None else "-"
        L.append(" | ".join([e.get("ts") or iso(int(e["t"])), e["level"].ljust(5), e["event"], e.get("step") or "-", e.get("actor") or "-",
                             what, str(status), dur, e.get("message", "")]))
    return "\n".join(L)

def otlp(summary, spans):
    """Трасса в OTLP/JSON (TracesData: resourceSpans → scopeSpans → spans). По спецификации OTLP «JSON Protobuf
    Encoding»: ключи lowerCamelCase, traceId / spanId — hex, enum — числом, 64-битные числа — десятичной строкой,
    у корневого span нет parentSpanId."""
    def attr(key, value):
        if isinstance(value, bool):
            return {"key": key, "value": {"boolValue": value}}
        if isinstance(value, (int, float)):
            return {"key": key, "value": {"intValue": str(int(value))}}
        return {"key": key, "value": {"stringValue": str(value)}}
    nano = lambda ms: str(int(ms) * 1000000)
    out = []
    for sp in spans:
        a = [attr("qa.kind", sp["kind"]), attr("qa.level", sp["level"])]
        for key, name in (("step", "qa.step"), ("actor", "qa.actor"), ("tool", "qa.tool"), ("artifact", "qa.artifact"), ("status", "qa.status"),
                          ("gate", "qa.gate"), ("mode", "qa.mode"), ("error_kind", "qa.error_kind"), ("retry", "qa.retry"),
                          ("attempt", "qa.attempt"), ("source", "qa.source")):
            if sp.get(key) is not None:
                a.append(attr(name, sp[key]))
        if sp["kind"] == "run":
            a += [attr(k, summary[k]) for k in ("run_id", "source_id", "status", "flow_status") if summary.get(k) is not None]
        if sp["state"] == "unfinished":
            a.append(attr("qa.unfinished", True))
        t1 = sp["t1"] if "t1" in sp else sp["t0"]
        o = {"traceId": summary["trace_id"], "spanId": sp["span_id"], "name": sp["name"],
             "kind": 3 if sp["kind"] == "tool" else 1,            # 3 = SPAN_KIND_CLIENT (вызов инструмента), 1 = SPAN_KIND_INTERNAL
             "startTimeUnixNano": nano(sp["t0"]), "endTimeUnixNano": nano(max(t1, sp["t0"])), "attributes": a,
             "events": [{"timeUnixNano": nano(x["t"]), "name": x["name"],
                         "attributes": [attr("qa.level", x["level"])] + [attr("qa." + k, x[k]) for k in ("limit", "on_exceed") if x.get(k)]}
                        for x in sp.get("events", [])],
             "status": {"code": 2 if sp["level"] == "ERROR" else 0 if sp["state"] == "unfinished" else 1}}   # 0 UNSET · 1 OK · 2 ERROR
        if sp["parent_span_id"]:
            o["parentSpanId"] = sp["parent_span_id"]
        out.append(o)
    return {"resourceSpans": [{"resource": {"attributes": [attr("service.name", "qa-agent"), attr("qa.source_id", summary.get("source_id") or ""),
                                                            attr("qa.run_id", summary.get("run_id") or "")]},
                               "scopeSpans": [{"scope": {"name": "qa-agent/run-metrics", "version": SCHEMA.rsplit("/", 1)[1]}, "spans": out}]}]}


# ── хук: состояние сессии (буфер до привязки к каталогу прогона) ─────────────
def state_dir():
    return Path(os.environ.get("QA_METRICS_STATE_DIR") or Path(tempfile.gettempdir()) / "qa-agent-run-metrics")

class Locked:
    """Блокировка на сессию: параллельные субагенты присылают события одновременно."""
    def __init__(self, path):
        self.path, self.fh = path, None
    def __enter__(self):
        try:
            import fcntl
            self.fh = open(self.path, "w")
            fcntl.flock(self.fh, fcntl.LOCK_EX)
        except (ImportError, OSError):
            self.fh = None                                 # нет flock (Windows) — работаем без блокировки
        return self
    def __exit__(self, *exc):
        if self.fh:
            self.fh.close()
        return False

def append(run_dir, records):
    if not records:
        return
    with open(run_dir / JOURNAL, "a", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=True, separators=(",", ":")) + "\n" for r in records))

def handle(event, root):
    sid = safe(event.get("session_id")) or "no-session"
    t, rec = now_ms(), None
    rec = record(event, t, root)
    if rec is None:
        return
    sdir = state_dir()
    sdir.mkdir(parents=True, exist_ok=True)
    spath = sdir / f"{sid}.json"
    with Locked(sdir / f"{sid}.lock"):
        try:
            state = json.loads(spath.read_text(encoding="utf-8"))
            if not isinstance(state, dict):
                raise ValueError
        except (OSError, ValueError):
            state = {}
        state.setdefault("buffer", [])
        if isinstance(event.get("transcript_path"), str) and not event.get("agent_id"):
            state["transcript"] = event["transcript_path"]      # только во временном состоянии, не в журнале
        if rec["event"] == "prompt":                            # новый запрос пользователя — новая привязка
            state["run_dir"], state["buffer"], state["trace"] = None, [], None
        target = bind_target(event, root)
        if target is not None and str(target) != state.get("run_dir"):
            if state.get("run_dir") and Path(state["run_dir"]).is_dir():
                finalize(Path(state["run_dir"]), state, t, snapshot=False)
            state["run_dir"], state["trace"] = str(target), None
        state["buffer"] = (state["buffer"] + [rec])[-MAX_BUFFER:]
        run = Path(state["run_dir"]) if state.get("run_dir") else None
        if run is not None and run.is_dir():                    # каталог создаёт агент первой записью, не хук
            ctx = state.get("trace")
            if not isinstance(ctx, dict) or ctx.get("trace_id") != trace_id_of(run) or not set(new_ctx("")) <= set(ctx):
                ctx = replay_ctx(run)                           # продолжение прогона: та же трасса, счётчики этапов — из журнала
            append(run, annotate(state["buffer"], ctx))
            state["buffer"], state["trace"] = [], ctx
            if rec["event"] in TERMINAL:
                finalize(run, state, t, snapshot=True)
        if rec["event"] == "session_end":
            for p in (spath, sdir / f"{sid}.lock"):
                try:
                    p.unlink()
                except OSError:
                    pass
            return
        tmp = spath.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, spath)

def finalize(run_dir, state, t, snapshot):
    """Снимок токенов из транскрипта (если он читается) и пересборка metrics.json."""
    events = read_journal(run_dir)
    if snapshot and events:
        usage = transcript_usage(state.get("transcript"), events[0].get("t", 0), t)
        if usage:
            tid = trace_id_of(run_dir)
            snap = dict({"ts": iso(t), "t": t, "event": "usage", "level": "INFO", "trace_id": tid, "span_id": span_id_of(tid, "run"),
                         "message": MESSAGES["usage"], "source": "transcript"}, **usage)
            append(run_dir, [snap])
            events.append(snap)
    write_summary(run_dir, events)


# ── токены из транскрипта (формат не документирован → всё через try) ─────────
def transcript_usage(path, t_from, t_to):
    """Сумма usage по ответам модели за время прогона: главная сессия + субагенты. → dict или None."""
    try:
        main = Path(path)
        files = [main] + sorted((main.with_suffix("") / "subagents").glob("*.jsonl"))
        seen, models, with_tools, model_of = {}, set(), set(), {}
        for f in files:
            if not f.is_file() or f.stat().st_size > 300 * 1024 * 1024:
                continue
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"usage"' not in line or '"assistant"' not in line:
                        continue
                    try:
                        e = json.loads(line)
                        msg, u = e["message"], e["message"]["usage"]
                        ts = datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")).timestamp() * 1000
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue
                    if e.get("type") != "assistant" or not isinstance(u, dict) or not (t_from - 1000 <= ts <= t_to + 1000):
                        continue
                    key = msg.get("id") or e.get("uuid")                   # один ответ = несколько строк (блоков)
                    cur = {k: num(u.get(k)) or 0 for k in TOKEN_KEYS}
                    old = seen.get(key)
                    seen[key] = cur if not old else {k: max(cur[k], old[k]) for k in TOKEN_KEYS}
                    model_of[key] = safe(msg.get("model")) or model_of.get(key) or "unknown"
                    content = msg.get("content")
                    if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_use" for c in content):
                        with_tools.add(key)                                  # ответ с вызовом инструмента = цикл LLM → Tools → LLM
                    if safe(msg.get("model")):
                        models.add(safe(msg.get("model")))
        if not seen:
            return None
        out = {k: sum(v[k] for v in seen.values()) for k in TOKEN_KEYS}
        by_model = {}
        for key, v in seen.items():
            b = by_model.setdefault(model_of[key], dict({k: 0 for k in TOKEN_KEYS}, llm_calls=0))
            b["llm_calls"] += 1
            for k in TOKEN_KEYS:
                b[k] += v[k]
        out.update(llm_calls=len(seen), agent_iterations=len(with_tools), models=sorted(models), by_model=by_model)
        return out
    except Exception:
        return None


# ── стоимость: токены × цены модели из профиля ───────────────────────────────
PRICE_KEYS = {"input": "input_tokens", "output": "output_tokens",
              "cache_read": "cache_read_input_tokens", "cache_write": "cache_creation_input_tokens"}

def _scalar(text):
    text = text.split(" #")[0].strip().strip("\"'")
    try:
        return float(text)
    except ValueError:
        return text or None

def parse_block(text, key):
    """Блок `key:` верхнего уровня из YAML-профиля → вложенный dict. Понимает отступы и `{ a: 1, b: 2 }`;
    этого достаточно для блока pricing, а PyYAML хуку не нужен."""
    lines, inside, root = text.splitlines(), False, {}
    stack = [(-1, root)]
    for raw in lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        if indent == 0:
            if inside:
                break
            inside = bool(re.match(rf"{re.escape(key)}\s*:\s*(#.*)?$", raw))
            continue
        if not inside or ":" not in raw:
            continue
        name, _, value = raw.strip().partition(":")
        name, value = name.strip().strip("\"'"), value.strip()
        while stack[-1][0] >= indent:
            stack.pop()
        node = stack[-1][1]
        if value.startswith("{"):
            node[name] = {k.strip().strip("\"'"): _scalar(v) for k, _, v in
                          (item.partition(":") for item in value[1:value.rfind("}")].split(",")) if k.strip()}
        elif value and not value.startswith("#"):
            node[name] = _scalar(value)
        else:
            node[name] = {}
            stack.append((indent, node[name]))
    return root

def load_pricing(root):
    """`pricing` из qa-profile.yaml (или из qa-profile.example.yaml). Нет блока или цен → {} (стоимость not_available)."""
    for name in ("qa-profile.yaml", "qa-profile.example.yaml"):
        try:
            p = parse_block((Path(root) / name).read_text(encoding="utf-8", errors="replace"), "pricing")
        except OSError:
            continue
        models = {m: {k: v for k, v in (pr or {}).items() if k in PRICE_KEYS and num(v) is not None}
                  for m, pr in (p.get("models") or {}).items() if isinstance(pr, dict)} if isinstance(p.get("models"), dict) else {}
        models = {m: pr for m, pr in models.items() if pr}
        if models:
            unit = p.get("per_tokens")
            return {"models": models, "per_tokens": unit if num(unit) else 1000000,
                    "currency": p.get("currency") if isinstance(p.get("currency"), str) else "USD", "profile": name}
    return {}

def price_for(model, pricing):
    """Цены модели: точное имя → самый длинный ключ-префикс (`claude-opus` для `claude-opus-5-5`) → `default`."""
    models = pricing.get("models") or {}
    if model in models:
        return models[model]
    prefix = max((k for k in models if k != "default" and model.startswith(k)), key=len, default=None)
    return models.get(prefix) if prefix else models.get("default")

def estimate_cost(by_model, pricing):
    """Cost = Σ по моделям (Input × Price_in + Output × Price_out + кэш × его цены). Без цен — not_available;
    нет цены у модели или у вида токенов, который был использован, — partial (сумма только по известным ценам)."""
    out = {"cost_usd": None, "cost_status": NOT_AVAILABLE, "cost_source": None, "cost_by_model": {}, "cost_unpriced": []}
    if not pricing:
        return dict(out, cost_note="в профиле нет блока pricing с ценами модели; в событиях хуков и в транскрипте стоимости нет")
    if not by_model:
        return dict(out, cost_note="нет токенов по моделям: транскрипт сессии не прочитан")
    total, per = 0.0, pricing["per_tokens"]
    for model, tok in sorted(by_model.items()):
        price = price_for(model, pricing)
        if not price:
            out["cost_unpriced"].append(model)
            continue
        cost = 0.0
        for pk, tk in PRICE_KEYS.items():
            n = num(tok.get(tk)) or 0
            if pk in price:
                cost += n * price[pk] / per
            elif n:
                out["cost_unpriced"].append(f"{model}:{pk}")
        out["cost_by_model"][model] = round(cost, 4)
        total += cost
    if not out["cost_by_model"]:
        return dict(out, cost_note="для моделей прогона в pricing нет цен")
    return dict(out, cost_usd=round(total, 4), cost_status="partial" if out["cost_unpriced"] else "ok",
                cost_source=f"оценка: токены из транскрипта × pricing из {pricing['profile']} ({pricing['currency']} за {per:g} токенов)",
                cost_note="не всё оценено — см. cost_unpriced" if out["cost_unpriced"] else None)


# ── сводка ───────────────────────────────────────────────────────────────────
def read_journal(run_dir):
    out = []
    try:
        with open(Path(run_dir) / JOURNAL, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and isinstance(e.get("event"), str) and num(e.get("t")) is not None:
                    out.append(e)
    except OSError:
        pass
    return sorted(out, key=lambda e: e["t"])

def rate(part, total):
    return round(part / total, 4) if total else None

def stats(values):
    v = sorted(x for x in values if x is not None)
    if not v:
        return {"count": 0, "total_ms": 0, "avg_ms": None, "p95_ms": None, "max_ms": None}
    p95 = v[max(0, min(len(v) - 1, -(-95 * len(v) // 100) - 1))]
    return {"count": len(v), "total_ms": round(sum(v)), "avg_ms": round(sum(v) / len(v)), "p95_ms": round(p95), "max_ms": round(v[-1])}

def flow_status(run_dir):
    try:
        m = FLOW_STATUS.search((Path(run_dir) / "summary.md").read_text(encoding="utf-8", errors="replace")[:4000])
        return m.group(1) if m else None
    except OSError:
        return None

def summarize(events, run_dir=None, pricing=None):
    """Журнал → сводка. Читает только строку `Status:` из summary.md каталога прогона и цены из профиля
    (pricing=None → `load_pricing(project_dir())`, pricing={} → без стоимости)."""
    pricing = load_pricing(project_dir()) if pricing is None else pricing
    events = sorted((e for e in events if isinstance(e, dict) and num(e.get("t")) is not None and isinstance(e.get("event"), str)),
                    key=lambda e: e["t"])
    events = traced(events, run_dir)                            # журнал схемы /1 и буфер сессии достраиваются
    trace, _, _ = trace_summary(events)
    real = [e for e in events if e.get("event") != "usage"]
    starts = {e.get("tool_use_id"): e for e in real if e.get("event") == "tool_start" and e.get("tool_use_id")}
    ends = [e for e in real if e.get("event") == "tool_end"]
    done = {e.get("tool_use_id") for e in ends}
    for e in ends:                                              # длительность: из события, иначе по часам хука
        s = starts.get(e.get("tool_use_id"))
        e["_d"] = e["duration_ms"] if num(e.get("duration_ms")) is not None else (e["t"] - s["t"] if s else None)
        e["_start"] = s["t"] if s else (e["t"] - e["_d"] if e["_d"] is not None else e["t"])
    agent_ends = [e for e in ends if e.get("tool") in AGENT_TOOLS]
    tool_ends = [e for e in ends if e.get("tool") not in AGENT_TOOLS]

    # повтор: тот же исполнитель вызывает тот же инструмент сразу после его ошибки
    last, retries = {}, set()
    for e in tool_ends:
        who = (e.get("session"), e.get("agent_id") or e.get("actor"))
        if last.get(who) and last[who].get("ok") is False and last[who].get("tool") == e.get("tool"):
            retries.add(id(e))
        last[who] = e
    by_tool = {}
    for e in tool_ends:
        b = by_tool.setdefault(e.get("tool", "unknown"), {"calls": 0, "failed": 0, "timeouts": 0, "retries": 0, "_d": []})
        b["calls"] += 1; b["failed"] += e.get("ok") is False; b["timeouts"] += e.get("error_kind") == "timeout"
        b["retries"] += id(e) in retries; b["_d"].append(e["_d"])
    for b in by_tool.values():
        s = stats(b.pop("_d"))
        b.update(duration_avg_ms=s["avg_ms"], duration_p95_ms=s["p95_ms"], duration_max_ms=s["max_ms"])
    by_actor = {}
    for e in tool_ends:
        a = by_actor.setdefault(e.get("actor", "main"), {"calls": 0, "failed": 0})
        a["calls"] += 1; a["failed"] += e.get("ok") is False
    failed, timeouts = sum(e.get("ok") is False for e in tool_ends), sum(e.get("error_kind") == "timeout" for e in tool_ends)
    lat = stats(e["_d"] for e in tool_ends if e.get("tool") not in USER_WAIT_TOOLS)    # ожидание человека — не Tool Latency
    unfinished = sum(1 for k, s in starts.items() if k not in done and s.get("tool") not in AGENT_TOOLS)

    runs, by_agent = [], {}
    for e in agent_ends:
        if e.get("background"):
            continue                                            # фоновый запуск: итог придёт отдельным событием
        ok = e.get("ok") is not False and e.get("handoff_status") != "FAILED"
        name = e.get("subagent") or "unknown"
        runs.append({"agent": name, "stage": e.get("stage"), "started_at": iso(int(e["_start"])), "duration_ms": e["_d"],
                     "ok": ok, "handoff_status": e.get("handoff_status"), "gate": e.get("gate"), "mode": e.get("mode"),
                     "error_kind": e.get("error_kind"), "tool_uses": e.get("tool_uses"), "total_tokens": e.get("total_tokens")})
        b = by_agent.setdefault(name, {"calls": 0, "failed": 0, "_d": []})
        b["calls"] += 1; b["failed"] += not ok; b["_d"].append(e["_d"])
    for name, b in by_agent.items():
        s = stats(b.pop("_d"))
        b.update(duration_total_ms=s["total_ms"], duration_avg_ms=s["avg_ms"], duration_max_ms=s["max_ms"],
                 tool_calls=(by_actor.get(name) or {}).get("calls", 0))
    agent_lat = stats(r["duration_ms"] for r in runs)
    agent_timeouts = sum(r["error_kind"] == "timeout" for r in runs)

    # время: простой между ответом и следующим запросом пользователя и ожидание AskUserQuestion — не работа системы
    idle, prev_stop = 0, None
    for e in real:
        if e.get("event") in TERMINAL:
            prev_stop = e["t"]
        elif prev_stop is not None:
            if e.get("event") == "prompt":
                idle += e["t"] - prev_stop
            prev_stop = None
    user_wait = sum(e["_d"] or 0 for e in tool_ends if e.get("tool") in USER_WAIT_TOOLS)
    started, ended = (real[0]["t"], real[-1]["t"]) if real else (None, None)
    total = ended - started if real else None

    stop_failures = sum(e.get("event") == "stop_failure" for e in real)
    agents_failed = sum(not r["ok"] for r in runs)
    finished = bool(real) and real[-1].get("event") in TERMINAL
    status = "error" if (stop_failures or agents_failed) else ("ok" if finished else "incomplete")

    usage = next((e for e in reversed(events) if e.get("event") == "usage"), None)
    if usage:
        tokens = dict({k: num(usage.get(k)) for k in TOKEN_KEYS}, status="ok", source="transcript")
        llm = {"calls": num(usage.get("llm_calls")), "agent_iterations": num(usage.get("agent_iterations")),
               "latency_avg_ms": None, "latency_status": NOT_AVAILABLE, "status": "ok", "source": "transcript",
               "models": [m for m in (usage.get("models") or []) if isinstance(m, str)]}
    else:
        tokens = dict({k: None for k in TOKEN_KEYS}, status=NOT_AVAILABLE, source=None,
                      note="транскрипт сессии не прочитан (нет файла, запуск без сохранения сессии или другой формат)")
        llm = {"calls": None, "agent_iterations": None, "latency_avg_ms": None, "latency_status": NOT_AVAILABLE,
               "status": NOT_AVAILABLE, "source": None, "models": []}
    by_model = {}
    if usage:
        raw = usage.get("by_model")
        if isinstance(raw, dict):
            by_model = {safe(m): {k: num(v.get(k)) or 0 for k in TOKEN_KEYS + ("llm_calls",)} for m, v in raw.items() if isinstance(v, dict) and safe(m)}
        elif len(llm["models"]) == 1:                       # журнал без разбивки: одна модель — все токены её
            by_model = {llm["models"][0]: {k: tokens[k] or 0 for k in TOKEN_KEYS}}
        tokens["by_model"] = by_model
    rd = Path(run_dir) if run_dir else None
    return {
        "schema": SCHEMA,
        "run_id": rd.name if rd else None, "source_id": rd.parent.name if rd else None,
        "status": status, "flow_status": flow_status(rd) if rd else None,
        "started_at": iso(started) if real else None, "ended_at": iso(ended) if real else None,
        "duration_ms": total, "idle_ms": idle if real else None, "user_wait_ms": user_wait if real else None,
        "active_ms": max(0, total - idle - user_wait) if real else None,
        "sessions": len({e.get("session") for e in real if e.get("session")}),
        "prompts": sum(e.get("event") == "prompt" for e in real),
        "events": len(real), "stop_failures": stop_failures,
        "agents": {"calls": len(runs), "failed": agents_failed, "duration_avg_ms": agent_lat["avg_ms"],
                   "duration_max_ms": agent_lat["max_ms"], "by_agent": by_agent, "runs": runs},
        "tools": {"calls": len(tool_ends), "ok": len(tool_ends) - failed, "failed": failed, "unfinished": unfinished,
                  "failure_rate": rate(failed, len(tool_ends)), "retries": len(retries), "retries_per_call": rate(len(retries), len(tool_ends)),
                  "timeouts": timeouts,
                  "latency_avg_ms": lat["avg_ms"], "latency_p95_ms": lat["p95_ms"], "latency_max_ms": lat["max_ms"],
                  "by_tool": by_tool, "by_actor": by_actor},
        # операции = вызовы инструментов + вызовы агентов; Timeout Rate = операции с таймаутом / все операции
        "operations": {"total": len(tool_ends) + len(runs), "timeouts": timeouts + agent_timeouts,
                       "timeout_rate": rate(timeouts + agent_timeouts, len(tool_ends) + len(runs))},
        "has_retries": bool(retries),   # для Retry Rate за период: запуски с повторными попытками / все запуски
        # llm.calls — ответы модели; llm.agent_iterations — из них ответы с вызовом инструмента (циклы LLM → Tools → LLM);
        # LLM Latency хуки не отдают: время запроса к модели событиями не размечено
        "llm": llm,
        "tokens": tokens,
        **estimate_cost(by_model, pricing),
        # лог и трасса (схема /2): уровни записей, WARN / ERROR без текстов, этапы, гейты, spans с длительностями
        **trace,
    }

def write_summary(run_dir, events=None):
    run_dir = Path(run_dir)
    s = summarize(read_journal(run_dir) if events is None else events, run_dir)
    tmp = run_dir / (SUMMARY + ".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, run_dir / SUMMARY)
    return s


# ── отчёт за период ──────────────────────────────────────────────────────────
def collect(art):
    """Сводки всех прогонов под artifacts_dir — пересчитанные из журналов, а не взятые из metrics.json."""
    out = []
    for j in sorted(Path(art).rglob(JOURNAL)):
        events = read_journal(j.parent)
        if events:
            out.append(summarize(events, j.parent))
    return out

def aggregate(runs):
    n = len(runs)
    calls = sum(r["tools"]["calls"] for r in runs)
    mean = lambda xs: (lambda v: round(sum(v) / len(v)) if v else None)([x for x in xs if x is not None])
    flows = {}
    for r in runs:
        flows[r["flow_status"] or "unknown"] = flows.get(r["flow_status"] or "unknown", 0) + 1
    tok = [r["tokens"] for r in runs if r["tokens"]["status"] == "ok"]
    costs = [r["cost_usd"] for r in runs if r["cost_usd"] is not None]
    return {
        "runs": n, "runs_ok": sum(r["status"] == "ok" for r in runs), "runs_error": sum(r["status"] == "error" for r in runs),
        "runs_incomplete": sum(r["status"] == "incomplete" for r in runs),
        "success_rate": rate(sum(r["status"] == "ok" for r in runs), n),
        "error_rate": rate(sum(r["status"] == "error" for r in runs), n),
        "flow_status": flows,
        "tool_calls": calls, "tool_failures": sum(r["tools"]["failed"] for r in runs),
        "retries": sum(r["tools"]["retries"] for r in runs), "runs_with_retries": sum(r["has_retries"] for r in runs),
        "operations": sum(r["operations"]["total"] for r in runs), "timeouts": sum(r["operations"]["timeouts"] for r in runs),
        "tool_failure_rate": rate(sum(r["tools"]["failed"] for r in runs), calls),
        "retry_rate": rate(sum(r["has_retries"] for r in runs), n),
        "timeout_rate": rate(sum(r["operations"]["timeouts"] for r in runs), sum(r["operations"]["total"] for r in runs)),
        "agent_calls": sum(r["agents"]["calls"] for r in runs), "agent_failures": sum(r["agents"]["failed"] for r in runs),
        "duration_avg_ms": mean(r["duration_ms"] for r in runs), "active_avg_ms": mean(r["active_ms"] for r in runs),
        "agent_duration_avg_ms": mean(a["duration_ms"] for r in runs for a in r["agents"]["runs"]),
        "tool_latency_avg_ms": (lambda t, c: round(t / c) if c else None)(
            *[sum(x) for x in zip(*([(b["duration_avg_ms"] * b["calls"], b["calls"]) for r in runs for n, b in r["tools"]["by_tool"].items()
                                    if b["duration_avg_ms"] is not None and n not in USER_WAIT_TOOLS] or [(0, 0)]))]),
        "llm_calls_avg": mean(r["llm"]["calls"] for r in runs),
        "agent_iterations_avg": mean(r["llm"]["agent_iterations"] for r in runs),
        "tokens": ({k: sum(t[k] or 0 for t in tok) for k in TOKEN_KEYS} if tok else {k: None for k in TOKEN_KEYS}),
        "tokens_status": "ok" if tok and len(tok) == n else ("partial" if tok else NOT_AVAILABLE), "runs_with_tokens": len(tok),
        "cost_usd": round(sum(costs), 4) if costs else None, "runs_with_cost": len(costs),
        "cost_avg_per_run_usd": round(sum(costs) / len(costs), 4) if costs else None,
        "cost_status": NOT_AVAILABLE if not costs else ("ok" if len(costs) == n and all(r["cost_status"] == "ok" for r in runs) else "partial"),
    }

def render_report(runs, agg, art):
    pct = lambda x: "—" if x is None else f"{x:.1%}"
    sec = lambda ms: "—" if ms is None else f"{ms / 1000:.1f}"
    L = [f"Run metrics — {art}", f"Прогонов с журналом {JOURNAL}: {agg['runs']}", ""]
    if not runs:
        return "\n".join(L + ["Нет данных: журнал появляется, когда хук scripts/run-metrics.py подключён в .claude/settings.json."])
    L += ["Стабильность (формулы слайда «Метрики стабильности»):",
          f"  Success Rate       {agg['runs_ok']}/{agg['runs']} = {pct(agg['success_rate'])}   успешные запуски / все запуски",
          f"  Error Rate         {agg['runs_error']}/{agg['runs']} = {pct(agg['error_rate'])}   запуски с ошибкой / все запуски (незавершённых: {agg['runs_incomplete']})",
          f"  Retry Rate         {agg['runs_with_retries']}/{agg['runs']} = {pct(agg['retry_rate'])}   запуски с повторными попытками / все запуски (повторов всего: {agg['retries']})",
          f"  Tool Failure Rate  {agg['tool_failures']}/{agg['tool_calls']} = {pct(agg['tool_failure_rate'])}   неуспешные вызовы инструментов / все вызовы инструментов",
          f"  Timeout Rate       {agg['timeouts']}/{agg['operations']} = {pct(agg['timeout_rate'])}   операции с таймаутом / все операции (вызовы инструментов и агентов)",
          f"  Итог флоу (summary.md): " + ", ".join(f"{k} {v}" for k, v in sorted(agg["flow_status"].items())),
          "", "Производительность (средние):",
          f"  End-to-End Latency {sec(agg['duration_avg_ms'])} с (без ожидания пользователя: {sec(agg['active_avg_ms'])} с)",
          f"  Вызов агента       {sec(agg['agent_duration_avg_ms'])} с · вызовов {agg['agent_calls']}, сбоев {agg['agent_failures']}",
          f"  Tool Latency       {'—' if agg['tool_latency_avg_ms'] is None else agg['tool_latency_avg_ms']} мс",
          f"  LLM-вызовов / прогон {'—' if agg['llm_calls_avg'] is None else agg['llm_calls_avg']} · Agent Iterations / прогон "
          f"{'—' if agg['agent_iterations_avg'] is None else agg['agent_iterations_avg']} · LLM Latency: {NOT_AVAILABLE}",
          "", "Токены и стоимость:"]
    t = agg["tokens"]
    L.append(f"  tokens: {NOT_AVAILABLE}" if agg["tokens_status"] == NOT_AVAILABLE else
             f"  input {t['input_tokens']} · output {t['output_tokens']} · cache read {t['cache_read_input_tokens']} · "
             f"cache write {t['cache_creation_input_tokens']} (есть у {agg['runs_with_tokens']} из {agg['runs']} прогонов)")
    L += [f"  cost: {NOT_AVAILABLE} (нет блока pricing в профиле или токенов)" if agg["cost_usd"] is None else
          f"  cost: {agg['cost_usd']:.4f} всего · {agg['cost_avg_per_run_usd']:.4f} на прогон (оценка по pricing профиля; "
          f"есть у {agg['runs_with_cost']} из {agg['runs']} прогонов, статус {agg['cost_status']})", "",
          "source-id/run_id | status | flow | E2E, с | агенты (сбои) | tools (fail / retry / timeout)"]
    for r in runs:
        tl = r["tools"]
        L.append(f"{r['source_id']}/{r['run_id']} | {r['status']} | {r['flow_status'] or '-'} | {sec(r['duration_ms'])} | "
                 f"{r['agents']['calls']} ({r['agents']['failed']}) | {tl['calls']} ({tl['failed']} / {tl['retries']} / {tl['timeouts']})")
    return "\n".join(L)


def main(argv):
    if argv[:1] == ["--summarize"] and len(argv) == 2:
        run = Path(argv[1])
        if not (run / JOURNAL).is_file():
            print(f"run-metrics: в {run} нет {JOURNAL}", file=sys.stderr)
            return 1
        s = write_summary(run)
        print(f"run-metrics: {run / SUMMARY} — status {s['status']}, агентов {s['agents']['calls']}, вызовов инструментов {s['tools']['calls']}")
        return 0
    if argv[:1] == ["--report"]:
        rest = [a for a in argv[1:] if a != "--json"]
        art = Path(rest[0]) if rest else artifacts_dir(project_dir())
        runs = collect(art)
        agg = aggregate(runs)
        print(json.dumps({"aggregate": agg, "runs": runs}, ensure_ascii=False, indent=2) if "--json" in argv
              else render_report(runs, agg, art))
        return 0
    if argv[:1] == ["--trace"] and len(argv) >= 2:
        run, rest, opt = Path(argv[1]), argv[2:], {"--format": "text", "--out": None}
        while len(rest) >= 2 and rest[0] in opt:
            opt[rest[0]], rest = rest[1], rest[2:]
        if rest or opt["--format"] not in ("text", "log", "otlp-json"):
            print("run-metrics: --trace <каталог прогона> [--format text|log|otlp-json] [--out <файл>]", file=sys.stderr)
            return 1
        events = read_journal(run)
        if not events:
            print(f"run-metrics: в {run} нет {JOURNAL}", file=sys.stderr)
            return 1
        events = traced(events, run)
        summary = summarize(events, run)
        spans = build_spans(events)
        if opt["--format"] == "otlp-json":
            dest = Path(opt["--out"]) if opt["--out"] else run / OTLP_FILE
            dest.write_text(json.dumps(otlp(summary, spans), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
            print(f"run-metrics: {dest} — OTLP/JSON, trace {summary['trace_id']}, spans {len(spans)}")
        else:
            print(render_log(events) if opt["--format"] == "log" else render_trace(summary, spans))
        return 0
    if argv:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 1
    try:                                                        # режим хука: никогда не мешаем работе
        event = json.loads(sys.stdin.read())
        if isinstance(event, dict):
            handle(event, project_dir())
    except BaseException:
        pass
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
