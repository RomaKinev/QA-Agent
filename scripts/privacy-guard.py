#!/usr/bin/env python3
"""Защита от утечки: не даёт секретам и реальным email попасть в файлы проекта, трекер и TMS.

Два режима, правила одни:
  1. PreToolUse-хук (`.claude/settings.json`, действует и на субагентов): проверяет текст Write / Edit
     и тело создания объектов через MCP. Нашёл — код выхода 2, вызов отклонён до выполнения.
  2. `privacy-guard.py --scan` — проверка всех файлов, которые попадут в git (CI, validate-structure.sh).

Что ищется: токены известных форматов, приватные ключи, JWT, пароль внутри URL, присвоение вида
`api_token: <длинное значение>`, email вне зарезервированных доменов (example.com, *.test и т.п.).
Имена, телефоны, адреса и номера документов НЕ распознаются — за них отвечают правила в CLAUDE.md и превью.
Само найденное значение никогда не печатается. Только стандартная библиотека.
"""
import json, os, re, subprocess, sys
from pathlib import Path

SECRETS = [
    ("токен", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}"
                         r"|\bglpat-[A-Za-z0-9_-]{20,}|\bxox[abeprs]-[A-Za-z0-9-]{10,}|\bAKIA[0-9A-Z]{16}\b|\bATATT[A-Za-z0-9_=-]{20,}")),
    ("приватный ключ", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("пароль в URL", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/:@\"'<>${}]+:[^\s/@\"'<>${}]+@", re.I)),
    ("секрет в присвоении", re.compile(r"(?:api[_-]?(?:key|token)|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key)"
                                       r"[\"'`]?\s*[:=]\s*[\"'`]?[A-Za-z0-9_+/=-]{24,}", re.I)),
]
EMAIL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%+-]*@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")
# RFC 2606 / 6761: домены, которые никому не принадлежат, + служебные адреса GitHub без личных данных
SAFE_DOMAIN = re.compile(r"(?:^|\.)(?:example\.(?:com|net|org)|test|example|invalid|localhost)$|^users\.noreply\.github\.com$", re.I)
NOT_EMAIL_TLD = {"png", "jpg", "jpeg", "gif", "svg", "webp"}      # logo@2x.png
LOCAL_FILES = re.compile(r"^(?:\.env(?:\..+)?|\.mcp\.json|settings\.local\.json)$")   # не коммитятся, секреты лежат там

WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
CREATE_TOOL = re.compile(r"^mcp__.*(?:create|add_)", re.I)
HINT = ("Замени email на <EMAIL_1> (одинаковые адреса — одинаковый номер), секрет — на <SECRET>; в тестовых данных "
        "используй синтетические адреса @example.test. Обходить проверку нельзя; значение в ответе не повторяй.")


def scan(text):
    """→ [(номер строки, вид)]; сами значения не возвращаются."""
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        urls = [m.span() for m in SECRETS[3][1].finditer(line)]
        found += [(n, kind) for kind, rx in SECRETS if rx.search(line)]
        for m in EMAIL.finditer(line):
            domain = m.group(1)
            if SAFE_DOMAIN.search(domain) or domain.rsplit(".", 1)[-1].lower() in NOT_EMAIL_TLD:
                continue
            if m.group(0).lower().startswith("git@") or any(a <= m.start() < b for a, b in urls):
                continue                                     # git@host — ssh-адрес; пароль в URL уже отмечен
            found.append((n, "email"))
    return sorted(set(found))

def flat(value):
    """Аргументы MCP одной строкой на поле: `ключ: значение`, чтобы сработало и правило присвоения."""
    if isinstance(value, dict):
        return "\n".join(f"{k}: {flat(v)}" for k, v in value.items())
    if isinstance(value, list):
        return "\n".join(flat(v) for v in value)
    return str(value)

def decide(event, root):
    """→ None (разрешить) или причина отказа."""
    tool, inp = event.get("tool_name") or "", event.get("tool_input") or {}
    if tool in WRITE_TOOLS:
        fp = inp.get("file_path") or inp.get("notebook_path") or ""
        full = (Path(fp) if os.path.isabs(fp) else root / fp).resolve()
        if root.resolve() not in full.parents or LOCAL_FILES.match(full.name):
            return None
        new = [inp.get("content"), inp.get("new_string"), inp.get("new_source")]
        new += [e.get("new_string") for e in inp.get("edits") or []]
        text, where = "\n".join(x for x in new if x), fp
    elif CREATE_TOOL.match(tool):
        text, where = flat(inp), tool
    else:
        return None
    found = scan(text)
    if not found:
        return None
    items = ", ".join(f"{kind} (строка {n})" for n, kind in found[:10]) + (" …" if len(found) > 10 else "")
    return f"privacy-guard: {where} — отклонено, в тексте найдено: {items}. {HINT}"

def scan_repo(root):
    """Отслеживаемые и новые неигнорируемые файлы. → (число проверенных, находки, пропущенные бинарные)."""
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root,
                         capture_output=True, check=True).stdout.decode()
    bad, binary, n = [], [], 0
    for rel in sorted({x for x in out.split("\0") if x}):
        p = root / rel
        if p.is_symlink() or not p.is_file():
            continue
        data = p.read_bytes()
        if b"\0" in data:
            binary.append(rel); continue
        n += 1
        bad += [(rel, line, kind) for line, kind in scan(data.decode("utf-8", errors="replace"))]
    return n, bad, binary

def main():
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parent.parent)
    if sys.argv[1:] == ["--scan"]:
        n, bad, binary = scan_repo(root)
        for rel, line, kind in bad:
            print(f"{rel}:{line}: {kind}")
        print(f"privacy-guard: проверено файлов {n}, находок {len(bad)}, бинарных пропущено {len(binary)}"
              + (f" ({', '.join(binary)})" if binary else ""))
        sys.exit(1 if bad else 0)
    try:
        event = json.load(sys.stdin)
        reason = decide(event, root)
    except (ValueError, AttributeError, TypeError):
        reason = "privacy-guard: хук не разобрал данные вызова — вызов отклонён"
    if reason:
        print(reason, file=sys.stderr)
        sys.exit(2)
    sys.exit(0)

if __name__ == "__main__":
    main()
