#!/usr/bin/env python3
"""Наблюдаемость рабочего прогона QA-флоу: журнал событий `metrics.jsonl` и сводка `metrics.json`.

Три режима:
  1. Хук Claude Code (`hooks` в `.claude/settings.json`; событие приходит JSON-ом на stdin): дописывает
     событие в журнал прогона. Ничего не блокирует и ничего не печатает: при любой собственной ошибке
     код выхода 0. Действует и на субагентов (в их событиях есть `agent_type`).
  2. `run-metrics.py --summarize <каталог прогона>` — пересобрать `metrics.json` из `metrics.jsonl`.
  3. `run-metrics.py --report [<artifacts_dir>] [--json]` — метрики стабильности и производительности
     по всем прогонам: Success / Error / Retry / Tool Failure / Timeout Rate и средние длительности.
     Формулы — слайд «Метрики стабильности»: Success = успешные запуски / все; Error = запуски с ошибкой / все;
     Retry = запуски с повторными попытками / все; Tool Failure = неуспешные вызовы инструментов / все вызовы;
     Timeout = операции с таймаутом / все операции (операция — вызов инструмента или агента).

Что попадает в журнал: время, имя события, имя инструмента и агента, длительность, успех / ошибка,
вид ошибки (timeout / interrupt / error), статус и гейт из HANDOFF, счётчики токенов. Тексты промптов,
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
import json, os, re, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "qa-agent-run-metrics/1"
NOT_AVAILABLE = "not_available"
JOURNAL, SUMMARY = "metrics.jsonl", "metrics.json"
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

def record(event, t):
    """→ запись журнала (только имена, времена, статусы, счётчики) или None, если событие не учитывается."""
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
                rec["error_kind"] = ("interrupt" if event.get("is_interrupt") is True
                                     else "timeout" if TIMEOUT.search(err or "") else "error")
            if tool in AGENT_TOOLS and isinstance(resp, dict):
                text = as_text(resp)
                for key, rx in (("handoff_status", HANDOFF_STATUS), ("gate", HANDOFF_GATE), ("mode", HANDOFF_MODE)):
                    m = rx.search(text)
                    rec[key] = m.group(1) if m else None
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
    with open(run_dir / JOURNAL, "a", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=True, separators=(",", ":")) + "\n" for r in records))

def handle(event, root):
    sid = safe(event.get("session_id")) or "no-session"
    t, rec = now_ms(), None
    rec = record(event, t)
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
            state["run_dir"], state["buffer"] = None, []
        target = bind_target(event, root)
        if target is not None and str(target) != state.get("run_dir"):
            if state.get("run_dir") and Path(state["run_dir"]).is_dir():
                finalize(Path(state["run_dir"]), state, t, snapshot=False)
            state["run_dir"] = str(target)
        state["buffer"] = (state["buffer"] + [rec])[-MAX_BUFFER:]
        run = Path(state["run_dir"]) if state.get("run_dir") else None
        if run is not None and run.is_dir():                    # каталог создаёт агент первой записью, не хук
            append(run, state["buffer"])
            state["buffer"] = []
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
            snap = dict({"ts": iso(t), "t": t, "event": "usage", "source": "transcript"}, **usage)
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
    events = sorted((e for e in events if isinstance(e, dict) and num(e.get("t")) is not None), key=lambda e: e["t"])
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
