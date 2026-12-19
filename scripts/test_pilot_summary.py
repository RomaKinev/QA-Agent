#!/usr/bin/env python3
"""Тесты свода пилота на подставных данных (во временном каталоге, в docs/pilot/data ничего не пишется):
python3 -m unittest scripts/test_pilot_summary.py"""
import csv
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pilot_summary", ROOT / "scripts/pilot_summary.py")
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)
spec_e = importlib.util.spec_from_file_location("pilot_economics", ROOT / "scripts/pilot_economics.py")
pe = importlib.util.module_from_spec(spec_e)
sys.modules["pilot_economics"] = pe  # dataclass ищет свой модуль в sys.modules
spec_e.loader.exec_module(pe)


def write(d: Path, name: str, cols: list[str], rows: list[dict]):
    with (d / name).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})


def item(page, reviewer, t, iid, verdict, find="yes", minutes="", severity="", role="analyst"):
    return dict(page=page, run_id="20270110-01", reviewer=reviewer, role=role, item_type=t, item_id=iid,
                severity=severity, verdict=verdict, would_find_myself=find, minutes_saved=minutes, comment="")


# Подставной пилот: 2 страницы, 2 оценщика (R1 аналитик, R2 тестировщик).
ITEMS = [
    # P1: 4 ISS, обе оценки; ISS-4 — расхождение (useful vs false_positive)
    item("P1", "R1", "ISS", "ISS-1", "useful", "yes", "5", "Blocker"),
    item("P1", "R1", "ISS", "ISS-2", "useful", "no", "10", "Major"),
    item("P1", "R1", "ISS", "ISS-3", "not_useful", "yes", "", "Minor"),
    item("P1", "R1", "ISS", "ISS-4", "useful", "unsure", "2", "Minor"),
    item("P1", "R2", "ISS", "ISS-1", "useful", "yes", "5", "Blocker", role="tester"),
    item("P1", "R2", "ISS", "ISS-2", "useful", "no", "10", "Major", role="tester"),
    item("P1", "R2", "ISS", "ISS-3", "not_useful", "yes", "", "Minor", role="tester"),
    item("P1", "R2", "ISS", "ISS-4", "false_positive", "yes", "", "Minor", role="tester"),
    # P2: 2 ISS одним оценщиком
    item("P2", "R1", "ISS", "ISS-1", "useful", "no", "15", "Major"),
    item("P2", "R1", "ISS", "ISS-2", "false_positive", "yes", "", "Minor"),
    # задачи и кейсы
    item("P1", "R1", "TASK", "T-1", "useful", "yes", "20"),
    item("P1", "R1", "TASK", "T-2", "not_useful", "yes", ""),
    item("P1", "R2", "CASE", "TC-1", "useful", "yes", "6", role="tester"),
    item("P1", "R2", "CASE", "TC-2", "useful", "no", "8", role="tester"),
    item("P1", "R2", "CASE", "TC-3", "false_positive", "yes", "", role="tester"),
]
MANUAL = [
    dict(page="P1", reviewer="R1", manual_id="M-1", severity="Blocker", summary="потолок скидки", matched_iss="ISS-1"),
    dict(page="P1", reviewer="R1", manual_id="M-2", severity="Major", summary="нет текста ошибки", matched_iss=""),
    dict(page="P1", reviewer="R1", manual_id="M-3", severity="Minor", summary="часовой пояс", matched_iss="ISS-3"),
]
OVERALL = [
    dict(page="P1", reviewer="R1", role="analyst", manual_review_minutes="40", manual_test_design_minutes="",
         manual_test_design_estimated="", agent_output_minutes="15", ready_to_use="rather_yes"),
    dict(page="P1", reviewer="R2", role="tester", manual_review_minutes="", manual_test_design_minutes="90",
         manual_test_design_estimated="no", agent_output_minutes="20", ready_to_use="yes"),
    dict(page="P2", reviewer="R1", role="analyst", manual_review_minutes="30", manual_test_design_minutes="60",
         manual_test_design_estimated="yes", agent_output_minutes="10", ready_to_use="rather_no"),
]


class PilotSummaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def fill(self, items=ITEMS, manual=MANUAL, overall=OVERALL):
        write(self.d, "feedback_items.csv", ps.ITEM_COLS, items)
        write(self.d, "manual_issues.csv", ps.MANUAL_COLS, manual)
        write(self.d, "feedback_overall.csv", ps.OVERALL_COLS, overall)
        return ps.summarize(self.d)

    def test_issue_precision_and_false_positives(self):
        res, errors = self.fill()
        self.assertEqual(errors, [])
        iss = res["issues"]
        self.assertEqual(iss["ratings"], 10)
        self.assertEqual(iss["items"], 6)
        self.assertEqual(iss["precision_ratings"]["k"], 6)          # useful: 4 на P1 + ... = 3+2+1
        self.assertAlmostEqual(iss["precision_ratings"]["value"], 0.6)
        self.assertEqual(iss["false_positive_ratings"]["k"], 2)
        # по находке: P1 ISS-4 — ничья useful/false_positive → строже, false_positive
        self.assertEqual(iss["precision_items"]["k"], 3)             # P1 ISS-1, ISS-2, P2 ISS-1
        self.assertEqual(iss["false_positive_items"]["k"], 2)        # P1 ISS-4, P2 ISS-2

    def test_would_miss_counts_only_useful(self):
        res, _ = self.fill()
        miss = res["issues"]["useful_would_miss"]
        self.assertEqual((miss["k"], miss["n"]), (3, 6))            # «no» у полезных: P1 ISS-2 ×2, P2 ISS-1
        self.assertEqual(res["issues"]["useful_unsure"], 1)

    def test_severity_breakdown(self):
        res, _ = self.fill()
        sev = res["issues"]["precision_by_severity"]
        self.assertEqual((sev["Blocker"]["k"], sev["Blocker"]["n"]), (2, 2))
        self.assertEqual((sev["Minor"]["k"], sev["Minor"]["n"]), (1, 5))

    def test_agreement_and_kappa(self):
        res, _ = self.fill()
        ag = res["issues"]["agreement"]
        self.assertEqual(ag["pairs"], 4)
        self.assertEqual(ag["percent"], 0.75)
        # po = 0.75; R1: useful 3, not_useful 1; R2: useful 2, not_useful 1, fp 1 → pe = (3*2 + 1*1)/16
        self.assertAlmostEqual(ag["cohen_kappa"], round((0.75 - 7 / 16) / (1 - 7 / 16), 3))

    def test_overlap_with_blind_manual_review(self):
        res, _ = self.fill()
        ov = res["overlap"]
        p1 = ov["per_page"]["P1"]
        self.assertEqual(p1["manual_issues"], 3)
        self.assertEqual(p1["manual_found_by_agent"], 2)
        self.assertEqual(p1["agent_useful_iss"], 3)                  # ISS-1, ISS-2, ISS-4 (useful хоть у одного)
        self.assertEqual(p1["agent_useful_only"], 2)                 # ISS-2, ISS-4 не сопоставлены с ручными
        self.assertEqual(ov["agent_recall_of_manual"]["value"], round(2 / 3, 3))
        self.assertEqual(ov["pages"], ["P1"])                         # P2 без ручного ревью в сравнение не идёт

    def test_tasks_cases_and_time(self):
        res, _ = self.fill()
        self.assertEqual(res["tasks"]["precision_ratings"]["k"], 1)
        self.assertEqual(res["tasks"]["minutes_saved"], 20)
        self.assertEqual(res["cases"]["false_positive_ratings"]["k"], 1)
        self.assertEqual(res["cases"]["useful_would_miss"]["k"], 1)
        t = res["time"]
        self.assertEqual(t["manual_review_minutes_total"], 70)
        self.assertEqual(t["manual_review_minutes_per_page"], 35)
        self.assertEqual(t["manual_test_design_minutes_measured"], 90)
        self.assertEqual(t["manual_test_design_minutes_estimated"], 60)
        self.assertEqual(t["minutes_saved_reported"], 5 + 10 + 2 + 5 + 10 + 15 + 20 + 6 + 8)
        self.assertEqual(t["minutes_saved_net"], t["minutes_saved_reported"] - 45)

    def test_readiness(self):
        res, _ = self.fill()
        r = res["readiness"]
        self.assertEqual((r["positive"]["k"], r["positive"]["n"]), (2, 3))
        self.assertEqual(r["by_role"]["tester"]["value"], 1.0)

    def test_wilson_interval(self):
        lo, hi = ps.wilson(8, 10)
        self.assertAlmostEqual(lo, 0.490, places=2)
        self.assertAlmostEqual(hi, 0.943, places=2)
        self.assertEqual(ps.wilson(0, 0), (0.0, 0.0))

    def test_validation_errors_reported_with_line(self):
        bad = [item("P1", "R1", "ISS", "T-1", "useful"),                   # ID не того типа
               item("P1", "R1", "ISS", "ISS-9", "maybe"),                   # неизвестный вердикт
               item("P1", "R1", "CASE", "TC-1", "false_positive", minutes="5"),  # ложное, но «сэкономило»
               item("P1", "R1", "ISS", "ISS-1", "useful", minutes="abc"),
               item("P1", "R1", "ISS", "ISS-1", "useful")]                  # повтор
        res, errors = self.fill(items=bad)
        text = "\n".join(errors)
        self.assertIn("feedback_items.csv:2", text)
        self.assertIn("verdict «maybe»", text)
        self.assertIn("не может экономить время", text)
        self.assertIn("не число", text)
        self.assertIn("повтор оценки", text)

    def test_comment_and_blank_rows_skipped(self):
        rows = [dict(item("# пример", "R0", "ISS", "ISS-1", "useful")), {}, item("P1", "R1", "ISS", "ISS-1", "useful")]
        res, errors = self.fill(items=rows, manual=[], overall=[])
        self.assertEqual(errors, [])
        self.assertEqual(res["issues"]["ratings"], 1)

    def test_missing_column_is_an_error(self):
        write(self.d, "feedback_items.csv", ["page", "reviewer"], [])
        write(self.d, "manual_issues.csv", ps.MANUAL_COLS, [])
        write(self.d, "feedback_overall.csv", ps.OVERALL_COLS, [])
        _, errors = ps.summarize(self.d)
        self.assertTrue(any("нет колонок" in e for e in errors))

    def test_render_and_cli(self):
        self.fill()
        out, js = self.d / "results.md", self.d / "results.json"
        code = ps.main(["--data", str(self.d), "--out", str(out), "--json", str(js)])
        self.assertEqual(code, 0)
        md = out.read_text(encoding="utf-8")
        self.assertIn("Точность глазами практиков", md)
        self.assertIn("95% ДИ", md)
        self.assertEqual(json.loads(js.read_text(encoding="utf-8"))["issues"]["ratings"], 10)

    def test_cli_fails_on_errors_without_force(self):
        self.fill(items=[item("P1", "R1", "ISS", "ISS-1", "maybe")])
        self.assertEqual(ps.main(["--data", str(self.d), "--out", str(self.d / "r.md")]), 1)
        self.assertFalse((self.d / "r.md").exists())

    def test_templates_parse_cleanly(self):
        """Шаблоны из docs/pilot/templates читаются без ошибок (строки-примеры с # пропускаются)."""
        res, errors = ps.summarize(ROOT / "docs/pilot/templates")
        self.assertEqual(errors, [])
        self.assertEqual(res["issues"]["ratings"], 0)


COST = {"summary": {"flow_full|claude-opus-5-5": {"cost_usd": {"median": 2.0}, "source_words": {"median": 200}}},
        "review_fit": [{"model": "claude-opus-5-5", "cost_usd": {"a": 0.2, "b_per_word": 0.001}}]}


class PilotEconomicsTest(unittest.TestCase):
    def test_run_cost_scales_by_review_fit(self):
        usd, _ = pe.run_cost(COST, 1000)
        self.assertAlmostEqual(usd, 2.0 * (0.2 + 1.0) / (0.2 + 0.2))
        self.assertAlmostEqual(pe.review_cost(COST, 1000), 1.2)

    def test_evaluate_arithmetic(self):
        p = pe.Params(n_iss=10, n_tasks=0, n_cases=0, p_useful=0.5, m_iss=6, triage_min=10,
                      rate=600, fx=100, pages=4, setup_h=10, upkeep_h=1)
        r = pe.evaluate(p, run_usd=1.0)
        self.assertEqual(r["saved_min_per_page"], 30)                 # 0.5 × 10 × 6
        self.assertEqual(r["gross_rub_per_page"], 300)                # 30 мин × 10 ₽/мин
        self.assertEqual(r["net_rub_per_page"], 300 - 100 - 100)
        self.assertEqual(r["net_rub_per_month"], 4 * 100 - 600)
        self.assertIsNone(r["payback_months"])                        # месяц в минусе — не окупается
        self.assertEqual(r["break_even_p_useful"], round((10 + 10) / 60, 3))
        self.assertEqual(r["break_even_pages_per_month"], 6.0)

    def test_pilot_values_replace_assumptions(self):
        pilot = {"time": {"pages": 2, "minutes_saved_reported": 120, "agent_output_minutes_total": 40},
                 "issues": {"precision_ratings": {"value": 0.7}}}
        p, used = pe.apply_pilot(pe.Params(), pilot)
        self.assertEqual((p.saved_min, p.triage_min, p.p_useful), (60, 20, 0.7))
        self.assertEqual(len(used), 3)
        r = pe.evaluate(p, run_usd=0)
        self.assertEqual(r["saved_min_per_page"], 60)
        self.assertIsNone(r["break_even_p_useful"])                   # при измеренной экономии доля не нужна

    def test_cli_on_repository_cost_data(self):
        """Калькулятор считается на фактическом docs/pilot/cost_data.json (только чтение)."""
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "e.md"
            self.assertEqual(pe.main(["--out", str(out)]), 0)
            self.assertIn("только ревью", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
