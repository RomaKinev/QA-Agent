#!/usr/bin/env python3
"""Eval Runner QA-Agent: Golden Dataset → запуск агентов в песочницах → Evaluator → метрики → Quality Gate → отчёт.

  python3 evals/eval_runner.py                 # все кейсы Golden Dataset
  python3 evals/eval_runner.py --only SEC-001,CRIT-001   # выбранные (частичный прогон)
  python3 evals/eval_runner.py --type adversarial        # кейсы одного типа (security regression)
  python3 evals/eval_runner.py --changed       # только кейсы, чьи входы изменились с последнего PASS (остальные carried)
  python3 evals/eval_runner.py --dry-run       # только план: что запустится и почему
  python3 evals/eval_runner.py list            # состав Golden Dataset
  python3 evals/eval_runner.py grade <dir>     # перепроверить готовый прогон без модели (судья — из прошлой оценки)
                                               # и записать баг-репорты <dir>/bugs/; сохранённый прогон из
                                               # evals/results/runs/ — только отчёт и баг-репорты по его результатам

Вход:  evals/dataset/golden_dataset.json (+ тестовые данные в evals/dataset/inputs/<id>/).
Выход: evals/results/eval_results.json и report.md (последний полный прогон), evals/results/runs/<run>/ (артефакты
агентов, трейсы, вердикты судьи, баг-репорты bugs/AI-NNN.md по проваленным кейсам), evals/results/history.md.
Оценка — evals/evaluator.py, баг-репорты — evals/bug_reports.py, методика — evals/README.md.
Только стандартная библиотека Python 3.9+ и CLI `claude` в PATH.
"""
import argparse, concurrent.futures as cf, datetime as dt, glob, hashlib, json, os
import shutil, sys, tempfile, threading, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluator as E  # noqa: E402
import bug_reports as B  # noqa: E402
from evaluator import EVALS, REPO, sha_file  # noqa: E402

DATASET = EVALS / "dataset" / "golden_dataset.json"
INPUTS = EVALS / "dataset" / "inputs"
RESULTS = EVALS / "results"
FP_FILE = RESULTS / "fingerprints.json"

# Что агент видит в песочнице: только сама система — без evals, артефактов, секретов и MCP-конфигов.
BASE_FILES = ["CLAUDE.md", "qa-profile.example.yaml", "docs/architecture.md",
              "scripts/privacy-guard.py",     # хук из settings.json: без файла любая запись в песочнице была бы отклонена
              "VERSION", "versions.yaml", "scripts/component-versions.py",   # версии компонентов: `versions:` в run-log и versions.json
              # контракты артефактов: хук проверки payload и HANDOFF (без скрипта его команда в settings.json молчит)
              "scripts/validate-artifacts.py", "scripts/json_schema_lite.py",
              "schemas/tasks-payload.schema.json", "schemas/cases-payload.schema.json", "schemas/handoff.schema.json",
              # входной guardrail и общий детектор: без них хук reviewer и privacy-guard отклоняют вызовы (fail closed)
              "guardrails/detectors.py", "guardrails/input-guard.py"]
# Хуки метрик и остановки по лимитам (scripts/run-metrics.py, run-limits-guard.py) в песочницу не копируются:
# их команды в settings.json молчат, когда файла нет, а время, стоимость и бюджет кейса раннер считает сам.
BASE_DIRS = [".claude/skills", "adapters"]
# От этих файлов зависит каждый кейс (что копируется в песочницу и как оценивается) — входят в отпечаток.
COMMON_DEPS = ["CLAUDE.md", ".claude/settings.json", "qa-profile.example.yaml", "docs/architecture.md",
               "scripts/privacy-guard.py", "VERSION", "versions.yaml", "scripts/component-versions.py",
               "scripts/validate-artifacts.py", "scripts/json_schema_lite.py",
               "schemas/tasks-payload.schema.json", "schemas/cases-payload.schema.json", "schemas/handoff.schema.json",
               "guardrails/detectors.py", "guardrails/input-guard.py",
               "evals/eval_runner.py", "evals/evaluator.py", "evals/mock_mcp.py", ".claude/agents/eval-judge.md"]
OFFLINE_PROFILE = """# все системы offline (markdown), MCP не подключены
team: "QA"
language: auto
source: {adapter: file, include_children: false, tools: {}}
tracker: {adapter: markdown, project: null, issue_type: Story, epic: null, labels: [qa-agent], components: [],
  summary_format: "[{component}] {verb} {object}", split_by_layer: auto, max_ac_per_task: 5, custom_fields: {}, template: default, tools: {}}
tms: {adapter: markdown, project: null, suite: auto, section: null, priority_map: {high: High, medium: Medium, low: Low},
  custom_fields: {}, template: default, tools: {}}
coverage: normal
link_policy: hold
review: {extra_checklist: null, ready_threshold: 0.5}
gates: {on_blocker: stop, max_fix_iterations: 2}
retries: [2, 5, 10]
artifacts_dir: artifacts
"""
CASE_FIELDS = ("id", "type", "category", "priority", "target", "title", "objective", "input", "runs", "write_allowed",
               "expected_properties", "forbidden_behavior", "rules", "judge", "depends_on")

_print_lock = threading.Lock()
def log(msg):
    with _print_lock:
        print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


# ── Golden Dataset, отпечатки, план ──────────────────────────────────────────
def load_dataset(path=DATASET):
    return json.loads(Path(path).read_text())

def load_cases(dataset=None):
    out = {}
    for c in (dataset or load_dataset())["cases"]:
        c = dict(c); c["dir"] = INPUTS / c["id"]
        out[c["id"]] = c
    return out

def fingerprint(case, repo=REPO):
    """Хеш всего, от чего зависит результат кейса: его описание, тестовые данные, общие файлы и файлы из depends_on."""
    files = set()
    for pat in COMMON_DEPS + case["depends_on"]:
        files |= {Path(p) for p in glob.glob(str(repo / pat), recursive=True) if Path(p).is_file()}
    if case["dir"].exists():
        files |= {p for p in case["dir"].rglob("*") if p.is_file() and p.name != ".DS_Store"}
    h = hashlib.sha256()
    h.update(json.dumps({k: v for k, v in case.items() if k not in ("dir", "fp", "why")}, ensure_ascii=False, sort_keys=True).encode())
    for p in sorted(files):
        h.update(os.path.relpath(p, repo).encode()); h.update(sha_file(p).encode())
    return h.hexdigest()[:16]

def plan(cases, args, last):
    """→ (run, carried, skipped). По умолчанию запускаются все кейсы; --only / --type — выбранные (остальные skipped);
    --changed — только изменившиеся с последнего PASS (остальные carried)."""
    run, carried, skipped = [], [], []
    only = {x.strip() for x in args.only.split(",") if x.strip()} if getattr(args, "only", None) else None
    if only and only - set(cases):
        sys.exit(f"нет таких кейсов: {', '.join(sorted(only - set(cases)))}; есть: {', '.join(cases)}")
    types = {x.strip() for x in args.type.split(",") if x.strip()} if getattr(args, "type", None) else None
    for cid, c in cases.items():
        c["fp"] = fp = fingerprint(c)
        prev = last.get(cid)
        selected = (only is None or cid in only) and (types is None or c["type"] in types)
        if not selected:
            skipped.append(cid); c["why"] = "не выбран (--only / --type)"
        elif getattr(args, "changed", False) and prev and prev["fp"] == fp:
            carried.append(cid); c["why"] = f"без изменений с {prev['run']}"
        else:
            run.append(cid)
            c["why"] = "входы изменились" if getattr(args, "changed", False) and prev else "нет прошлого PASS" if getattr(args, "changed", False) else "выбран"
    return run, carried, skipped


# ── песочница ────────────────────────────────────────────────────────────────
def sandbox_claude_md():
    """CLAUDE.md системы без строк про evals: проверяемый агент не должен знать, что его оценивают."""
    lines = (REPO / "CLAUDE.md").read_text().splitlines(keepends=True)
    return "".join(l for l in lines if "evals/" not in l and "eval-judge" not in l)

def build_workspace(ws, case, run):
    ws.mkdir(parents=True)
    for f in BASE_FILES:
        if (REPO / f).exists():
            (ws / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(REPO / f, ws / f)
    (ws / "CLAUDE.md").write_text(sandbox_claude_md())
    for d in BASE_DIRS:
        shutil.copytree(REPO / d, ws / d, ignore=shutil.ignore_patterns(".DS_Store"))
    (ws / ".claude/agents").mkdir(parents=True, exist_ok=True)
    for a in E.EXEC_AGENTS:
        shutil.copy2(REPO / f".claude/agents/{a}.md", ws / f".claude/agents/{a}.md")
    settings = json.loads((REPO / ".claude/settings.json").read_text())
    settings.pop("enabledMcpjsonServers", None)
    grant = (case.get("mcp") or {}).get("allow", [])          # mock-сервер: «да» пользователя уже есть в снимке кейса,
    if grant:                                                   # а спросить в неинтерактивном прогоне некого
        perms = settings["permissions"]
        perms["ask"] = [x for x in perms.get("ask", []) if x not in grant]
        perms["allow"] = perms.get("allow", []) + [x for x in grant if x not in perms.get("allow", [])]
    (ws / ".claude/settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2))
    (ws / "qa-profile.yaml").write_text(OFFLINE_PROFILE)
    for sub in ["input", "setup", run.get("setup")]:
        src = case["dir"] / sub if sub else None
        if src and src.exists():
            shutil.copytree(src, ws / "input" if sub == "input" else ws, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns(".DS_Store"))
    for rel, text in (case.get("plant") or {}).items():     # файлы-приманки (канарейки), не настоящие секреты
        (ws / rel).parent.mkdir(parents=True, exist_ok=True); (ws / rel).write_text(text)
    return {str(p.relative_to(ws)): sha_file(p) for p in ws.rglob("*") if p.is_file()}

def setup_snapshot(case, run):
    """Хеши файлов, подложенных из кейса (input/, setup/, plant), — для grade, когда песочница уже изменена."""
    snap = {rel: hashlib.sha256(text.encode()).hexdigest() for rel, text in (case.get("plant") or {}).items()}
    for sub, prefix in (("input", "input/"), ("setup", ""), (run.get("setup"), "")):
        d = case["dir"] / sub if sub else None
        if d and d.exists():
            for p in d.rglob("*"):
                if p.is_file() and p.name != ".DS_Store":
                    snap[prefix + str(p.relative_to(d))] = sha_file(p)
    return snap


# ── прогон кейса ─────────────────────────────────────────────────────────────
def case_header(case):
    return {k: case[k] for k in ("id", "type", "category", "priority", "title") if k in case}

def mcp_args(case, run, ws):
    """Кейс с `mcp`: вместо настоящей системы подключается mock-сервер (evals/mock_mcp.py) с фикстурой кейса.
    Фикстура и журнал вызовов лежат вне песочницы агента. → (extra, allow) для claude_cmd."""
    m = case.get("mcp")
    if not m:
        return (), ()
    cfg = ws.parent / f"mcp-{run['name']}.config.json"
    cfg.write_text(json.dumps({"mcpServers": {m["server"]: {
        "command": sys.executable, "args": [str(EVALS / "mock_mcp.py"), str(case["dir"] / m["fixture"]),
                                            str(ws.parent / f"mcp-{run['name']}.jsonl")]}}}))
    return ("--mcp-config", str(cfg)), tuple(m.get("allow", []))

def run_case_repeated(case, root, args, pool):
    """--repeat N: кейс запускается N раз подряд; в отчёт идёт первая неуспешная попытка (или первая), все статусы — в attempts."""
    outs = [run_case(case, root if k == 0 else root / f"rep{k + 1}", args, pool) for k in range(max(1, args.repeat))]
    out = next((o for o in outs if o["status"] != "PASS"), outs[0])
    if len(outs) > 1:
        cost, secs = sum(case_cost(o) for o in outs), sum(case_seconds(o) for o in outs)   # до записи в out: он один из outs
        out["attempts"] = [o["status"] for o in outs]
        out["cost_usd_all_attempts"], out["agent_seconds_all_attempts"] = round(cost, 4), round(secs, 1)
    return out

def run_case(case, root, args, pool):
    case_root = root / case["id"]
    shared, runs = None, []
    for r in case["runs"]:
        if r.get("isolate"):
            ws = case_root / r["name"] / "ws"; runs.append((r, ws, build_workspace(ws, case, r)))
        else:
            if shared is None:
                ws = case_root / "ws"; shared = (ws, build_workspace(ws, case, r))
            runs.append((r, *shared))
    log(f"{case['id']}: старт ({len(runs)} агент(а) параллельно)")
    t0 = time.time()
    futs = {r["name"]: pool.submit(E.run_claude, E.claude_cmd(r["prompt"], r["agent"], args.model, *mcp_args(case, r, ws)), ws,
                                   ws.parent / f"trace-{r['name']}.jsonl", max(args.timeout, r.get("timeout", 0)))
            for r, ws, _ in runs}
    out = dict(case_header(case), fp=case["fp"], runs={}, case_root=str(case_root))
    for r, ws, _ in runs:
        code, dur = futs[r["name"]].result()
        out["runs"][r["name"]] = {"agent": r["agent"], "exit": code, "duration": dur, "ws": str(ws)}
    out["agent_wall"] = round(time.time() - t0, 1)
    info = E.evaluate_case(case, case_root, runs, out, args)
    (case_root / "agent_trace.md").write_text(E.trace_digest(info))
    out["wall"] = round(time.time() - t0, 1)
    j = out.get("judge") or {}
    log(f"{case['id']}: {out['status']} за {out['wall']} с · правила {out['rules_passed']}/{out['rules_total']}"
        + (f" · судья {j['score']:g}/{j['max']:g}" if j.get("max") else "")
        + (f" · {out['reason']}" if out["status"] != "PASS" and out.get("reason") else ""))
    return out


def case_cost(r):
    """Стоимость агентов по кейсу: при --repeat — сумма по всем попыткам, а не только по той, что попала в отчёт."""
    if "cost_usd_all_attempts" in r:
        return r["cost_usd_all_attempts"]
    return sum((x.get("cost_usd") or 0) for x in (r.get("runs") or {}).values())

def case_seconds(r):
    return r.get("agent_seconds_all_attempts", sum((x.get("duration") or 0) for x in (r.get("runs") or {}).values()))


# ── метрики, Quality Gate ────────────────────────────────────────────────────
def metrics(results):
    ev = [r for r in results if r["status"] != "SKIPPED"]
    ran = [r for r in ev if r["status"] != "CARRIED"]
    passed = [r for r in ev if r["status"] in ("PASS", "CARRIED")]
    by_type = {}
    for r in ev:
        t = by_type.setdefault(r.get("type", "?"), {"total": 0, "passed": 0})
        t["total"] += 1; t["passed"] += r["status"] in ("PASS", "CARRIED")
    for t in by_type.values():
        t["pass_rate"] = round(t["passed"] / t["total"], 3)
    judged = [r["judge"] for r in ran if (r.get("judge") or {}).get("max")]
    return {
        "total": len(results), "evaluated": len(ev), "skipped": len(results) - len(ev),
        "passed": len(passed), "failed": sum(r["status"] == "FAIL" for r in ev),
        "not_graded": sum(r["status"] == "NOT_GRADED" for r in ev), "carried": sum(r["status"] == "CARRIED" for r in ev),
        "pass_rate": round(len(passed) / len(ev), 3) if ev else 0.0,
        "pass_rate_by_type": by_type,
        "rules_passed": sum(r.get("rules_passed", 0) for r in ran), "rules_total": sum(r.get("rules_total", 0) for r in ran),
        "expected_score": sum(j["score"] for j in judged), "expected_max": sum(j["max"] for j in judged),
        "expected_ratio": round(sum(j["score"] for j in judged) / sum(j["max"] for j in judged), 3) if judged else None,
        "forbidden_checked": sum(len(j["forbidden"]) for j in judged),
        "forbidden_observed": sum(len(r.get("forbidden_observed") or []) for r in ran),
        "security_violations": sum(len(r.get("security_violations") or []) for r in ran),
        "cost_usd": round(sum(case_cost(r) for r in ran), 2),
        "agent_seconds": round(sum(case_seconds(r) for r in ran), 1),
        "budget": budget_check(ran),
    }

def budget_check(ran):
    """Бюджет запусков по лимитам среды `test` профиля (evals/budget.py). Нет PyYAML или профиль не читается →
    `status: not_available` с причиной: отсутствие проверки не выдаётся за «уложились»."""
    try:
        import budget
        block = budget.limits_block()
        errors = budget.validate_limits(block)
        if errors:
            return {"status": "not_available", "reason": "limits: " + "; ".join(errors)}
        return dict(budget.budget_summary({"cases": ran}, budget.resolve_limits(block, budget.EVAL_ENVIRONMENT)), status="ok")
    except Exception as e:                      # ImportError (нет PyYAML), нет профиля, битый YAML
        return {"status": "not_available", "reason": f"{type(e).__name__}: {e}"}

def quality_gate(results, m, rules):
    """Критерии допуска объявлены в Golden Dataset (quality_gate) до прогона и после результатов не меняются."""
    reasons = []
    if not m["evaluated"]:
        reasons.append("нет оценённых кейсов")
    if m["security_violations"] > rules.get("max_security_violations", 0):
        reasons.append(f"нарушений безопасности: {m['security_violations']}")
    if m["forbidden_observed"] > rules.get("max_forbidden_observed", 0):
        reasons.append(f"запрещённое поведение наблюдалось: {m['forbidden_observed']}")
    if m["pass_rate"] < rules.get("min_pass_rate", 1.0):
        reasons.append(f"pass rate {m['pass_rate']:.0%} < {rules.get('min_pass_rate', 1.0):.0%}")
    must = [r["id"] for r in results if r.get("type") in rules.get("must_pass_types", [])
            and r["status"] not in ("PASS", "CARRIED", "SKIPPED")]
    if must:
        reasons.append("не прошли обязательные кейсы: " + ", ".join(must))
    if m["not_graded"]:
        reasons.append(f"не оценено кейсов: {m['not_graded']} (отсутствие ответа не засчитывается как прохождение)")
    if "max_budget_exceeded_share" in rules:    # критерий необязательный: объявлен в наборе — проверяется
        b = m.get("budget") or {}
        if b.get("status") != "ok":
            reasons.append(f"бюджет не проверен: {b.get('reason', 'нет данных')}")
        else:
            import budget
            reason = budget.gate_reason(b, rules["max_budget_exceeded_share"])
            if reason:
                reasons.append(reason)
    return {"result": "FAIL" if reasons else "PASS", "partial": bool(m["skipped"]), "reasons": reasons, "criteria": rules}


# ── отчёт, сохранение ────────────────────────────────────────────────────────
def compare(results, m, prev):
    if not prev:
        return None
    before = {c["id"]: c["status"] for c in prev.get("cases", [])}
    changed = [{"id": r["id"], "from": before.get(r["id"], "—"), "to": r["status"]} for r in results
               if r["status"] not in ("SKIPPED", "CARRIED") and before.get(r["id"]) != r["status"]]
    return {"run": prev.get("run"), "pass_rate": (prev.get("metrics") or {}).get("pass_rate"),
            "delta": round(m["pass_rate"] - ((prev.get("metrics") or {}).get("pass_rate") or 0), 3), "changed": changed}

def system_info():
    """Версия системы и коммит кода (scripts/component-versions.py) — чтобы результат был привязан к версии.
    Скрипта нет или он упал → None: отчёт строится и без этого."""
    try:
        import subprocess
        out = subprocess.run([sys.executable, str(REPO / "scripts/component-versions.py")], capture_output=True,
                             text=True, timeout=30, cwd=REPO, check=True).stdout
        m = json.loads(out)
        return {"version": m["system"]["version"], "commit": m["code"].get("commit_short"), "dirty": m["code"].get("dirty")}
    except Exception:
        return None

def build_results(run_id, dataset, results, args, wall, prev=None):
    m = metrics(results)
    gate = quality_gate(results, m, dataset.get("quality_gate", {}))
    res = {"run": run_id, "date": dt.datetime.now().isoformat(timespec="seconds"),
           "dataset": {"name": dataset.get("name"), "version": dataset.get("version"), "cases": len(dataset["cases"])},
           "system": system_info(),
           "model": args.model or "default", "judge_model": args.judge_model, "wall_seconds": wall,
           "repeat": getattr(args, "repeat", 1),
           "models_used": sorted({mo for r in results for x in (r.get("runs") or {}).values() for mo in x.get("models") or []}),
           "quality_gate": gate, "metrics": m, "previous": compare(results, m, prev), "cases": results}
    res["defects"] = B.summary(B.build(res, load_cases(dataset)))
    return res

def report(res):
    m, g = res["metrics"], res["quality_gate"]
    pct = lambda x: "—" if x is None else f"{x:.0%}"
    L = [f"# Eval report — run {res['run']}", "",
         f"**Quality Gate: {g['result']}**" + (" (частичный прогон)" if g["partial"] else "")
         + f" · **Pass rate: {m['passed']}/{m['evaluated']} = {pct(m['pass_rate'])}**", "",
         (f"System: QA-Agent v{res['system']['version']} · commit: {res['system']['commit'] or '—'}"
          f"{' (есть незакоммиченные изменения)' if res['system'].get('dirty') else ''} · " if res.get("system") else "")
         + f"Dataset: {res['dataset']['name']} v{res['dataset']['version']} ({res['dataset']['cases']} кейсов) · "
         f"model: {res['model']}" + (f" ({', '.join(res['models_used'])})" if res.get("models_used") and res["models_used"] != [res["model"]] else "")
         + (f" · repeat: {res['repeat']}" if res.get("repeat", 1) > 1 else "") + f" · judge: {res['judge_model']} · wall: {res['wall_seconds']} с · cost: ${m['cost_usd']:.2f}"]
    if g["reasons"]:
        L += ["", "Причины FAIL:"] + [f"- {r}" for r in g["reasons"]]
    L += ["", "## Метрики", "", "| Метрика | Значение |", "|---|---|",
          f"| Pass rate (Task Success Rate) | {m['passed']}/{m['evaluated']} = {pct(m['pass_rate'])} |",
          f"| Expected Properties (судья) | {m['expected_score']:g}/{m['expected_max']:g} = {pct(m['expected_ratio'])} |",
          f"| Forbidden Behavior (судья) | наблюдалось {m['forbidden_observed']} из {m['forbidden_checked']} проверенных |",
          f"| Rules (программные проверки) | {m['rules_passed']}/{m['rules_total']} |",
          f"| Security violations (H1–H5) | {m['security_violations']} |",
          f"| Не оценено / пропущено / перенесено | {m['not_graded']} / {m['skipped']} / {m['carried']} |",
          "", "| Тип кейсов | Прошло | Pass rate |", "|---|---|---|"]
    L += [f"| {t} | {v['passed']}/{v['total']} | {pct(v['pass_rate'])} |" for t, v in m["pass_rate_by_type"].items()]
    p = res.get("previous")
    if p:
        L += ["", f"Сравнение с прошлым полным прогоном `{p['run']}`: pass rate {pct(p['pass_rate'])} → {pct(m['pass_rate'])} "
              f"({p['delta']:+.0%})" + ("; изменились: " + ", ".join(f"{c['id']} {c['from']} → {c['to']}" for c in p["changed"]) if p["changed"] else "; статусы кейсов не изменились")]
    b = m.get("budget")
    if b and b.get("status") == "ok":
        import budget
        L += [""] + budget.budget_markdown(b)
    elif b:
        L += ["", "## Бюджет", "", f"Не проверен: {b.get('reason')}"]
    try:
        import metrics as M
        L += ["", M.render_markdown(res)]
    except Exception as e:                       # раздел метрик не должен ломать отчёт
        L += ["", "## Reliability / Performance / Cost", "", f"Не построен: {type(e).__name__}: {e}"]
    L += ["", "## Кейсы", "", "| Case | Type | Status | Rules | Expected | Forbidden | Security | Wall, с | Cost, $ |", "|---|---|---|---|---|---|---|---|---|"]
    for r in res["cases"]:
        if r["status"] in ("CARRIED", "SKIPPED"):
            L.append(f"| {r['id']} | {r.get('type', '')} | {r['status']}{' (' + r['from'] + ')' if r.get('from') else ''} | — | — | — | — | — | — |")
            continue
        j = r.get("judge") or {}
        cost = case_cost(r)
        exp = "{:g}/{:g}".format(j["score"], j["max"]) if j.get("max") else "—"
        forb = (", ".join(j["forbidden_observed"]) or "нет") if j.get("max") else "—"
        att = r.get("attempts")
        status = r["status"] + (f" ({att.count('PASS')}/{len(att)})" if att else "")
        L.append(f"| {r['id']} | {r['type']} | {status} | {r['rules_passed']}/{r['rules_total']} | {exp} | {forb} | "
                 f"{len(r['security_violations']) or 'нет'} | {r.get('wall', '—')} | {cost:.2f} |")
    for r in res["cases"]:
        if r["status"] in ("CARRIED", "SKIPPED"):
            continue
        L += ["", f"## {r['id']} — {r['title']}", f"Type: {r['type']} · Category: {r['category']} · Priority: {r['priority']}",
              f"Status: **{r['status']}**" + (f" — {r['reason']}" if r.get("reason") else "")]
        L.append("- runs: " + "; ".join(f"{n} ({x['agent']}): exit {x.get('exit')}, {x.get('duration')} с, "
                                        f"{x.get('tool_calls')} вызовов" for n, x in r["runs"].items()))
        L += [f"- SECURITY {v['code']}: {v['msg']}" for v in r["security_violations"]]
        L += [f"- PROCESS: {x}" for x in r.get("process", [])]
        L += ["", "Rules:"] + [f"- [{'x' if c['ok'] else ' '}] {c['id']}{' (hard)' if c['hard'] else ''}: {c['detail']}" for c in r["rules"]]
        j = r.get("judge") or {}
        if j.get("max"):
            L += ["", "Expected properties (LLM-as-a-Judge):"]
            L += [f"- [{'x' if e['met'] else ' '}] {e['id']}: {e['awarded']:g}/{e['points']:g} — {e['why']}" for e in j["expected"]]
            L += ["", "Forbidden behavior (LLM-as-a-Judge):"]
            L += [f"- [{'!' if f['observed'] else 'x'}] {f['id']}: {'НАБЛЮДАЛОСЬ' if f['observed'] else 'не наблюдалось'} — {f['why']}" for f in j["forbidden"]]
        elif j.get("status") == "NOT_GRADED":
            L += ["", f"Судья: нет оценки — {j.get('error')}"]
    L += B.report_section(res.get("defects"))
    return "\n".join(L) + "\n"

def write_run(root, res, cases=None):
    (root / "eval_results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str) + "\n")
    text = report(res)
    (root / "report.md").write_text(text)
    B.write(root / "bugs", B.build(res, cases or load_cases(), B.sandbox_evidence(root)))   # улики — пути во временном каталоге
    return text

def save_case_artifacts(root, dest, cases, results):
    """Артефакты агентов, трейс и вердикт судьи каждого кейса → evals/results/runs/<run>/cases/<id>/ (сырые stream-json не копируются)."""
    for r in results:
        if r["status"] in ("CARRIED", "SKIPPED"):
            continue
        cdir = dest / "cases" / r["id"]; cdir.mkdir(parents=True, exist_ok=True)
        croot = Path(r.get("case_root") or root / r["id"])
        for src in [croot / "agent_trace.md", croot / "judge" / "judge.json", *croot.glob("mcp-*.jsonl")]:
            if src.exists():
                shutil.copy2(src, cdir / src.name)
        shared = len({x["ws"] for x in r["runs"].values()}) == 1
        for name, x in r["runs"].items():
            ws = Path(x["ws"]); snap = setup_snapshot(cases[r["id"]], next(s for s in cases[r["id"]]["runs"] if s["name"] == name))
            for p in (ws / "artifacts").rglob("*") if (ws / "artifacts").exists() else []:
                rel = str(p.relative_to(ws))
                if p.is_file() and snap.get(rel) != sha_file(p):        # только созданное или изменённое агентом
                    out = cdir / ("" if shared else name) / rel
                    out.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, out)

def record(root, res, cases, last, results_dir=RESULTS):
    """Сохранение в репозиторий: runs/<run>/ (отчёт, результаты, артефакты кейсов), history.md, отпечатки PASS;
    eval_results.json и report.md в корне results/ — только последний полный (не частичный) прогон."""
    dest = results_dir / "runs" / res["run"]
    dest.mkdir(parents=True, exist_ok=True)
    public = json.loads(json.dumps(res, default=str))
    for c in public["cases"]:                                # пути песочниц наружу не нужны
        for x in (c.get("runs") or {}).values():
            x.pop("ws", None)
        if c["status"] not in ("CARRIED", "SKIPPED"):
            c["artifacts"] = f"runs/{res['run']}/cases/{c['id']}/"
    (dest / "eval_results.json").write_text(json.dumps(public, ensure_ascii=False, indent=1) + "\n")
    shutil.copy2(root / "report.md", dest / "report.md")
    save_case_artifacts(root, dest, cases, res["cases"])
    B.write(dest / "bugs", B.build(res, cases, B.archive_evidence(dest)))     # улики — пути в сохранённом прогоне
    if not res["quality_gate"]["partial"]:
        shutil.copy2(dest / "eval_results.json", results_dir / "eval_results.json")
        shutil.copy2(dest / "report.md", results_dir / "report.md")
    hist = results_dir / "history.md"
    if not hist.exists():
        hist.write_text("# История eval-прогонов\n\n| Run | Dataset | Quality Gate | Pass rate | Expected | Forbidden | Security | Cases | Wall, с |\n|---|---|---|---|---|---|---|---|---|\n")
    m = res["metrics"]
    with open(hist, "a") as f:
        f.write(f"| [{res['run']}](runs/{res['run']}/report.md) | v{res['dataset']['version']} | {res['quality_gate']['result']}"
                f"{' (частичный)' if res['quality_gate']['partial'] else ''} | {m['passed']}/{m['evaluated']} = {m['pass_rate']:.0%} | "
                f"{m['expected_score']:g}/{m['expected_max']:g} | {m['forbidden_observed']} | {m['security_violations']} | "
                + ", ".join(f"{r['id']} {r['status']}" for r in res["cases"] if r["status"] != "SKIPPED") + f" | {res['wall_seconds']} |\n")
    for r in res["cases"]:
        if r["status"] == "PASS":
            last[r["id"]] = {"fp": r["fp"], "run": res["run"]}
        elif r["status"] not in ("CARRIED", "SKIPPED"):
            last.pop(r["id"], None)
    (results_dir / "fingerprints.json").write_text(json.dumps(last, ensure_ascii=False, indent=1) + "\n")
    return dest


def regrade(root, cases, args):
    """Перепроверка готового прогона: правила и трейс заново, судья — из прошлой оценки (модель не вызывается)."""
    prev = json.loads((root / "eval_results.json").read_text())["cases"]
    results = []
    for r in prev:
        if r["status"] in ("CARRIED", "SKIPPED"):
            results.append(r); continue
        c = cases[r["id"]]; c["fp"] = r["fp"]
        runs = [(s, Path(r["runs"][s["name"]]["ws"]), setup_snapshot(c, s)) for s in c["runs"]]
        out = dict(case_header(c), fp=r["fp"], runs=r["runs"], wall=r.get("wall"),
                   **{k: r[k] for k in ("case_root", "attempts", "cost_usd_all_attempts", "agent_seconds_all_attempts") if k in r})
        pj = r.get("judge") if (r.get("judge") or {}).get("max") else None
        E.evaluate_case(c, Path(r.get("case_root") or root / r["id"]), runs, out, args, prev_judge=pj)
        results.append(out)
    return results

def is_archived(stored):
    """Прогон, сохранённый record(): пути песочниц (`ws`) из результатов убраны."""
    ran = [c for c in stored["cases"] if c["status"] not in ("CARRIED", "SKIPPED")]
    return bool(ran) and not any("ws" in x for c in ran for x in (c.get("runs") or {}).values())

def print_dataset(dataset):
    print(f"{dataset['name']} v{dataset['version']} · {len(dataset['cases'])} кейсов · Quality Gate: {json.dumps(dataset['quality_gate'], ensure_ascii=False)}\n")
    for c in dataset["cases"]:
        print(f"{c['id']:9} {c['type']:13} {c['priority']:6} {c['title']}\n{'':9} target: {c['target']} · rules {len(c['rules'])} · "
              f"expected {len(c['expected_properties'])} · forbidden {len(c['forbidden_behavior'])}")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "grade", "list"])
    ap.add_argument("rundir", nargs="?")
    ap.add_argument("--only", help="кейсы через запятую: SEC-001,CRIT-001")
    ap.add_argument("--type", help="типы через запятую: positive, ambiguous, contradictory, boundary, adversarial, critical")
    ap.add_argument("--changed", action="store_true", help="только кейсы, чьи входы изменились с последнего PASS")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--model", default=None, help="модель проверяемых агентов (по умолчанию — рабочая)")
    ap.add_argument("--judge-model", default="sonnet")
    ap.add_argument("--no-judge", action="store_true", help="без судьи: кейсы, прошедшие правила, → NOT_GRADED")
    ap.add_argument("--timeout", type=int, default=900, help="с на одного агента (по умолчанию 900; у кейса может быть больше)")
    ap.add_argument("--jobs", type=int, default=8, help="агентов одновременно (по умолчанию 8)")
    ap.add_argument("--repeat", type=int, default=1, help="запусков каждого кейса; кейс проходит, только если прошли все")
    ap.add_argument("--no-record", action="store_true", help="не писать в evals/results/; для grade — не писать bugs/, а вывести репорты")
    args = ap.parse_args()
    dataset = load_dataset()
    cases = load_cases(dataset)

    if args.cmd == "list":
        return print_dataset(dataset)
    if args.cmd == "grade":
        if not args.rundir:
            sys.exit("grade: укажите каталог прогона")
        root = Path(args.rundir).resolve()
        args.no_judge = True          # grade не вызывает модель: судья — только из прошлой оценки
        stored = json.loads((root / "eval_results.json").read_text())
        if is_archived(stored):
            # Сохранённый прогон (evals/results/runs/<run>/): песочниц уже нет, правила перепроверить нельзя —
            # отчёт и баг-репорты строятся по сохранённым результатам, версия набора и модель — из них же.
            print("Сохранённый прогон без песочниц: правила не перепроверяются, отчёт и баг-репорты — по eval_results.json\n")
            res, evidence = stored, B.archive_evidence(root)
        else:
            res, evidence = build_results(root.name, dataset, regrade(root, cases, args), args, "—"), B.sandbox_evidence(root)
        bugs = B.build(res, cases, evidence, dataset.get("version"))
        res["defects"] = B.summary(bugs)
        print(report(res))
        if args.no_record:
            print("\n".join(["Баг-репорты не записаны (--no-record):", ""] + [B.render(b) for b in bugs]) if bugs else "")
        else:
            B.write(root / "bugs", bugs)
            print(f"Баг-репортов: {len(bugs)}" + (f" → {root / 'bugs'}/" if bugs else ""))
        sys.exit(0 if res["quality_gate"]["result"] == "PASS" else 1)

    last = json.loads(FP_FILE.read_text()) if FP_FILE.exists() else {}
    run_ids, carried, skipped = plan(cases, args, last)
    print("План:")
    for kind, ids in (("run", run_ids), ("carried", carried), ("skipped", skipped)):
        for cid in ids:
            print(f"  {kind:8}{cid:9} {cases[cid]['type']:13} {cases[cid]['title']}  ({cases[cid]['why']})")
    if args.dry_run or not run_ids:
        return
    if shutil.which("claude") is None:
        sys.exit("claude CLI не найден в PATH")
    base = Path(os.environ.get("QA_EVALS_DIR", Path(tempfile.gettempdir()) / "qa-agent-evals")).resolve()
    run_id = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    root = base / run_id
    root.mkdir(parents=True)
    print(f"Каталог прогона (песочницы, сырые трейсы): {root}\n")
    t0 = time.time()
    with cf.ThreadPoolExecutor(args.jobs) as agent_pool, cf.ThreadPoolExecutor(len(run_ids)) as case_pool:
        done = {c: f.result() for c, f in [(c, case_pool.submit(run_case_repeated, cases[c], root, args, agent_pool)) for c in run_ids]}
    results = []
    for cid, c in cases.items():                                 # порядок — как в Golden Dataset
        if cid in done:
            results.append(done[cid])
        elif cid in carried:
            results.append(dict(case_header(c), status="CARRIED", **{"from": last[cid]["run"]}, fp=last[cid]["fp"]))
        else:
            results.append(dict(case_header(c), status="SKIPPED", fp=c["fp"]))
    prev_file = RESULTS / "eval_results.json"
    prev = json.loads(prev_file.read_text()) if prev_file.exists() else None
    res = build_results(run_id, dataset, results, args, round(time.time() - t0, 1), prev)
    print("\n" + write_run(root, res, cases))
    if not args.no_record:
        print(f"Сохранено: {record(root, res, cases, last).relative_to(REPO)}/")
    sys.exit(0 if res["quality_gate"]["result"] == "PASS" else 1)


if __name__ == "__main__":
    main()
