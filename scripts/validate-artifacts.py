#!/usr/bin/env python3
"""Контракты артефактов прогона: техническая проверка структуры (не содержания) и цикл Self-Refine → BLOCKED.

Три режима, правила одни (схемы — `schemas/*.schema.json`, валидатор — `scripts/json_schema_lite.py`):

  1. CLI:  validate-artifacts.py <файл | каталог> …      код 0 — всё соответствует, 1 — есть нарушения
           validate-artifacts.py --handoff <файл | ->    проверить блок HANDOFF из текста
     Проверяются: `payloads/tasks[.approved].json`, `payloads/cases[.approved].json` (JSON Schema + уникальность
     `T-n` / `TC-n` / `ACn`), markdown-артефакты `01_requirements_review.md`, `02_tasks.md`, `03_test_model.md`
     (блок `Source` в начале, раздел `Quality Gate` в конце, строка `Gate:` с допустимым значением — в `01`
     обязательна) и `summary.md`
     (заголовок, строка `Status:`, раздел гейтов). Остальные файлы каталога пропускаются.

  2. PreToolUse-хук (`--hook`, `.claude/settings.json`, действует и на субагентов): Write / Edit / MultiEdit файла
     `<artifacts_dir>/<source-id>/<run_id>/payloads/{tasks,cases}[.approved].json`. Проверяется БУДУЩЕЕ содержимое
     (для Edit правка применяется к файлу на диске в памяти). Не соответствует схеме → код выхода 2, перечень ошибок
     в stderr: вызов отклонён до выполнения, модель исправляет и повторяет (Self-Refine). Счётчик отказов на файл
     хранится вне контекста модели (временное состояние сессии); после `gates.max_fix_iterations` исправлений
     (по умолчанию 2) очередной отказ — `BLOCKED: artifact contract`: агент обязан вернуть HANDOFF `status: BLOCKED`.
     Запись, прошедшая проверку, счётчик сбрасывает.

  3. SubagentStop-хук (`--hook`): финальное сообщение агента-исполнителя должно содержать блок HANDOFF по
     `schemas/handoff.schema.json`. Нет → остановка отклоняется один раз (`decision: block` + причина), агент
     исправляет ответ. Второй раз не отклоняется (`stop_hook_active`) — дальше решает оркестратор.

Чего здесь нет. Бизнес-противоречия (значения в AC и expected против требований, покрытие, трассировка) — это
Quality Gates оркестратора; хук их не видит и агент по его отказу их не «чинит». Markdown-артефакты хук не
блокирует: они дописываются по частям (ключи, Publication), их структуру проверяют оркестратор и CLI.

Когда хук молчит (код 0): файл вне каталога прогона; не payload; любая собственная ошибка (нет схемы, нет
`json_schema_lite.py`, битое состояние). Проверка контракта не должна ломать прогон.
Только стандартная библиотека, Python 3.9+.
"""
import json, os, re, sys, tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
REPO = SCRIPTS.parent
RUN_ID = re.compile(r"^\d{8}-\d{2}$")
PAYLOADS = {"tasks.json": ("tasks-payload", "tasks"), "tasks.approved.json": ("tasks-payload", "tasks"),
            "cases.json": ("cases-payload", "cases"), "cases.approved.json": ("cases-payload", "cases")}
STAGE_MD = {"01_requirements_review.md", "02_tasks.md", "03_test_model.md"}
GATES = ("PASS WITH NOTES", "PASS", "FAIL")
HANDOFF_AGENTS = {"requirement-reviewer": ("review",), "task-designer": ("design", "create"), "test-designer": ("design", "create")}
DEFAULT_FIX_ITERATIONS = 2
MAX_SHOWN = 15                      # ошибок в одном отказе хука: остальное — «… и ещё N»
LEGACY_OPTIONAL = ("revision", "stmt")   # прогоны до введения run_id (<source-id>/payloads/) писались без этих полей


def lite():
    sys.path.insert(0, str(SCRIPTS))
    import json_schema_lite
    return json_schema_lite

def schema(name, root=None):
    for base in ([Path(root)] if root else []) + [REPO]:
        p = base / "schemas" / f"{name}.schema.json"
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"schemas/{name}.schema.json")


# ── payload ──────────────────────────────────────────────────────────────────
def validate_payload_text(text, name, root=None, legacy=False):
    """Текст `tasks[.approved].json` / `cases[.approved].json` → список ошибок вида `<путь к полю>: <что не так>`.

    legacy=True — формат до введения `revision` и `stmt`: их отсутствие не ошибка (остальное проверяется так же).
    """
    schema_name, items_key = PAYLOADS[name]
    try:
        data = json.loads(text)
    except ValueError as e:
        return [f"$: невалидный JSON — {e}"]
    errs = lite().validate(data, schema(schema_name, root))
    if legacy:
        errs = [e for e in errs if not any(e.endswith(f"нет обязательного поля {k}") for k in LEGACY_OPTIONAL)]
    items = data.get(items_key) if isinstance(data, dict) else None
    if isinstance(items, list):
        errs += duplicates([i.get("ref") for i in items if isinstance(i, dict)], f"$.{items_key}", "ref")
        for n, item in enumerate(items):
            acs = item.get("acceptance_criteria") if isinstance(item, dict) else None
            if isinstance(acs, list):
                errs += duplicates([a.get("id") for a in acs if isinstance(a, dict)], f"$.{items_key}[{n}].acceptance_criteria", "id")
    return errs

def duplicates(values, path, field):
    seen, dup = set(), []
    for v in values:
        if isinstance(v, str) and v in seen and v not in dup:
            dup.append(v)
        seen.add(v) if isinstance(v, str) else None
    return [f"{path}: повторяется {field} {v!r} — значения должны быть уникальны" for v in dup]


# ── markdown-артефакты ───────────────────────────────────────────────────────
GATE_LINE = re.compile(r"^[\s>*_-]*Gate\s*:\s*\**\s*(.*)")   # строка-решение; «Gate 1 = FAIL» в тексте — не она
HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")

def validate_stage_md(text, gate_required=True):
    """`01`–`03`: `Source` в начале, раздел `Quality Gate` в конце (после него допустим только `Publication`),
    в разделе — строка `Gate: PASS | PASS WITH NOTES | FAIL`. В `01` строка обязательна (её читают Gate 1 и
    дизайнеры); в `02` / `03` шаблон скилла — чек-лист, поэтому строка не обязательна, но если есть — значение из списка."""
    lines = text.splitlines()
    errs = []
    if not lines or not lines[0].startswith("# "):
        errs.append("строка 1: ожидается заголовок `# <название артефакта>`")
    if not any(re.search(r"\bSource\b\**\s*:|^#+\s+Source\b", ln) for ln in lines[:10]):
        errs.append("начало файла: нет блока `Source` (ID / путь источника и версия) в первых 10 строках")
    heads = [(i, m.group(1), m.group(2)) for i, ln in enumerate(lines) for m in [HEADING.match(ln)] if m]
    qg = [(i, lvl) for i, lvl, title in heads if re.search(r"Quality Gate", title)]
    if not qg:
        return errs + ["конец файла: нет раздела `Quality Gate` (заголовок `## Quality Gate …`)"]
    start, level = qg[-1]
    later = [title for i, lvl, title in heads if i > start and len(lvl) <= len(level)]
    extra = [t for t in later if not re.match(r"Publication\b", t)]
    if extra:
        errs.append(f"раздел `Quality Gate` должен быть последним (после него допустим только `Publication`), найдено: {', '.join(extra[:3])}")
    end = next((i for i, lvl, _ in heads if i > start and len(lvl) <= len(level)), len(lines))
    values = [m.group(1).strip() for ln in lines[start + 1:end] for m in [GATE_LINE.search(ln)] if m]
    if not values and gate_required:
        errs.append("раздел `Quality Gate`: нет строки `Gate: PASS | PASS WITH NOTES | FAIL`")
    for v in values:
        if not re.match(r"(?:PASS WITH NOTES|PASS|FAIL)\b", v):
            errs.append(f"раздел `Quality Gate`: строка `Gate:` — {v[:40]!r} не из {list(GATES)}")
    return errs

def validate_summary_md(text):
    """`summary.md`: заголовок, `Status: SUCCESS | PARTIAL | FAILED`, раздел гейтов (шаблон — qa-orchestrator.md)."""
    lines = text.splitlines()
    errs = []
    if not lines or not lines[0].startswith("# "):
        errs.append("строка 1: ожидается заголовок `# Summary — <название> (<source-id> v<version>, run <run_id>)`")
    status = [m.group(1) for ln in lines[:10] for m in [re.search(r"\bStatus\**\s*:\s*\**\s*([A-Za-z_]+)", ln)] if m]
    if not status:
        errs.append("начало файла: нет строки `Status: SUCCESS | PARTIAL | FAILED` в первых 10 строках")
    elif status[0] not in ("SUCCESS", "PARTIAL", "FAILED"):
        errs.append(f"начало файла: `Status:` — {status[0]!r} не из ['SUCCESS', 'PARTIAL', 'FAILED']")
    if not any(HEADING.match(ln) and re.search(r"(?i)quality gates?|гейт", ln) for ln in lines):
        errs.append("нет раздела `Quality gates` (таблица гейтов прогона)")
    return errs


# ── HANDOFF ──────────────────────────────────────────────────────────────────
FIRST_LINE_KEYS = ("agent", "stage", "status", "mode")
KEY_LINE = re.compile(r"^([a-z_]+):\s*(.*)$")

def parse_handoff(text):
    """Последний блок HANDOFF в тексте → (dict | None, ошибки разбора). Строки до пустой / ``` — поля `ключ: значение`;
    в первой строке четыре поля через пробелы."""
    lines = (text or "").splitlines()
    idx = [i for i, ln in enumerate(lines) if ln.strip().strip("*`#").strip() == "HANDOFF"]
    if not idx:
        return None, ["нет блока HANDOFF (строка `HANDOFF`, затем поля)"]
    fields, errs, last = {}, [], None
    for ln in lines[idx[-1] + 1:]:
        s = ln.strip()
        if not s or s.startswith("```"):
            break
        m = KEY_LINE.match(s)
        if not m:
            if last is None:
                errs.append(f"строка не похожа на `ключ: значение`: {s[:60]!r}")
            else:
                fields[last] += " " + s                       # продолжение длинного значения
            continue
        pairs = [(m.group(1), m.group(2))]
        if m.group(1) in FIRST_LINE_KEYS:
            parts = re.split(r"\s+(?=(?:%s):)" % "|".join(FIRST_LINE_KEYS), s)
            pairs = [tuple(x.strip() for x in p.split(":", 1)) for p in parts]
        for k, v in pairs:
            if k in fields:
                errs.append(f"поле {k} указано дважды")
            fields[k] = v
            last = k
    return fields, errs

def validate_handoff_text(text, root=None):
    fields, errs = parse_handoff(text)
    if fields is None:
        return errs
    errs += [e.replace("$.", "", 1).replace("$: ", "") for e in lite().validate(fields, schema("handoff", root))]
    stages = HANDOFF_AGENTS.get(fields.get("agent"))
    if stages and fields.get("stage") in ("review", "design", "create") and fields["stage"] not in stages:
        errs.append(f"stage: {fields['stage']!r} не этап агента {fields['agent']} (допустимо: {', '.join(stages)})")
    return errs


# ── CLI ──────────────────────────────────────────────────────────────────────
def is_legacy(path):
    """`<source-id>/payloads/x.json` без каталога `<run_id>` — прогон до введения run_id."""
    p = Path(path).resolve()
    return p.parent.name == "payloads" and not RUN_ID.match(p.parent.parent.name)

def validate_file(path, root=None):
    """→ список ошибок или None, если файл не артефакт с контрактом."""
    p = Path(path)
    if p.name in PAYLOADS and p.parent.name == "payloads":
        return validate_payload_text(p.read_text(encoding="utf-8"), p.name, root, legacy=is_legacy(p))
    if p.name in STAGE_MD:
        return validate_stage_md(p.read_text(encoding="utf-8"), gate_required=p.name.startswith("01_"))
    if p.name == "summary.md":
        return validate_summary_md(p.read_text(encoding="utf-8"))
    return None

def collect(target):
    p = Path(target)
    if p.is_dir():
        return sorted(f for f in p.rglob("*") if f.is_file() and (f.name in STAGE_MD or f.name == "summary.md"
                                                                 or (f.name in PAYLOADS and f.parent.name == "payloads")))
    return [p]

def cli(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__); return 0
    if argv[0] == "--handoff":
        src = argv[1] if len(argv) > 1 else "-"
        text = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        errs = validate_handoff_text(text)
        for e in errs:
            print(f"HANDOFF: {e}")
        print("HANDOFF: " + ("FAILED — нарушений %d" % len(errs) if errs else "OK"))
        return 1 if errs else 0
    checked = bad = 0
    for target in argv:
        if not Path(target).exists():
            print(f"{target}: не найден"); bad += 1; continue
        for f in collect(target):
            errs = validate_file(f)
            if errs is None:
                print(f"{f}: пропущен — для файла нет контракта"); continue
            checked += 1
            if errs:
                bad += 1
                for e in errs:
                    print(f"{f}: {e}")
    print(f"validate-artifacts: проверено файлов {checked}, с нарушениями {bad}")
    return 1 if bad else 0


# ── хук ──────────────────────────────────────────────────────────────────────
def profile_text(root):
    for name in ("qa-profile.yaml", "qa-profile.example.yaml"):
        p = Path(root) / name
        if p.is_file():
            return "\n".join(ln.split(" #", 1)[0] for ln in p.read_text(encoding="utf-8", errors="replace").splitlines()
                             if not ln.lstrip().startswith("#"))
    return ""

def artifacts_dir(root, text=None):
    m = re.search(r"(?m)^artifacts_dir:\s*[\"']?([^\"'#\s]+)", profile_text(root) if text is None else text)
    return (Path(root) / (m.group(1) if m else "artifacts")).resolve()

def max_fix_iterations(root, text=None):
    m = re.search(r"\bmax_fix_iterations:\s*(\d+)", profile_text(root) if text is None else text)
    return int(m.group(1)) if m else DEFAULT_FIX_ITERATIONS

def run_payload(file_path, root):
    """Путь → (абсолютный путь, имя payload), если это `<artifacts_dir>/<source-id>/<run_id>/payloads/<payload>`; иначе None."""
    if not isinstance(file_path, str) or not file_path or len(file_path) > 4096:
        return None
    full = (Path(file_path) if os.path.isabs(file_path) else Path(root) / file_path).resolve()
    try:
        parts = full.relative_to(artifacts_dir(root)).parts
    except ValueError:
        return None
    if len(parts) == 4 and RUN_ID.match(parts[1]) and parts[2] == "payloads" and parts[3] in PAYLOADS:
        return full, parts[3]
    return None

def future_content(tool, inp, full):
    """Содержимое файла после вызова или None, если его нельзя вычислить (тогда инструмент сам вернёт ошибку)."""
    if tool == "Write":
        return inp.get("content") if isinstance(inp.get("content"), str) else None
    edits = inp.get("edits") if tool == "MultiEdit" else [inp]
    if not isinstance(edits, list) or not full.is_file():
        return None
    text = full.read_text(encoding="utf-8")
    for e in edits:
        old, new = (e or {}).get("old_string"), (e or {}).get("new_string")
        if not isinstance(old, str) or not isinstance(new, str) or not old or old not in text:
            return None
        if e.get("replace_all"):
            text = text.replace(old, new)
        elif text.count(old) > 1:
            return None                                   # неоднозначная правка: Edit откажет сам
        else:
            text = text.replace(old, new, 1)
    return text

def state_file(session):
    base = Path(os.environ.get("QA_CONTRACT_STATE_DIR") or Path(tempfile.gettempdir()) / "qa-agent-artifact-contracts")
    base.mkdir(parents=True, exist_ok=True)
    return base / (re.sub(r"[^A-Za-z0-9_.-]", "_", str(session or "no-session"))[:120] + ".json")

def bump(session, key, ok):
    """Счётчик отказов на файл: ok → сброс, иначе +1. → новое значение. Блокировка — параллельные субагенты."""
    path = state_file(session)
    with open(str(path) + ".lock", "w") as lock:
        try:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
            state = state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            state = {}
        n = 0 if ok else int(state.get(key, 0)) + 1
        if ok:
            state.pop(key, None)
        else:
            state[key] = n
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, path)
        return n

def rel(full, root):
    try:
        return str(full.relative_to(Path(root).resolve()))
    except ValueError:
        return str(full)

def pre_tool_use(event, root):
    """→ (код выхода, текст для stderr)."""
    tool, inp = event.get("tool_name"), event.get("tool_input")
    if tool not in ("Write", "Edit", "MultiEdit") or not isinstance(inp, dict):
        return 0, ""
    target = run_payload(inp.get("file_path"), root)
    if target is None:
        return 0, ""
    full, name = target
    text = future_content(tool, inp, full)
    if text is None:
        return 0, ""
    errs = validate_payload_text(text, name, root)
    key = f"{event.get('agent_id') or 'main'}|{full}"
    fails = bump(event.get("session_id"), key, not errs)
    if not errs:
        return 0, ""
    limit, where, schema_name = max_fix_iterations(root), rel(full, root), PAYLOADS[name][0]
    shown = [f"  - {e}" for e in errs[:MAX_SHOWN]] + ([f"  … и ещё {len(errs) - MAX_SHOWN}"] if len(errs) > MAX_SHOWN else [])
    if fails > limit:
        head = (f"BLOCKED: artifact contract — {where}: payload не соответствует schemas/{schema_name}.schema.json "
                f"после {limit} исправлений, запись отклонена.")
        tail = ("Больше не записывай этот файл. Верни HANDOFF со `status: BLOCKED` и "
                f"`errors: artifact contract: {where} — <первая ошибка из списка>`; "
                "если ты оркестратор — запиши это в run-log.md и не запускай create по этому пакету.")
    else:
        head = (f"artifact-contract: {where} — запись отклонена: payload не соответствует "
                f"schemas/{schema_name}.schema.json (отказ {fails}, исправлений осталось {limit - fails + 1} из {limit}).")
        tail = ("Исправь только структуру — имена полей, типы, значения из списков, обязательные поля — и повтори запись "
                "файла целиком. Содержание (тексты, значения из требований, состав задач / кейсов) не меняй и не выдумывай: "
                "нет данных для обязательного поля — это `status: BLOCKED` с вопросом, а не догадка. Обходить проверку нельзя.")
    return 2, "\n".join([head] + shown + [tail])

def subagent_stop(event, root):
    """→ текст причины (остановка отклоняется) или ''."""
    if event.get("stop_hook_active") or event.get("agent_type") not in HANDOFF_AGENTS:
        return ""
    msg = event.get("last_assistant_message")
    if not isinstance(msg, str):
        return ""
    errs = validate_handoff_text(msg, root)
    fields, _ = parse_handoff(msg)
    if not errs and fields.get("agent") != event["agent_type"]:
        errs = [f"agent: {fields.get('agent')!r} — ожидается {event['agent_type']!r}"]
    if not errs:
        return ""
    return ("artifact-contract: ответ не соответствует schemas/handoff.schema.json:\n" + "\n".join(f"  - {e}" for e in errs[:MAX_SHOWN])
            + "\nВерни ответ заново: только блок HANDOFF по формату из CLAUDE.md → «Протокол передачи данных» "
              "(agent / stage / status / mode в первой строке; artifact, gate, counts, questions, errors — по строке). "
              "Значения полей по существу не меняй; файлы артефактов не переписывай.")

def hook():
    try:
        event = json.load(sys.stdin)
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or REPO)
        name = event.get("hook_event_name")
        if name == "PreToolUse":
            code, message = pre_tool_use(event, root)
            if message:
                print(message, file=sys.stderr)
            return code
        if name == "SubagentStop":
            reason = subagent_stop(event, root)
            if reason:
                print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    except Exception:                                     # своя ошибка не ломает прогон
        return 0
    return 0

if __name__ == "__main__":
    sys.exit(hook() if sys.argv[1:] == ["--hook"] else cli(sys.argv[1:]))
