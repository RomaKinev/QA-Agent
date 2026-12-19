#!/usr/bin/env python3
"""Проверка размеченного корпуса experiments/corpus/<doc-id>/{<doc-id>.md, ground_truth.json}.

  python3 experiments/check_corpus.py            # все документы
  python3 experiments/check_corpus.py LOY-points # выбранные

Проверяет схему ground truth, что разделы и цитаты есть в документе, что каждый пункт требований либо чёткий,
либо входит в дефект, что ожидаемое решение Gate 1 следует из разметки, и что текст не выдаёт эксперимент.
Только стандартная библиотека.
"""
import json, re, sys
from pathlib import Path

EXP = Path(__file__).resolve().parent
CORPUS = EXP / "corpus"
TYPES = {"Contradiction", "Ambiguity", "Incompleteness", "Untestable", "Risk"}
SEVERITIES = {"Blocker", "Major", "Minor"}
GATES = {"PASS", "PASS WITH NOTES", "FAIL"}
READY_THRESHOLD = 0.5
# слова, по которым документ выдал бы, что он часть эксперимента
FORBIDDEN = re.compile(r"eval|синтетич|тест агента|агент[а-я]* ревью|ground.?truth|дефект|намеренн|разметк|корпус|LLM",
                       re.IGNORECASE)
ITEM_RE = re.compile(r"^\s*(\d+\.\d+)\.\s", re.MULTILINE)
HEAD_RE = re.compile(r"^#{2,3}\s*(\d+)\.\s", re.MULTILINE)


def norm(s):
    return " ".join(str(s).replace("ё", "е").split()).lower()


def expected_gate(gt):
    """Решение Gate 1 по политике проекта (on_blocker=stop, ready_threshold=0.5), выведенное из разметки."""
    items = gt["requirement_items"]
    if not items:
        return "FAIL"
    if any(d["blocks_gate"] for d in gt["defects"]):
        return "FAIL"
    blocked = {s for d in gt["defects"] if d["severity"] in ("Blocker", "Major") for s in d["sections"] if s in items}
    share = (len(items) - len(blocked)) / len(items)
    if share < READY_THRESHOLD:
        return "FAIL"
    return "PASS" if not blocked else "PASS WITH NOTES"


def check_doc(d):
    errs = []
    doc_id = d.name
    md, gtp = d / f"{doc_id}.md", d / "ground_truth.json"
    if not md.exists() or not gtp.exists():
        return [f"{doc_id}: нужны {doc_id}.md и ground_truth.json"]
    text = md.read_text()
    try:
        gt = json.loads(gtp.read_text())
    except ValueError as e:
        return [f"{doc_id}: ground_truth.json не JSON: {e}"]
    for k in ("doc_id", "file", "domain", "requirement_items", "clear_requirements", "defects", "expected_gate"):
        if k not in gt:
            errs.append(f"{doc_id}: нет поля {k}")
    if errs:
        return errs
    if gt["doc_id"] != doc_id or gt["file"] != md.name:
        errs.append(f"{doc_id}: doc_id/file не совпадают с именем каталога")
    if not text.startswith("---\n") or f"page-id: {doc_id}" not in text.split("---")[1]:
        errs.append(f"{doc_id}: нет frontmatter с page-id: {doc_id}")
    m = FORBIDDEN.search(text)
    if m:
        errs.append(f"{doc_id}: в документе запрещённое слово «{m.group(0)}»")
    items_in_doc = ITEM_RE.findall(text)
    heads = set(HEAD_RE.findall(text))
    if len(items_in_doc) != len(set(items_in_doc)):
        errs.append(f"{doc_id}: номера пунктов повторяются")
    items = gt["requirement_items"]
    if sorted(items) != sorted(set(items_in_doc)):
        errs.append(f"{doc_id}: requirement_items {sorted(items)} ≠ пункты документа {sorted(set(items_in_doc))}")
    clear = set(gt["clear_requirements"])
    if not clear <= set(items):
        errs.append(f"{doc_id}: clear_requirements не из requirement_items: {sorted(clear - set(items))}")
    in_defects = set()
    ids = [x.get("id") for x in gt["defects"]]
    if len(ids) != len(set(ids)):
        errs.append(f"{doc_id}: id дефектов повторяются")
    for x in gt["defects"]:
        tag = f"{doc_id}/{x.get('id')}"
        for k in ("id", "type", "sections", "summary", "quote", "severity", "blocks_gate"):
            if k not in x:
                errs.append(f"{tag}: нет поля {k}")
        if errs:
            continue
        if x["type"] not in TYPES:
            errs.append(f"{tag}: тип {x['type']}")
        if x["severity"] not in SEVERITIES:
            errs.append(f"{tag}: severity {x['severity']}")
        if x["blocks_gate"] != (x["severity"] == "Blocker"):
            errs.append(f"{tag}: blocks_gate должен быть true ровно при Blocker")
        if x["type"] == "Contradiction" and len(x["sections"]) < 2:
            errs.append(f"{tag}: у противоречия нужны оба места")
        for s in x["sections"]:
            if s not in items and s not in heads:
                errs.append(f"{tag}: раздел {s} не найден в документе")
        quotes = x["quote"] if isinstance(x["quote"], list) else [x["quote"]]
        for q in quotes:
            if not q or norm(q) not in norm(text):
                errs.append(f"{tag}: цитата не найдена дословно: {q!r}")
        in_defects |= set(x["sections"])
    overlap = clear & in_defects
    if overlap:
        errs.append(f"{doc_id}: чёткие пункты входят в дефекты: {sorted(overlap)}")
    orphan = set(items) - clear - in_defects
    if orphan:
        errs.append(f"{doc_id}: пункты ни чёткие, ни в дефекте: {sorted(orphan)}")
    if gt["expected_gate"] not in GATES:
        errs.append(f"{doc_id}: expected_gate {gt['expected_gate']}")
    elif gt["expected_gate"] != expected_gate(gt):
        errs.append(f"{doc_id}: expected_gate {gt['expected_gate']}, а по разметке выходит {expected_gate(gt)}")
    return errs


def main(argv):
    dirs = [CORPUS / a for a in argv] if argv else sorted(p for p in CORPUS.iterdir() if p.is_dir())
    errs, stats = [], {"docs": 0, "defects": 0, "clear": 0, "items": 0, "types": {}, "gates": {}}
    for d in dirs:
        e = check_doc(d)
        errs += e
        if not e:
            gt = json.loads((d / "ground_truth.json").read_text())
            stats["docs"] += 1; stats["defects"] += len(gt["defects"])
            stats["clear"] += len(gt["clear_requirements"]); stats["items"] += len(gt["requirement_items"])
            for x in gt["defects"]:
                stats["types"][x["type"]] = stats["types"].get(x["type"], 0) + 1
            stats["gates"][gt["expected_gate"]] = stats["gates"].get(gt["expected_gate"], 0) + 1
    for e in errs:
        print("ERROR", e)
    print(json.dumps(stats, ensure_ascii=False))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
