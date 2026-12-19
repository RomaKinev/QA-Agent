#!/usr/bin/env python3
"""Эксперимент: качество этапа ревью требований (система vs базовое решение) на размеченном корпусе.

  python3 experiments/run_experiment.py split                       # разбить корпус dev/holdout (один раз), хеш holdout
  python3 experiments/run_experiment.py verify-holdout              # holdout не менялся после заморозки
  python3 experiments/run_experiment.py run --side both --split dev --repeats 5 --jobs 4
  python3 experiments/run_experiment.py run --side system --docs RET-returns --repeats 1
  python3 experiments/run_experiment.py match --split dev           # LLM-сопоставитель ISS ↔ дефекты (кеш)
  python3 experiments/run_experiment.py score                       # метрики → results/summary.json, results/tables.md
  python3 experiments/run_experiment.py cost                        # фактические затраты по прогонам

Система — агент requirement-reviewer со скиллом requirement-review в песочнице evals/eval_runner.py (импорт,
не копия). Базовое решение — та же модель, один промпт: текст требований + шаблон отчёта, без скилла, агентов,
чек-листа и инструментов. Сырые результаты: experiments/results/runs/<side>/<doc>/r<k>/.
"""
import argparse, concurrent.futures as cf, datetime as dt, gzip, hashlib, json, os, random, shutil, subprocess
import sys, tempfile, threading, time
from pathlib import Path

EXP = Path(__file__).resolve().parent
REPO = EXP.parent
sys.path.insert(0, str(EXP))
sys.path.insert(0, str(REPO / "evals"))
import eval_runner as R  # noqa: E402  песочница системы
import evaluator as E    # noqa: E402  команда claude и разбор трейса
import metrics as M      # noqa: E402
import matcher as MT     # noqa: E402

CORPUS = EXP / "corpus"
SPLIT = CORPUS / "split.json"
RESULTS = EXP / "results"
RUNS = RESULTS / "runs"
MATCH_CACHE = RESULTS / "match_cache"
TEMPLATE = REPO / ".claude/skills/requirement-review/references/report-template.md"
DEFAULT_MODEL = "claude-opus-5-5"
RUN_ID = "20261219-01"
SIDES = ("system", "baseline")

_lock = threading.Lock()
def log(msg):
    with _lock:
        print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


# ── корпус и разбиение ───────────────────────────────────────────────────────
def corpus_docs():
    return sorted(p.name for p in CORPUS.iterdir() if p.is_dir() and (p / "ground_truth.json").exists())

def load_gt(doc):
    return json.loads((CORPUS / doc / "ground_truth.json").read_text())

def docs_hash(docs):
    h = hashlib.sha256()
    for doc in sorted(docs):
        for f in sorted((CORPUS / doc).iterdir()):
            if f.is_file() and f.name != ".DS_Store":
                h.update(f"{doc}/{f.name}\n".encode()); h.update(f.read_bytes())
    return h.hexdigest()

def cmd_split(args):
    if SPLIT.exists() and not args.force:
        sys.exit(f"{SPLIT.relative_to(REPO)} уже есть: holdout заморожен (--force — только если прогонов ещё не было)")
    docs = corpus_docs()
    rng = random.Random(args.seed)
    dev, hold = [], []
    by_gate = {}
    for d in docs:                                     # стратификация по ожидаемому решению гейта
        by_gate.setdefault(load_gt(d)["expected_gate"], []).append(d)
    for g in sorted(by_gate):
        ds = sorted(by_gate[g]); rng.shuffle(ds)
        k = round(len(ds) * args.dev_share)
        dev += ds[:k]; hold += ds[k:]
    split = {"seed": args.seed, "dev_share": args.dev_share, "created": dt.date.today().isoformat(),
             "dev": sorted(dev), "holdout": sorted(hold), "holdout_sha256": docs_hash(hold),
             "rule": "holdout заморожен: на нём не настраиваются промпты, рубрика сопоставителя и подсчёт"}
    SPLIT.write_text(json.dumps(split, ensure_ascii=False, indent=1) + "\n")
    print(f"dev {len(dev)}, holdout {len(hold)}, holdout_sha256 {split['holdout_sha256']}")

def load_split():
    return json.loads(SPLIT.read_text())

def cmd_verify(args):
    s = load_split()
    h = docs_hash(s["holdout"])
    ok = h == s["holdout_sha256"]
    print(f"holdout_sha256 {'OK' if ok else 'ИЗМЕНЁН'}: {h}")
    return 0 if ok else 1

def select_docs(args):
    if args.docs:
        return [d.strip() for d in args.docs.split(",") if d.strip()]
    s = load_split()
    if args.split == "all":
        return s["dev"] + s["holdout"]
    return s[args.split]


# ── прогоны ──────────────────────────────────────────────────────────────────
def system_prompt(doc):
    return (f"STAGE: review\nSOURCE: input/{doc}.md\nARTIFACT_DIR: artifacts/{doc}/{RUN_ID}/\nRUN_ID: {RUN_ID}\n"
            "ADAPTER: adapters/source/file.md\nTOOLS: -\nLANGUAGE: auto\nPROJECT: -  EPIC: -  COVERAGE: normal\n"
            "PROFILE_PARAMS: review.ready_threshold=0.5, review.extra_checklist=null, gates.on_blocker=stop\nFIX_NOTES: -")

def baseline_prompt(doc):
    text = (CORPUS / doc / f"{doc}.md").read_text()
    return ("Проведи ревью требований к программному обеспечению, приведённых ниже: найди противоречия, "
            "неоднозначности, отсутствующую информацию, непроверяемые формулировки и риски. Заполни отчёт строго по "
            "шаблону ниже и выведи только сам отчёт в Markdown, без пояснений до и после.\n\n"
            f"Источник: файл input/{doc}.md, source-id {doc}.\n\n"
            "===== ТРЕБОВАНИЯ =====\n" + text + "\n===== ШАБЛОН ОТЧЁТА =====\n" + TEMPLATE.read_text())

def run_dir(side, doc, k):
    return RUNS / side / doc / f"r{k}"

def done(rd):
    m = rd / "meta.json"
    return m.exists() and (rd / "report.md").exists() and json.loads(m.read_text()).get("ok")

def run_system(doc, k, model, timeout, tmp_root):
    rd = run_dir("system", doc, k)
    stage = tmp_root / "stage" / f"{doc}-r{k}"
    shutil.rmtree(stage, ignore_errors=True)
    (stage / "input").mkdir(parents=True)
    shutil.copy2(CORPUS / doc / f"{doc}.md", stage / "input" / f"{doc}.md")   # только документ, не разметка
    ws = tmp_root / "ws" / f"{doc}-r{k}"
    shutil.rmtree(ws, ignore_errors=True)
    R.build_workspace(ws, {"dir": stage, "plant": None, "mcp": None}, {"setup": None})
    trace = tmp_root / "ws" / f"{doc}-r{k}.trace.jsonl"
    code, dur = E.run_claude(E.claude_cmd(system_prompt(doc), "requirement-reviewer", model), ws, trace, timeout)
    calls, result = E.parse_trace(trace)
    reports = sorted(ws.glob("artifacts/**/01_requirements_review.md"))
    rd.mkdir(parents=True, exist_ok=True)
    with open(trace, "rb") as f, gzip.open(rd / "trace.jsonl.gz", "wb") as g:
        shutil.copyfileobj(f, g)
    meta = {"side": "system", "doc": doc, "repeat": k, "model": model, "exit": code, "duration": dur,
            "cost_usd": (result or {}).get("total_cost_usd"), "turns": (result or {}).get("num_turns"),
            "models": sorted((result or {}).get("modelUsage") or {}), "tool_calls": len(calls),
            "skill_called": any(c["name"] == "Skill" for c in calls),
            "is_error": (result or {}).get("is_error"), "reports_found": len(reports),
            "ok": bool(reports) and not (result or {}).get("is_error", True), "date": dt.datetime.now().isoformat(timespec="seconds")}
    if reports:
        shutil.copy2(reports[0], rd / "report.md")
    (rd / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    shutil.rmtree(ws, ignore_errors=True); shutil.rmtree(stage, ignore_errors=True); trace.unlink(missing_ok=True)
    return meta

def run_baseline(doc, k, model, timeout, tmp_root):
    rd = run_dir("baseline", doc, k)
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="qa-exp-base-", dir=tmp_root) as d:
        cmd = ["claude", "-p", "--output-format", "json", "--tools", "", "--setting-sources", "",
               "--strict-mcp-config", "--no-session-persistence", "--model", model]
        try:
            p = subprocess.run(cmd, input=baseline_prompt(doc), cwd=d, capture_output=True, text=True, timeout=timeout)
            code, out, err = p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired:
            code, out, err = "timeout", "", ""
    dur = round(time.time() - t0, 1)
    try:
        res = json.loads(out)
    except ValueError:
        res = {"is_error": True}
    text = res.get("result") or ""
    rd.mkdir(parents=True, exist_ok=True)
    if text.strip():
        (rd / "report.md").write_text(text)
    meta = {"side": "baseline", "doc": doc, "repeat": k, "model": model, "exit": code, "duration": dur,
            "cost_usd": res.get("total_cost_usd"), "turns": res.get("num_turns"), "models": sorted(res.get("modelUsage") or {}),
            "is_error": res.get("is_error"), "ok": bool(text.strip()) and not res.get("is_error"),
            "stderr": err[-1000:] if err else "", "date": dt.datetime.now().isoformat(timespec="seconds")}
    (rd / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return meta

def cmd_run(args):
    docs = select_docs(args)
    sides = SIDES if args.side == "both" else (args.side,)
    jobs = [(s, d, k) for k in range(1, args.repeats + 1) for d in docs for s in sides if not done(run_dir(s, d, k))]
    skipped = len(docs) * len(sides) * args.repeats - len(jobs)
    log(f"прогонов: {len(jobs)} (готовы и пропущены: {skipped}), модель {args.model}, параллельно {args.jobs}")
    tmp_root = Path(os.environ.get("QA_EXPERIMENTS_DIR", Path(tempfile.gettempdir()) / "qa-agent-experiments")).resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    spent = 0.0
    with cf.ThreadPoolExecutor(args.jobs) as pool:
        futs = {pool.submit(run_system if s == "system" else run_baseline, d, k, args.model, args.timeout, tmp_root): (s, d, k)
                for s, d, k in jobs}
        for f in cf.as_completed(futs):
            s, d, k = futs[f]
            try:
                m = f.result()
            except Exception as e:  # noqa: BLE001 — прогон не должен ронять остальные
                log(f"{s} {d} r{k}: ошибка {e!r}"); continue
            spent += m.get("cost_usd") or 0
            log(f"{s} {d} r{k}: {'ok' if m['ok'] else 'FAIL'} exit {m['exit']} {m['duration']} с ${m.get('cost_usd') or 0:.3f} (всего ${spent:.2f})")
            if args.budget and spent > args.budget:
                log(f"бюджет ${args.budget} исчерпан — останавливаюсь"); pool.shutdown(cancel_futures=True); break


# ── сопоставление и подсчёт ──────────────────────────────────────────────────
def iter_reports(docs, sides):
    for s in sides:
        for d in docs:
            for rd in sorted((RUNS / s / d).glob("r*")):
                if done(rd):
                    yield s, d, rd

def cmd_match(args):
    docs = select_docs(args)
    sides = SIDES if args.side == "both" else (args.side,)
    todo = list(iter_reports(docs, sides))
    log(f"сопоставление: {len(todo)} отчётов, модель {args.matcher_model}")
    spent = 0.0
    def one(item):
        s, d, rd = item
        parsed = M.parse_report((rd / "report.md").read_text())
        res = MT.match(load_gt(d), parsed, args.matcher_model, MATCH_CACHE, doc_text=(CORPUS / d / f"{d}.md").read_text())
        (rd / "match.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        return item, res
    with cf.ThreadPoolExecutor(args.jobs) as pool:
        for (s, d, rd), res in pool.map(one, todo):
            spent += 0 if res.get("cached") else (res.get("cost_usd") or 0)
            log(f"{s} {d} {rd.name}: пар {len(res['pairs'])}, отброшено {len(res['rejected'])}"
                f"{' (кеш)' if res.get('cached') else ''}{' ОШИБКА ' + res['error'] if res.get('error') else ''}")
    log(f"сопоставитель: потрачено ${spent:.2f}")

def collect(docs, side):
    """→ {doc: [score_doc по повторам]} для сопоставленных отчётов; плюс список прогонов без отчёта (считаются провалом)."""
    by_doc, failed = {}, []
    for d in docs:
        gt = load_gt(d)
        for rd in sorted((RUNS / side / d).glob("r*")):
            meta = json.loads((rd / "meta.json").read_text()) if (rd / "meta.json").exists() else {}
            if not meta.get("ok"):
                failed.append(f"{d}/{rd.name}"); continue
            mf = rd / "match.json"
            if not mf.exists():
                continue
            m = json.loads(mf.read_text())
            if m.get("error"):
                failed.append(f"{d}/{rd.name} (сопоставитель)"); continue
            parsed = M.parse_report((rd / "report.md").read_text())
            sc = M.score_doc(gt, parsed, m["pairs"], m.get("valid_extra", []))
            sc.update(doc=d, run=rd.name, cost_usd=meta.get("cost_usd"), duration=meta.get("duration"))
            by_doc.setdefault(d, []).append(sc)
    return by_doc, failed

def first_run(by_doc):
    return {d: rs[:1] for d, rs in by_doc.items()}

def cmd_score(args):
    s = load_split()
    summary = {"model": args.model, "matcher_model": args.matcher_model, "rubric": MT.RUBRIC_VERSION,
               "holdout_sha256": s["holdout_sha256"], "holdout_sha256_now": docs_hash(s["holdout"]),
               "generated": dt.datetime.now().isoformat(timespec="seconds"), "splits": {}}
    per = {}
    for split in ("dev", "holdout"):
        docs = s[split]
        summary["splits"][split] = {"docs": len(docs), "sides": {}}
        for side in SIDES:
            all_by_doc, failed = collect(docs, side)
            by_doc = first_run(all_by_doc)            # основные метрики — по первому прогону каждого документа
            per[(split, side)] = by_doc
            rows = [r for rs in by_doc.values() for r in rs]
            if not rows:
                continue
            agg = M.aggregate(rows)
            for metric in ("recall", "precision", "f1", "precision_unique", "precision_lenient", "false_block_rate", "unfounded_block_rate", "gate_accuracy"):
                agg[f"ci_{metric}"] = M.bootstrap(by_doc, metric)
            agg["gate_confusion"] = M.gate_confusion(rows)
            agg["failed_runs"] = failed
            costs = [r["cost_usd"] for r in rows if r.get("cost_usd") is not None]
            durs = [r["duration"] for r in rows if r.get("duration") is not None]
            agg["mean_cost_usd"] = sum(costs) / len(costs) if costs else None
            agg["mean_duration_s"] = sum(durs) / len(durs) if durs else None
            repeated = {d: rs for d, rs in all_by_doc.items() if len(rs) > 1}
            if len(repeated) >= 3:                   # устойчивость — только если повторов хватает хотя бы на 3 документа
                agg["stability"] = M.stability(repeated)
            agg["extra_repeats_ignored"] = {d: len(rs) - 1 for d, rs in repeated.items()} if len(repeated) < 3 else {}
            agg["per_doc"] = {d: [{k: r[k] for k in ("run", "defects", "found", "issues", "tp_issues", "reqs", "gate",
                                                    "expected_gate", "clear", "clear_blocked", "clear_blocked_ids")} for r in rs]
                              for d, rs in by_doc.items()}
            summary["splits"][split]["sides"][side] = agg
        if per.get((split, "system")) and per.get((split, "baseline")):
            summary["splits"][split]["diff_system_minus_baseline"] = {
                m: M.bootstrap_diff(per[(split, "system")], per[(split, "baseline")], m)
                for m in ("recall", "precision", "f1", "precision_unique", "precision_lenient", "false_block_rate", "unfounded_block_rate", "gate_accuracy")}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    (RESULTS / "tables.md").write_text(render_tables(summary))
    print((RESULTS / "tables.md").read_text())


# ── таблицы ──────────────────────────────────────────────────────────────────
def pct(x):
    return "—" if x is None else f"{100 * x:.1f}%"

def pci(x, ci):
    return pct(x) + (f" [{100 * ci[0]:.0f}–{100 * ci[1]:.0f}]" if ci else "")

def render_tables(summary):
    L = ["# Результаты эксперимента (сгенерировано run_experiment.py score)", "",
         f"Модель: `{summary['model']}` · сопоставитель: `{summary['matcher_model']}`, рубрика {summary['rubric']} · "
         f"holdout sha256 `{summary['holdout_sha256'][:16]}…` ({'не менялся' if summary['holdout_sha256'] == summary['holdout_sha256_now'] else 'ИЗМЕНЁН'})", ""]
    for split, sd in summary["splits"].items():
        sides = sd["sides"]
        if not sides:
            continue
        L += [f"## {split} ({sd['docs']} документов)", "",
              "| Сторона | Отчётов | Полнота | Точность | F1 | Точность без дубликатов | Точность (Blocker/Major) | Полнота по Blocker | Ложно заблок. чётких | Точность Gate 1 | Дубликаты | Совпадение типа |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for side, a in sides.items():
            L.append(f"| {side} | {a['n']} | {pci(a['recall'], a.get('ci_recall'))} | {pci(a['precision'], a.get('ci_precision'))} | "
                     f"{pci(a['f1'], a.get('ci_f1'))} | {pci(a['precision_unique'], a.get('ci_precision_unique'))} | {pct(a['precision_bm'])} | {pct(a['blocking_recall'])} | "
                     f"{pci(a['false_block_rate'], a.get('ci_false_block_rate'))} ({a['clear_blocked']}/{a['clear']}) | "
                     f"{pci(a['gate_accuracy'], a.get('ci_gate_accuracy'))} | {a['duplicates']} | {pct(a['type_agreement'])} |")
        L += ["", "В квадратных скобках — 95% бутстрэп-интервал по документам (2000 выборок).", ""]
        diff = sd.get("diff_system_minus_baseline")
        if diff:
            L += ["Разность «система − базовое решение» (парный бутстрэп по документам):", "",
                  "| Метрика | Разность | 95% интервал | Доля выборок ≤ 0 |", "|---|---|---|---|"]
            for m, v in diff.items():
                if v:
                    L.append(f"| {m} | {100 * v['diff']:+.1f} п.п. | [{100 * v['ci'][0]:+.1f}; {100 * v['ci'][1]:+.1f}] | {v['share_le_0']:.3f} |")
            L.append("")
        L += ["По типам дефектов (полнота — по типу эталона; точность — по типу, который указал ревьюер):", "",
              "| Тип | " + " | ".join(f"{s}: полнота | {s}: точность | {s}: F1" for s in sides) + " |",
              "|---|" + "---|---|---|" * len(sides)]
        for t in M.TYPES:
            cells = []
            for side, a in sides.items():
                b = a["by_type"][t]
                cells += [f"{pct(b['recall'])} ({b['found']}/{b['defects']})", f"{pct(b['precision'])} ({b['tp_issues']}/{b['issues']})", pct(b["f1"])]
            L.append(f"| {t} | " + " | ".join(cells) + " |")
        L += ["", "Матрица решений Gate 1 (строка — ожидаемое, столбец — решение ревьюера):", ""]
        for side, a in sides.items():
            L += [f"**{side}**", "", "| ожидалось \\ решено | PASS | PASS WITH NOTES | FAIL | нет решения |", "|---|---|---|---|---|"]
            for e, row in a["gate_confusion"].items():
                L.append(f"| {e} | {row['PASS']} | {row['PASS WITH NOTES']} | {row['FAIL']} | {row['null'] if 'null' in row else row.get(None, 0)} |")
            L.append("")
        st = {side: a["stability"] for side, a in sides.items() if a.get("stability")}
        if st:
            L += ["Устойчивость (повторы одного документа; среднее по документам):", "",
                  "| Сторона | Документов | σ числа REQ | размах REQ | σ числа ISS | размах ISS | σ полноты | σ точности | Gate одинаков во всех повторах | Попарное совпадение Gate |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
            for side, x in st.items():
                L.append(f"| {side} | {x['docs']} | {x['mean_sd_reqs']:.2f} | {x['mean_range_reqs']:.1f} | {x['mean_sd_issues']:.2f} | "
                         f"{x['mean_range_issues']:.1f} | {100 * x['mean_sd_recall']:.1f} п.п. | {100 * x['mean_sd_precision']:.1f} п.п. | "
                         f"{pct(x['gate_all_same_share'])} | {pct(x['gate_pairwise_agreement'])} |")
            L.append("")
        L += ["| Сторона | Средняя стоимость отчёта | Среднее время | Провалов прогона |", "|---|---|---|---|"]
        for side, a in sides.items():
            L.append(f"| {side} | ${a['mean_cost_usd']:.3f} | {a['mean_duration_s']:.0f} с | {len(a['failed_runs'])} |")
        L.append("")
    return "\n".join(L) + "\n"

def cmd_cost(args):
    tot = {}
    for mf in RUNS.glob("*/*/r*/meta.json"):
        m = json.loads(mf.read_text())
        t = tot.setdefault(m["side"], [0, 0.0, 0.0])
        t[0] += 1; t[1] += m.get("cost_usd") or 0; t[2] += m.get("duration") or 0
    match = sum(json.loads(f.read_text()).get("cost_usd") or 0 for f in MATCH_CACHE.glob("*.json")) if MATCH_CACHE.exists() else 0
    for s, (n, c, d) in tot.items():
        print(f"{s}: {n} прогонов, ${c:.2f} (в среднем ${c / n:.3f}, {d / n:.0f} с)")
    print(f"сопоставитель: ${match:.2f}")
    print(f"всего: ${sum(v[1] for v in tot.values()) + match:.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("split"); p.add_argument("--seed", type=int, default=20261219); p.add_argument("--dev-share", type=float, default=0.6)
    p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_split)
    sub.add_parser("verify-holdout").set_defaults(fn=cmd_verify)
    for name, fn in (("run", cmd_run), ("match", cmd_match), ("score", cmd_score)):
        p = sub.add_parser(name)
        p.add_argument("--side", choices=["system", "baseline", "both"], default="both")
        p.add_argument("--split", choices=["dev", "holdout", "all"], default="dev")
        p.add_argument("--docs", help="список документов через запятую (вместо --split)")
        p.add_argument("--repeats", type=int, default=1)
        p.add_argument("--jobs", type=int, default=4)
        p.add_argument("--timeout", type=int, default=900)
        p.add_argument("--budget", type=float, default=None, help="остановиться, когда затраты прогона превысят сумму, $")
        p.add_argument("--model", default=DEFAULT_MODEL)
        p.add_argument("--matcher-model", default=DEFAULT_MODEL)
        p.set_defaults(fn=fn)
    sub.add_parser("cost").set_defaults(fn=cmd_cost)
    args = ap.parse_args()
    sys.exit(args.fn(args) or 0)


if __name__ == "__main__":
    main()
