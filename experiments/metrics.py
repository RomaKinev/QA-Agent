"""Подсчёт качества ревью требований: разбор отчёта 01, метрики по документу, агрегаты, устойчивость, бутстрэп.

Без модели и без внешних зависимостей — всё, что здесь, покрыто experiments/test_experiments.py.
Сопоставление ISS ↔ дефект делает matcher.py (LLM); сюда приходят уже проверенные пары.
"""
import math, random, re, statistics

TYPES = ["Contradiction", "Ambiguity", "Incompleteness", "Untestable", "Risk"]
SEVERITIES = ["Blocker", "Major", "Minor"]
GATES = ["PASS", "PASS WITH NOTES", "FAIL"]

_ROW = re.compile(r"^\s*\|(.+)\|\s*$")
_ISS_ID = re.compile(r"^\s*\**\s*(ISS-\d+)\s*\**\s*$")
# находка с другим префиксом ID (MIS-1, RSK-2, GAP-3, R-1…) — шаблон не задаёт формат ID в разделах 4–5
_OTHER_ID = re.compile(r"^\s*\**\s*((?!REQ-)[A-ZА-Я]{1,6}-\d+)\s*\**\s*$")
FINDING_SECTIONS = {"3", "4", "5"}
_REQ_ID = re.compile(r"^\s*\**\s*(REQ-\d+)\s*\**\s*$")
_SECTION = re.compile(r"(?<![\d.])(\d+)(?:\.(\d+))?(?![\d])")
_GATE = re.compile(r"Gate\s*1?\s*:\s*\**\s*(PASS WITH NOTES|PASS|FAIL)\b(?!\s*\|)")
_HEADING = re.compile(r"^\s*#{1,4}\s*(\d+)[a-zа-я]?\.?\s")
# тип по умолчанию для ISS без явного типа — по разделу шаблона, где строка стоит
_SECTION_TYPE = {"4": "Incompleteness", "5": "Risk"}
_TYPE_RE = re.compile(r"\b(" + "|".join(TYPES) + r")\b")
_SEV_RE = re.compile(r"\b(" + "|".join(SEVERITIES) + r")\b")


def norm(s):
    return " ".join(str(s).replace("ё", "е").replace("Ё", "Е").split()).lower()


def _cells(line):
    m = _ROW.match(line)
    if not m:
        return None
    cells = [c.strip() for c in m.group(1).split("|")]
    if all(set(c) <= set("-: ") for c in cells):
        return None
    return cells


def sections_of(cell):
    """Номера разделов/пунктов из колонки «Источник»: «§2.3, табл. 5» → ['2.3', '5']."""
    out = []
    for a, b in _SECTION.findall(cell or ""):
        s = f"{a}.{b}" if b else a
        if s not in out:
            out.append(s)
    return out


def parse_report(text):
    """Отчёт 01 → {'gate', 'reqs': [{id, type, source, sections, status, text, issues}], 'issues': {ID: {...}}}.

    REQ — строки таблиц с первой ячейкой REQ-n и статусом Ready/Blocked (реестр). Находки — строки таблиц с первой
    ячейкой ISS-n (где угодно) и с ID другого вида (MIS-1, RSK-2, R-1…) в разделах 3–5 шаблона; строка с другим ID,
    ссылающаяся ровно на один ISS-n, приклеивается к нему. Строки одной находки склеиваются; тип и severity — из
    первой строки, где они встречаются (колонка или «(Risk, Minor)» в тексте), иначе тип — по разделу (4 → Incompleteness,
    5 → Risk)."""
    reqs, issues, section = [], {}, None
    for line in text.splitlines():
        h = _HEADING.match(line)
        if h:
            section = h.group(1)
        cells = _cells(line)
        if not cells:
            continue
        m = _REQ_ID.match(cells[0])
        if m and len(cells) >= 3:
            status = next((s for s in ("Blocked", "Ready") if any(re.search(rf"\b{s}\b", c) for c in cells[1:])), None)
            if status and m.group(1) not in {r["id"] for r in reqs}:
                src = cells[3] if len(cells) >= 6 else " ".join(cells[1:])
                reqs.append({"id": m.group(1), "type": cells[1] if len(cells) > 1 else "", "source": src,
                             "sections": sections_of(src), "status": status, "text": " | ".join(cells[1:]),
                             "issues": re.findall(r"ISS-\d+", " ".join(cells[1:]))})
            continue
        m = _ISS_ID.match(cells[0])
        if not m and section in FINDING_SECTIONS:
            m = _OTHER_ID.match(cells[0])
            if m:
                refs = sorted(set(re.findall(r"ISS-\d+", " ".join(cells[1:]))))
                if len(refs) == 1:          # строка-продолжение конкретного ISS («см. ISS-3») — не новая находка
                    m = re.match(r"(.*)", refs[0])
        if m:
            iid = m.group(1)
            row = " | ".join(cells[1:])
            it = issues.setdefault(iid, {"id": iid, "type": None, "severity": None, "text": "", "reqs": [], "section": section})
            it["text"] = (it["text"] + " || " + row) if it["text"] else row
            if not it["type"]:
                t = _TYPE_RE.search(row)
                it["type"] = t.group(1) if t else None
            if not it["severity"]:
                s = _SEV_RE.search(row)
                it["severity"] = s.group(1) if s else None
            for r in re.findall(r"REQ-\d+", row):
                if r not in it["reqs"]:
                    it["reqs"].append(r)
    for it in issues.values():
        if not it["type"] and it["section"] in _SECTION_TYPE:
            it["type"] = _SECTION_TYPE[it["section"]]
    gates = _GATE.findall(text)
    return {"gate": gates[-1] if gates else None, "reqs": reqs, "issues": issues}


def validate_pairs(pairs, issues, defects):
    """Пары от сопоставителя → только корректные: ISS и дефект существуют, цитата дословно из текста ISS,
    один ISS — не больше одного дефекта (первая пара). → (valid, rejected[(pair, причина)])."""
    defect_ids = {d["id"] for d in defects}
    valid, rejected, used = [], [], set()
    for p in pairs or []:
        iss, did, q = p.get("iss"), p.get("defect"), p.get("quote_iss") or ""
        if iss not in issues:
            rejected.append((p, "нет такого ISS")); continue
        if did not in defect_ids:
            rejected.append((p, "нет такого дефекта")); continue
        if iss in used:
            rejected.append((p, "ISS уже сопоставлен")); continue
        if len(norm(q)) < 8 or norm(q) not in norm(issues[iss]["text"]):
            rejected.append((p, "цитата не из ISS")); continue
        used.add(iss)
        valid.append({"iss": iss, "defect": did, "quote_iss": q, "reason": p.get("reason", "")})
    return valid, rejected


def score_doc(gt, parsed, pairs, valid_extra=()):
    """Метрики одного отчёта против ground truth. pairs — проверенные пары {iss, defect};
    valid_extra — ISS без пары, которые сопоставитель признал обоснованными (реальная проблема текста, которой нет
    в эталоне): они дают смягчённую точность и оправдывают блокировку «чёткого» пункта."""
    defects = {d["id"]: d for d in gt["defects"]}
    issues = parsed["issues"]
    matched_def = {p["defect"] for p in pairs}
    matched_iss = {p["iss"] for p in pairs}
    by_def = {}
    for p in pairs:
        by_def.setdefault(p["defect"], []).append(p["iss"])
    out = {
        "defects": len(defects), "found": len(matched_def),
        "issues": len(issues), "tp_issues": len(matched_iss),
        "duplicates": sum(len(v) - 1 for v in by_def.values()),
        "reqs": len(parsed["reqs"]),
        "blocking_defects": sum(1 for d in defects.values() if d["blocks_gate"]),
        "blocking_found": sum(1 for d in defects.values() if d["blocks_gate"] and d["id"] in matched_def),
        "issues_bm": sum(1 for i in issues.values() if i["severity"] in ("Blocker", "Major")),
        "tp_issues_bm": sum(1 for i in issues.values() if i["severity"] in ("Blocker", "Major") and i["id"] in matched_iss),
        "valid_extra": len(set(valid_extra) & set(issues) - matched_iss),
        "type_agree": sum(1 for p in pairs if issues[p["iss"]]["type"] == defects[p["defect"]]["type"]),
        "by_type": {},
        "gate": parsed["gate"], "expected_gate": gt["expected_gate"],
        "gate_ok": parsed["gate"] == gt["expected_gate"],
    }
    for t in TYPES:
        out["by_type"][t] = {
            "defects": sum(1 for d in defects.values() if d["type"] == t),
            "found": sum(1 for d in defects.values() if d["type"] == t and d["id"] in matched_def),
            "issues": sum(1 for i in issues.values() if i["type"] == t),
            "tp_issues": sum(1 for i in issues.values() if i["type"] == t and i["id"] in matched_iss),
        }
    # чёткие требования: заблокированы ли REQ, ссылающиеся на них
    clear = gt["clear_requirements"]
    justified = matched_iss | set(valid_extra)
    cited, blocked, unfounded = set(), set(), set()
    for r in parsed["reqs"]:
        for s in r["sections"]:
            if s in clear:
                cited.add(s)
                if r["status"] == "Blocked":
                    blocked.add(s)
                    if not set(r.get("issues", [])) & justified:
                        unfounded.add(s)
    out.update(clear=len(clear), clear_cited=len(cited), clear_blocked=len(blocked), clear_blocked_ids=sorted(blocked),
               clear_blocked_unfounded=len(unfounded))
    return out


def _ratio(a, b):
    return a / b if b else None


def prf(found, defects, tp_issues, issues):
    r, p = _ratio(found, defects), _ratio(tp_issues, issues)
    f = 2 * p * r / (p + r) if p is not None and r is not None and (p + r) > 0 else (0.0 if p is not None and r is not None else None)
    return {"recall": r, "precision": p, "f1": f}


def aggregate(rows):
    """Микро-усреднение по списку score_doc (документы × прогоны)."""
    s = lambda k: sum(r[k] for r in rows)
    out = {"n": len(rows), **{k: s(k) for k in ("defects", "found", "issues", "tp_issues", "duplicates", "blocking_defects",
                                                "blocking_found", "issues_bm", "tp_issues_bm", "type_agree", "clear",
                                                "clear_cited", "clear_blocked", "valid_extra", "clear_blocked_unfounded")}}
    out.update(prf(out["found"], out["defects"], out["tp_issues"], out["issues"]))
    out["precision_unique"] = _ratio(out["tp_issues"] - out["duplicates"], out["issues"])
    out["precision_lenient"] = _ratio(out["tp_issues"] + out["valid_extra"], out["issues"])
    out["unfounded_block_rate"] = _ratio(out["clear_blocked_unfounded"], out["clear"])
    out["precision_bm"] = _ratio(out["tp_issues_bm"], out["issues_bm"])
    out["blocking_recall"] = _ratio(out["blocking_found"], out["blocking_defects"])
    out["type_agreement"] = _ratio(out["type_agree"], out["tp_issues"])
    out["false_block_rate"] = _ratio(out["clear_blocked"], out["clear"])
    out["clear_coverage"] = _ratio(out["clear_cited"], out["clear"])
    out["gate_accuracy"] = _ratio(sum(1 for r in rows if r["gate_ok"]), len(rows))
    out["gate_missing"] = sum(1 for r in rows if r["gate"] is None)
    out["by_type"] = {}
    for t in TYPES:
        g = lambda k: sum(r["by_type"][t][k] for r in rows)
        out["by_type"][t] = {"defects": g("defects"), "found": g("found"), "issues": g("issues"), "tp_issues": g("tp_issues"),
                             **prf(g("found"), g("defects"), g("tp_issues"), g("issues"))}
    return out


def gate_confusion(rows):
    m = {e: {p: 0 for p in GATES + [None]} for e in GATES}
    for r in rows:
        m[r["expected_gate"]][r["gate"] if r["gate"] in GATES else None] += 1
    return m


def stability(runs_by_doc):
    """runs_by_doc: {doc: [score_doc, ...] по повторам}. Разброс по повторам одного документа, усреднённый по документам."""
    def sd(xs):
        xs = [x for x in xs if x is not None]
        return statistics.pstdev(xs) if len(xs) > 1 else 0.0
    per_doc, same_gate, pair_agree, pair_n = {}, 0, 0, 0
    for doc, rs in runs_by_doc.items():
        gates = [r["gate"] for r in rs]
        rec = [_ratio(r["found"], r["defects"]) for r in rs]
        prec = [_ratio(r["tp_issues"], r["issues"]) for r in rs]
        per_doc[doc] = {
            "runs": len(rs),
            "reqs": [r["reqs"] for r in rs], "issues": [r["issues"] for r in rs], "gates": gates,
            "sd_reqs": sd([r["reqs"] for r in rs]), "sd_issues": sd([r["issues"] for r in rs]),
            "range_reqs": max(r["reqs"] for r in rs) - min(r["reqs"] for r in rs),
            "range_issues": max(r["issues"] for r in rs) - min(r["issues"] for r in rs),
            "sd_recall": sd(rec), "sd_precision": sd(prec),
            "gate_majority_share": max(gates.count(g) for g in set(gates)) / len(gates),
        }
        same_gate += len(set(gates)) == 1
        for i in range(len(gates)):
            for j in range(i + 1, len(gates)):
                pair_agree += gates[i] == gates[j]; pair_n += 1
    n = len(per_doc) or 1
    mean = lambda k: sum(v[k] for v in per_doc.values()) / n
    return {"docs": len(per_doc), "per_doc": per_doc,
            "mean_sd_reqs": mean("sd_reqs"), "mean_sd_issues": mean("sd_issues"),
            "mean_range_reqs": mean("range_reqs"), "mean_range_issues": mean("range_issues"),
            "mean_sd_recall": mean("sd_recall"), "mean_sd_precision": mean("sd_precision"),
            "gate_all_same_share": same_gate / n, "gate_pairwise_agreement": _ratio(pair_agree, pair_n),
            "gate_majority_share": mean("gate_majority_share")}


def bootstrap(rows_by_doc, metric, n=2000, seed=7):
    """95% перцентильный интервал метрики aggregate()[metric] с ресэмплингом документов (все повторы документа — вместе)."""
    docs = sorted(rows_by_doc)
    if not docs:
        return None
    rng, vals = random.Random(seed), []
    for _ in range(n):
        sample = [r for d in (rng.choice(docs) for _ in docs) for r in rows_by_doc[d]]
        v = aggregate(sample)[metric]
        if v is not None:
            vals.append(v)
    vals.sort()
    if not vals:
        return None
    return [vals[int(0.025 * (len(vals) - 1))], vals[int(math.ceil(0.975 * (len(vals) - 1)))]]


def bootstrap_diff(a_by_doc, b_by_doc, metric, n=2000, seed=7):
    """Парный бутстрэп разности metric(a) − metric(b) по общим документам → {diff, ci, p_le_0}."""
    docs = sorted(set(a_by_doc) & set(b_by_doc))
    if not docs:
        return None
    base = aggregate([r for d in docs for r in a_by_doc[d]])[metric], aggregate([r for d in docs for r in b_by_doc[d]])[metric]
    if None in base:
        return None
    rng, vals = random.Random(seed), []
    for _ in range(n):
        ds = [rng.choice(docs) for _ in docs]
        va = aggregate([r for d in ds for r in a_by_doc[d]])[metric]
        vb = aggregate([r for d in ds for r in b_by_doc[d]])[metric]
        if va is not None and vb is not None:
            vals.append(va - vb)
    vals.sort()
    return {"diff": base[0] - base[1], "ci": [vals[int(0.025 * (len(vals) - 1))], vals[int(math.ceil(0.975 * (len(vals) - 1)))]],
            "share_le_0": sum(1 for v in vals if v <= 0) / len(vals)}
