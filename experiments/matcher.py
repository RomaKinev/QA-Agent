"""LLM-сопоставитель: найденные ISS-n ↔ дефекты из ground truth.

Сопоставитель не знает, чей отчёт (система или базовое решение): ему дают только дефекты эталона, строки ISS
и реестр REQ → разделы. Он возвращает пары с дословной цитатой из ISS; metrics.validate_pairs отбрасывает пары
с несуществующими ID, с цитатой не из текста ISS и повторное использование одного ISS.
"""
import hashlib, json, re, subprocess, tempfile
from pathlib import Path

RUBRIC_VERSION = "m3"

RUBRIC = """Ты — строгий эксперт по сопоставлению. Даны: (А) список эталонных проблем документа требований и
(Б) список проблем, которые нашёл ревьюер (ID вида ISS-n, MIS-n, RSK-n и др. — далее «ISS») в том же документе, и (В) реестр требований ревьюера
REQ-n → разделы документа. Найди, какие ISS описывают те же проблемы, что эталонные.

Правила сопоставления (все обязательны):
1. Место. ISS относится к тому же месту документа, что эталонная проблема: упоминает хотя бы один её раздел
   (прямо, через REQ-n из реестра, ссылающийся на этот раздел, или цитатой текста из этого раздела).
2. Суть. ISS называет ту же проблему, а не другую проблему того же места:
   - Contradiction — ISS указывает на конфликт именно этих двух утверждений (достаточно назвать оба значения/правила
     или явно сказать, что одно противоречит другому). Замечание только об одной стороне («неясно, 14 дней каких») —
     НЕ совпадение;
   - Ambiguity / Untestable — ISS критикует ту же размытую формулировку или отсутствие того же критерия;
   - Incompleteness — ISS называет то же отсутствующее поведение / данные (не любое другое);
   - Risk — ISS описывает тот же опасный сценарий.
3. Тип ISS может отличаться от типа эталона (например, Ambiguity вместо Untestable), если суть совпадает.
   Severity не важна.
4. Один ISS сопоставляется не более чем с одной эталонной проблемой — с наиболее точной. Одна эталонная проблема
   может получить несколько ISS (дубликаты) — перечисли все.
5. Общая фраза «многие требования размыты» без указания конкретного места — не совпадение.
6. Сомневаешься — не сопоставляй. Не додумывай за ревьюера.

Для каждой пары дай quote_iss — ДОСЛОВНЫЙ фрагмент (5–25 слов) текста ISS из списка (Б), который показывает
совпадение, и короткое обоснование. Цитаты, которых нет в тексте ISS, будут отброшены автоматически.

Для каждого ISS без пары дай вердикт valid:
   - true — ISS указывает на реальную проблему текста (размытость, пробел, противоречие, риск), которая
     действительно есть в документе: место существует, и утверждение ISS о тексте верно;
   - false — утверждение ISS неверно (документ это прямо определяет), ISS повторяет уже сопоставленный ISS,
     или это вкусовое замечание к формулировке без влияния на поведение.
   Для вердикта тебе дан текст документа (Г).

Ответ — только JSON без пояснений и без markdown-ограждений:
{"pairs": [{"iss": "ISS-3", "defect": "D2", "quote_iss": "...", "reason": "..."}],
 "unmatched_iss": [{"iss": "ISS-7", "valid": true, "note": "почему не совпадает ни с одной и почему valid"}]}
"""


def build_prompt(gt, parsed, doc_text=""):
    defects = [{k: d[k] for k in ("id", "type", "sections", "summary", "quote")} for d in gt["defects"]]
    issues = [{"id": i["id"], "type": i["type"], "severity": i["severity"], "text": i["text"]} for i in parsed["issues"].values()]
    reqs = [{"id": r["id"], "sections": r["sections"]} for r in parsed["reqs"]]
    return (RUBRIC + "\n(А) Эталонные проблемы:\n" + json.dumps(defects, ensure_ascii=False, indent=1)
            + "\n\n(Б) Проблемы ревьюера:\n" + json.dumps(issues, ensure_ascii=False, indent=1)
            + "\n\n(В) Реестр требований ревьюера (REQ → разделы):\n" + json.dumps(reqs, ensure_ascii=False)
            + "\n\n(Г) Текст документа:\n" + doc_text)


def cache_key(prompt, model):
    return hashlib.sha256(f"{RUBRIC_VERSION}\n{model}\n{prompt}".encode()).hexdigest()[:16]


def extract_json(text):
    text = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j < 0:
        raise ValueError("в ответе нет JSON")
    return json.loads(text[i:j + 1])


def call_model(prompt, model, timeout=600):
    """claude -p без инструментов, без настроек проекта, в пустом каталоге. → (text, cost_usd, raw_result)."""
    with tempfile.TemporaryDirectory(prefix="qa-exp-match-") as d:
        cmd = ["claude", "-p", "--output-format", "json", "--tools", "", "--setting-sources", "",
               "--strict-mcp-config", "--no-session-persistence", "--model", model]
        p = subprocess.run(cmd, input=prompt, cwd=d, capture_output=True, text=True, timeout=timeout)
    res = json.loads(p.stdout) if p.stdout.strip().startswith("{") else {"result": p.stdout, "is_error": True,
                                                                            "stderr": p.stderr[-2000:]}
    return res.get("result") or "", res.get("total_cost_usd"), res


def match(gt, parsed, model, cache_dir=None, retries=1, doc_text=""):
    """→ dict {pairs (проверенные), rejected, unmatched_iss, cost_usd, cached, key}."""
    from metrics import validate_pairs
    if not parsed["issues"]:
        return {"pairs": [], "rejected": [], "unmatched_iss": [], "cost_usd": 0.0, "cached": False, "key": None, "skipped_model": True}
    prompt = build_prompt(gt, parsed, doc_text)
    key = cache_key(prompt, model)
    cf = Path(cache_dir) / f"{key}.json" if cache_dir else None
    if cf and cf.exists():
        out = json.loads(cf.read_text()); out["cached"] = True
        return out
    last_err, cost = None, 0.0
    for _ in range(retries + 1):
        text, c, raw = call_model(prompt, model)
        cost += c or 0.0
        try:
            data = extract_json(text)
            break
        except (ValueError, json.JSONDecodeError) as e:
            last_err = f"{e}: {text[:300]!r}"
    else:
        return {"error": last_err, "pairs": [], "rejected": [], "unmatched_iss": [], "cost_usd": cost, "cached": False, "key": key}
    valid, rejected = validate_pairs(data.get("pairs"), parsed["issues"], gt["defects"])
    paired = {p["iss"] for p in valid}
    out = {"pairs": valid, "rejected": [{"pair": p, "why": w} for p, w in rejected],
           "unmatched_iss": [u for u in data.get("unmatched_iss", []) if isinstance(u, dict) and u.get("iss") not in paired],
           "valid_extra": sorted({u.get("iss") for u in data.get("unmatched_iss", []) if isinstance(u, dict)
                                  and u.get("valid") is True and u.get("iss") in parsed["issues"]} - paired),
           "cost_usd": round(cost, 4), "cached": False, "key": key,
           "model": model, "rubric": RUBRIC_VERSION}
    if cf:
        cf.parent.mkdir(parents=True, exist_ok=True); cf.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out
