#!/usr/bin/env python3
"""Лимиты и бюджеты прогона: разбор блока `limits` профиля и проверка результатов evals.

Чистые функции, модель не вызывается. Один источник правды для трёх потребителей:
  - `scripts/validate-structure.sh` — `validate_limits()` (известные ключи, числа > 0, допустимые on_exceed);
  - раннер evals — `check_case()` / `budget_summary()` / `budget_markdown()` по `eval_results.json`;
  - хук жёсткой остановки (подключается при сведении веток) — `check_metrics()` по `metrics.json` прогона.

Единица проверки в evals — один запуск агента кейса (`case["runs"][name]`): для него раннер знает
время, стоимость, число вызовов инструментов и turns. Токены проверяются, если они есть в записи.

CLI (платных вызовов нет):
  python3 evals/budget.py [eval_results.json] [--env test] [--profile qa-profile.yaml] [--strict]
"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTIONS = ("stop", "fallback", "escalate")
ENVIRONMENTS = ("dev", "test", "production")
EVAL_ENVIRONMENT = "test"

# лимит → кто проверяет: agent — оркестратор / исполнитель сам; external — раннер evals или хук метрик;
# declared — пока только объявлен (данных нет ни у агента, ни у раннера)
KNOWN_LIMITS = {
    "max_input_tokens": "declared",
    "max_output_tokens": "declared",
    "max_total_tokens": "declared",
    "max_llm_calls": "external",
    "max_agent_iterations": "agent",
    "max_cost_usd": "external",
    "max_execution_seconds": "external",
    "max_agent_calls": "agent",
    "max_tool_calls": "external",
    "max_source_chars": "agent",
    "max_requirements": "agent",
    "max_tasks": "agent",
    "max_cases": "agent",
    "max_external_retries": "agent",
}
# упрощённый режим определён только для этих лимитов (qa-orchestrator.md → «Лимиты и бюджеты»)
FALLBACK_OK = {"max_requirements", "max_cases", "max_cost_usd", "max_execution_seconds",
               "max_input_tokens", "max_output_tokens", "max_total_tokens", "max_llm_calls", "max_tool_calls"}
# поля записи запуска в eval_results.json → имя метрики (= имя лимита без `max_`)
RUN_FIELDS = {"duration": "execution_seconds", "cost_usd": "cost_usd", "tool_calls": "tool_calls", "turns": "llm_calls",
              "input_tokens": "input_tokens", "output_tokens": "output_tokens", "total_tokens": "total_tokens"}


def metric_name(limit):
    return limit[len("max_"):]


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _entry(name, raw, where, errors, base=None):
    """Одна запись лимита: число или {value, on_exceed}. Возвращает {value, on_exceed} или None."""
    if name not in KNOWN_LIMITS:
        errors.append(f"{where}.{name}: unknown limit (known: {', '.join(KNOWN_LIMITS)})")
        return None
    if _is_number(raw):
        raw = {"value": raw}
    if not isinstance(raw, dict):
        errors.append(f"{where}.{name}: must be a number or {{value, on_exceed}}")
        return None
    extra = set(raw) - {"value", "on_exceed"}
    if extra:
        errors.append(f"{where}.{name}: unknown keys {sorted(extra)}")
    value = raw.get("value", (base or {}).get("value"))
    action = raw.get("on_exceed", (base or {}).get("on_exceed"))
    if not _is_number(value) or value <= 0:
        errors.append(f"{where}.{name}: value must be a number > 0, got {value!r}")
        return None
    if action not in ACTIONS:
        errors.append(f"{where}.{name}: on_exceed must be {' | '.join(ACTIONS)}, got {action!r}")
        return None
    if action == "fallback" and name not in FALLBACK_OK:
        errors.append(f"{where}.{name}: on_exceed 'fallback' is not defined for this limit (use stop | escalate)")
        return None
    return {"value": value, "on_exceed": action}


def _parse(block):
    """(errors, {env: {limit: {value, on_exceed}}}, active_env). Блока нет → лимитов нет, ошибок нет."""
    errors, resolved = [], {}
    if block is None:
        return errors, resolved, None
    if not isinstance(block, dict):
        return ["limits: must be a mapping"], resolved, None
    extra = set(block) - {"environment", "defaults", "environments"}
    if extra:
        errors.append(f"limits: unknown keys {sorted(extra)}")
    active = block.get("environment", "production")
    if active not in ENVIRONMENTS:
        errors.append(f"limits.environment: must be {' | '.join(ENVIRONMENTS)}, got {active!r}")
    defaults_raw = block.get("defaults") or {}
    if not isinstance(defaults_raw, dict):
        errors.append("limits.defaults: must be a mapping"); defaults_raw = {}
    defaults = {}
    for name, raw in defaults_raw.items():
        e = _entry(name, raw, "limits.defaults", errors)
        if e:
            defaults[name] = e
    envs_raw = block.get("environments") or {}
    if not isinstance(envs_raw, dict):
        errors.append("limits.environments: must be a mapping"); envs_raw = {}
    for env in envs_raw:
        if env not in ENVIRONMENTS:
            errors.append(f"limits.environments.{env}: unknown environment (known: {', '.join(ENVIRONMENTS)})")
    for env in ENVIRONMENTS:
        over = envs_raw.get(env) or {}
        if not isinstance(over, dict):
            errors.append(f"limits.environments.{env}: must be a mapping"); over = {}
        merged = {k: dict(v) for k, v in defaults.items()}
        for name, raw in over.items():
            e = _entry(name, raw, f"limits.environments.{env}", errors, base=defaults.get(name))
            if e:
                merged[name] = e
        resolved[env] = merged
    return errors, resolved, active


def validate_limits(block):
    """Ошибки блока `limits` профиля (пустой список — блок корректен или его нет)."""
    return _parse(block)[0]


def resolve_limits(profile, env=None):
    """Действующие лимиты среды: defaults + environments[env]. `profile` — профиль целиком или сам блок limits.

    env=None → `limits.environment` профиля. Некорректные записи пропускаются (их покажет validate_limits).
    """
    block = profile.get("limits") if isinstance(profile, dict) and "limits" in profile else profile
    if isinstance(block, dict) and not ({"environment", "defaults", "environments"} & set(block)):
        block = None                      # профиль без блока limits
    _, resolved, active = _parse(block)
    env = env or active or "production"
    if env not in ENVIRONMENTS:
        raise ValueError(f"unknown environment {env!r}, expected {' | '.join(ENVIRONMENTS)}")
    return resolved.get(env, {})


def _scalar(text):
    t = text.strip().strip("\"'")
    if t in ("null", "~", ""):
        return None
    for cast in (int, float):
        try:
            return cast(t)
        except ValueError:
            pass
    return t


def _value(text):
    """Значение строки блока limits: число / слово / `{}` / `{ value: N, on_exceed: X }`."""
    t = text.strip()
    if t.startswith("{") and t.endswith("}"):
        out = {}
        for part in t[1:-1].split(","):
            if part.strip():
                k, _, v = part.partition(":")
                out[k.strip()] = _scalar(v)
        return out
    return _scalar(t)


def parse_limits_text(text):
    """Блок `limits:` из текста профиля без PyYAML → dict или None, если блока нет.

    Понимает ровно тот формат, которым блок записан в qa-profile.example.yaml: вложенность отступами,
    значения — число, слово или однострочный `{ … }`, комментарии через `#`. Не YAML-парсер: всё остальное
    в профиле он не читает. Нужен, чтобы проверка бюджета в evals не зависела от установленной библиотеки.
    """
    lines, inside = [], False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not line.startswith((" ", "\t")):
            if inside:
                break
            inside = line.split(":", 1)[0] == "limits"
            if inside and line.split(":", 1)[1].strip():
                return _value(line.split(":", 1)[1])
            continue
        if inside:
            lines.append(line)
    if not inside and not lines:
        return None
    root = {}
    stack = [(-1, root)]
    for line in lines:
        indent = len(line) - len(line.lstrip())
        key, _, rest = line.strip().partition(":")
        while stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        if rest.strip():
            parent[key.strip()] = _value(rest)
        else:
            parent[key.strip()] = {}
            stack.append((indent, parent[key.strip()]))
    return root


def load_profile(path=None):
    """Профиль команды: явный путь → qa-profile.yaml → qa-profile.example.yaml.

    С PyYAML — профиль целиком; без него — только блок `limits` (parse_limits_text): этого достаточно
    для проверки бюджета, остальные поля профиля этому модулю не нужны.
    """
    candidates = [Path(path)] if path else [ROOT / "qa-profile.yaml", ROOT / "qa-profile.example.yaml"]
    for p in candidates:
        if p.is_file():
            text = p.read_text(encoding="utf-8")
            try:
                import yaml
            except ImportError:
                block = parse_limits_text(text)
                return {} if block is None else {"limits": block}
            return yaml.safe_load(text) or {}
    raise FileNotFoundError(f"profile not found: {', '.join(str(p) for p in candidates)}")


def limits_block(profile=None):
    """Блок `limits` профиля; в профиле команды его нет → блок из qa-profile.example.yaml.

    Отсутствие блока не значит «лимитов нет»: действуют значения по умолчанию, как и для остальных полей профиля.
    """
    profile = load_profile() if profile is None else profile
    block = profile.get("limits")
    if block is None:
        block = load_profile(ROOT / "qa-profile.example.yaml").get("limits")
    return block


def eval_limits(profile=None):
    """Лимиты среды `test` — ими проверяются evals."""
    return resolve_limits(limits_block(profile), EVAL_ENVIRONMENT)


def check_metrics(metrics, limits):
    """Превышения по словарю метрик {execution_seconds, cost_usd, tool_calls, llm_calls, agent_calls, …}.

    Метрика отсутствует или None → лимит не проверяется (а не «уложился»). Превышение — строго больше лимита.
    Возвращает список {limit, metric, actual, value, on_exceed} в порядке KNOWN_LIMITS.
    """
    out = []
    for name in KNOWN_LIMITS:
        lim, actual = limits.get(name), metrics.get(metric_name(name))
        if lim is None or not _is_number(actual):
            continue
        if actual > lim["value"]:
            out.append({"limit": name, "metric": metric_name(name), "actual": actual,
                        "value": lim["value"], "on_exceed": lim["on_exceed"]})
    return out


def metrics_from_run_summary(summary, include_llm_calls=False):
    """Сводка хука метрик (`metrics.json`, схема qa-agent-run-metrics/1) → плоский словарь для check_metrics().

    Соответствие (сверено с scripts/run-metrics.py → summarize()):
      agent_calls        ← agents.calls (фоновые запуски хук не считает);
      agent_iterations   ← повторы в agents.runs: вызовы одной пары (agent, stage) сверх первого;
      tool_calls         ← tools.calls + agents.calls — как `tool_calls` раннера evals (все исполнители, включая Agent);
      execution_seconds  ← active_ms / 1000 (без простоя между запросами и ожидания ответа пользователя);
      input_tokens       ← tokens.input_tokens + cache_read_input_tokens + cache_creation_input_tokens;
      output_tokens      ← tokens.output_tokens; total_tokens — их сумма.
    Не переносится:
      cost_usd — в сводке всегда null (`cost_status: not_available`);
      llm_calls — llm.calls считает ответы модели главной сессии И субагентов, а `max_llm_calls` подобран по
        `turns` раннера (только главная сессия): числа несравнимы. include_llm_calls=True — после пересмотра лимита;
      external_retries — tools.retries считается на весь прогон, лимит — на один вызов исполнителя;
      source_chars, requirements, tasks, cases — в сводке нет (считаются по артефактам).
    Поле отсутствует или null → ключа нет → лимит не проверяется.
    """
    s = summary if isinstance(summary, dict) else {}
    agents, tools, tokens, llm = (s.get(k) if isinstance(s.get(k), dict) else {} for k in ("agents", "tools", "tokens", "llm"))
    m = {}
    if _is_number(agents.get("calls")):
        m["agent_calls"] = agents["calls"]
    runs = agents.get("runs")
    if isinstance(runs, list):
        seen = {}
        for r in runs:
            if isinstance(r, dict):
                key = (r.get("agent"), r.get("stage"))
                seen[key] = seen.get(key, 0) + 1
        m["agent_iterations"] = sum(n - 1 for n in seen.values())
    if _is_number(tools.get("calls")):
        m["tool_calls"] = tools["calls"] + m.get("agent_calls", 0)
    if _is_number(s.get("active_ms")):
        m["execution_seconds"] = round(s["active_ms"] / 1000, 1)
    inp = [tokens.get(k) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
    if _is_number(inp[0]):
        m["input_tokens"] = sum(v for v in inp if _is_number(v))
    if _is_number(tokens.get("output_tokens")):
        m["output_tokens"] = tokens["output_tokens"]
    if "input_tokens" in m and "output_tokens" in m:
        m["total_tokens"] = m["input_tokens"] + m["output_tokens"]
    if include_llm_calls and _is_number(llm.get("calls")):
        m["llm_calls"] = llm["calls"]
    return m


def run_metrics(run):
    """Метрики одного запуска агента из eval_results.json (`case["runs"][name]`)."""
    usage = run.get("usage") if isinstance(run.get("usage"), dict) else {}
    m = {}
    for field, metric in RUN_FIELDS.items():
        v = run.get(field, usage.get(field))
        if _is_number(v):
            m[metric] = v
    if "total_tokens" not in m and "input_tokens" in m and "output_tokens" in m:
        m["total_tokens"] = m["input_tokens"] + m["output_tokens"]
    return m


def check_case(case, limits):
    """Превышения по всем запускам кейса; к каждому добавлено имя запуска `run`."""
    out = []
    for name, run in (case.get("runs") or {}).items():
        for e in check_metrics(run_metrics(run or {}), limits):
            out.append({"run": name, **e})
    return out


def budget_summary(results, limits, env=EVAL_ENVIRONMENT):
    """Сводка по прогону evals. Кейсы без запусков (перенесённые, пропущенные) не считаются проверенными."""
    cases, checked = [], 0
    for c in results.get("cases", []):
        if not c.get("runs"):
            continue
        checked += 1
        ex = check_case(c, limits)
        if ex:
            cases.append({"id": c.get("id"), "exceeded": ex})
    n = len(cases)
    return {"checked": checked, "exceeded": n, "within": checked - n,
            "share": round(n / checked, 4) if checked else 0.0, "cases": cases, "environment": env,
            "limits": {k: v["value"] for k, v in limits.items() if KNOWN_LIMITS[k] != "agent"}}


def _num(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def budget_markdown(summary):
    """Строки раздела отчёта «Бюджет»."""
    s = summary
    pct = f"{s['share']:.0%}"
    lines = ["## Бюджет", "",
             f"Запусков с превышением бюджета: {s['exceeded']} из {s['checked']} ({pct}) · уложились: {s['within']}",
             f"Лимиты среды `{s['environment']}` на один запуск агента: " + ", ".join(f"`{k}` {_num(v)}" for k, v in s["limits"].items())]
    if s["cases"]:
        lines += ["", "| Case | Run | Лимит | Факт | Порог | on_exceed |", "|---|---|---|---|---|---|"]
        for c in s["cases"]:
            for e in c["exceeded"]:
                lines.append(f"| {c['id']} | {e['run']} | `{e['limit']}` | {_num(e['actual'])} | {_num(e['value'])} | {e['on_exceed']} |")
    return lines


def gate_reason(summary, max_exceeded_share=0.0):
    """Причина для Quality Gate набора или None: доля кейсов с превышением бюджета выше допустимой."""
    if summary["checked"] and summary["share"] > max_exceeded_share:
        return (f"запусков с превышением бюджета {summary['exceeded']}/{summary['checked']} = {summary['share']:.0%} "
                f"> {max_exceeded_share:.0%}")
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Проверка бюджета по сохранённым результатам evals (модель не вызывается)")
    ap.add_argument("results", nargs="?", default=str(ROOT / "evals/results/eval_results.json"))
    ap.add_argument("--env", default=EVAL_ENVIRONMENT, choices=ENVIRONMENTS)
    ap.add_argument("--profile", help="путь к профилю (по умолчанию qa-profile.yaml, затем qa-profile.example.yaml)")
    ap.add_argument("--strict", action="store_true", help="код выхода 1, если есть превышения")
    args = ap.parse_args(argv)
    block = limits_block(load_profile(args.profile))
    errors = validate_limits(block)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 2
    summary = budget_summary(json.loads(Path(args.results).read_text(encoding="utf-8")), resolve_limits(block, args.env), args.env)
    print("\n".join(budget_markdown(summary)))
    return 1 if args.strict and summary["exceeded"] else 0


if __name__ == "__main__":
    sys.exit(main())
