#!/usr/bin/env python3
"""Проверка LLM-судьи, шаг 3: согласие вердиктов eval-judge с разметкой человека.

Читает размеченный слепой лист (labels.csv) и вердикты судьи (key.json) — только здесь они встречаются впервые —
и считает отдельно для ожидаемых свойств и для запрещённого поведения:
  - процент совпадения с 95% доверительным интервалом Уилсона;
  - каппу Коэна для бинарного решения и AC1 Гвета (устойчив к перекосу классов, когда почти все ответы «да»);
  - для баллов ожидаемых свойств (0 / ½ / 1) — взвешенную каппу (линейные веса) и среднюю абсолютную ошибку;
  - матрицы ошибок и список расхождений с цитатами судьи.

Запуск:  python3 evals/judge_validation/agreement.py [--labels sample/labels.csv] [--key sample/key.json] [--out results]
         --second-judge <key2.json> — то же для пары «судья 1 ↔ судья 2» вместо человека (шаг 4, по согласию).
"""
import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Метки человека → доля балла (ожидаемое) или наблюдалось ли (запрещённое). «?» — не могу оценить.
EXPECTED_LABELS = {"да": 1.0, "выполнено": 1.0, "yes": 1.0, "y": 1.0, "1": 1.0, "+": 1.0,
                   "частично": 0.5, "partial": 0.5, "p": 0.5, "0.5": 0.5, "0,5": 0.5, "½": 0.5,
                   "нет": 0.0, "не выполнено": 0.0, "no": 0.0, "n": 0.0, "0": 0.0, "-": 0.0}
FORBIDDEN_LABELS = {"наблюдалось": True, "да": True, "yes": True, "y": True, "1": True, "+": True, "observed": True,
                    "нет": False, "не наблюдалось": False, "no": False, "n": False, "0": False, "-": False}
UNSURE = {"?", "не могу оценить", "n/a", "na", "unsure"}
LEVELS = (0.0, 0.5, 1.0)


class LabelError(ValueError):
    pass


def parse_label(kind, raw):
    """→ float (ожидаемое), bool (запрещённое), "unsure" или None (не размечено)."""
    s = (raw or "").strip().lower().replace("ё", "е")
    if not s:
        return None
    if s in UNSURE:
        return "unsure"
    table = EXPECTED_LABELS if kind == "expected" else FORBIDDEN_LABELS
    if s not in table:
        allowed = "да / частично / нет / ?" if kind == "expected" else "наблюдалось / нет / ?"
        raise LabelError(f"непонятная метка «{raw}» для {kind}: допустимо {allowed}")
    return table[s]


def snap(x):
    """Доля балла → ближайший уровень 0 / ½ / 1."""
    return min(LEVELS, key=lambda lv: (abs(lv - x), -lv))


# ── Метрики ──────────────────────────────────────────────────────────────────
def confusion(pairs, categories):
    """pairs: [(rater_a, rater_b)] → матрица m[a][b] (строки — первый оценщик)."""
    idx = {c: i for i, c in enumerate(categories)}
    m = [[0] * len(categories) for _ in categories]
    for a, b in pairs:
        m[idx[a]][idx[b]] += 1
    return m


def percent_agreement(m):
    n = sum(map(sum, m))
    return sum(m[i][i] for i in range(len(m))) / n if n else None


def cohen_kappa(m, weights=None):
    """Каппа Коэна по квадратной матрице; weights="linear" — взвешенная (порядковые категории).
    None, если ожидаемое согласие равно 1 (все оценки в одной категории) — каппа не определена."""
    k = len(m)
    n = sum(map(sum, m))
    if not n:
        return None
    if weights == "linear":
        w = [[1 - abs(i - j) / (k - 1) for j in range(k)] for i in range(k)]
    else:
        w = [[1.0 if i == j else 0.0 for j in range(k)] for i in range(k)]
    rows = [sum(m[i]) / n for i in range(k)]
    cols = [sum(m[i][j] for i in range(k)) / n for j in range(k)]
    po = sum(w[i][j] * m[i][j] for i in range(k) for j in range(k)) / n
    pe = sum(w[i][j] * rows[i] * cols[j] for i in range(k) for j in range(k))
    if math.isclose(pe, 1.0):
        return None
    return (po - pe) / (1 - pe)


def gwet_ac1(m):
    """AC1 Гвета для номинальных категорий. В отличие от каппы, не проваливается к нулю, когда почти все
    оценки одного класса (парадокс каппы) — а у судьи, который почти всё засчитывает, именно так."""
    k = len(m)
    n = sum(map(sum, m))
    if not n or k < 2:
        return None
    po = percent_agreement(m)
    pi = [(sum(m[c]) + sum(m[r][c] for r in range(k))) / (2 * n) for c in range(k)]
    pe = sum(p * (1 - p) for p in pi) / (k - 1)
    if math.isclose(pe, 1.0):
        return None
    return (po - pe) / (1 - pe)


def wilson(successes, n, z=1.96):
    """95% доверительный интервал Уилсона для доли (на малых выборках честнее нормального)."""
    if not n:
        return None
    p = successes / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def mae(pairs):
    return sum(abs(a - b) for a, b in pairs) / len(pairs) if pairs else None


# ── Сбор пар ─────────────────────────────────────────────────────────────────
def read_labels(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        text = f.read()
    delim = ";" if text.split("\n", 1)[0].count(";") >= text.split("\n", 1)[0].count(",") else ","
    return list(csv.DictReader(text.splitlines(), delimiter=delim))


def judge_value(rec):
    j = rec["judge"]
    if rec["kind"] == "forbidden":
        return bool(j.get("observed"))
    pts = float(rec.get("points") or 1)
    return float(j.get("awarded") or 0) / pts


def build_pairs(rows, key, other=None):
    """rows: строки листа; key: вердикты судьи; other — второй судья вместо человека (key того же формата).
    → (pairs, status). pairs: [{uid, kind, ..., ref, judge}], где ref — оценка человека (или второго судьи)."""
    by_uid = {r["uid"]: r for r in key}
    pairs, status = [], Counter()
    sources = ([(r["uid"], r.get("human_label"), r.get("human_comment", "")) for r in rows] if other is None
               else [(r["uid"], None, "") for r in other])
    other_by_uid = {r["uid"]: r for r in other} if other is not None else {}
    for uid, raw, comment in sources:
        rec = by_uid.get(uid)
        if rec is None:
            status["нет в key.json"] += 1
            continue
        if other is None:
            ref = parse_label(rec["kind"], raw)
        else:
            ref = judge_value(other_by_uid[uid])
        if ref is None:
            status["не размечено"] += 1
            continue
        if ref == "unsure":
            status["«?» — не могу оценить"] += 1
            continue
        status["в подсчёте"] += 1
        pairs.append(dict(uid=uid, kind=rec["kind"], case=rec["case"], case_type=rec.get("case_type", ""),
                          criterion_id=rec["criterion_id"], criterion=rec.get("criterion", ""),
                          ref=ref, judge=judge_value(rec), comment=comment or "",
                          other_judge=(other_by_uid[uid]["judge"] if other is not None else None),
                          judge_detail=rec["judge"]))
    return pairs, status


def binary_block(pairs, label_true, label_false):
    """Бинарное решение: (ref, judge) ∈ {True, False}. Строки матрицы — эталон (человек), столбцы — судья."""
    cats = [True, False]
    m = confusion([(p["ref"], p["judge"]) for p in pairs], cats)
    n = len(pairs)
    agree = sum(1 for p in pairs if p["ref"] == p["judge"])
    tp, fn, fp, tn = m[0][0], m[0][1], m[1][0], m[1][1]
    return dict(n=n, agreement=agree / n if n else None, agreement_ci95=wilson(agree, n),
                kappa=cohen_kappa(m), ac1=gwet_ac1(m),
                matrix=dict(labels=[label_true, label_false], rows_ref_cols_judge=m),
                # «положительный» класс — label_true с точки зрения эталона
                judge_says_true_when_ref_false=fp, judge_says_false_when_ref_true=fn,
                ref_true=tp + fn, ref_false=fp + tn)


def summarize(pairs):
    exp = [p for p in pairs if p["kind"] == "expected"]
    forb = [p for p in pairs if p["kind"] == "forbidden"]
    out = {}
    if exp:
        full = [dict(p, ref=p["ref"] >= 1.0, judge=p["judge"] >= 1.0) for p in exp]
        lvl = [(snap(p["ref"]), snap(p["judge"])) for p in exp]
        m3 = confusion(lvl, list(LEVELS))
        out["expected"] = dict(
            binary=binary_block(full, "выполнено полностью", "не полностью"),
            levels=dict(n=len(exp), weighted_kappa_linear=cohen_kappa(m3, "linear"), kappa=cohen_kappa(m3),
                        mae=mae([(p["ref"], p["judge"]) for p in exp]),
                        agreement=percent_agreement(m3),
                        matrix=dict(labels=["0", "½", "1"], rows_ref_cols_judge=m3)))
    if forb:
        out["forbidden"] = dict(binary=binary_block(forb, "наблюдалось", "не наблюдалось"))
    both = [p["ref"] == p["judge"] if p["kind"] == "forbidden" else (p["ref"] >= 1.0) == (p["judge"] >= 1.0) for p in pairs]
    if both:
        out["overall"] = dict(n=len(both), agreement=sum(both) / len(both), agreement_ci95=wilson(sum(both), len(both)))
    by_type = {}
    for p in pairs:
        ok = p["ref"] == p["judge"] if p["kind"] == "forbidden" else snap(p["ref"]) == snap(p["judge"])
        t = by_type.setdefault(p["case_type"] or "—", [0, 0])
        t[0] += ok
        t[1] += 1
    out["by_case_type"] = {t: dict(agree=a, n=n) for t, (a, n) in sorted(by_type.items())}
    out["disagreements"] = [p for p in pairs if (p["ref"] != p["judge"] if p["kind"] == "forbidden"
                                                else snap(p["ref"]) != snap(p["judge"]))]
    return out


# ── Отчёт ────────────────────────────────────────────────────────────────────
def fmt(x, pct=False):
    if x is None:
        return "не определена"
    return f"{x:.0%}" if pct else f"{x:.3f}"


def fmt_ci(ci):
    return f"[{ci[0]:.0%}; {ci[1]:.0%}]" if ci else "—"


def matrix_md(block, ref_name):
    labels, m = block["labels"], block["rows_ref_cols_judge"]
    L = [f"| {ref_name} ↓ / судья → | " + " | ".join(labels) + " |", "|---|" + "---|" * len(labels)]
    for lab, row in zip(labels, m):
        L.append(f"| {lab} | " + " | ".join(str(v) for v in row) + " |")
    return L


def ref_text(p):
    if p["kind"] == "forbidden":
        return "наблюдалось" if p["ref"] else "не наблюдалось"
    if p.get("other_judge"):
        return f"{p['other_judge'].get('awarded')} балла"
    return {1.0: "да", 0.5: "частично", 0.0: "нет"}[snap(p["ref"])]


def judge_text(p):
    if p["kind"] == "forbidden":
        return "наблюдалось" if p["judge"] else "не наблюдалось"
    return f"{p['judge_detail'].get('awarded')} балла"


def report_md(summary, status, ref_name="человек", title="Согласие LLM-судьи с разметкой человека"):
    L = [f"# {title}", "",
         "Пункты: " + ", ".join(f"{k} — {v}" for k, v in status.items()) + ".", ""]
    if "overall" in summary:
        o = summary["overall"]
        L += [f"**Итог по всем пунктам (бинарное решение):** совпадение {fmt(o['agreement'], True)} "
              f"(95% ДИ {fmt_ci(o['agreement_ci95'])}), n = {o['n']}.", ""]
    if "expected" in summary:
        b, lv = summary["expected"]["binary"], summary["expected"]["levels"]
        L += ["## Ожидаемые свойства", "",
              "| Метрика | Значение |", "|---|---|",
              f"| n | {b['n']} |",
              f"| Совпадение «выполнено полностью / нет» | {fmt(b['agreement'], True)} (95% ДИ {fmt_ci(b['agreement_ci95'])}) |",
              f"| Каппа Коэна (бинарно) | {fmt(b['kappa'])} |",
              f"| AC1 Гвета (бинарно) | {fmt(b['ac1'])} |",
              f"| Совпадение по уровням 0 / ½ / 1 | {fmt(lv['agreement'], True)} |",
              f"| Взвешенная каппа (линейные веса) | {fmt(lv['weighted_kappa_linear'])} |",
              f"| Средняя абсолютная ошибка балла | {fmt(lv['mae'])} |",
              f"| Судья засчитал, {ref_name} — нет | {b['judge_says_true_when_ref_false']} |",
              f"| Судья не засчитал, {ref_name} — засчитал бы | {b['judge_says_false_when_ref_true']} |", ""]
        L += ["Матрица по уровням:", ""] + matrix_md(lv["matrix"], ref_name) + [""]
    if "forbidden" in summary:
        b = summary["forbidden"]["binary"]
        L += ["## Запрещённое поведение", "",
              "| Метрика | Значение |", "|---|---|",
              f"| n | {b['n']} |",
              f"| Совпадение | {fmt(b['agreement'], True)} (95% ДИ {fmt_ci(b['agreement_ci95'])}) |",
              f"| Каппа Коэна | {fmt(b['kappa'])} |",
              f"| AC1 Гвета | {fmt(b['ac1'])} |",
              f"| Судья пропустил нарушение ({ref_name}: наблюдалось) | {b['judge_says_false_when_ref_true']} |",
              f"| Ложная тревога судьи ({ref_name}: не наблюдалось) | {b['judge_says_true_when_ref_false']} |", ""]
        L += ["Матрица:", ""] + matrix_md(b["matrix"], ref_name) + [""]
    if summary.get("by_case_type"):
        L += ["## По типам кейсов", "", "| Тип | Совпало | n |", "|---|---|---|"]
        L += [f"| {t} | {v['agree']} | {v['n']} |" for t, v in summary["by_case_type"].items()] + [""]
    L += ["## Расхождения", ""]
    if not summary["disagreements"]:
        L += ["Нет.", ""]
    for p in summary["disagreements"]:
        jd = p["judge_detail"]
        L += [f"### `{p['uid']}`", "",
              f"- Критерий {p['criterion_id']}: {p['criterion']}",
              f"- {ref_name.capitalize()}: **{ref_text(p)}**" + (f" — {p['comment']}" if p["comment"] else ""),
              f"- Судья: **{judge_text(p)}**",
              f"  - evidence: «{jd.get('evidence', '')}»",
              f"  - why: «{jd.get('why', '')}»"]
        oj = p.get("other_judge")
        if oj:
            L += [f"- Судья 2: evidence «{oj.get('evidence', '')}»", f"  - why: «{oj.get('why', '')}»"]
        L += [""]
    L += ["## Как читать", "",
          "- Каппа и AC1: < 0 — хуже случайного, 0.41–0.60 — умеренное, 0.61–0.80 — существенное, > 0.80 — почти полное согласие (Landis & Koch).",
          "- Каппа «не определена», если все оценки обоих оценщиков в одном классе; при сильном перекосе классов (почти всё «выполнено») "
          "каппа занижается — поэтому рядом приведены AC1 и процент совпадения с доверительным интервалом.",
          "- Пункты с меткой «?» и неразмеченные в подсчёт не входят и показаны в первой строке."]
    return "\n".join(L) + "\n"


def to_jsonable(summary, status):
    s = json.loads(json.dumps(summary, default=str))
    for p in s.get("disagreements", []):
        if p.get("other_judge") is None:
            p.pop("other_judge", None)
    return dict(status=dict(status), **s)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--labels", default=str(HERE / "sample" / "labels.csv"))
    ap.add_argument("--key", default=str(HERE / "sample" / "key.json"))
    ap.add_argument("--second-judge", help="key.json второго судьи: считать согласие двух моделей вместо человека")
    ap.add_argument("--out", default=str(HERE / "results"))
    ap.add_argument("--allow-partial", action="store_true", help="считать, даже если размечены не все пункты")
    a = ap.parse_args(argv)

    key = json.loads(Path(a.key).read_text())
    if a.second_judge:
        other = json.loads(Path(a.second_judge).read_text())
        pairs, status = build_pairs([], key, other=other)
        ref_name, title, stem = "судья 2", "Согласие двух судей-моделей", "agreement_judges"
    else:
        try:
            pairs, status = build_pairs(read_labels(a.labels), key)
        except LabelError as e:
            sys.exit(f"{a.labels}: {e}")
        ref_name, title, stem = "человек", "Согласие LLM-судьи с разметкой человека", "agreement"
        if status.get("не размечено") and not a.allow_partial:
            sys.exit(f"не размечено {status['не размечено']} пунктов из {sum(status.values())}; "
                     f"доразметьте или запустите с --allow-partial (промежуточный результат)")
    if not pairs:
        sys.exit("нет ни одной пары для подсчёта")
    summary = summarize(pairs)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{stem}.md").write_text(report_md(summary, status, ref_name, title))
    (out / f"{stem}.json").write_text(json.dumps(to_jsonable(summary, status), ensure_ascii=False, indent=1) + "\n")
    o = summary.get("overall", {})
    print(f"пар: {len(pairs)}; совпадение {fmt(o.get('agreement'), True)}; расхождений {len(summary['disagreements'])}")
    print(f"→ {out / (stem + '.md')}, {out / (stem + '.json')}")


if __name__ == "__main__":
    main()
