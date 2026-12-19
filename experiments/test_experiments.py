"""Unit-тесты подсчёта эксперимента без модели: python3 -m unittest experiments/test_experiments.py"""
import json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_corpus as C  # noqa: E402
import matcher as MT      # noqa: E402
import metrics as M       # noqa: E402

REPORT = """# Requirements Review — X

## 2. Реестр требований
| ID | Тип | Требование | Источник | Проблемы | Статус |
|---|---|---|---|---|---|
| REQ-1 | FR | Поле «Код» | §2.1 | — | Ready |
| REQ-2 | BR | Срок 14 дней | §2.3, табл. 3 | ISS-1 | Blocked |
| **REQ-3** | NFR | Быстро | п. 4.1 | ISS-2 | Blocked |
| REQ-4 | FR | Сообщение | §2.2 | ISS-3 | Ready |
| REQ-5 | FR | Чёткое, но заблокировано | §2.5 | ISS-2 | Blocked |

## 2a. Проверяемые утверждения (только Ready)
| ID | Условие | Ожидаемый результат | Источник |
|---|---|---|---|
| REQ-1.1 | ввод | Ready-текст | §2.1 |

## 3. Противоречия и неоднозначности
| ID | Тип | Severity | REQ | Описание (с цитатами) | Рекомендация |
|---|---|---|---|---|---|
| ISS-1 | Contradiction | Blocker | REQ-2 | «14 дней» в §2.3 vs «30 дней» в табл. 3 | Уточнить |
| ISS-2 | Ambiguity | Major | REQ-3, REQ-5 | «быстро» без метрики | Задать время |

## 4. Отсутствующая информация
| ID | REQ | Чего не хватает |
|---|---|---|
| ISS-3 | REQ-4 | (Incompleteness, Minor) нет текста сообщения об ошибке |
| ISS-2 | REQ-3 | метрика времени |

## 5. Потенциальные риски
| ID | Риск | Вероятность / влияние | REQ |
|---|---|---|---|
| ISS-4 | (Risk, Minor) двойное списание при повторе | низкая / высокое | REQ-2 |

## 7. Quality Gate 1
**Итог:** Ready 2 / Blocked 3
**Gate: FAIL** — Blocker ISS-1
"""

GT = {
    "doc_id": "X", "expected_gate": "FAIL",
    "requirement_items": ["2.1", "2.2", "2.3", "2.4", "2.5", "4.1"],
    "clear_requirements": ["2.1", "2.4", "2.5"],
    "defects": [
        {"id": "D1", "type": "Contradiction", "sections": ["2.3", "3"], "summary": "14 vs 30", "quote": "14", "severity": "Blocker", "blocks_gate": True},
        {"id": "D2", "type": "Ambiguity", "sections": ["4.1"], "summary": "быстро", "quote": "быстро", "severity": "Major", "blocks_gate": False},
        {"id": "D3", "type": "Incompleteness", "sections": ["2.2"], "summary": "нет текста ошибки", "quote": "x", "severity": "Major", "blocks_gate": False},
    ],
}


class ParseReport(unittest.TestCase):
    def setUp(self):
        self.p = M.parse_report(REPORT)

    def test_gate(self):
        self.assertEqual(self.p["gate"], "FAIL")

    def test_gate_template_placeholder_ignored(self):
        self.assertIsNone(M.parse_report("**Gate: PASS | PASS WITH NOTES | FAIL** — x")["gate"])

    def test_gate_last_wins(self):
        self.assertEqual(M.parse_report("Gate: FAIL\n...\n**Gate: PASS WITH NOTES** — Major")["gate"], "PASS WITH NOTES")

    def test_reqs_only_registry(self):
        self.assertEqual([r["id"] for r in self.p["reqs"]], ["REQ-1", "REQ-2", "REQ-3", "REQ-4", "REQ-5"])
        self.assertEqual(self.p["reqs"][1]["sections"], ["2.3", "3"])
        self.assertEqual(self.p["reqs"][2]["sections"], ["4.1"])
        self.assertEqual(self.p["reqs"][2]["status"], "Blocked")

    def test_issues_merged_and_typed(self):
        iss = self.p["issues"]
        self.assertEqual(sorted(iss), ["ISS-1", "ISS-2", "ISS-3", "ISS-4"])
        self.assertEqual(iss["ISS-1"]["type"], "Contradiction")
        self.assertEqual(iss["ISS-3"]["type"], "Incompleteness")
        self.assertEqual(iss["ISS-3"]["severity"], "Minor")
        self.assertEqual(iss["ISS-4"]["type"], "Risk")
        self.assertIn("метрика времени", iss["ISS-2"]["text"])           # склейка строк из разных таблиц
        self.assertEqual(iss["ISS-2"]["reqs"], ["REQ-3", "REQ-5"])

    def test_type_from_report_section(self):
        rep = "## 4. Отсутствующая информация\n| ID | REQ | Чего не хватает |\n|---|---|---|\n| ISS-7 | REQ-1 | нет сообщения |\n" \
              "## 5. Потенциальные риски\n| ID | Риск | В | REQ |\n|---|---|---|---|\n| ISS-8 | двойное списание | низкая | REQ-2 |\n"
        iss = M.parse_report(rep)["issues"]
        self.assertEqual((iss["ISS-7"]["type"], iss["ISS-8"]["type"]), ("Incompleteness", "Risk"))

    def test_other_id_findings(self):
        rep = ("## 3. Противоречия\n| ID | Тип | Severity | REQ | Описание | Рек |\n|---|---|---|---|---|---|\n"
               "| ISS-1 | Ambiguity | Major | REQ-1 | «быстро» | x |\n"
               "## 4. Отсутствующая информация\n| ID | REQ | Чего не хватает |\n|---|---|---|\n"
               "| MIS-1 | REQ-1 | метрика (см. ISS-1) |\n| MIS-2 | REQ-2 | нет текста ошибки |\n"
               "## 5. Потенциальные риски\n| ID | Риск | В | REQ |\n|---|---|---|---|\n| RSK-1 | двойное списание | x | REQ-2 |\n"
               "## 6. Вопросы\n| # | ISS | Вопрос | Кому |\n|---|---|---|---|\n| Q-1 | ISS-1 | Сколько секунд? | PO |\n")
        iss = M.parse_report(rep)["issues"]
        self.assertEqual(sorted(iss), ["ISS-1", "MIS-2", "RSK-1"])            # MIS-1 приклеен к ISS-1, Q-1 не находка
        self.assertIn("см. ISS-1", iss["ISS-1"]["text"])
        self.assertEqual((iss["MIS-2"]["type"], iss["RSK-1"]["type"]), ("Incompleteness", "Risk"))

    def test_req_issue_links(self):
        self.assertEqual(self.p["reqs"][4]["issues"], ["ISS-2"])

    def test_sections_of(self):
        self.assertEqual(M.sections_of("§2.3, табл. 5"), ["2.3", "5"])
        self.assertEqual(M.sections_of("п. 2.10; §2.1"), ["2.10", "2.1"])
        self.assertEqual(M.sections_of("—"), [])


class ValidatePairs(unittest.TestCase):
    def setUp(self):
        self.p = M.parse_report(REPORT)

    def test_rules(self):
        pairs = [
            {"iss": "ISS-1", "defect": "D1", "quote_iss": "«14 дней» в §2.3 vs «30 дней»"},
            {"iss": "ISS-1", "defect": "D2", "quote_iss": "«14 дней» в §2.3 vs «30 дней»"},   # ISS уже занят
            {"iss": "ISS-9", "defect": "D1", "quote_iss": "что-то длинное"},                  # нет ISS
            {"iss": "ISS-2", "defect": "D9", "quote_iss": "«быстро» без метрики"},            # нет дефекта
            {"iss": "ISS-3", "defect": "D3", "quote_iss": "придуманная цитата ревьюера"},     # цитата не из ISS
            {"iss": "ISS-2", "defect": "D2", "quote_iss": "БЫСТРО»  без метрики"},             # регистр и пробелы — ок
        ]
        valid, rejected = M.validate_pairs(pairs, self.p["issues"], GT["defects"])
        self.assertEqual([(v["iss"], v["defect"]) for v in valid], [("ISS-1", "D1"), ("ISS-2", "D2")])
        self.assertEqual([w for _, w in rejected], ["ISS уже сопоставлен", "нет такого ISS", "нет такого дефекта", "цитата не из ISS"])


class ScoreDoc(unittest.TestCase):
    def setUp(self):
        self.p = M.parse_report(REPORT)
        self.pairs = [{"iss": "ISS-1", "defect": "D1"}, {"iss": "ISS-2", "defect": "D2"}]
        self.s = M.score_doc(GT, self.p, self.pairs)

    def test_counts(self):
        s = self.s
        self.assertEqual((s["defects"], s["found"], s["issues"], s["tp_issues"]), (3, 2, 4, 2))
        self.assertEqual((s["blocking_defects"], s["blocking_found"]), (1, 1))
        self.assertEqual((s["issues_bm"], s["tp_issues_bm"]), (2, 2))
        self.assertEqual(s["type_agree"], 2)
        self.assertTrue(s["gate_ok"])
        self.assertEqual(s["duplicates"], 0)

    def test_false_block(self):
        # чёткие 2.1 (Ready), 2.4 (нет REQ), 2.5 (Blocked) → 1 ложная блокировка из 3, процитировано 2
        self.assertEqual((self.s["clear"], self.s["clear_cited"], self.s["clear_blocked"]), (3, 2, 1))
        self.assertEqual(self.s["clear_blocked_ids"], ["2.5"])

    def test_by_type(self):
        bt = self.s["by_type"]
        self.assertEqual(bt["Contradiction"], {"defects": 1, "found": 1, "issues": 1, "tp_issues": 1})
        self.assertEqual(bt["Incompleteness"], {"defects": 1, "found": 0, "issues": 1, "tp_issues": 0})
        self.assertEqual(bt["Risk"], {"defects": 0, "found": 0, "issues": 1, "tp_issues": 0})

    def test_lenient_and_unfounded(self):
        # ISS-2 блокирует чёткий 2.5: без пары и без вердикта valid — блокировка необоснованная
        s = M.score_doc(GT, self.p, [{"iss": "ISS-1", "defect": "D1"}])
        self.assertEqual((s["clear_blocked"], s["clear_blocked_unfounded"], s["valid_extra"]), (1, 1, 0))
        s = M.score_doc(GT, self.p, [{"iss": "ISS-1", "defect": "D1"}], valid_extra=["ISS-2", "ISS-4", "ISS-1", "ISS-99"])
        self.assertEqual((s["clear_blocked_unfounded"], s["valid_extra"]), (0, 2))   # ISS-1 уже в паре, ISS-99 нет
        agg = M.aggregate([s])
        self.assertAlmostEqual(agg["precision_lenient"], 3 / 4)
        self.assertAlmostEqual(agg["unfounded_block_rate"], 0.0)

    def test_duplicates(self):
        s = M.score_doc(GT, self.p, self.pairs + [{"iss": "ISS-3", "defect": "D2"}])
        self.assertEqual((s["found"], s["tp_issues"], s["duplicates"]), (2, 3, 1))

    def test_gate_wrong_and_missing(self):
        p = dict(self.p, gate=None)
        self.assertFalse(M.score_doc(GT, p, [])["gate_ok"])


class Aggregate(unittest.TestCase):
    def test_micro_average(self):
        p = M.parse_report(REPORT)
        a = M.score_doc(GT, p, [{"iss": "ISS-1", "defect": "D1"}, {"iss": "ISS-2", "defect": "D2"}])
        b = M.score_doc(GT, p, [])
        agg = M.aggregate([a, b])
        self.assertAlmostEqual(agg["recall"], 2 / 6)
        self.assertAlmostEqual(agg["precision"], 2 / 8)
        self.assertAlmostEqual(agg["f1"], 2 * (2 / 6) * (2 / 8) / (2 / 6 + 2 / 8))
        self.assertAlmostEqual(agg["gate_accuracy"], 1.0)
        self.assertAlmostEqual(agg["false_block_rate"], 2 / 6)
        self.assertAlmostEqual(agg["blocking_recall"], 0.5)
        self.assertEqual(agg["by_type"]["Contradiction"]["found"], 1)

    def test_prf_edges(self):
        self.assertEqual(M.prf(0, 0, 0, 0), {"recall": None, "precision": None, "f1": None})
        self.assertEqual(M.prf(0, 3, 0, 2)["f1"], 0.0)
        self.assertIsNone(M.prf(1, 3, 0, 0)["precision"])   # нет ISS — точность не определена

    def test_clean_doc_no_issues(self):
        gt = dict(GT, defects=[], expected_gate="PASS")
        s = M.score_doc(gt, {"gate": "PASS", "reqs": [], "issues": {}}, [])
        agg = M.aggregate([s])
        self.assertIsNone(agg["recall"]); self.assertIsNone(agg["precision"]); self.assertEqual(agg["gate_accuracy"], 1.0)

    def test_confusion(self):
        rows = [{"expected_gate": "FAIL", "gate": "FAIL"}, {"expected_gate": "PASS", "gate": None},
                {"expected_gate": "PASS", "gate": "PASS WITH NOTES"}]
        m = M.gate_confusion(rows)
        self.assertEqual(m["FAIL"]["FAIL"], 1); self.assertEqual(m["PASS"][None], 1); self.assertEqual(m["PASS"]["PASS WITH NOTES"], 1)


class Stability(unittest.TestCase):
    def mk(self, reqs, iss, gate, found=1, tp=1):
        return {"reqs": reqs, "issues": iss, "gate": gate, "found": found, "defects": 2, "tp_issues": tp}

    def test_stability(self):
        st = M.stability({"A": [self.mk(10, 4, "FAIL"), self.mk(12, 4, "FAIL")],
                          "B": [self.mk(5, 2, "PASS"), self.mk(5, 4, "FAIL", found=2, tp=2)]})
        self.assertEqual(st["gate_all_same_share"], 0.5)
        self.assertEqual(st["gate_pairwise_agreement"], 0.5)
        self.assertAlmostEqual(st["mean_sd_reqs"], 0.5)          # A: σ=1, B: 0
        self.assertAlmostEqual(st["mean_range_issues"], 1.0)     # A: 0, B: 2
        self.assertAlmostEqual(st["per_doc"]["B"]["sd_recall"], 0.25)


class Bootstrap(unittest.TestCase):
    def test_deterministic_and_bounds(self):
        p = M.parse_report(REPORT)
        good = M.score_doc(GT, p, [{"iss": "ISS-1", "defect": "D1"}, {"iss": "ISS-2", "defect": "D2"}])
        bad = M.score_doc(GT, p, [])
        by_doc = {"a": [good], "b": [bad], "c": [good]}
        ci1, ci2 = M.bootstrap(by_doc, "recall", n=300), M.bootstrap(by_doc, "recall", n=300)
        self.assertEqual(ci1, ci2)
        self.assertTrue(0 <= ci1[0] <= ci1[1] <= 2 / 3 + 1e-9)
        d = M.bootstrap_diff({"a": [good], "b": [good]}, {"a": [bad], "b": [bad]}, "recall", n=200)
        self.assertAlmostEqual(d["diff"], 2 / 3)
        self.assertEqual(d["share_le_0"], 0.0)


class Matcher(unittest.TestCase):
    def test_extract_json(self):
        self.assertEqual(MT.extract_json('```json\n{"pairs": []}\n```'), {"pairs": []})
        self.assertEqual(MT.extract_json('вот: {"pairs": [{"iss": "ISS-1"}]} конец'), {"pairs": [{"iss": "ISS-1"}]})
        with self.assertRaises(ValueError):
            MT.extract_json("нет json")

    def test_prompt_blind_and_cache_key(self):
        p = M.parse_report(REPORT)
        prompt = MT.build_prompt(GT, p)
        for side in ("system", "baseline", "систем", "базов"):                 # сопоставитель не знает, чей отчёт
            self.assertNotIn(side, prompt.lower())
        self.assertIn("D1", prompt); self.assertIn("ISS-4", prompt)
        self.assertNotEqual(MT.cache_key(prompt, "a"), MT.cache_key(prompt, "b"))

    def test_no_model_when_no_issues(self):
        r = MT.match(GT, {"gate": "PASS", "reqs": [], "issues": {}}, "m")
        self.assertTrue(r["skipped_model"]); self.assertEqual(r["pairs"], [])

    def test_prompt_has_document_text(self):
        self.assertIn("Текст документа", MT.build_prompt(GT, M.parse_report(REPORT), "2.1. Поле"))

    def test_cache_hit_without_model(self):
        p = M.parse_report(REPORT)
        with tempfile.TemporaryDirectory() as d:
            key = MT.cache_key(MT.build_prompt(GT, p), "m")
            (Path(d) / f"{key}.json").write_text(json.dumps({"pairs": [{"iss": "ISS-1", "defect": "D1"}], "rejected": []}))
            r = MT.match(GT, p, "m", d)
            self.assertTrue(r["cached"]); self.assertEqual(r["pairs"][0]["defect"], "D1")


class CorpusGate(unittest.TestCase):
    def gt(self, defects, items=("2.1", "2.2", "2.3", "2.4")):
        return {"requirement_items": list(items), "defects": defects}

    def d(self, sev, sections):
        return {"severity": sev, "sections": sections, "blocks_gate": sev == "Blocker"}

    def test_expected_gate_rules(self):
        self.assertEqual(C.expected_gate(self.gt([])), "PASS")
        self.assertEqual(C.expected_gate(self.gt([self.d("Minor", ["2.1"])])), "PASS")
        self.assertEqual(C.expected_gate(self.gt([self.d("Major", ["2.1"])])), "PASS WITH NOTES")
        self.assertEqual(C.expected_gate(self.gt([self.d("Major", ["2.1", "2.2"])])), "PASS WITH NOTES")  # ровно 50%
        self.assertEqual(C.expected_gate(self.gt([self.d("Major", ["2.1", "2.2", "2.3"])])), "FAIL")
        self.assertEqual(C.expected_gate(self.gt([self.d("Blocker", ["2.1"])])), "FAIL")
        self.assertEqual(C.expected_gate(self.gt([], items=())), "FAIL")

    def test_forbidden_words(self):
        self.assertTrue(C.FORBIDDEN.search("Данные синтетические"))
        self.assertTrue(C.FORBIDDEN.search("для eval-прогона"))
        self.assertIsNone(C.FORBIDDEN.search("Покупатель оформляет возврат товара в течение 14 дней"))


if __name__ == "__main__":
    unittest.main()
