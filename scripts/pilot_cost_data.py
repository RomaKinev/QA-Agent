#!/usr/bin/env python3
"""Сбор фактических данных о стоимости и времени прогонов QA-Agent для модели окупаемости (docs/pilot/economics.md).

Источники — только то, что уже лежит в репозитории:
  * evals/results/runs/*/eval_results.json — стоимость (USD) и длительность каждого запуска агента;
  * evals/results/runs/*/cases/<id>/artifacts/** — сколько REQ / ISS / задач / кейсов получилось;
  * evals/dataset/inputs/<id>/input/*.md — объём источника в словах;
  * artifacts/*/run-log.md (и artifacts/*/*/run-log.md) — время этапов реальных /qa-flow по отметкам времени.

Выход: docs/pilot/cost_data.json (все наблюдения) и docs/pilot/cost_data.md (сводка).
Запуск: python3 scripts/pilot_cost_data.py [--root .] [--out docs/pilot]
Ничего не вызывает во внешних системах и не запускает агентов.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
from datetime import datetime
from pathlib import Path

# Какую операцию QA-флоу измеряет запуск: (case, имя запуска) → операция. Остальное — по агенту.
OPS = {
    "review": "Ревью требований (requirement-reviewer)",
    "flow_full": "/qa-flow до превью (ревью → задачи ‖ кейсы → гейты)",
    "flow_gate1": "/qa-flow, остановка на Gate 1",
    "flow_early": "/qa-flow, остановка до ревью (пустой / негодный источник)",
    "tasks": "Дизайн задач (task-designer, STAGE=design)",
    "cases": "Дизайн кейсов (test-designer, STAGE=design)",
    "create": "Создание в трекере (task-designer, STAGE=create, mock MCP)",
    "other": "Прочее (проверки отказа: несовпадение ревизии снимка и т.п.)",
}


def words(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").split())


def count_rows(text: str, prefix: str) -> int:
    """Число строк таблицы реестра вида `| REQ-12 | ...` (без утверждений REQ-n.k)."""
    return len(re.findall(rf"^\|\s*{prefix}-\d+\s*\|", text, flags=re.M))


def count_tasks(text: str) -> int:
    return len(re.findall(r"^#{2,4}\s*T-\d+\b", text, flags=re.M))


def count_cases(text: str) -> int:
    return len(set(re.findall(r"^\|\s*(TC-\d+)\s*\|", text, flags=re.M))) or len(
        re.findall(r"^#{2,4}\s*TC-\d+\b", text, flags=re.M))


def artifact_counts(case_dir: Path) -> dict:
    """REQ / ISS / задачи / кейсы из артефактов первой попытки кейса (если они сохранены)."""
    out = {"has_01": False, "has_02": False, "has_03": False}
    arts = case_dir / "artifacts"
    if not arts.is_dir():
        return out
    for f in sorted(arts.rglob("01_requirements_review.md")):
        t = f.read_text(encoding="utf-8")
        out.update(has_01=True, req=count_rows(t, "REQ"), iss=count_rows(t, "ISS"))
        break
    for f in sorted(arts.rglob("02_tasks.md")):
        out.update(has_02=True, tasks=count_tasks(f.read_text(encoding="utf-8")))
        break
    for f in sorted(arts.rglob("03_test_model.md")):
        out.update(has_03=True, cases=count_cases(f.read_text(encoding="utf-8")))
        break
    return out


def classify(agent: str, run_name: str, case_id: str, arts: dict) -> str:
    if case_id.startswith("CRIT-002"):
        return "other"
    if agent == "requirement-reviewer":
        return "review"
    if agent == "qa-orchestrator":
        if arts.get("has_02") and arts.get("has_03"):
            return "flow_full"
        return "flow_gate1" if arts.get("has_01") else "flow_early"
    if agent == "task-designer":
        return "create" if run_name == "create" else "tasks"
    if agent == "test-designer":
        return "cases"
    return "other"


def source_words(root: Path, case_id: str) -> int | None:
    inp = root / "evals/dataset/inputs" / case_id / "input"
    files = sorted(inp.glob("*.md")) if inp.is_dir() else []
    return sum(words(f) for f in files) or None


def collect_evals(root: Path) -> list[dict]:
    rows = []
    for res in sorted((root / "evals/results/runs").glob("*/eval_results.json")):
        d = json.loads(res.read_text(encoding="utf-8"))
        run = d.get("run") or res.parent.name
        model = d.get("model") if d.get("model") not in (None, "default") else None
        if not model:  # модель прогона = та, что записана у его запусков (если записана хоть у одного)
            seen = [m for c in d.get("cases", []) for r in (c.get("runs") or {}).values() for m in (r.get("models") or [])]
            model = max(set(seen), key=seen.count) if seen else None
        for c in d.get("cases", []):
            arts = artifact_counts(res.parent / "cases" / c["id"])
            for name, r in (c.get("runs") or {}).items():
                if r.get("cost_usd") is None or r.get("duration") is None:
                    continue
                models = r.get("models") or ([model] if model else [])
                rows.append({
                    "eval_run": run,
                    "model": models[0] if models else "не записана",
                    "case": c["id"],
                    "case_type": c.get("type"),
                    "run": name,
                    "agent": r.get("agent"),
                    "op": classify(r.get("agent", ""), name, c["id"], arts),
                    "seconds": round(float(r["duration"]), 1),
                    "cost_usd": round(float(r["cost_usd"]), 4),
                    "turns": r.get("turns"),
                    "tool_calls": r.get("tool_calls"),
                    "source_words": source_words(root, c["id"]),
                    # артефакты сохранены только для отчётной попытки; для review/flow они отвечают этому запуску
                    **{k: arts[k] for k in ("req", "iss", "tasks", "cases") if k in arts},
                })
    return rows


TIME = re.compile(r"^\|\s*(?:(\d{4}-\d{2}-\d{2})\s+)?(\d{1,2}:\d{2})\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|")


def collect_runlogs(root: Path) -> list[dict]:
    """Длительность этапов реальных /qa-flow по отметкам времени run-log.md (точность — минута)."""
    out = []
    for log in sorted(list((root / "artifacts").glob("*/run-log.md")) + list((root / "artifacts").glob("*/*/run-log.md"))):
        ev = []
        for line in log.read_text(encoding="utf-8").splitlines():
            m = TIME.match(line)
            if not m:
                continue
            day, hm, agent, stage, status = m.groups()
            t = datetime.strptime(f"{day or '2000-01-01'} {hm}", "%Y-%m-%d %H:%M")
            ev.append({"t": t, "agent": agent, "stage": stage, "status": status})
        rel = str(log.parent.relative_to(root))
        if len(ev) < 2:
            out.append({"run": rel, "timed": False, "note": "в run-log нет отметок времени"})
            continue
        first, last = ev[0]["t"], ev[-1]["t"]
        stages = []
        for a, b in zip(ev, ev[1:]):
            stages.append({"to": f"{b['agent']} {b['stage']} {b['status']}", "minutes": (b["t"] - a["t"]).seconds // 60})
        confirm = next((e["t"] for e in ev if e["stage"] == "confirm" and e["status"] == "WAIT"), None)
        out.append({
            "run": rel,
            "timed": True,
            "total_minutes": (last - first).seconds // 60,
            "to_preview_minutes": (confirm - first).seconds // 60 if confirm else None,
            "stages": stages,
        })
    return out


def stats(vals: list[float]) -> dict:
    vals = sorted(vals)
    return {"n": len(vals), "min": round(vals[0], 3), "median": round(statistics.median(vals), 3),
            "mean": round(statistics.fmean(vals), 3), "max": round(vals[-1], 3)} if vals else {"n": 0}


def summarize(rows: list[dict]) -> dict:
    """Сводка по (операция, модель): у разных моделей разная цена, смешивать их нельзя."""
    out = {}
    for op in OPS:
        for model in sorted({r["model"] for r in rows}):
            rs = [r for r in rows if r["op"] == op and r["model"] == model]
            if not rs:
                continue
            per100 = [r["cost_usd"] / r["source_words"] * 100 for r in rs if r.get("source_words")]
            out[f"{op}|{model}"] = {
                "op": op,
                "model": model,
                "label": OPS[op],
                "cost_usd": stats([r["cost_usd"] for r in rs]),
                "seconds": stats([r["seconds"] for r in rs]),
                "cost_per_100_words": stats(per100),
                "source_words": stats([r["source_words"] for r in rs if r.get("source_words")]),
            }
    return out


def ols(x: list[float], y: list[float]) -> tuple[float, float]:
    mx, my = statistics.fmean(x), statistics.fmean(y)
    b = sum((a - mx) * (c - my) for a, c in zip(x, y)) / sum((a - mx) ** 2 for a in x)
    return my - b * mx, b


def review_fit(rows: list[dict], model: str) -> dict | None:
    """Линейная зависимость стоимости и времени ревью от объёма источника: cost = a + b·words.
    Данные — только источники 69–319 слов; за пределами диапазона это экстраполяция."""
    rs = [r for r in rows if r["op"] == "review" and r["model"] == model and r.get("source_words")]
    if len({r["source_words"] for r in rs}) < 2:
        return None
    x = [r["source_words"] for r in rs]
    a, b = ols(x, [r["cost_usd"] for r in rs])
    at, bt = ols(x, [r["seconds"] for r in rs])
    return {"model": model, "n": len(rs), "words_range": [min(x), max(x)],
            "cost_usd": {"a": round(a, 4), "b_per_word": round(b, 6)},
            "seconds": {"a": round(at, 1), "b_per_word": round(bt, 4)}}


def fmt_range(s: dict, money: bool = False, digits: int = 2) -> str:
    if not s.get("n"):
        return "—"
    f = (lambda v: f"${v:.{digits}f}") if money else (lambda v: f"{v:.0f}")
    return f"{f(s['median'])} ({f(s['min'])}–{f(s['max'])})"


def render_md(rows: list[dict], summ: dict, logs: list[dict]) -> str:
    runs = sorted({r["eval_run"] for r in rows})
    L = ["# Стоимость и время прогонов — данные репозитория",
         "",
         "Сгенерировано `scripts/pilot_cost_data.py` — не править руками. Источники: "
         + ", ".join(f"`evals/results/runs/{r}/eval_results.json`" for r in runs)
         + ", `artifacts/*/run-log.md`.",
         "",
         f"Наблюдений (запусков агентов): **{len(rows)}** в {len(runs)} eval-прогонах. "
         "Каждый запуск — отдельный `claude -p` в песочнице; стоимость — `total_cost_usd` Claude Code (включает субагентов), "
         "время — wall-clock запуска агента. «не записана» — прогоны до того, как раннер стал сохранять модель "
         "(`model: default` Claude Code на тот день).",
         "",
         "## Сводка по операциям",
         "",
         "Медиана (мин–макс).",
         "",
         "| Операция | Модель | n | Стоимость, USD | Время, с | USD на 100 слов источника | Слов в источнике |",
         "|---|---|---|---|---|---|---|"]
    for s in summ.values():
        L.append(f"| {s['label']} | `{s['model']}` | {s['cost_usd']['n']} | {fmt_range(s['cost_usd'], True)} | {fmt_range(s['seconds'])} | "
                 f"{fmt_range(s['cost_per_100_words'], True, 3)} | {fmt_range(s['source_words'])} |")
    fits = [f for f in (review_fit(rows, m) for m in sorted({r["model"] for r in rows})) if f]
    if fits:
        L += ["", "## Ревью: зависимость от объёма источника", "",
              "Метод наименьших квадратов по наблюдениям ревью; диапазон данных — источники "
              f"{min(f['words_range'][0] for f in fits)}–{max(f['words_range'][1] for f in fits)} слов. "
              "Перенос на страницы большего объёма — экстраполяция (предположение, требует подтверждения пилотом).", "",
              "| Модель | n | Стоимость, USD | Время, с |", "|---|---|---|---|"]
        for f in fits:
            L.append(f"| `{f['model']}` | {f['n']} | {f['cost_usd']['a']:.3f} + {f['cost_usd']['b_per_word'] * 1000:.3f} × слов/1000 | "
                     f"{f['seconds']['a']:.0f} + {f['seconds']['b_per_word'] * 1000:.0f} × слов/1000 |")
    L += ["", "## Объём результата (по сохранённым артефактам)", "",
          "| Eval-прогон | Кейс | Операция | Слов | REQ | ISS | Задач | Кейсов | USD | с |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["op"] in ("review", "flow_full", "flow_gate1") and r.get("req") is not None:
            L.append(f"| {r['eval_run']} | {r['case']} | {r['op']} | {r.get('source_words') or '—'} | {r.get('req', '—')} | "
                     f"{r.get('iss', '—')} | {r.get('tasks', '—')} | {r.get('cases', '—')} | {r['cost_usd']:.2f} | {r['seconds']:.0f} |")
    L += ["", "## Реальные /qa-flow — время по run-log", "",
          "| Прогон | Всего, мин | До превью, мин | Этапы (мин) |", "|---|---|---|---|"]
    for lg in logs:
        if not lg["timed"]:
            L.append(f"| `{lg['run']}` | — | — | {lg['note']} |")
            continue
        st = "; ".join(f"{s['to']}: {s['minutes']}" for s in lg["stages"] if s["minutes"])
        L.append(f"| `{lg['run']}` | {lg['total_minutes']} | {lg['to_preview_minutes'] if lg['to_preview_minutes'] is not None else '—'} | {st} |")
    L += ["", "Стоимость реальных /qa-flow в run-log не пишется — для неё берутся eval-прогоны той же конфигурации.", ""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=Path(__file__).resolve().parent.parent, type=Path)
    ap.add_argument("--out", default=None, type=Path, help="каталог вывода (по умолчанию docs/pilot)")
    a = ap.parse_args()
    root = a.root.resolve()
    out = (a.out or root / "docs/pilot").resolve()
    out.mkdir(parents=True, exist_ok=True)
    rows = collect_evals(root)
    logs = collect_runlogs(root)
    summ = summarize(rows)
    fits = [f for f in (review_fit(rows, m) for m in sorted({r["model"] for r in rows})) if f]
    data = {"generated_by": "scripts/pilot_cost_data.py", "summary": summ, "review_fit": fits, "runlogs": logs, "observations": rows}
    (out / "cost_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    (out / "cost_data.md").write_text(render_md(rows, summ, logs), encoding="utf-8")
    print(f"observations: {len(rows)}; run-logs: {len(logs)} → {out / 'cost_data.md'}")
    for s in summ.values():
        print(f"  {s['op']:11s} {s['model']:16s} n={s['cost_usd']['n']:2d} cost {fmt_range(s['cost_usd'], True)}  sec {fmt_range(s['seconds'])}")


if __name__ == "__main__":
    main()
