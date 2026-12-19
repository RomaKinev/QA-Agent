#!/usr/bin/env python3
"""Свод результатов пилота QA-Agent по заполненным формам (docs/pilot/feedback-form.md).

Читает три CSV из каталога данных пилота (по умолчанию docs/pilot/data/):
  feedback_items.csv   — оценка каждой находки ISS-n, задачи T-n и кейса TC-n агента;
  manual_issues.csv    — проблемы, найденные человеком в слепом ручном ревью, и совпадение с ISS-n агента;
  feedback_overall.csv — по странице и оценщику: время ручного ревью / тест-дизайна, время разбора отчёта, готовность использовать.

Считает: точность глазами практиков (доля полезных, доля ложных срабатываний) с 95% доверительным интервалом Уилсона,
долю полезных проблем, которые человек бы пропустил (самооценка и объективно — по слепому ручному ревью),
пересечение ручного ревью и агента, сэкономленное время, итог по задачам и кейсам, согласие оценщиков, готовность.

Запуск:  python3 scripts/pilot_summary.py [--data docs/pilot/data] [--out docs/pilot/results.md] [--json out.json]
Ошибки заполнения выводятся с номером строки; при ошибках код возврата 1 (свод не пишется без --force).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ITEM_TYPES = {"ISS", "TASK", "CASE"}
VERDICTS = {"useful", "not_useful", "false_positive"}
FIND = {"yes", "no", "unsure"}
ROLES = {"analyst", "tester", "dev", "other"}
SEVERITIES = {"Blocker", "Major", "Minor", ""}
READY = {"yes": 4, "rather_yes": 3, "rather_no": 2, "no": 1}
ID_RE = {"ISS": re.compile(r"^ISS-\d+$"), "TASK": re.compile(r"^T-\d+$"), "CASE": re.compile(r"^TC-\d+$")}

ITEM_COLS = ["page", "run_id", "reviewer", "role", "item_type", "item_id", "severity", "verdict",
             "would_find_myself", "minutes_saved", "comment"]
MANUAL_COLS = ["page", "reviewer", "manual_id", "severity", "summary", "matched_iss"]
OVERALL_COLS = ["page", "reviewer", "role", "manual_review_minutes", "manual_test_design_minutes",
                "manual_test_design_estimated", "agent_output_minutes", "ready_to_use", "comment"]


class FormError(Exception):
    pass


def read_csv(path: Path, cols: list[str], errors: list[str]) -> list[dict]:
    if not path.exists():
        errors.append(f"{path.name}: файл не найден")
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        missing = [c for c in cols if c not in (rd.fieldnames or [])]
        if missing:
            errors.append(f"{path.name}: нет колонок {', '.join(missing)}")
            return []
        rows = []
        for n, r in enumerate(rd, start=2):  # строка 1 — заголовок
            r = {k: (v or "").strip() for k, v in r.items() if k}
            if not any(r.values()) or r.get("page", "").startswith("#"):
                continue  # пустые строки и строки-комментарии шаблона
            r["_line"] = f"{path.name}:{n}"
            rows.append(r)
        return rows


def num(v: str, where: str, errors: list[str], required: bool = True) -> float | None:
    if v == "":
        if required:
            errors.append(f"{where}: пустое число")
        return None
    try:
        x = float(v.replace(",", "."))
    except ValueError:
        errors.append(f"{where}: «{v}» — не число")
        return None
    if x < 0:
        errors.append(f"{where}: отрицательное число {v}")
        return None
    return x


def validate_items(rows: list[dict], errors: list[str]) -> list[dict]:
    seen = set()
    ok = []
    for r in rows:
        w = r["_line"]
        bad = False
        t = r["item_type"].upper()
        r["item_type"] = t
        if t not in ITEM_TYPES:
            errors.append(f"{w}: item_type «{r['item_type']}» — ожидается ISS | TASK | CASE"); bad = True
        elif not ID_RE[t].match(r["item_id"]):
            errors.append(f"{w}: item_id «{r['item_id']}» не похож на ID для {t}"); bad = True
        if r["verdict"] not in VERDICTS:
            errors.append(f"{w}: verdict «{r['verdict']}» — ожидается useful | not_useful | false_positive"); bad = True
        if r["would_find_myself"] not in FIND:
            errors.append(f"{w}: would_find_myself «{r['would_find_myself']}» — ожидается yes | no | unsure"); bad = True
        if r["role"] not in ROLES:
            errors.append(f"{w}: role «{r['role']}» — ожидается analyst | tester | dev | other"); bad = True
        if r["severity"] not in SEVERITIES:
            errors.append(f"{w}: severity «{r['severity']}» — Blocker | Major | Minor или пусто"); bad = True
        if not r["page"] or not r["reviewer"]:
            errors.append(f"{w}: page и reviewer обязательны"); bad = True
        m = num(r["minutes_saved"], f"{w} minutes_saved", errors, required=False)
        r["minutes_saved"] = m or 0.0
        if r["verdict"] == "false_positive" and m:
            errors.append(f"{w}: ложное срабатывание не может экономить время (minutes_saved={m:g})"); bad = True
        key = (r["page"], r["reviewer"], r["item_type"], r["item_id"])
        if key in seen:
            errors.append(f"{w}: повтор оценки {r['item_id']} тем же оценщиком на той же странице"); bad = True
        seen.add(key)
        if not bad:
            ok.append(r)
    return ok


def validate_manual(rows: list[dict], errors: list[str]) -> list[dict]:
    ok = []
    for r in rows:
        w = r["_line"]
        bad = False
        if not r["page"] or not r["reviewer"] or not r["manual_id"]:
            errors.append(f"{w}: page, reviewer и manual_id обязательны"); bad = True
        if r["severity"] not in SEVERITIES:
            errors.append(f"{w}: severity «{r['severity']}» — Blocker | Major | Minor или пусто"); bad = True
        ids = [x.strip() for x in re.split(r"[;, ]+", r["matched_iss"]) if x.strip()]
        for x in ids:
            if not ID_RE["ISS"].match(x):
                errors.append(f"{w}: matched_iss «{x}» — ожидается ISS-n (несколько — через ;)"); bad = True
        r["matched"] = ids
        if not bad:
            ok.append(r)
    return ok


def validate_overall(rows: list[dict], errors: list[str]) -> list[dict]:
    ok = []
    for r in rows:
        w = r["_line"]
        bad = False
        if r["role"] not in ROLES:
            errors.append(f"{w}: role «{r['role']}» — ожидается analyst | tester | dev | other"); bad = True
        if r["ready_to_use"] not in READY:
            errors.append(f"{w}: ready_to_use «{r['ready_to_use']}» — yes | rather_yes | rather_no | no"); bad = True
        for c in ("manual_review_minutes", "manual_test_design_minutes", "agent_output_minutes"):
            r[c] = num(r[c], f"{w} {c}", errors, required=False)
        if r["manual_test_design_estimated"] not in ("yes", "no", ""):
            errors.append(f"{w}: manual_test_design_estimated — yes | no или пусто"); bad = True
        if not bad:
            ok.append(r)
    return ok


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% доверительный интервал Уилсона для доли k/n — корректен и на малых выборках пилота."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def share(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "value": round(k / n, 3) if n else None, "ci95": [round(lo, 3), round(hi, 3)]}


def cohen_kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Каппа Коэна для двух оценщиков по одним и тем же элементам."""
    n = len(pairs)
    if n == 0:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return 1.0 if pe == 1 else round((po - pe) / (1 - pe), 3)


def majority(verdicts: list[str]) -> str:
    """Вердикт элемента по всем оценщикам: большинство; ничья → более строгий (false_positive > not_useful > useful)."""
    c = Counter(verdicts)
    top = max(c.values())
    for v in ("false_positive", "not_useful", "useful"):
        if c[v] == top:
            return v
    return verdicts[0]


def item_block(items: list[dict], t: str) -> dict:
    rs = [r for r in items if r["item_type"] == t]
    n = len(rs)
    useful = sum(r["verdict"] == "useful" for r in rs)
    fp = sum(r["verdict"] == "false_positive" for r in rs)
    by_item = defaultdict(list)
    for r in rs:
        by_item[(r["page"], r["item_id"])].append(r)
    maj = {k: majority([r["verdict"] for r in v]) for k, v in by_item.items()}
    out = {
        "ratings": n,
        "items": len(by_item),
        "precision_ratings": share(useful, n),
        "false_positive_ratings": share(fp, n),
        "precision_items": share(sum(v == "useful" for v in maj.values()), len(maj)),
        "false_positive_items": share(sum(v == "false_positive" for v in maj.values()), len(maj)),
        "minutes_saved": round(sum(r["minutes_saved"] for r in rs), 1),
    }
    u = [r for r in rs if r["verdict"] == "useful"]
    out["useful_would_miss"] = share(sum(r["would_find_myself"] == "no" for r in u), len(u))
    out["useful_unsure"] = sum(r["would_find_myself"] == "unsure" for r in u)
    if t == "ISS":
        sev = {}
        for s in ("Blocker", "Major", "Minor"):
            ss = [r for r in rs if r["severity"] == s]
            if ss:
                sev[s] = share(sum(r["verdict"] == "useful" for r in ss), len(ss))
        out["precision_by_severity"] = sev
    # согласие: пары оценок одного элемента двумя разными оценщиками
    pairs = [(v[0]["verdict"], v[1]["verdict"]) for v in by_item.values() if len(v) == 2]
    out["agreement"] = {"pairs": len(pairs),
                        "percent": round(sum(a == b for a, b in pairs) / len(pairs), 3) if pairs else None,
                        "cohen_kappa": cohen_kappa(pairs)}
    return out


def overlap_block(items: list[dict], manual: list[dict]) -> dict:
    """Пересечение слепого ручного ревью и агента по каждой странице, где было ручное ревью."""
    pages = sorted({r["page"] for r in manual})
    res = {"pages": pages, "per_page": {}}
    tot = Counter()
    for p in pages:
        m = [r for r in manual if r["page"] == p]
        matched_iss = {x for r in m for x in r["matched"]}
        iss = [r for r in items if r["page"] == p and r["item_type"] == "ISS"]
        useful_iss = {r["item_id"] for r in iss if r["verdict"] == "useful"}
        all_iss = {r["item_id"] for r in iss}
        row = {
            "manual_issues": len(m),
            "manual_found_by_agent": sum(bool(r["matched"]) for r in m),
            "agent_iss_rated": len(all_iss),
            "agent_useful_iss": len(useful_iss),
            "agent_useful_only": len(useful_iss - matched_iss),
            "matched_but_not_rated": sorted(matched_iss - all_iss),
        }
        res["per_page"][p] = row
        for k in ("manual_issues", "manual_found_by_agent", "agent_useful_iss", "agent_useful_only"):
            tot[k] += row[k]
    union = tot["manual_issues"] + tot["agent_useful_only"]
    res["agent_recall_of_manual"] = share(tot["manual_found_by_agent"], tot["manual_issues"])
    res["useful_agent_only_share"] = share(tot["agent_useful_only"], tot["agent_useful_iss"])
    res["manual_share_of_union"] = share(tot["manual_issues"], union)
    res["agent_share_of_union"] = share(tot["manual_found_by_agent"] + tot["agent_useful_only"], union)
    res["totals"] = dict(tot)
    return res


def time_block(items: list[dict], overall: list[dict]) -> dict:
    rev = [r["manual_review_minutes"] for r in overall if r["manual_review_minutes"] is not None]
    agent = [r["agent_output_minutes"] for r in overall if r["agent_output_minutes"] is not None]
    td = [r for r in overall if r["manual_test_design_minutes"] is not None]
    pages = sorted({r["page"] for r in overall} | {r["page"] for r in items})
    return {
        "pages": len(pages),
        "manual_review_minutes_total": round(sum(rev), 1),
        "manual_review_minutes_per_page": round(sum(rev) / len(rev), 1) if rev else None,
        "agent_output_minutes_total": round(sum(agent), 1),
        "manual_test_design_minutes_measured": round(sum(r["manual_test_design_minutes"] for r in td if r["manual_test_design_estimated"] != "yes"), 1),
        "manual_test_design_minutes_estimated": round(sum(r["manual_test_design_minutes"] for r in td if r["manual_test_design_estimated"] == "yes"), 1),
        "minutes_saved_reported": round(sum(r["minutes_saved"] for r in items), 1),
        "minutes_saved_net": round(sum(r["minutes_saved"] for r in items) - sum(agent), 1),
    }


def ready_block(overall: list[dict]) -> dict:
    c = Counter(r["ready_to_use"] for r in overall)
    pos = c["yes"] + c["rather_yes"]
    by_role = {}
    for role in sorted({r["role"] for r in overall}):
        rs = [r for r in overall if r["role"] == role]
        by_role[role] = share(sum(r["ready_to_use"] in ("yes", "rather_yes") for r in rs), len(rs))
    return {"answers": dict(c), "positive": share(pos, len(overall)), "by_role": by_role}


def summarize(data_dir: Path) -> tuple[dict, list[str]]:
    errors: list[str] = []
    items = validate_items(read_csv(data_dir / "feedback_items.csv", ITEM_COLS, errors), errors)
    manual = validate_manual(read_csv(data_dir / "manual_issues.csv", MANUAL_COLS, errors), errors)
    overall = validate_overall(read_csv(data_dir / "feedback_overall.csv", OVERALL_COLS, errors), errors)
    res = {
        "pages": sorted({r["page"] for r in items + overall}),
        "reviewers": sorted({r["reviewer"] for r in items + overall}),
        "issues": item_block(items, "ISS"),
        "tasks": item_block(items, "TASK"),
        "cases": item_block(items, "CASE"),
        "overlap": overlap_block(items, manual),
        "time": time_block(items, overall),
        "readiness": ready_block(overall),
    }
    return res, errors


def pct(s: dict) -> str:
    if not s or not s.get("n"):
        return "— (нет данных)"
    return f"{s['value'] * 100:.0f}% ({s['k']}/{s['n']}; 95% ДИ {s['ci95'][0] * 100:.0f}–{s['ci95'][1] * 100:.0f}%)"


def render(res: dict) -> str:
    L = ["# Пилот QA-Agent — свод результатов", "",
         "Сгенерировано `scripts/pilot_summary.py` по формам в `docs/pilot/data/` — не править руками.", "",
         f"Страниц: **{len(res['pages'])}** · оценщиков: **{len(res['reviewers'])}**", ""]
    iss = res["issues"]
    L += ["## 1. Проблемы в требованиях (ISS-n)", "",
          f"- Оценок: {iss['ratings']} по {iss['items']} находкам",
          f"- Точность глазами практиков (доля «полезно» среди оценок): **{pct(iss['precision_ratings'])}**",
          f"- То же по находке (вердикт большинства оценщиков, ничья — строже): {pct(iss['precision_items'])}",
          f"- Ложные срабатывания: {pct(iss['false_positive_ratings'])}",
          f"- Полезные находки, которые оценщик сам бы не нашёл (самооценка): **{pct(iss['useful_would_miss'])}**; «не уверен» — {iss['useful_unsure']}"]
    for s, v in iss.get("precision_by_severity", {}).items():
        L.append(f"- Точность для {s}: {pct(v)}")
    ag = iss["agreement"]
    if ag["pairs"]:
        L.append(f"- Согласие двух оценщиков: {ag['percent'] * 100:.0f}% на {ag['pairs']} находках, каппа Коэна {ag['cohen_kappa']}")
    ov = res["overlap"]
    L += ["", "## 2. Сравнение со слепым ручным ревью", ""]
    if ov["pages"]:
        L += ["| Страница | Проблем у человека | Из них нашёл агент | Полезных ISS агента | Только у агента |", "|---|---|---|---|---|"]
        for p, r in ov["per_page"].items():
            L.append(f"| {p} | {r['manual_issues']} | {r['manual_found_by_agent']} | {r['agent_useful_iss']} | {r['agent_useful_only']} |")
        L += ["",
              f"- Агент нашёл из проблем человека: **{pct(ov['agent_recall_of_manual'])}**",
              f"- Полезные находки агента, которых не было в ручном ревью: **{pct(ov['useful_agent_only_share'])}**",
              f"- Доля объединённого множества проблем (ручные + полезные только у агента): человек {pct(ov['manual_share_of_union'])}, агент {pct(ov['agent_share_of_union'])}"]
        nr = {p: r["matched_but_not_rated"] for p, r in ov["per_page"].items() if r["matched_but_not_rated"]}
        if nr:
            L.append(f"- Внимание: ISS из ручного сопоставления без оценки в feedback_items: {nr}")
    else:
        L.append("Слепое ручное ревью не проводилось — сравнение только по самооценке «нашёл бы сам».")
    for key, title in (("tasks", "3. Задачи (T-n)"), ("cases", "4. Тест-кейсы (TC-n)")):
        b = res[key]
        L += ["", f"## {title}", "",
              f"- Оценок: {b['ratings']} по {b['items']} элементам",
              f"- Полезны: **{pct(b['precision_ratings'])}** · ложные / ошибочные: {pct(b['false_positive_ratings'])}",
              f"- Полезные, которые оценщик сам бы не сделал / не учёл: {pct(b['useful_would_miss'])}",
              f"- Сэкономлено по оценкам практиков: {b['minutes_saved']:g} мин"]
    t = res["time"]
    L += ["", "## 5. Время", "",
          f"- Ручное ревью: {t['manual_review_minutes_total']:g} мин всего, {t['manual_review_minutes_per_page'] or '—'} мин на страницу и оценщика",
          f"- Ручной тест-дизайн: измерено {t['manual_test_design_minutes_measured']:g} мин, оценено (не измерено) {t['manual_test_design_minutes_estimated']:g} мин",
          f"- Разбор вывода агента: {t['agent_output_minutes_total']:g} мин",
          f"- Сэкономлено по оценкам практиков: {t['minutes_saved_reported']:g} мин; за вычетом разбора вывода агента: **{t['minutes_saved_net']:g} мин**"]
    r = res["readiness"]
    L += ["", "## 6. Готовность использовать", "",
          f"- «Да» или «скорее да»: **{pct(r['positive'])}** · ответы: " + ", ".join(f"{k} — {v}" for k, v in sorted(r["answers"].items()))]
    for role, s in r["by_role"].items():
        L.append(f"- {role}: {pct(s)}")
    L += ["", "Доли с 95% доверительным интервалом Уилсона: на выборке пилота интервалы широкие — это ориентир, а не измерение.", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=root / "docs/pilot/data")
    ap.add_argument("--out", type=Path, default=None, help="куда записать свод (markdown); без флага — в stdout")
    ap.add_argument("--json", type=Path, default=None, help="записать числа свода в JSON")
    ap.add_argument("--force", action="store_true", help="писать свод, даже если в формах есть ошибки (строки с ошибками пропускаются)")
    a = ap.parse_args(argv)
    res, errors = summarize(a.data)
    for e in errors:
        print(f"ERROR {e}", file=sys.stderr)
    if errors and not a.force:
        print(f"{len(errors)} ошибок в формах — исправьте или запустите с --force", file=sys.stderr)
        return 1
    md = render(res)
    if a.out:
        a.out.write_text(md, encoding="utf-8")
        print(f"→ {a.out}")
    else:
        print(md)
    if a.json:
        a.json.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
