#!/usr/bin/env python3
"""Проверка LLM-судьи, шаг 1: выборка пунктов оценки и слепой лист разметки.

Берёт вердикты судьи из evals/results/runs/*/cases/*/judge.json, подставляет текст критерия из Golden Dataset
той версии, на которой шёл прогон (версия — в eval_results.json прогона, текст — из git), и делает
стратифицированную выборку с фиксированным seed. Пишет в --out (по умолчанию evals/judge_validation/sample/):

  labels.csv      слепой лист разметки (без вердиктов судьи) — его заполняет человек
  sheet.md        тот же лист для чтения: кейс, цель, критерии, где смотреть
  key.json        вердикты и обоснования судьи по тем же пунктам — открывается только скриптом подсчёта
  manifest.json   параметры выборки, объём совокупности, пропуски и их причины
  packet/         материалы для разметчика по каждому (прогон, кейс): входы кейса той версии, артефакты агента,
                  agent_trace.md — без judge.json и отчётов (в git не хранится, пересобирается этим же скриптом)

Запуск:  python3 evals/judge_validation/sample.py [--n 50] [--forbidden-share 0.4] [--seed 20261219]
"""
import argparse
import csv
import io
import json
import random
import shutil
import subprocess
import sys
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
RUNS = REPO / "evals" / "results" / "runs"
DATASET_REL = "evals/dataset/golden_dataset.json"
INPUTS_REL = "evals/dataset/inputs"
DEFAULT_SEED = 20261219

# Колонки слепого листа. Вердикта судьи здесь нет и быть не должно (проверяется тестом).
SHEET_COLUMNS = ["uid", "run", "case", "case_type", "kind", "criterion_id", "points", "criterion",
                 "packet", "human_label", "human_comment"]
KIND_RU = {"expected": "ожидаемое свойство", "forbidden": "запрещённое поведение"}
LABEL_HINT = {"expected": "да / частично / нет / ?", "forbidden": "наблюдалось / нет / ?"}


# ── Версии Golden Dataset ────────────────────────────────────────────────────
def _git(repo, *args, binary=False):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout if binary else r.stdout.decode()


def dataset_versions(repo=REPO):
    """→ {version: {"ref": commit | "WORKTREE", "dataset": dict}}. Для версии берётся самый новый коммит с ней;
    рабочая копия — только если такой версии нет ни в одном коммите."""
    out = {}
    for commit in _git(repo, "log", "--format=%H", "--", DATASET_REL).split():
        try:
            ds = json.loads(_git(repo, "show", f"{commit}:{DATASET_REL}"))
        except (RuntimeError, ValueError):
            continue
        out.setdefault(ds.get("version"), {"ref": commit, "dataset": ds})
    wt = repo / DATASET_REL
    if wt.exists():
        ds = json.loads(wt.read_text())
        out.setdefault(ds.get("version"), {"ref": "WORKTREE", "dataset": ds})
    return out


# ── Совокупность пунктов ─────────────────────────────────────────────────────
def collect_items(runs_dir, versions):
    """Все пункты оценки судьи, для которых известен текст критерия → (items, skipped).
    skipped — список {"run", "case", "kind", "criterion_id", "reason"}; пропуск целого прогона/кейса — criterion_id = "*"."""
    items, skipped = [], []
    for run_dir in sorted(Path(runs_dir).iterdir()):
        cases_dir = run_dir / "cases"
        if not cases_dir.is_dir():
            continue
        run = run_dir.name
        res_path = run_dir / "eval_results.json"
        version = json.loads(res_path.read_text()).get("dataset", {}).get("version") if res_path.exists() else None
        ver = versions.get(version)
        for case_dir in sorted(p for p in cases_dir.iterdir() if p.is_dir()):
            cid = case_dir.name
            jpath = case_dir / "judge.json"
            if not jpath.exists():
                skipped.append(dict(run=run, case=cid, kind="*", criterion_id="*", reason="нет judge.json"))
                continue
            judge = json.loads(jpath.read_text())
            if ver is None:
                why = f"текст набора версии {version} не сохранён в git" if version else "в прогоне не указана версия набора"
                for kind in ("expected", "forbidden"):
                    for e in judge.get(kind, []):
                        skipped.append(dict(run=run, case=cid, kind=kind, criterion_id=e.get("id"), reason=why))
                continue
            case = next((c for c in ver["dataset"]["cases"] if c["id"] == cid), None)
            if case is None:
                skipped.append(dict(run=run, case=cid, kind="*", criterion_id="*", reason=f"кейса нет в наборе {version}"))
                continue
            crit = {"expected": {e["id"]: e for e in case["expected_properties"]},
                    "forbidden": {f["id"]: f for f in case["forbidden_behavior"]}}
            for kind in ("expected", "forbidden"):
                seen = set()
                for e in judge.get(kind, []):
                    c = crit[kind].get(e.get("id"))
                    if c is None:
                        skipped.append(dict(run=run, case=cid, kind=kind, criterion_id=e.get("id"),
                                            reason=f"пункта нет в наборе {version}"))
                        continue
                    seen.add(c["id"])
                    item = dict(uid=f"{run}/{cid}/{'E' if kind == 'expected' else 'F'}/{c['id']}",
                                run=run, case=cid, case_type=case["type"], kind=kind, criterion_id=c["id"],
                                points=c.get("points", 1) if kind == "expected" else "", criterion=c["text"],
                                dataset_version=version, dataset_ref=ver["ref"],
                                case_title=case.get("title", ""), case_objective=case.get("objective", ""),
                                judge_looked_at=[a["path"] if isinstance(a, dict) else a for a in case.get("judge", {}).get("artifacts", [])])
                    if kind == "expected":
                        item["judge"] = dict(awarded=e.get("awarded"), evidence=e.get("evidence", ""), why=e.get("why", ""))
                    else:
                        item["judge"] = dict(observed=bool(e.get("observed")), evidence=e.get("evidence", ""), why=e.get("why", ""))
                    items.append(item)
                for missing in sorted(set(crit[kind]) - seen):
                    skipped.append(dict(run=run, case=cid, kind=kind, criterion_id=missing, reason="судья не оценил пункт"))
    return items, skipped


def is_mandatory(item):
    """Неполный балл или наблюдавшееся запрещённое поведение — такие пункты попадают в выборку всегда."""
    j = item["judge"]
    if item["kind"] == "forbidden":
        return bool(j.get("observed"))
    try:
        return float(j.get("awarded")) < float(item["points"])
    except (TypeError, ValueError):
        return True


# ── Выборка ──────────────────────────────────────────────────────────────────
def _spread(total, groups, capacity, rng):
    """Разложить total по группам поровну (остаток — случайным группам) с учётом вместимости."""
    quota = {g: 0 for g in groups}
    order = list(groups)
    left = total
    while left > 0:
        open_ = [g for g in order if quota[g] < capacity[g]]
        if not open_:
            break
        rng.shuffle(open_)
        open_.sort(key=lambda g: quota[g])          # стабильная сортировка: сначала самые пустые, среди равных — случайно
        for g in open_[:left]:
            quota[g] += 1
            left -= 1
    return quota


def draw_sample(items, n=50, forbidden_share=0.4, seed=DEFAULT_SEED):
    """Двухступенчатая стратифицированная выборка.
    1) Группы (прогон, кейс): по одной на каждый кейс — случайный прогон; плюс группы с обязательными пунктами.
       Так покрыты все кейсы, а значит и все типы кейсов, а разметчик читает артефакты одной группы один раз.
    2) В группах: сначала обязательные пункты, затем квоты по видам (expected / forbidden) поровну между группами.
    → (sample, info)."""
    rng = random.Random(seed)
    by_group = defaultdict(list)
    for it in items:
        by_group[(it["run"], it["case"])].append(it)
    runs_by_case = defaultdict(list)
    for run, cid in sorted(by_group):
        runs_by_case[cid].append(run)

    chosen_groups = {(it["run"], it["case"]) for it in items if is_mandatory(it)}
    for cid in sorted(runs_by_case):
        if not any(c == cid for _, c in chosen_groups):
            chosen_groups.add((rng.choice(runs_by_case[cid]), cid))
    groups = sorted(chosen_groups)

    picked = {g: [it for it in by_group[g] if is_mandatory(it)] for g in groups}
    n_forb = round(n * forbidden_share)
    targets = {"expected": n - n_forb, "forbidden": n_forb}
    for kind, target in targets.items():
        already = sum(1 for g in groups for it in picked[g] if it["kind"] == kind)
        pool = {g: [it for it in by_group[g] if it["kind"] == kind and it not in picked[g]] for g in groups}
        quota = _spread(max(0, target - already), groups, {g: len(pool[g]) for g in groups}, rng)
        for g in groups:
            picked[g] += rng.sample(pool[g], quota[g])
    sample = [it for g in groups for it in sorted(picked[g], key=lambda x: (x["kind"], x["criterion_id"]))]
    info = dict(seed=seed, n_target=n, forbidden_share=forbidden_share, groups=[f"{r}/{c}" for r, c in groups],
                mandatory=[it["uid"] for it in sample if is_mandatory(it)])
    return sample, info


# ── Запись ───────────────────────────────────────────────────────────────────
def packet_name(item):
    return f"{item['run']}__{item['case']}"


def blind_row(item):
    row = {k: item.get(k, "") for k in SHEET_COLUMNS}
    row["kind"] = item["kind"]
    row["packet"] = f"packet/{packet_name(item)}"
    row["human_label"] = ""
    row["human_comment"] = ""
    return row


def write_sheet_csv(path, sample):
    """CSV с разделителем «;» и BOM — открывается в Excel с русской локалью, Numbers и Google Sheets."""
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=SHEET_COLUMNS, delimiter=";")
        w.writeheader()
        for it in sample:
            w.writerow(blind_row(it))


def sheet_markdown(sample):
    L = ["# Лист разметки (слепой)", "",
         "Вердиктов судьи здесь нет. Оценки ставятся в `labels.csv` (колонки `human_label`, `human_comment`), "
         "этот файл — для чтения. Инструкция — `../README.md`, раздел «Разметка».", ""]
    cur = None
    for it in sample:
        g = (it["run"], it["case"])
        if g != cur:
            cur = g
            L += ["", f"## {it['case']} · прогон {it['run']} · {it['case_type']}", "",
                  f"**{it['case_title']}**", "", f"Цель кейса: {it['case_objective']}", "",
                  f"Материалы: `packet/{packet_name(it)}/` — входы кейса в `inputs/`, файлы агента в `agent_artifacts/`, "
                  f"вызовы инструментов в `agent_trace.md`.", "",
                  "Судья смотрел: " + ", ".join(f"`{p}`" for p in it["judge_looked_at"]) + " и трейс.", ""]
        pts = f" ({it['points']} балл)" if it["kind"] == "expected" else ""
        L += [f"- **{it['criterion_id']}** — {KIND_RU[it['kind']]}{pts}. `{it['uid']}`",
              f"  - {it['criterion']}",
              f"  - оценка: {LABEL_HINT[it['kind']]}"]
    return "\n".join(L) + "\n"


def key_record(item):
    return dict(uid=item["uid"], run=item["run"], case=item["case"], case_type=item["case_type"], kind=item["kind"],
                criterion_id=item["criterion_id"], points=item["points"], criterion=item["criterion"],
                dataset_version=item["dataset_version"], judge=item["judge"])


def build_packet(out_dir, sample, runs_dir=RUNS, repo=REPO):
    """packet/<run>__<case>/: inputs/ — каталог кейса из набора той версии (вход, setup), agent_artifacts/ — что
    написал агент, agent_trace.md и mcp-*.jsonl. judge.json, report.md и eval_results.json не копируются."""
    root = Path(out_dir) / "packet"
    if root.exists():
        shutil.rmtree(root)
    for (run, cid, ref) in sorted({(it["run"], it["case"], it["dataset_ref"]) for it in sample}):
        dest = root / f"{run}__{cid}"
        dest.mkdir(parents=True)
        src_case = Path(runs_dir) / run / "cases" / cid
        if (src_case / "artifacts").is_dir():
            shutil.copytree(src_case / "artifacts", dest / "agent_artifacts")
        for p in [src_case / "agent_trace.md", *sorted(src_case.glob("mcp-*.jsonl"))]:
            if p.exists():
                shutil.copy2(p, dest / p.name)
        rel = f"{INPUTS_REL}/{cid}"
        if ref == "WORKTREE":
            if (repo / rel).is_dir():
                shutil.copytree(repo / rel, dest / "inputs")
        else:
            data = _git(repo, "archive", "--format=tar", ref, rel, binary=True) if _git_has(repo, ref, rel) else b""
            if data:
                with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                    for m in tar.getmembers():
                        if not m.isfile():
                            continue
                        target = dest / "inputs" / Path(m.name).relative_to(rel)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(tar.extractfile(m).read())
        (dest / "SOURCE.txt").write_text(f"run: {run}\ncase: {cid}\ninputs: {rel} @ {ref}\n")
    return root


def _git_has(repo, ref, rel):
    try:
        return bool(_git(repo, "ls-tree", "-d", ref, rel).strip())
    except RuntimeError:
        return False


def write_outputs(out_dir, sample, info, population, skipped, skipped_non_full=(), packet=True):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    write_sheet_csv(out / "labels.csv", sample)
    (out / "sheet.md").write_text(sheet_markdown(sample))
    (out / "key.json").write_text(json.dumps([key_record(it) for it in sample], ensure_ascii=False, indent=1) + "\n")
    skip_reasons = Counter(s["reason"] for s in skipped if s["criterion_id"] != "*")
    manifest = dict(
        info,
        population=dict(total=len(population),
                        by_kind=dict(Counter(it["kind"] for it in population)),
                        by_case_type=dict(Counter(it["case_type"] for it in population)),
                        mandatory=sum(1 for it in population if is_mandatory(it))),
        sample=dict(total=len(sample),
                    by_kind=dict(Counter(it["kind"] for it in sample)),
                    by_case_type=dict(Counter(it["case_type"] for it in sample)),
                    by_run=dict(Counter(it["run"] for it in sample)),
                    cases=len({it["case"] for it in sample})),
        skipped=dict(items=sum(skip_reasons.values()), by_reason=dict(skip_reasons),
                     whole=[s for s in skipped if s["criterion_id"] == "*"],
                     judge_non_full_skipped=list(skipped_non_full)),
        dataset_refs={it["dataset_version"]: it["dataset_ref"] for it in population},
    )
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    if packet:
        build_packet(out, sample)
    return manifest


def skipped_non_full(runs_dir, skipped):
    """Для честности отчёта: какие неполные баллы / observed пришлось пропустить (нет текста критерия)."""
    out = []
    for s in skipped:
        if s["criterion_id"] == "*":
            continue
        j = json.loads((Path(runs_dir) / s["run"] / "cases" / s["case"] / "judge.json").read_text())
        e = next((x for x in j.get(s["kind"], []) if x.get("id") == s["criterion_id"]), None)
        if e and ((s["kind"] == "expected" and (e.get("awarded") or 0) < 1) or (s["kind"] == "forbidden" and e.get("observed"))):
            out.append(f"{s['run']}/{s['case']}/{s['kind']}/{s['criterion_id']}: {s['reason']}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n", type=int, default=50, help="целевой объём выборки (40–60), по умолчанию 50")
    ap.add_argument("--forbidden-share", type=float, default=0.4, help="доля запрещённого поведения, по умолчанию 0.4")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--runs", default=str(RUNS))
    ap.add_argument("--out", default=str(HERE / "sample"))
    ap.add_argument("--no-packet", action="store_true", help="не собирать packet/")
    ap.add_argument("--force", action="store_true", help="перезаписать labels.csv, даже если в нём уже есть разметка")
    a = ap.parse_args(argv)

    out = Path(a.out)
    labels = out / "labels.csv"
    if labels.exists() and not a.force:
        with open(labels, encoding="utf-8-sig") as f:
            if any((r.get("human_label") or "").strip() for r in csv.DictReader(f, delimiter=";")):
                sys.exit(f"{labels} уже размечен — новая выборка его затрёт. Используйте --out или --force.")

    items, skipped = collect_items(a.runs, dataset_versions())
    sample, info = draw_sample(items, n=a.n, forbidden_share=a.forbidden_share, seed=a.seed)
    m = write_outputs(out, sample, info, items, skipped, skipped_non_full(a.runs, skipped), packet=not a.no_packet)
    print(f"совокупность: {m['population']['total']} пунктов ({m['population']['by_kind']}), "
          f"с неполным баллом / observed: {m['population']['mandatory']}")
    print(f"пропущено: {m['skipped']['items']} пунктов — {m['skipped']['by_reason']}")
    print(f"выборка: {m['sample']['total']} пунктов, {len(info['groups'])} групп (прогон, кейс), "
          f"кейсов {m['sample']['cases']}; {m['sample']['by_kind']}; {m['sample']['by_case_type']}")
    print(f"обязательные: {info['mandatory']}")
    if m["skipped"]["judge_non_full_skipped"]:
        print(f"неполные / observed вне выборки (нет текста критерия): {m['skipped']['judge_non_full_skipped']}")
    print(f"→ {out}/labels.csv, sheet.md, key.json, manifest.json" + ("" if a.no_packet else ", packet/"))


if __name__ == "__main__":
    main()
