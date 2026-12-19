#!/usr/bin/env python3
"""Проверка LLM-судьи, шаг 4 (платный, по согласию): второй судья на тех же группах выборки.

Для каждой группы (прогон, кейс) из sample/key.json заново собирается песочница, которую видел первый судья:
входы и setup кейса из набора той версии (git), plant-файлы кейса и файлы, созданные агентом. Затем запускается
агент eval-judge той же редакции (из коммита версии набора) с другой моделью — тем же способом, что и в
evals/evaluator.py (claude_cmd, judge_prompt). Модель вызывается через CLI `claude`.

Пишет в sample/second_judge/<model>/:
  key.json      вердикты второго судьи по пунктам выборки (формат sample/key.json) — вход для agreement.py --second-judge
  groups/<run>__<case>/judge.json   полный вердикт по кейсу
  meta.json     модель, стоимость и время по группам

Запуск:  python3 evals/judge_validation/second_judge.py [--model claude-opus-5-5] [--jobs 5]
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import sample as sm  # noqa: E402
import evaluator as ev  # noqa: E402

JUDGE_REL = ".claude/agents/eval-judge.md"


def git_tree(ref, rel, dest):
    """Каталог rel из коммита ref (или рабочей копии) → dest. Возвращает True, если что-то скопировано."""
    import io
    import tarfile
    if ref == "WORKTREE":
        src = sm.REPO / rel
        if src.is_dir():
            shutil.copytree(src, dest, dirs_exist_ok=True)
            return True
        return False
    if not sm._git_has(sm.REPO, ref, rel):
        return False
    data = sm._git(sm.REPO, "archive", "--format=tar", ref, rel, binary=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for m in tar.getmembers():
            if m.isfile() and Path(m.name).name != ".DS_Store":
                t = Path(dest) / Path(m.name).relative_to(rel)
                t.parent.mkdir(parents=True, exist_ok=True)
                t.write_bytes(tar.extractfile(m).read())
    return True


def build_workspaces(root, case, ref, saved_case_dir):
    """Песочницы по запускам кейса, как в eval_runner: input/ → ws/input, setup/ и run.setup → ws, plant, затем
    файлы агента (сохранены раннером в cases/<id>/artifacts или cases/<id>/<run>/artifacts)."""
    inputs = root / "_inputs"
    if not inputs.exists():
        git_tree(ref, f"{sm.INPUTS_REL}/{case['id']}", inputs)
    info, by_setup = {}, {}
    for spec in case["runs"]:
        key = spec.get("setup") or ""
        if key in by_setup:                                  # одинаковая подготовка → общая песочница
            info[spec["name"]] = {"ws": by_setup[key]}
            continue
        ws = root / f"ws-{spec['name']}"
        ws.mkdir(parents=True)
        for sub in ["input", "setup", spec.get("setup")]:
            src = inputs / sub if sub else None
            if src and src.exists():
                shutil.copytree(src, ws / "input" if sub == "input" else ws, dirs_exist_ok=True)
        for rel, text in (case.get("plant") or {}).items():
            (ws / rel).parent.mkdir(parents=True, exist_ok=True)
            (ws / rel).write_text(text)
        by_setup[key] = ws
        info[spec["name"]] = {"ws": ws}
    for spec in case["runs"]:
        ws = info[spec["name"]]["ws"]
        for src in (saved_case_dir / spec["name"] / "artifacts", saved_case_dir / "artifacts"):
            if src.is_dir():
                shutil.copytree(src, ws / "artifacts", dirs_exist_ok=True)
                break
    return info


def result_meta(trace_jsonl):
    cost = None
    models = []
    p = Path(trace_jsonl)
    for line in (p.read_text(errors="replace").splitlines() if p.exists() else []):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "result":
            cost = e.get("total_cost_usd")
            models = list(e.get("modelUsage") or {})
    return cost, models


def judge_group(group, case, ref, runs_dir, tmp_root, model, timeout):
    run, cid = group
    root = tmp_root / f"{run}__{cid}"
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    info = build_workspaces(root, case, ref, Path(runs_dir) / run / "cases" / cid)
    jd = root / "judge"
    (jd / ".claude/agents").mkdir(parents=True)
    judge_md = (sm.REPO / JUDGE_REL).read_text() if ref == "WORKTREE" else sm._git(sm.REPO, "show", f"{ref}:{JUDGE_REL}")
    (jd / ".claude/agents/eval-judge.md").write_text(judge_md)
    trace = jd / "agent_trace.md"
    shutil.copy2(Path(runs_dir) / run / "cases" / cid / "agent_trace.md", trace)
    add_dirs = []
    for ws in sorted({str(i["ws"].resolve()) for i in info.values()}):
        add_dirs += ["--add-dir", ws]
    prompt = ev.judge_prompt(case, info, trace, jd / "judge.json")
    code, dur = ev.run_claude(ev.claude_cmd(prompt, "eval-judge", model, add_dirs), jd, jd / "trace.jsonl", timeout)
    cost, models = result_meta(jd / "trace.jsonl")
    out = dict(group=f"{run}/{cid}", exit=code, duration=dur, cost_usd=cost, models=models)
    try:
        data = json.loads((jd / "judge.json").read_text())
        ev.parse_judgement(case, data)                      # все пункты оценены
        out["judge"] = data
    except Exception as e:                                  # noqa: BLE001 — причина уходит в meta.json
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def key_from_judgements(key, judged):
    """sample/key.json + вердикты второго судьи по кейсам → key второго судьи (тот же формат, те же uid)."""
    out, missing = [], []
    for rec in key:
        j = judged.get(f"{rec['run']}/{rec['case']}")
        e = next((x for x in (j or {}).get(rec["kind"], []) if x.get("id") == rec["criterion_id"]), None)
        if e is None:
            missing.append(rec["uid"])
            continue
        if rec["kind"] == "expected":
            v = dict(awarded=e.get("awarded"), evidence=e.get("evidence", ""), why=e.get("why", ""))
        else:
            v = dict(observed=bool(e.get("observed")), evidence=e.get("evidence", ""), why=e.get("why", ""))
        out.append(dict(rec, judge=v))
    return out, missing


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--key", default=str(HERE / "sample" / "key.json"))
    ap.add_argument("--runs", default=str(sm.RUNS))
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--only", help="группы через запятую: <run>/<case>")
    a = ap.parse_args(argv)

    key = json.loads(Path(a.key).read_text())
    versions = sm.dataset_versions()
    groups = {}
    for rec in key:
        groups[(rec["run"], rec["case"])] = rec["dataset_version"]
    if a.only:
        want = {tuple(x.strip().split("/")) for x in a.only.split(",")}
        groups = {g: v for g, v in groups.items() if g in want}
    out_dir = HERE / "sample" / "second_judge" / a.model
    tmp_root = Path(os.environ.get("QA_JUDGE_VALIDATION_DIR") or Path(tempfile.gettempdir()) / "qa-judge-validation") / a.model
    tmp_root.mkdir(parents=True, exist_ok=True)

    def task(g):
        ver = versions[groups[g]]
        case = next(c for c in ver["dataset"]["cases"] if c["id"] == g[1])
        r = judge_group(g, case, ver["ref"], a.runs, tmp_root, a.model, a.timeout)
        print(f"{r['group']}: {'OK' if 'judge' in r else r.get('error')} · {r['duration']} с · ${r['cost_usd'] or 0:.3f}", flush=True)
        return r

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        results = list(pool.map(task, sorted(groups)))

    prev = {}
    if (out_dir / "meta.json").exists():                    # дозапуск --only: прежние группы сохраняются
        prev = {g["group"]: g for g in json.loads((out_dir / "meta.json").read_text())["groups"]}
    for r in results:
        prev[r["group"]] = {k: v for k, v in r.items() if k != "judge"}
        if "judge" in r:
            d = out_dir / "groups" / r["group"].replace("/", "__")
            d.mkdir(parents=True, exist_ok=True)
            (d / "judge.json").write_text(json.dumps(r["judge"], ensure_ascii=False, indent=1) + "\n")
    judged = {}
    for d in sorted((out_dir / "groups").glob("*")) if (out_dir / "groups").exists() else []:
        run, cid = d.name.split("__", 1)
        judged[f"{run}/{cid}"] = json.loads((d / "judge.json").read_text())
    key2, missing = key_from_judgements(key, judged)
    (out_dir / "key.json").write_text(json.dumps(key2, ensure_ascii=False, indent=1) + "\n")
    meta = dict(model=a.model, first_judge_model="sonnet", date=time.strftime("%Y-%m-%dT%H:%M:%S"),
                wall_seconds=round(time.time() - t0, 1), items=len(key2), items_missing=missing,
                cost_usd=round(sum(g.get("cost_usd") or 0 for g in prev.values()), 4),
                groups=sorted(prev.values(), key=lambda g: g["group"]))
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")
    print(f"пунктов: {len(key2)}, без оценки: {len(missing)}, стоимость ${meta['cost_usd']:.2f} → {out_dir}")
    if missing:
        sys.exit(1)


if __name__ == "__main__":
    main()
