#!/usr/bin/env python3
"""Ручная проверка сопоставления: дефекты эталона, ISS отчёта и пары сопоставителя рядом.
  python3 experiments/inspect_match.py <side> <doc> [r1]"""
import json, sys
from pathlib import Path
EXP = Path(__file__).resolve().parent
sys.path.insert(0, str(EXP))
import metrics as M
side, doc = sys.argv[1], sys.argv[2]
run = sys.argv[3] if len(sys.argv) > 3 else "r1"
rd = EXP / "results/runs" / side / doc / run
gt = json.loads((EXP / "corpus" / doc / "ground_truth.json").read_text())
p = M.parse_report((rd / "report.md").read_text())
m = json.loads((rd / "match.json").read_text())
print(f"== {side} {doc} {run}: gate {p['gate']} (ожидалось {gt['expected_gate']}), REQ {len(p['reqs'])}, ISS {len(p['issues'])}")
for d in gt["defects"]:
    print(f"  {d['id']} {d['type']}/{d['severity']} {d['sections']}: {d['summary']}")
pair = {x["iss"]: x for x in m["pairs"]}
for i in p["issues"].values():
    x = pair.get(i["id"])
    tag = f"→ {x['defect']}" if x else "  —"
    print(f"{tag} {i['id']} {i['type']}/{i['severity']}: {i['text'][:220]}")
for r in m.get("rejected", []):
    print("  ОТБРОШЕНО", r)
s = M.score_doc(gt, p, m["pairs"])
print(f"  ложно заблокированы чёткие: {s['clear_blocked_ids']} из {s['clear']} (процитировано {s['clear_cited']})")
