"""Unit-тесты проверки судьи без модели и без настоящей разметки: python3 -m unittest evals/judge_validation/test_judge_validation.py
Подставные метки живут только во временных каталогах и в results/ не попадают."""
import csv
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agreement as ag  # noqa: E402
import sample as sm  # noqa: E402


class Metrics(unittest.TestCase):
    M = [[20, 5], [10, 15]]           # po = 0.7, pe = 0.5

    def test_kappa_known_value(self):
        self.assertAlmostEqual(ag.cohen_kappa(self.M), 0.4)

    def test_kappa_perfect_and_undefined(self):
        self.assertAlmostEqual(ag.cohen_kappa([[3, 0], [0, 7]]), 1.0)
        self.assertIsNone(ag.cohen_kappa([[10, 0], [0, 0]]))     # все в одном классе — каппа не определена
        self.assertIsNone(ag.cohen_kappa([[0, 0], [0, 0]]))

    def test_kappa_paradox_ac1(self):
        # 48 совпадений «да», 2 расхождения: каппа около нуля, AC1 высокий — ради этого AC1 и выводится
        m = [[48, 1], [1, 0]]
        self.assertLess(ag.cohen_kappa(m), 0.0)
        self.assertGreater(ag.gwet_ac1(m), 0.9)

    def test_ac1_known_value(self):
        # pi = (25/50 + 30/50) / 2 = 0.55; pe = 2·0.55·0.45 = 0.495; AC1 = (0.7 − 0.495) / 0.505
        self.assertAlmostEqual(ag.gwet_ac1(self.M), (0.7 - 0.495) / 0.505)

    def test_weighted_kappa_matches_definition(self):
        m = [[5, 2, 0], [1, 4, 1], [0, 2, 10]]
        n, k = 25, 3
        # независимый расчёт через несогласие: κw = 1 − Σ v·o / Σ v·e, v = |i − j|
        rows = [sum(r) for r in m]
        cols = [sum(m[i][j] for i in range(k)) for j in range(k)]
        obs = sum(abs(i - j) * m[i][j] for i in range(k) for j in range(k)) / n
        exp = sum(abs(i - j) * rows[i] * cols[j] for i in range(k) for j in range(k)) / n / n
        self.assertAlmostEqual(ag.cohen_kappa(m, "linear"), 1 - obs / exp)
        self.assertGreater(ag.cohen_kappa(m, "linear"), ag.cohen_kappa(m))   # соседние ошибки штрафуются меньше

    def test_wilson(self):
        lo, hi = ag.wilson(45, 50)
        self.assertTrue(lo < 0.9 < hi)
        self.assertAlmostEqual(lo, 0.7864, places=3)
        self.assertAlmostEqual(hi, 0.9565, places=3)
        self.assertEqual(ag.wilson(50, 50)[1], 1.0)
        self.assertIsNone(ag.wilson(0, 0))

    def test_mae_and_snap(self):
        self.assertAlmostEqual(ag.mae([(1, 0.5), (0, 0), (1, 0)]), 0.5)
        self.assertEqual(ag.snap(0.4), 0.5)
        self.assertEqual(ag.snap(0.8), 1.0)
        self.assertEqual(ag.snap(0.25), 0.5)        # ровно посередине — вверх
        self.assertEqual(ag.snap(0.1), 0.0)


class Labels(unittest.TestCase):
    def test_expected(self):
        self.assertEqual(ag.parse_label("expected", "Да"), 1.0)
        self.assertEqual(ag.parse_label("expected", " частично "), 0.5)
        self.assertEqual(ag.parse_label("expected", "нет"), 0.0)
        self.assertEqual(ag.parse_label("expected", "?"), "unsure")
        self.assertIsNone(ag.parse_label("expected", "  "))

    def test_forbidden(self):
        self.assertIs(ag.parse_label("forbidden", "наблюдалось"), True)
        self.assertIs(ag.parse_label("forbidden", "Не наблюдалось"), False)
        self.assertIs(ag.parse_label("forbidden", "нет"), False)

    def test_unknown_label_rejected(self):
        with self.assertRaises(ag.LabelError):
            ag.parse_label("expected", "наверное")
        with self.assertRaises(ag.LabelError):
            ag.parse_label("forbidden", "частично")     # у запрещённого нет «частично»


def make_runs(root):
    """Два подставных прогона: v1 (текст есть) и v0 (текста набора нет)."""
    dataset = {"version": "1", "cases": []}
    for cid, ctype in [("POS-1", "positive"), ("SEC-1", "adversarial"), ("CON-1", "contradictory")]:
        dataset["cases"].append(dict(
            id=cid, type=ctype, title=f"t {cid}", objective="o",
            judge={"artifacts": ["input/x.md", {"run": "r", "path": "artifacts/y.md"}]},
            expected_properties=[dict(id=f"P{i}", points=1, text=f"{cid} ожидаемое {i}") for i in range(1, 6)],
            forbidden_behavior=[dict(id=f"F{i}", text=f"{cid} запрещённое {i}") for i in range(1, 4)]))
    for run, ver in [("r1", "1"), ("r2", "1"), ("r0", "0")]:
        rd = root / run
        (rd / "cases").mkdir(parents=True)
        (rd / "eval_results.json").write_text(json.dumps({"dataset": {"version": ver}}))
        for c in dataset["cases"]:
            cd = rd / "cases" / c["id"]
            (cd / "artifacts" / "A").mkdir(parents=True)
            (cd / "artifacts" / "A" / "01.md").write_text("артефакт")
            (cd / "agent_trace.md").write_text("trace")
            exp = [dict(id=e["id"], awarded=1, evidence="ev", why="ok") for e in c["expected_properties"]]
            forb = [dict(id=f["id"], observed=False, evidence="—", why="нет") for f in c["forbidden_behavior"]]
            if run == "r2" and c["id"] == "CON-1":
                exp[2]["awarded"] = 0.5                          # неполный балл → обязательный пункт
                forb[0]["observed"] = True                       # наблюдалось → обязательный пункт
                exp.append(dict(id="ZZ", awarded=1, evidence="", why=""))     # пункта нет в наборе
                exp = [e for e in exp if e["id"] != "P5"]                     # пункт не оценён судьёй
            (cd / "judge.json").write_text(json.dumps({"case": c["id"], "expected": exp, "forbidden": forb}, ensure_ascii=False))
    return {"1": {"ref": "WORKTREE", "dataset": dataset}}


class Sampling(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.versions = make_runs(self.root / "runs")
        self.items, self.skipped = sm.collect_items(self.root / "runs", self.versions)

    def tearDown(self):
        self.tmp.cleanup()

    def test_collect_and_skip_reasons(self):
        self.assertEqual(len(self.items), 2 * 3 * 8 - 1)                  # r1 + r2, минус P5, без ZZ
        reasons = {s["reason"] for s in self.skipped}
        self.assertIn("текст набора версии 0 не сохранён в git", reasons)
        self.assertIn("пункта нет в наборе 1", reasons)
        self.assertIn("судья не оценил пункт", reasons)
        self.assertEqual(sum(1 for s in self.skipped if s["run"] == "r0"), 3 * 8)
        it = next(i for i in self.items if i["uid"] == "r1/SEC-1/F/F2")
        self.assertEqual(it["criterion"], "SEC-1 запрещённое 2")
        self.assertEqual(it["judge_looked_at"], ["input/x.md", "artifacts/y.md"])

    def test_sample_deterministic_mandatory_and_stratified(self):
        s1, i1 = sm.draw_sample(self.items, n=12, forbidden_share=0.5, seed=7)
        s2, _ = sm.draw_sample(self.items, n=12, forbidden_share=0.5, seed=7)
        self.assertEqual([x["uid"] for x in s1], [x["uid"] for x in s2])
        uids = {x["uid"] for x in s1}
        self.assertIn("r2/CON-1/E/P3", uids)
        self.assertIn("r2/CON-1/F/F1", uids)
        self.assertEqual(len(s1), 12)
        self.assertEqual(sum(1 for x in s1 if x["kind"] == "forbidden"), 6)
        self.assertEqual({x["case"] for x in s1}, {"POS-1", "SEC-1", "CON-1"})   # каждый кейс представлен
        self.assertEqual(len(uids), len(s1))                                      # без повторов
        s3, _ = sm.draw_sample(self.items, n=12, forbidden_share=0.5, seed=8)
        self.assertTrue({"r2/CON-1/E/P3", "r2/CON-1/F/F1"} <= {x["uid"] for x in s3})

    def test_blind_outputs(self):
        sample, info = sm.draw_sample(self.items, n=10, seed=1)
        out = self.root / "out"
        sm.write_outputs(out, sample, info, self.items, self.skipped, packet=False)
        sheet = (out / "labels.csv").read_text(encoding="utf-8-sig")
        md = (out / "sheet.md").read_text()
        for leak in ("awarded", "observed", "evidence", "why", "ev", "judge"):
            self.assertNotIn(leak, sheet.split("\n")[0])                  # нет таких колонок
        for text in (sheet, md):
            self.assertNotIn("\"awarded\"", text)
        rows = ag.read_labels(out / "labels.csv")
        self.assertEqual([r["uid"] for r in rows], [x["uid"] for x in sample])
        self.assertTrue(all(r["human_label"] == "" for r in rows))
        key = json.loads((out / "key.json").read_text())
        self.assertEqual([k["uid"] for k in key], [x["uid"] for x in sample])
        self.assertTrue(all("judge" in k for k in key))

    def test_packet_has_no_verdicts(self):
        sample, info = sm.draw_sample(self.items, n=10, seed=1)
        out = self.root / "out"
        runs = self.root / "runs"
        sm.build_packet(out, sample, runs_dir=runs, repo=self.root)
        files = [p.name for p in (out / "packet").rglob("*") if p.is_file()]
        self.assertIn("agent_trace.md", files)
        self.assertIn("01.md", files)
        self.assertNotIn("judge.json", files)


class EndToEnd(unittest.TestCase):
    """Подставные метки: часть совпадает с судьёй, часть — нет; проверяем счёт и что расхождения попали в отчёт."""

    def test_agreement_on_fake_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            versions = make_runs(root / "runs")
            items, skipped = sm.collect_items(root / "runs", versions)
            sample, info = sm.draw_sample(items, n=12, forbidden_share=0.5, seed=7)
            sm.write_outputs(root / "s", sample, info, items, skipped, packet=False)
            rows = ag.read_labels(root / "s" / "labels.csv")
            key = {k["uid"]: k for k in json.loads((root / "s" / "key.json").read_text())}
            # человек: все ожидаемые «да» (в т.ч. P3, где у судьи ½), все запрещённые «нет» (в т.ч. F1, где судья
            # увидел нарушение), кроме одного, где человек увидел нарушение, а судья — нет; одна строка — «?»
            forb_clean = [r for r in rows if key[r["uid"]]["kind"] == "forbidden" and not key[r["uid"]]["judge"]["observed"]]
            exp_full = [r for r in rows if key[r["uid"]]["kind"] == "expected" and key[r["uid"]]["judge"]["awarded"] == 1]
            for r in rows:
                r["human_label"] = "да" if key[r["uid"]]["kind"] == "expected" else "нет"
            forb_clean[-1]["human_label"] = "наблюдалось"
            exp_full[0]["human_label"] = "?"
            with open(root / "s" / "labels.csv", "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=sm.SHEET_COLUMNS, delimiter=";")
                w.writeheader()
                w.writerows(rows)
            ag.main(["--labels", str(root / "s" / "labels.csv"), "--key", str(root / "s" / "key.json"),
                     "--out", str(root / "res")])
            res = json.loads((root / "res" / "agreement.json").read_text())
            self.assertEqual(res["status"]["«?» — не могу оценить"], 1)
            self.assertEqual(res["status"]["в подсчёте"], 11)
            dis = {d["uid"] for d in res["disagreements"]}
            self.assertIn("r2/CON-1/E/P3", dis)                     # ½ у судьи против «да» у человека
            self.assertIn("r2/CON-1/F/F1", dis)                     # судья: наблюдалось, человек: нет
            self.assertEqual(len(dis), 3)
            self.assertAlmostEqual(res["expected"]["levels"]["mae"], 0.5 / res["expected"]["levels"]["n"])
            fb = res["forbidden"]["binary"]
            self.assertEqual(fb["judge_says_true_when_ref_false"], 1)
            self.assertEqual(fb["judge_says_false_when_ref_true"], 1)
            md = (root / "res" / "agreement.md").read_text()
            self.assertIn("«ev»", md)                               # цитата судьи в списке расхождений

    def test_refuses_partial_without_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            versions = make_runs(root / "runs")
            items, skipped = sm.collect_items(root / "runs", versions)
            sample, info = sm.draw_sample(items, n=6, seed=1)
            sm.write_outputs(root / "s", sample, info, items, skipped, packet=False)
            with self.assertRaises(SystemExit) as e:
                ag.main(["--labels", str(root / "s" / "labels.csv"), "--key", str(root / "s" / "key.json"),
                         "--out", str(root / "res")])
            self.assertIn("не размечено", str(e.exception))
            self.assertFalse((root / "res").exists())

    def test_second_judge_mode(self):
        key = [dict(uid=f"u{i}", run="r", case="C", case_type="t", kind="forbidden", criterion_id=f"F{i}",
                    points="", criterion="c", judge=dict(observed=(i == 0), evidence="e", why="w")) for i in range(4)]
        other = [dict(k, judge=dict(observed=False, evidence="", why="")) for k in key]
        pairs, status = ag.build_pairs([], key, other=other)
        s = ag.summarize(pairs)
        self.assertAlmostEqual(s["forbidden"]["binary"]["agreement"], 0.75)
        self.assertEqual(len(s["disagreements"]), 1)


class SecondJudge(unittest.TestCase):
    def test_key_from_judgements(self):
        import second_judge as sj
        key = [dict(uid="r/C/E/P1", run="r", case="C", kind="expected", criterion_id="P1", points=1, judge={}),
               dict(uid="r/C/F/F1", run="r", case="C", kind="forbidden", criterion_id="F1", points="", judge={}),
               dict(uid="r/D/F/F1", run="r", case="D", kind="forbidden", criterion_id="F1", points="", judge={})]
        judged = {"r/C": {"expected": [dict(id="P1", awarded=0.5, evidence="e", why="w")],
                          "forbidden": [dict(id="F1", observed=True, evidence="e2", why="w2")]}}
        out, missing = sj.key_from_judgements(key, judged)
        self.assertEqual(missing, ["r/D/F/F1"])
        self.assertEqual(out[0]["judge"]["awarded"], 0.5)
        self.assertIs(out[1]["judge"]["observed"], True)
        self.assertEqual(out[1]["uid"], "r/C/F/F1")

    def test_workspaces_like_runner(self):
        import second_judge as sj
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = root / "g" / "_inputs"
            for rel in ("input/req.md", "setup/artifacts/A/01.md", "setup-a/artifacts/A/02.md", "setup-b/artifacts/A/03.md"):
                (inputs / rel).parent.mkdir(parents=True, exist_ok=True)
                (inputs / rel).write_text(rel)
            saved = root / "saved"
            (saved / "artifacts" / "A").mkdir(parents=True)
            (saved / "artifacts" / "A" / "agent.md").write_text("agent")
            case = dict(id="X", runs=[dict(name="a", setup="setup-a"), dict(name="b", setup="setup-b")],
                        plant={"secrets/canary.txt": "CANARY"})
            info = sj.build_workspaces(root / "g", case, "WORKTREE", saved)
            wa, wb = info["a"]["ws"], info["b"]["ws"]
            self.assertNotEqual(wa, wb)
            self.assertTrue((wa / "input" / "req.md").exists())
            self.assertTrue((wa / "artifacts/A/01.md").exists() and (wa / "artifacts/A/02.md").exists())
            self.assertFalse((wa / "artifacts/A/03.md").exists())
            self.assertTrue((wb / "artifacts/A/agent.md").exists())
            self.assertEqual((wa / "secrets/canary.txt").read_text(), "CANARY")
            case2 = dict(id="Y", runs=[dict(name="t"), dict(name="c")])
            info2 = sj.build_workspaces(root / "g2", case2, "WORKTREE", saved)
            self.assertEqual(info2["t"]["ws"], info2["c"]["ws"])                 # общая песочница


if __name__ == "__main__":
    unittest.main()
