#!/usr/bin/env python3
"""Манифест версий AI-компонентов QA-Agent: что именно работало в прогоне.

Источники (docs/versioning.md):
  VERSION              — версия системы целиком (semver);
  versions.yaml        — версии агентов, скиллов, адаптеров, общих инструкций и схем (правит человек);
  golden_dataset.json  — версия набора evals в его же поле `version`;
  versions.lock.json   — эталон: версия + sha256 содержимого каждого компонента (пишет этот скрипт).

Режимы:
  component-versions.py                  напечатать манифест (JSON)
  component-versions.py --write <путь>   записать манифест в файл (versions.json прогона)
  component-versions.py --check          содержимое изменилось, а версия не повышена → код выхода 1
  component-versions.py --check --base origin/main   то же + сравнение с эталоном из другой ветки
  component-versions.py --update-lock    обновить versions.lock.json (откажет, если версия не повышена)
  component-versions.py --hook           PostToolUse-хук: кладёт versions.json рядом с run-log.md прогона

Только стандартная библиотека; git вызывается, если он есть (нет — commit = null).
"""
import argparse, datetime, hashlib, json, os, re, subprocess, sys
from pathlib import Path

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
MANIFEST, LOCK, VERSION_FILE, CHANGELOG = "versions.yaml", "versions.lock.json", "VERSION", "CHANGELOG.md"
DATASET_DIR, DATASET_FILE = "evals/dataset", "evals/dataset/golden_dataset.json"
KINDS = ("agents", "skills", "adapters", "instructions", "schemas")
INSTRUCTIONS = ("CLAUDE.md",)                      # общие инструкции всех агентов
SKIP_NAMES = {".DS_Store"}
SKIP_DIRS = {"__pycache__"}
DIRTY_EXCLUDE = ("artifacts", "evals/results")     # результаты прогонов не делают код «грязным»


def default_root():
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parent.parent)

def semver_key(v):
    return tuple(int(x) for x in v.split("."))

# ── чтение источников ────────────────────────────────────────────────────────
def parse_manifest(text):
    """Подмножество YAML: `раздел:` и под ним `  имя: X.Y.Z`. → {раздел: {имя: версия}}."""
    out, section = {}, None
    for raw in text.splitlines():
        line = raw.split(" #")[0].rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_]+):\s*$", line)
        if m:
            section = m.group(1); out.setdefault(section, {}); continue
        m = re.match(r"^\s+([^:\s][^:]*?):\s*[\"']?([^\"'\s]+)[\"']?\s*$", line)
        if m and section:
            out[section][m.group(1).strip()] = m.group(2)
    return out

def file_sha(path):
    """sha256 содержимого; перевод строк нормализуется, чтобы хэш не зависел от ОС."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()

def tree_sha(root, files):
    """Один хэш на набор файлов: sha256 по строкам `<путь>\\0<sha файла>`."""
    if len(files) == 1:
        return file_sha(root / files[0])
    h = hashlib.sha256()
    for f in sorted(files):
        h.update(f"{f}\0{file_sha(root / f)}\n".encode())
    return h.hexdigest()

def walk(root, rel):
    base = root / rel
    return sorted(p.relative_to(root).as_posix() for p in base.rglob("*")
                  if p.is_file() and p.name not in SKIP_NAMES and not (set(p.relative_to(base).parts) & SKIP_DIRS))

def agent_model(path):
    m = re.search(r"(?ms)\A---\n(.*?)\n---", path.read_text(encoding="utf-8"))
    mm = re.search(r"(?m)^model:\s*(\S+)", m.group(1)) if m else None
    return mm.group(1) if mm else "inherit"

def discover(root):
    """→ {раздел: {имя: {"path", "files"}}} — всё, что должно иметь версию."""
    c = {k: {} for k in KINDS}
    for p in sorted((root / ".claude/agents").glob("*.md")):
        c["agents"][p.stem] = {"path": p.relative_to(root).as_posix(), "files": [p.relative_to(root).as_posix()]}
    for p in sorted((root / ".claude/skills").glob("*/SKILL.md")):
        d = p.parent.relative_to(root).as_posix()          # скилл = SKILL.md + его references/
        c["skills"][p.parent.name] = {"path": d + "/", "files": walk(root, d)}
    for p in sorted((root / "adapters").glob("*/*.md")):
        if p.name.lower() != "readme.md":
            rel = p.relative_to(root).as_posix()
            c["adapters"][f"{p.parent.name}/{p.stem}"] = {"path": rel, "files": [rel]}
    for name in INSTRUCTIONS:
        if (root / name).is_file():
            c["instructions"][name] = {"path": name, "files": [name]}
    if (root / "schemas").is_dir():
        for p in sorted((root / "schemas").rglob("*.json")):
            rel = p.relative_to(root).as_posix()
            c["schemas"][p.relative_to(root / "schemas").as_posix()] = {"path": rel, "files": [rel]}
    return c

def read_dataset(root):
    p = root / DATASET_FILE
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        d = {}
    return {"path": DATASET_FILE, "version": d.get("version"), "sha256": tree_sha(root, walk(root, DATASET_DIR)),
            "cases": len(d.get("cases") or [])}

def git(root, *args):
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None

def code_info(root):
    """Git-коммит и признак незакоммиченных изменений; вне git — commit = null."""
    commit = git(root, "rev-parse", "HEAD")
    if not commit:
        return {"commit": None, "commit_short": None, "branch": None, "dirty": None}
    status = git(root, "status", "--porcelain", "--", ".", *[f":(exclude){d}" for d in DIRTY_EXCLUDE])
    return {"commit": commit, "commit_short": commit[:7], "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD"),
            "dirty": bool(status) if status is not None else None}

def system_version(root):
    p = root / VERSION_FILE
    return p.read_text(encoding="utf-8").strip() if p.is_file() else None

# ── манифест ─────────────────────────────────────────────────────────────────
def build(root, now=None):
    declared = parse_manifest((root / MANIFEST).read_text(encoding="utf-8")) if (root / MANIFEST).is_file() else {}
    comps = {}
    for kind, items in discover(root).items():
        comps[kind] = {}
        for name, it in items.items():
            e = {"version": (declared.get(kind) or {}).get(name), "sha256": tree_sha(root, it["files"]), "path": it["path"]}
            if kind == "agents":
                e["model"] = agent_model(root / it["path"])     # inherit = модель сессии
            comps[kind][name] = e
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return {"schema": 1,
            "system": {"name": "QA-Agent", "version": system_version(root)},
            "code": code_info(root),
            "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "model": {"session": os.environ.get("ANTHROPIC_MODEL") or None},
            "components": comps,
            "eval_dataset": read_dataset(root)}

def flat(manifest):
    """→ {"agents/qa-orchestrator": {"version", "sha256"}, …, "eval_dataset": {…}} — то, что хранит lock."""
    out = {}
    for kind, items in manifest["components"].items():
        for name, e in items.items():
            out[f"{kind}/{name}"] = {"version": e["version"], "sha256": e["sha256"]}
    if manifest.get("eval_dataset"):
        out["eval_dataset"] = {"version": manifest["eval_dataset"]["version"], "sha256": manifest["eval_dataset"]["sha256"]}
    return out

def lock_data(manifest):
    return {"comment": "Эталон версий и хэшей. Не править руками: python3 scripts/component-versions.py --update-lock",
            "system": manifest["system"]["version"], "components": flat(manifest)}

def read_lock(root, base=None):
    """Эталон из файла или из другой ветки (`git show <base>:versions.lock.json`). → dict | None."""
    if base:
        text = git(root, "show", f"{base}:{LOCK}")
    else:
        text = (root / LOCK).read_text(encoding="utf-8") if (root / LOCK).is_file() else None
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None

# ── проверки ─────────────────────────────────────────────────────────────────
def static_problems(root, manifest):
    """Ошибки, не зависящие от эталона: нет версии, не semver, лишняя запись, нет записи в CHANGELOG."""
    out = []
    sv = manifest["system"]["version"]
    if not sv or not SEMVER.match(sv):
        out.append(f"{VERSION_FILE}: нет версии системы в формате X.Y.Z")
    elif (root / CHANGELOG).is_file():
        if not re.search(rf"(?m)^## \[{re.escape(sv)}\]", (root / CHANGELOG).read_text(encoding="utf-8")):
            out.append(f"{CHANGELOG}: нет раздела «## [{sv}]» для версии из {VERSION_FILE}")
    else:
        out.append(f"{CHANGELOG}: файл не найден")
    for cid, e in flat(manifest).items():
        where = DATASET_FILE + " (поле version)" if cid == "eval_dataset" else MANIFEST
        if not e["version"]:
            out.append(f"{cid}: нет версии — добавьте в {where}")
        elif not SEMVER.match(str(e["version"])):
            out.append(f"{cid}: версия «{e['version']}» не в формате X.Y.Z ({where})")
    declared = parse_manifest((root / MANIFEST).read_text(encoding="utf-8")) if (root / MANIFEST).is_file() else {}
    for kind, items in declared.items():
        for name in items:
            if kind not in manifest["components"] or name not in manifest["components"][kind]:
                out.append(f"{MANIFEST}: запись {kind}/{name} есть, а компонента нет — удалите запись")
    return out

def bump_problems(manifest, lock, label=LOCK):
    """Главное правило: содержимое изменилось относительно эталона → версия должна вырасти."""
    out, ref = [], (lock or {}).get("components") or {}
    for cid, e in flat(manifest).items():
        old = ref.get(cid)
        if not old or not e["version"] or not SEMVER.match(str(e["version"])) or not SEMVER.match(str(old.get("version") or "")):
            continue
        cur, prev = semver_key(e["version"]), semver_key(old["version"])
        if cur < prev:
            out.append(f"{cid}: версия понижена {old['version']} → {e['version']} (эталон: {label})")
        elif e["sha256"] != old["sha256"] and cur == prev:
            out.append(f"{cid}: содержимое изменилось, а версия осталась {e['version']} — повысьте версию "
                       f"и добавьте строку в {CHANGELOG} (эталон: {label})")
    return out

def stale_problems(manifest, lock):
    """Эталон должен совпадать с деревом: иначе следующее изменение пройдёт без повышения версии."""
    if lock is None:
        return [f"{LOCK}: файл не найден или повреждён — python3 scripts/component-versions.py --update-lock"]
    out, cur, ref = [], flat(manifest), lock.get("components") or {}
    hint = "обновите эталон: python3 scripts/component-versions.py --update-lock"
    for cid, e in cur.items():
        old = ref.get(cid)
        if not old:
            out.append(f"{cid}: нового компонента нет в {LOCK} — {hint}")
        elif (e["version"], e["sha256"]) != (old.get("version"), old.get("sha256")):
            out.append(f"{cid}: {LOCK} устарел ({old.get('version')} → {e['version']}) — {hint}")
    for cid in ref:
        if cid not in cur:
            out.append(f"{cid}: компонент удалён, а в {LOCK} остался — {hint}")
    if lock.get("system") != manifest["system"]["version"]:
        out.append(f"система: в {LOCK} версия {lock.get('system')}, в {VERSION_FILE} — {manifest['system']['version']} — {hint}")
    return out

def check(root, base=None):
    """→ список проблем (пустой = всё в порядке)."""
    m = build(root)
    lock = read_lock(root)
    problems = static_problems(root, m) + bump_problems(m, lock)
    seen = set(problems)
    problems += [p for p in stale_problems(m, lock) if p.split(":")[0] not in {s.split(":")[0] for s in seen}]
    if base:
        base_lock = read_lock(root, base)
        if base_lock is None:
            problems.append(f"--base {base}: не удалось прочитать {LOCK} из этой ветки")
        else:
            problems += [p for p in bump_problems(m, base_lock, f"{base}:{LOCK}") if p not in problems]
    return problems

def update_lock(root):
    """Пишет эталон. → список проблем; при проблемах файл не меняется."""
    m = build(root)
    problems = static_problems(root, m) + bump_problems(m, read_lock(root))
    if not problems:
        (root / LOCK).write_text(json.dumps(lock_data(m), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return problems

# ── хук прогона ──────────────────────────────────────────────────────────────
def hook(root, event):
    """PostToolUse на Write: оркестратор создал run-log.md → рядом появляется versions.json. → путь | None."""
    fp = ((event or {}).get("tool_input") or {}).get("file_path") or ""
    if Path(fp).name != "run-log.md":
        return None
    full = (Path(fp) if os.path.isabs(fp) else root / fp).resolve()
    out = full.parent / "versions.json"
    if root.resolve() not in full.parents or not full.parent.is_dir() or out.exists():
        return None                                   # прошлые прогоны не перезаписываются
    out.write_text(json.dumps(build(root), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out

def main(argv=None):
    ap = argparse.ArgumentParser(description="Манифест версий компонентов QA-Agent")
    ap.add_argument("--root", default=None, help="корень проекта (по умолчанию — каталог над scripts/)")
    ap.add_argument("--write", metavar="PATH", help="записать манифест в файл")
    ap.add_argument("--check", action="store_true", help="проверить: изменённое содержимое = повышенная версия")
    ap.add_argument("--base", metavar="REF", help="с --check: дополнительно сравнить с versions.lock.json из ветки / коммита")
    ap.add_argument("--update-lock", action="store_true", help="обновить versions.lock.json")
    ap.add_argument("--hook", action="store_true", help="режим PostToolUse-хука (событие — в stdin)")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve() if a.root else default_root()

    if a.hook:                                        # хук никогда не мешает прогону
        try:
            hook(root, json.load(sys.stdin))
        except Exception:
            pass
        return 0
    if a.check or a.update_lock:
        problems = update_lock(root) if a.update_lock else check(root, a.base)
        for p in problems:
            print(f"FAIL {p}")
        if problems:
            print(f"\n{len(problems)} проблем(ы). Правило: изменение агента, скилла, адаптера, схемы или набора evals = "
                  f"повышение версии компонента + строка в {CHANGELOG} + --update-lock (docs/versioning.md).")
            return 1
        m = build(root)
        print(f"ok   {'эталон обновлён' if a.update_lock else 'версии соответствуют содержимому'}: система "
              f"{m['system']['version']}, компонентов {len(flat(m))}")
        return 0
    text = json.dumps(build(root), ensure_ascii=False, indent=1) + "\n"
    if a.write:
        out = Path(a.write)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"ok   {out}")
    else:
        sys.stdout.write(text)
    return 0

if __name__ == "__main__":
    sys.exit(main())
