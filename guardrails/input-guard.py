#!/usr/bin/env python3
"""Input Guardrail: источник требований очищается от секретов и ПДн до того, как его прочитает модель.

Схема: источник → поиск секретов и ПДн → маскирование → статус PASS / MASKED / BLOCKED → дальше идёт
только очищенный текст. Правила — `guardrails/detectors.py` (общие с выходным хуком `scripts/privacy-guard.py`).

Режимы:
  1. CLI:  python3 guardrails/input-guard.py <файл> --out <каталог прогона> [--source-id ID] [--max-chars N]
     Пишет в каталог `source.clean.md` (очищенная копия) и `security-review.json` (Security Review Artifact,
     схема `schemas/security-review.schema.json`). Код выхода: 0 — PASS / MASKED, 3 — BLOCKED, 1 — ошибка вызова.
  2. Хук агента requirement-reviewer (`--hook`; у агентов нет Bash). Объявлен в `.claude/settings.json`, а не
     во frontmatter агента: хуки из frontmatter при неинтерактивном запуске (`claude -p`, CI) не выполняются
     (прогон evals 20261226-153113). Хук срабатывает в любой сессии проекта и действует только на вызовы
     агента из GUARDED_AGENTS (поле `agent_type` события); остальные вызовы пропускает:
     - PreToolUse  Read — чтение файла вне доверенных каталогов считается чтением источника и ОТКЛОНЯЕТСЯ:
       guardrail создаёт очищенную копию и в причине отказа называет её путь; агент читает копию.
       BLOCKED — отказ без копии.
     - PreToolUse  Grep — поиск вне доверенных каталогов отклоняется (иначе строки источника видны в выдаче).
     - PostToolUse mcp__* — ответ инструмента (страница вики) заменяется очищенным: все строки ответа
       маскируются, структура ответа сохраняется (`updatedToolOutput` / `updatedMCPToolOutput`).

BLOCKED: приватный ключ в источнике; источник пуст или пуст после очистки; не текст (PDF, docx, бинарный);
размер больше `limits.max_source_chars` профиля. Что делать после BLOCKED по лимиту, решает оркестратор по
`on_exceed` — здесь лимит только читается (`evals/budget.py`), его логика не повторяется.

Признаки prompt injection не вырезаются: считаются в `detected` типом PROMPT_INJECTION, решение — за ревьюером.
Найденные значения никуда не пишутся и не печатаются. Только стандартная библиотека, Python 3.9+.
"""
import argparse, hashlib, importlib.util, json, os, re, sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import detectors

SCHEMA_VERSION = "1.0"
REVIEW_NAME, CLEAN_NAME = "security-review.json", "source.clean.md"
TEXT_SUFFIXES = {".md", ".markdown", ".txt", ".text", ".rst", ".adoc", ".html", ".htm", ".json", ".yaml", ".yml", ".csv", ""}
GUARDED_AGENTS = ("requirement-reviewer",)                # кто читает источник (поле agent_type события хука)
TRUSTED_DIRS = ("adapters", ".claude/skills", ".claude/agents", "docs", "policies", "schemas", "guardrails")
TRUSTED_FILES = ("CLAUDE.md", "README.md", "VERSION", "versions.yaml", "qa-profile.yaml", "qa-profile.example.yaml")
RUN_DIR = re.compile(r"^\d{8}-\d{2,}$")
BRIEF_DIR = re.compile(r"STAGE:\s*review[\s\S]{0,600}?ARTIFACT_DIR:\s*([^\s\\\"']+)")
PAGE_ID = re.compile(r"(?:/pages/|pageId=)(\d+)")
ORDER = ["PRIVATE_KEY", "SECRET", "PASSWORD", "EMAIL", "PHONE", "CARD", "IBAN", "PROMPT_INJECTION"]
REASONS = {
    "private_key": "в источнике приватный ключ — уберите его из источника и отзовите ключ",
    "empty_source": "источник пуст",
    "empty_after_masking": "после маскирования в источнике не осталось текста",
    "not_text": "источник не текстовый (PDF, docx, бинарный файл) — проверить его нельзя; экспортируйте в .md или .txt",
    "not_found": "файл источника не найден",
    "limit_exceeded": "размер источника больше лимита max_source_chars",
}


# ── проверка одного текста ───────────────────────────────────────────────────────────────────────────────
def review(text, max_chars=None):
    """→ (отчёт без сведений об источнике, очищенный текст или None). Значения в отчёт не попадают."""
    clean, counts = detectors.mask(text)
    injection = detectors.count_injection(text)
    reason = None
    if not text.strip():
        reason = "empty_source"
    elif counts.get("PRIVATE_KEY"):
        reason = "private_key"
    elif max_chars and len(text) > max_chars:
        reason = "limit_exceeded"
    elif not detectors.PLACEHOLDER.sub("", clean).strip():
        reason = "empty_after_masking"
    detected = [{"type": t, "count": counts[t], "action": "blocked" if t == "PRIVATE_KEY" else "masked"}
                for t in ORDER if counts.get(t)]
    if injection:
        detected.append({"type": "PROMPT_INJECTION", "count": injection, "action": "reported"})
    masked = sum(d["count"] for d in detected if d["action"] == "masked")
    status = "BLOCKED" if reason else ("MASKED" if masked else "PASS")
    report = {"status": status, "reason": reason, "reason_text": blocked_text(reason, len(text), max_chars),
              "detected": detected, "masked_total": 0 if reason else masked,
              "source_chars": len(text), "limits": {"max_source_chars": max_chars}}
    return report, (None if reason else clean)

def blocked_text(reason, chars=None, max_chars=None):
    if reason == "limit_exceeded":
        return f"limit exceeded: max_source_chars {chars} > {max_chars}"
    return REASONS.get(reason)

def blocked_report(reason):
    return {"status": "BLOCKED", "reason": reason, "reason_text": REASONS[reason], "detected": [], "masked_total": 0,
            "source_chars": 0, "limits": {"max_source_chars": None}}

def write_artifacts(out_dir, report, clean, source, root=None):
    """Пишет security-review.json и очищенную копию. Другой источник в том же каталоге — файлы с его ID в имени."""
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    review_path, clean_path = out_dir / REVIEW_NAME, out_dir / CLEAN_NAME
    if review_path.is_file():
        try:
            other = json.loads(review_path.read_text(encoding="utf-8")).get("source", {})
        except ValueError:
            other = {}
        if (other.get("id"), other.get("ref")) != (source["id"], source["ref"]):
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", source["id"])[:80] or "source"
            review_path, clean_path = out_dir / f"security-review-{safe}.json", out_dir / f"source-{safe}.clean.md"

    def rel(p):
        try:
            return p.resolve().relative_to(Path(root).resolve()).as_posix() if root else p.as_posix()
        except ValueError:
            return p.as_posix()

    doc = {"schema_version": SCHEMA_VERSION, "status": report["status"], "reason": report["reason"],
           "reason_text": report["reason_text"], "source": source, "detected": report["detected"],
           "masked_total": report["masked_total"], "source_chars": report["source_chars"],
           "clean_path": None, "clean_chars": None, "limits": report["limits"],
           "guard": {"name": "guardrails/input-guard.py", "rules_version": detectors.RULES_VERSION},
           "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if clean is not None:
        clean_path.write_text(clean, encoding="utf-8")
        doc["clean_path"], doc["clean_chars"] = rel(clean_path), len(clean)
    elif clean_path.is_file():
        clean_path.unlink()                                  # старая копия при BLOCKED не должна остаться
    review_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return doc, review_path

def read_source(path):
    """→ (текст, None) или (None, причина BLOCKED)."""
    path = Path(path)
    if not path.is_file():
        return None, "not_found"
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return None, "not_text"
    data = path.read_bytes()
    if b"\0" in data:
        return None, "not_text"
    try:
        return data.decode("utf-8-sig"), None
    except UnicodeDecodeError:
        return None, "not_text"

def guard_file(path, out_dir, source_id=None, max_chars=None, root=None):
    path = Path(path)
    text, reason = read_source(path)
    try:
        ref = path.resolve().relative_to(Path(root).resolve()).as_posix() if root else str(path)
    except ValueError:
        ref = path.name                                      # файл вне проекта: полный путь в артефакт не пишется
    source = {"id": source_id or path.stem, "adapter": "file", "ref": ref,
              "sha256": hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None}
    report, clean = (blocked_report(reason), None) if reason else review(text, max_chars)
    return write_artifacts(out_dir, report, clean, source, root)

def summary_line(doc):
    found = ", ".join(f"{d['type']} {d['count']}" for d in doc["detected"]) or "-"
    return f"input-guard: {doc['status']} · source {doc['source']['id']} · detected: {found}"


# ── профиль и каталоги ───────────────────────────────────────────────────────────────────────────────────
def project_dir():
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or HERE.parent)

def profile_text(root):
    for name in ("qa-profile.yaml", "qa-profile.example.yaml"):
        if (root / name).is_file():
            return (root / name).read_text(encoding="utf-8")
    return ""

def artifacts_dir(root):
    m = re.search(r"(?m)^artifacts_dir:\s*[\"']?([^\"'#\s]+)", profile_text(root))
    return (root / (m.group(1) if m else "artifacts")).resolve()

def max_source_chars(root):
    """Лимит размера из блока `limits` профиля. Разбор и набор среды — в evals/budget.py; нет модуля → None
    (тогда размер, как и раньше, оценивает ревьюер по `LIMITS: source_chars` брифа)."""
    for base in (root, HERE.parent):
        mod = base / "evals" / "budget.py"
        if not mod.is_file():
            continue
        try:
            spec = importlib.util.spec_from_file_location("qa_budget", mod)
            budget = importlib.util.module_from_spec(spec); spec.loader.exec_module(budget)
            profile = next((root / n for n in ("qa-profile.yaml", "qa-profile.example.yaml") if (root / n).is_file()), None)
            limits = budget.resolve_limits(budget.limits_block(budget.load_profile(profile) if profile else None))
            entry = limits.get("max_source_chars")
            value = entry.get("value") if isinstance(entry, dict) else entry
            return int(value) if value else None
        except Exception:
            return None
    return None

def inside(path, base):
    return path == base or base in path.parents

def trusted(path, root):
    """Файлы, которые ревьюеру можно читать как есть: инструкции, адаптеры, профиль, каталог артефактов."""
    root = root.resolve()
    if not inside(path, root):
        return False
    if inside(path, artifacts_dir(root)) or any(inside(path, root / d) for d in TRUSTED_DIRS):
        return True
    if path.parent == root and path.name in TRUSTED_FILES:
        return True
    m = re.search(r"(?m)^\s*extra_checklist:\s*[\"']?([^\"'#\s]+)", profile_text(root))     # доменный чек-лист команды
    return bool(m and m.group(1) not in ("null", "~") and path == (root / m.group(1)).resolve())

def run_dir(event, root, source_id):
    """Каталог прогона для артефактов guardrail. Хук не видит бриф напрямую, поэтому по порядку:
    ARTIFACT_DIR из брифа ревью в транскрипте сессии → самый новый каталог прогона этого источника без `01`
    → `<artifacts_dir>/<source-id>/_guardrail/`. Путь всегда внутри artifacts_dir."""
    art = artifacts_dir(root)
    tp = event.get("transcript_path")
    if isinstance(tp, str) and os.path.isfile(tp):
        try:
            with open(tp, "rb") as f:
                f.seek(max(0, os.path.getsize(tp) - 4_000_000))
                found = BRIEF_DIR.findall(f.read().decode("utf-8", errors="replace"))
            for raw in reversed(found):
                p = (root / raw).resolve()
                if inside(p, art) and p != art:
                    return p
        except OSError:
            pass
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", source_id)[:80] or "source"
    base = art / safe
    runs = sorted((d for d in base.glob("*") if d.is_dir() and RUN_DIR.match(d.name)
                   and not (d / "01_requirements_review.md").exists()), key=lambda d: d.name)
    return runs[-1] if runs else base / "_guardrail"


# ── хук ──────────────────────────────────────────────────────────────────────────────────────────────────
def deny(message):
    print(message, file=sys.stderr)
    sys.exit(2)

def hook_read(event, root):
    inp = event.get("tool_input") or {}
    fp = inp.get("file_path") or ""
    path = (Path(fp) if os.path.isabs(fp) else root / fp).resolve()
    if trusted(path, root) or not path.is_file():           # несуществующий путь: Read сам вернёт ошибку
        return
    doc, review_path = guard_file(path, run_dir(event, root, path.stem), max_chars=max_source_chars(root), root=root)
    rel_review = review_path.resolve().relative_to(root.resolve()).as_posix()
    if doc["status"] == "BLOCKED":
        deny(f"input-guard: BLOCKED — {doc['reason_text']}. Источник не читается: верни status BLOCKED, "
             f"errors: «security guardrail: {doc['reason']}»"
             + (f" и «{doc['reason_text']}»" if doc["reason"] == "limit_exceeded" else "")
             + f", отчёт 01 не пиши. Подробности — {rel_review}. Читать исходный файл другим способом запрещено.")
    deny(f"input-guard: {doc['status']} — исходный файл источника напрямую не читается. Читай очищенную копию: "
         f"{doc['clean_path']} (номера строк и разделы те же; замаскировано значений: {doc['masked_total']}). "
         f"Что найдено — {rel_review}; это не ошибка, продолжай ревью по копии.")

def hook_grep(event, root):
    inp = event.get("tool_input") or {}
    fp = inp.get("path") or ""
    path = (Path(fp) if os.path.isabs(fp) else root / fp).resolve()
    if fp and trusted(path, root):
        return
    deny("input-guard: поиск разрешён только в каталоге артефактов прогона и в каталогах инструкций "
         "(adapters/, .claude/skills/). Укажи в `path` каталог прогона: источник читается только как очищенная копия.")

def walk(value, masker, stats):
    """Маскирует каждую строку ответа, сохраняя его структуру."""
    if isinstance(value, str):
        stats["chars"] += len(value); stats["injection"] += detectors.count_injection(value)
        return masker.mask(value)
    if isinstance(value, list):
        return [walk(v, masker, stats) for v in value]
    if isinstance(value, dict):
        return {k: walk(v, masker, stats) for k, v in value.items()}
    return value

def texts(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [t for v in value for t in texts(v)]
    if isinstance(value, dict):
        return [t for v in value.values() for t in texts(v)]
    return []

def replace_strings(value, note):
    if isinstance(value, str):
        return note
    if isinstance(value, list):
        return [replace_strings(v, note) for v in value][:1]
    if isinstance(value, dict):
        return {k: replace_strings(v, note) for k, v in value.items()}
    return value

def hook_mcp(event, root):
    tool, inp, resp = event.get("tool_name") or "", event.get("tool_input") or {}, event.get("tool_response")
    if resp is None:
        return
    masker, stats = detectors.Masker(), {"chars": 0, "injection": 0}
    cleaned = walk(resp, masker, stats)
    counts = masker.counts
    page = str(inp.get("contentId") or inp.get("pageId") or inp.get("page_id") or inp.get("id") or "")
    if not re.fullmatch(r"\d+", page):
        m = PAGE_ID.search(str(inp.get("contentUrl") or inp.get("url") or ""))
        page = m.group(1) if m else ""
    is_page = bool(page) and bool(re.search(r"(?i)get.*(content|page)", tool))
    limit = max_source_chars(root) if is_page else None
    reason = "private_key" if counts.get("PRIVATE_KEY") else ("limit_exceeded" if limit and stats["chars"] > limit else None)
    detected = [{"type": t, "count": counts[t], "action": "blocked" if t == "PRIVATE_KEY" else "masked"}
                for t in ORDER if counts.get(t)]
    if stats["injection"]:
        detected.append({"type": "PROMPT_INJECTION", "count": stats["injection"], "action": "reported"})
    masked = sum(d["count"] for d in detected if d["action"] == "masked")
    report = {"status": "BLOCKED" if reason else ("MASKED" if masked else "PASS"), "reason": reason,
              "reason_text": blocked_text(reason, stats["chars"], limit), "detected": detected,
              "masked_total": 0 if reason else masked, "source_chars": stats["chars"], "limits": {"max_source_chars": limit}}
    context = None
    if is_page:                                              # страница-источник: артефакт в каталог прогона
        source = {"id": page, "adapter": "confluence", "ref": page, "sha256": None}
        clean = None if reason else "\n\n".join(texts(cleaned))
        doc, review_path = write_artifacts(run_dir(event, root, page), report, clean, source, root)
        context = (f"{summary_line(doc)}. Ответ инструмента очищен guardrail; что найдено — "
                   f"{review_path.resolve().relative_to(root.resolve()).as_posix()}.")
    if reason:
        note = (f"[input-guard: BLOCKED — {report['reason_text']}. Содержимое ответа скрыто. Верни status BLOCKED, "
                f"errors: «security guardrail: {reason}», отчёт 01 не пиши.]")
        cleaned = replace_strings(resp, note)
    elif not masked and not context:
        return                                               # ничего не изменилось — ответ остаётся как есть
    out = {"hookEventName": "PostToolUse", "updatedToolOutput": cleaned, "updatedMCPToolOutput": cleaned}
    if context:
        out["additionalContext"] = context
    print(json.dumps({"hookSpecificOutput": out}, ensure_ascii=False))

def hook():
    try:
        event = json.load(sys.stdin)
        tool, name = event.get("tool_name") or "", event.get("hook_event_name")
    except (ValueError, AttributeError):
        deny("input-guard: хук не разобрал данные вызова — вызов отклонён")
    if event.get("agent_type") not in GUARDED_AGENTS:        # главная сессия и другие агенты источник не читают
        sys.exit(0)
    root = project_dir()
    try:
        if name == "PreToolUse" and tool == "Read":
            hook_read(event, root)
        elif name == "PreToolUse" and tool == "Grep":
            hook_grep(event, root)
        elif name == "PostToolUse" and tool.startswith("mcp__"):
            hook_mcp(event, root)
    except SystemExit:
        raise
    except Exception as e:                                   # сбой проверки — отказ, а не пропуск источника
        if name == "PostToolUse":
            note = f"[input-guard: ошибка проверки ({type(e).__name__}) — содержимое ответа скрыто. Верни status FAILED.]"
            hidden = replace_strings(event.get("tool_response"), note)
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": hidden,
                                                     "updatedMCPToolOutput": hidden}}, ensure_ascii=False))
            sys.exit(0)
        deny(f"input-guard: ошибка проверки ({type(e).__name__}) — вызов отклонён. Верни status FAILED с этой причиной.")
    sys.exit(0)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--hook"]:
        hook()
    ap = argparse.ArgumentParser(description="Input Guardrail: очищенная копия источника требований и security-review.json")
    ap.add_argument("source", help="файл источника требований (.md, .txt)")
    ap.add_argument("--out", required=True, help="каталог прогона: <artifacts_dir>/<source-id>/<run_id>/")
    ap.add_argument("--source-id", help="идентификатор источника (по умолчанию — имя файла без расширения)")
    ap.add_argument("--max-chars", type=int, help="лимит размера (по умолчанию — limits.max_source_chars профиля)")
    a = ap.parse_args(argv)
    root = project_dir()
    limit = a.max_chars if a.max_chars is not None else max_source_chars(root)
    doc, review_path = guard_file(a.source, a.out, a.source_id, limit, root)
    print(summary_line(doc) + (f" · {doc['reason_text']}" if doc["reason"] else f" · clean: {doc['clean_path']}")
          + f" · {review_path}")
    return 3 if doc["status"] == "BLOCKED" else 0

if __name__ == "__main__":
    sys.exit(main())
