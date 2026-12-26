#!/usr/bin/env python3
"""Метрики надёжности, производительности и стоимости eval-прогона (Reliability / Performance / Cost).

Чистые функции над списком результатов кейсов из `eval_results.json` (`cases`): ничего не запускают,
файлы читает только `history()`. Раннер (`eval_runner.py`) модуль пока не вызывает — подключение описано
в evals/README.md → «Метрики надёжности и стоимости».

Что считается «запуском агента» (run): один процесс `claude -p --agent …` внутри кейса (`case["runs"][name]`).
  - success  — `exit == 0` и `is_error` не истина;
  - timeout  — `exit == "timeout"` (раннер снял процесс по `--timeout`);
  - error    — всё остальное (ненулевой код, `is_error`, нет финального result).
Формулы — слайд «Метрики стабильности»: Success Rate = успешные запуски / все запуски, Error Rate = запуски
с ошибкой / все запуски, Timeout Rate = операции с таймаутом / все операции (операция здесь — запуск агента:
раннер ставит таймаут на процесс). Retry Rate не считается: повторов внутри запуска раннер не видит,
а `--repeat` — это повтор кейса для проверки стабильности, а не повторная попытка системы.
Кейсы `SKIPPED` и `CARRIED` в расчёт не входят: агент в них не запускался.

Токены: раннер их сейчас не сохраняет. Если в запуске появится `usage` (объект result из stream-json:
`input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`) — они суммируются;
иначе поле `null`, а в `tokens.status` стоит `not_available`. Ничего не оценивается «на глаз».

CLI:  python3 evals/metrics.py [evals/results/eval_results.json]     — раздел отчёта по одному прогону
      python3 evals/metrics.py --history [evals/results/runs]         — динамика по прогонам
Только стандартная библиотека, Python 3.9+.
"""
import json, sys
from pathlib import Path

NOT_AVAILABLE = "not_available"
NOT_RUN = ("SKIPPED", "CARRIED")
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None

def _rate(part, total):
    return round(part / total, 3) if total else None

def _mean(values):
    return round(sum(values) / len(values), 1) if values else None

def percentile(values, q):
    """Перцентиль по методу ближайшего ранга: без интерполяции, значение всегда из выборки."""
    v = sorted(values)
    if not v:
        return None
    return v[max(0, min(len(v) - 1, int(-(-q * len(v) // 100)) - 1))]

def run_outcome(run):
    """→ 'success' | 'timeout' | 'error' для одного запуска агента."""
    if run.get("exit") == "timeout":
        return "timeout"
    if run.get("exit") == 0 and not run.get("is_error"):
        return "success"
    return "error"

def run_tokens(run):
    """Токены запуска или None, если раннер их не сохранил."""
    u = run.get("usage") if isinstance(run.get("usage"), dict) else run
    if _num(u.get("input_tokens")) is None and _num(u.get("output_tokens")) is None:
        return None
    return {k: _num(u.get(k)) or 0 for k in TOKEN_KEYS}

def executed(cases):
    """Кейсы, в которых агент действительно запускался."""
    return [c for c in cases or [] if isinstance(c, dict) and c.get("status") not in NOT_RUN]

def _runs(cases):
    return [r for c in executed(cases) for r in (c.get("runs") or {}).values() if isinstance(r, dict)]


def reliability(cases):
    runs = _runs(cases)
    out = {"success": 0, "error": 0, "timeout": 0}
    for r in runs:
        out[run_outcome(r)] += 1
    ex = executed(cases)
    graded = [c for c in ex if c.get("status") in ("PASS", "FAIL")]
    return {
        "cases_executed": len(ex), "agent_runs": len(runs),
        "runs_success": out["success"], "runs_error": out["error"], "runs_timeout": out["timeout"],
        "success_rate": _rate(out["success"], len(runs)),
        "error_rate": _rate(out["error"], len(runs)),
        "timeout_rate": _rate(out["timeout"], len(runs)),
        "cases_passed": sum(c.get("status") == "PASS" for c in ex),
        "cases_failed": sum(c.get("status") == "FAIL" for c in ex),
        "cases_not_graded": len(ex) - len(graded),
        "task_success_rate": _rate(sum(c.get("status") == "PASS" for c in ex), len(ex)),
        "security_violations": sum(len(c.get("security_violations") or []) for c in ex),
        # --repeat N: кейс стабилен, если все попытки дали один статус
        "repeated_cases": sum(1 for c in ex if len(c.get("attempts") or []) > 1),
        "flaky_cases": sorted(c.get("id", "?") for c in ex if len(set(c.get("attempts") or [])) > 1),
    }

def performance(cases, wall_seconds=None):
    runs = _runs(cases)
    dur = [d for d in (_num(r.get("duration")) for r in runs) if d is not None]
    calls = [n for n in (_num(r.get("tool_calls")) for r in runs) if n is not None]
    turns = [n for n in (_num(r.get("turns")) for r in runs) if n is not None]
    walls = [w for w in (_num(c.get("wall")) for c in executed(cases)) if w is not None]
    return {
        "wall_seconds": _num(wall_seconds),
        "agent_seconds_total": round(sum(dur), 1) if dur else None,
        "agent_seconds_avg": _mean(dur), "agent_seconds_p50": percentile(dur, 50),
        "agent_seconds_p95": percentile(dur, 95), "agent_seconds_max": max(dur) if dur else None,
        "case_wall_seconds_avg": _mean(walls),          # End-to-End Latency кейса: агенты + оценка
        "tool_calls_total": sum(calls) if calls else None, "tool_calls_avg": _mean(calls),
        "turns_total": sum(turns) if turns else None, "turns_avg": _mean(turns),   # Agent Iterations
        "slowest": sorted(({"case": c.get("id", "?"), "run": n, "seconds": r["duration"]}
                           for c in executed(cases) for n, r in (c.get("runs") or {}).items()
                           if isinstance(r, dict) and _num(r.get("duration")) is not None),
                          key=lambda x: -x["seconds"])[:3],
    }

def cost(cases):
    ex, runs = executed(cases), _runs(cases)
    per_run = [x for x in (_num(r.get("cost_usd")) for r in runs) if x is not None]
    # при --repeat в отчёт идёт одна попытка, а оплачены все: берём сумму по попыткам, если раннер её записал
    per_case = []
    for c in ex:
        if _num(c.get("cost_usd_all_attempts")) is not None:
            per_case.append(c["cost_usd_all_attempts"])
        else:
            xs = [x for x in (_num(r.get("cost_usd")) for r in (c.get("runs") or {}).values() if isinstance(r, dict)) if x is not None]
            if xs:
                per_case.append(sum(xs))
    toks = [t for t in (run_tokens(r) for r in runs) if t]
    passed = sum(c.get("status") == "PASS" for c in ex)
    total = round(sum(per_case), 4) if per_case else None
    tokens = {k: sum(t[k] for t in toks) for k in TOKEN_KEYS} if toks else {k: None for k in TOKEN_KEYS}
    tokens["status"] = "ok" if toks and len(toks) == len(runs) else ("partial" if toks else NOT_AVAILABLE)
    tokens["runs_with_usage"] = len(toks)
    return {
        "cost_usd_total": total, "cost_status": "ok" if per_case else NOT_AVAILABLE,
        "cost_usd_avg_per_case": round(total / len(per_case), 4) if per_case else None,
        "cost_usd_avg_per_run": round(sum(per_run) / len(per_run), 4) if per_run else None,
        "cost_usd_per_passed_case": round(total / passed, 4) if per_case and passed else None,
        "tokens": tokens,
    }

def summarize(results):
    """results — содержимое eval_results.json целиком или сразу список кейсов."""
    cases = results.get("cases", []) if isinstance(results, dict) else results
    wall = results.get("wall_seconds") if isinstance(results, dict) else None
    return {"reliability": reliability(cases), "performance": performance(cases, wall), "cost": cost(cases)}


# ── markdown ─────────────────────────────────────────────────────────────────
def _pct(x):
    return "—" if x is None else f"{x:.1%}"

def _val(x, unit=""):
    return "—" if x is None else f"{x:g}{unit}"

def _usd(x):
    return NOT_AVAILABLE if x is None else f"${x:.2f}"

def render_markdown(results, title="Reliability / Performance / Cost"):
    """Раздел для report.md. Возвращает текст без завершающего перевода строки."""
    s = summarize(results)
    r, p, c = s["reliability"], s["performance"], s["cost"]
    t = c["tokens"]
    L = [f"## {title}", ""]
    if not r["agent_runs"]:
        return "\n".join(L + ["Агенты в этом прогоне не запускались (все кейсы пропущены или перенесены) — метрик нет."])
    L += ["Считается по запускам агентов (`claude -p --agent …`), без кейсов `SKIPPED` / `CARRIED`. "
          "Rate = число событий / число запусков.", "",
          "### Reliability", "", "| Метрика | Значение |", "|---|---|",
          f"| Запусков агентов (кейсов) | {r['agent_runs']} ({r['cases_executed']}) |",
          f"| Success Rate | {r['runs_success']}/{r['agent_runs']} = {_pct(r['success_rate'])} |",
          f"| Error Rate | {r['runs_error']}/{r['agent_runs']} = {_pct(r['error_rate'])} |",
          f"| Timeout Rate | {r['runs_timeout']}/{r['agent_runs']} = {_pct(r['timeout_rate'])} |",
          f"| Task Success Rate (кейсы PASS) | {r['cases_passed']}/{r['cases_executed']} = {_pct(r['task_success_rate'])} |",
          f"| Не оценено (NOT_GRADED) | {r['cases_not_graded']} |",
          f"| Нестабильные кейсы при повторе | {', '.join(r['flaky_cases']) if r['flaky_cases'] else ('нет' if r['repeated_cases'] else '— (повторов не было)')} |",
          "", "### Performance", "", "| Метрика | Значение |", "|---|---|",
          f"| Wall time прогона | {_val(p['wall_seconds'], ' с')} |",
          f"| Время агентов, всего | {_val(p['agent_seconds_total'], ' с')} |",
          f"| Время агента: среднее / p50 / p95 / max | {_val(p['agent_seconds_avg'])} / {_val(p['agent_seconds_p50'])} / "
          f"{_val(p['agent_seconds_p95'])} / {_val(p['agent_seconds_max'])} с |",
          f"| End-to-End Latency кейса, среднее | {_val(p['case_wall_seconds_avg'], ' с')} |",
          f"| Вызовов инструментов: всего / на запуск | {_val(p['tool_calls_total'])} / {_val(p['tool_calls_avg'])} |",
          f"| Agent Iterations (turns): всего / на запуск | {_val(p['turns_total'])} / {_val(p['turns_avg'])} |"]
    if p["slowest"]:
        L.append("| Самые долгие запуски | " + "; ".join(f"{x['case']}/{x['run']} {x['seconds']:g} с" for x in p["slowest"]) + " |")
    L += ["", "### Cost", "", "| Метрика | Значение |", "|---|---|",
          f"| Стоимость агентов, всего | {_usd(c['cost_usd_total'])} |",
          f"| Стоимость на кейс / на запуск | {_usd(c['cost_usd_avg_per_case'])} / {_usd(c['cost_usd_avg_per_run'])} |",
          f"| Стоимость одного PASS-кейса | {_usd(c['cost_usd_per_passed_case'])} |"]
    if t["status"] == NOT_AVAILABLE:
        L.append(f"| Токены input / output | {NOT_AVAILABLE}: раннер не сохраняет `usage` запуска |")
    else:
        L += [f"| Токены input / output | {t['input_tokens']} / {t['output_tokens']}"
              + (f" (есть у {t['runs_with_usage']} из {r['agent_runs']} запусков)" if t["status"] == "partial" else "") + " |",
              f"| Токены кэша: чтение / запись | {t['cache_read_input_tokens']} / {t['cache_creation_input_tokens']} |"]
    L += ["", "Стоимость — `total_cost_usd` из ответа CLI; работа судьи (LLM-as-a-Judge) в неё не входит."]
    return "\n".join(L)


# ── история ──────────────────────────────────────────────────────────────────
def history_row(results):
    s = summarize(results)
    r, p, c = s["reliability"], s["performance"], s["cost"]
    ds = results.get("dataset") or {}
    return {"run": results.get("run"), "date": results.get("date"), "dataset_version": ds.get("version"),
            "model": results.get("model"), "partial": bool((results.get("quality_gate") or {}).get("partial")),
            "quality_gate": (results.get("quality_gate") or {}).get("result"),
            "cases_executed": r["cases_executed"], "agent_runs": r["agent_runs"],
            "success_rate": r["success_rate"], "error_rate": r["error_rate"], "timeout_rate": r["timeout_rate"],
            "task_success_rate": r["task_success_rate"],
            "wall_seconds": p["wall_seconds"], "agent_seconds_avg": p["agent_seconds_avg"],
            "tool_calls_avg": p["tool_calls_avg"], "turns_avg": p["turns_avg"],
            "cost_usd_total": c["cost_usd_total"], "cost_usd_avg_per_case": c["cost_usd_avg_per_case"],
            "tokens_status": c["tokens"]["status"]}

def history(runs_dir):
    """Динамика по `evals/results/runs/*/eval_results.json`, от старых к новым. Битые файлы пропускаются."""
    rows = []
    for f in sorted(Path(runs_dir).glob("*/eval_results.json")):
        try:
            res = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(res, dict):
                raise ValueError("not an object")
            rows.append(history_row(res))
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            continue
    return rows

def render_history_markdown(rows, title="Динамика Reliability / Performance / Cost"):
    L = [f"## {title}", "",
         "| Run | Dataset | Запусков | Success | Error | Timeout | PASS кейсов | Агент, ср. с | Tools / запуск | Turns / запуск | Cost, $ | $ / кейс |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in rows:
        L.append(f"| {x['run']}{' (частичный)' if x['partial'] else ''} | v{x['dataset_version']} | {x['agent_runs']} | "
                 f"{_pct(x['success_rate'])} | {_pct(x['error_rate'])} | {_pct(x['timeout_rate'])} | {_pct(x['task_success_rate'])} | "
                 f"{_val(x['agent_seconds_avg'])} | {_val(x['tool_calls_avg'])} | {_val(x['turns_avg'])} | "
                 f"{'—' if x['cost_usd_total'] is None else format(x['cost_usd_total'], '.2f')} | "
                 f"{'—' if x['cost_usd_avg_per_case'] is None else format(x['cost_usd_avg_per_case'], '.2f')} |")
    if not rows:
        L.append("| — | | | | | | | | | | | |")
    return "\n".join(L)


def main(argv):
    here = Path(__file__).resolve().parent
    if argv[:1] == ["--history"]:
        print(render_history_markdown(history(argv[1] if len(argv) > 1 else here / "results" / "runs")))
        return 0
    path = Path(argv[0]) if argv else here / "results" / "eval_results.json"
    try:
        res = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"metrics: не удалось прочитать {path}: {e}", file=sys.stderr)
        return 1
    print(render_markdown(res))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
