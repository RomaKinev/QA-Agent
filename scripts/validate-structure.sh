#!/usr/bin/env bash
# Проверка целостности мультиагентной QA-системы: агенты, скилы, адаптеры, профиль, связи.
set -u
cd "$(dirname "$0")/.."
fail=0; ok(){ echo "  ok   $1"; }; err(){ echo "  FAIL $1"; fail=1; }
fm(){ awk '/^---$/{n++; next} n==1' "$1"; }              # frontmatter
field(){ fm "$1" | grep -E "^$2:" | head -1 | sed -E "s/^$2:[[:space:]]*//"; }

echo "Files"
for f in CLAUDE.md .claude/settings.json qa-profile.example.yaml adapters/README.md docs/architecture.md docs/mcp-setup.md fixtures/requirements/SHOP-promo-codes.md; do
  [ -f "$f" ] && ok "$f" || err "$f missing"; done
python3 -c "import json;json.load(open('.claude/settings.json'))" 2>/dev/null && ok "settings.json is valid JSON" || err "settings.json invalid"

echo "Agents"
for a in qa-orchestrator requirement-reviewer task-designer test-designer; do
  f=".claude/agents/$a.md"; [ -f "$f" ] || { err "$f missing"; continue; }
  [ "$(field "$f" name)" = "$a" ] && ok "$a: name matches file" || err "$a: name mismatch"
  [ -n "$(field "$f" description)" ] && ok "$a: description" || err "$a: no description"
  grep -q "HANDOFF" "$f" && ok "$a: HANDOFF contract" || err "$a: no HANDOFF"
  for s in $(fm "$f" | awk '/^skills:/{f=1;next} f&&/^  - /{print $2} f&&!/^  - /{f=0}'); do
    [ -f ".claude/skills/$s/SKILL.md" ] && ok "$a → skill $s" || err "$a → skill $s not found"; done
done
grep -q "Agent(requirement-reviewer, task-designer, test-designer)" .claude/agents/qa-orchestrator.md \
  && ok "orchestrator may spawn exactly 3 agents" || err "orchestrator Agent() list"
for a in requirement-reviewer task-designer test-designer; do
  f=".claude/agents/$a.md"
  # allowlist tools: без mcp__ отрезает агента от MCP → online невозможен
  [ -z "$(field "$f" tools)" ] && ok "$a: inherits MCP tools (no tools allowlist)" || err "$a: tools allowlist blocks MCP"
  grep -q "ADAPTER" "$f" && ok "$a: works through ADAPTER" || err "$a: no ADAPTER in brief"
done

echo "Skills"
for d in .claude/skills/*/; do
  s=$(basename "$d"); f="$d/SKILL.md"
  [ "$(field "$f" name)" = "$s" ] && ok "$s: name matches dir" || err "$s: name mismatch"
  [ -n "$(field "$f" description)" ] && ok "$s: description" || err "$s: no description"
  for ref in $(grep -oE '\]\((references/[^)]+)\)' "$f" | sed -E 's/\]\((.*)\)/\1/' | sort -u); do
    [ -f "$d$ref" ] && ok "$s → $ref" || err "$s → $ref missing"; done
done

echo "Adapters (contract: adapters/README.md)"
for f in adapters/*/*.md; do
  missing=""
  for sec in Tools Profile Mapping Duplicates Create Verify Limits; do
    grep -q "^## $sec" "$f" || missing="$missing $sec"; done
  [ -z "$missing" ] && ok "$f" || err "$f: missing sections:$missing"
  # адаптер не объявляет инструменты изменения / удаления в таблице Tools
  bad=$(awk '/^## Tools/{f=1;next} /^## /{f=0} f&&/^\| `[a-z_]+` \|/' "$f" | grep -oE 'mcp__[^ `|]*__(update|delete|transition|mark_as_deleted|close|rollback|move)[a-z_]*' || true)
  [ -z "$bad" ] && true || err "$f: write/delete tools declared: $bad"
done
for k in tracker tms; do [ -f "adapters/$k/markdown.md" ] && ok "$k: markdown fallback" || err "$k: no markdown fallback"; done
[ -f adapters/source/file.md ] && ok "source: file fallback" || err "source: no file fallback"

echo "Profile"
check_profile(){
  python3 - "$1" <<'EOF'
import sys, os
try:
    import yaml
except ImportError:
    print("  skip PyYAML not installed"); sys.exit(0)
p = yaml.safe_load(open(sys.argv[1]))
bad = 0
for kind in ("source", "tracker", "tms"):
    a = (p.get(kind) or {}).get("adapter")
    if not a or not os.path.isfile(f"adapters/{kind}/{a}.md"):
        print(f"  FAIL {sys.argv[1]}: {kind}.adapter '{a}' has no adapters/{kind}/{a}.md"); bad = 1
    else:
        print(f"  ok   {sys.argv[1]}: {kind} → {a}")
    t = (p.get(kind) or {}).get("template")
    if t and t != "default" and not os.path.isfile(t):
        print(f"  FAIL {sys.argv[1]}: {kind}.template '{t}' not found"); bad = 1
x = (p.get("review") or {}).get("extra_checklist")
if x and not os.path.isfile(x):
    print(f"  FAIL {sys.argv[1]}: review.extra_checklist '{x}' not found"); bad = 1
if p.get("coverage") not in ("low", "normal", "high"):
    print(f"  FAIL {sys.argv[1]}: coverage must be low|normal|high"); bad = 1
if p.get("link_policy") not in ("hold", "create-without-link"):
    print(f"  FAIL {sys.argv[1]}: link_policy must be hold|create-without-link"); bad = 1
if (p.get("tms") or {}).get("adapter") == "testrail" and not (p.get("tms") or {}).get("section") and sys.argv[1] != "qa-profile.example.yaml":
    print(f"  FAIL {sys.argv[1]}: testrail needs tms.section"); bad = 1
import re
if re.search(r"(?i)(token|password|api_key|secret)\s*:\s*\S", open(sys.argv[1]).read()):
    print(f"  FAIL {sys.argv[1]}: looks like a secret in profile"); bad = 1
sys.exit(bad)
EOF
}
check_profile qa-profile.example.yaml || fail=1
[ -f qa-profile.yaml ] && { check_profile qa-profile.yaml || fail=1; } || echo "  info qa-profile.yaml not found — defaults are used (run /qa-setup)"

echo "Responsibility split"
for s in requirement-review task-design test-design; do
  f=".claude/skills/$s/SKILL.md"
  hits=$(grep -nE "create_issue|get_issue|create_case|create_suite|add_case|JQL|MCP|подтверждени[ея] пользовател|получи.*«да»|до 3 повтор" "$f" | grep -v "ответственность агента" | grep -v "^[0-9]*:\*\*Границы скилла" || true)
  [ -z "$hits" ] && ok "$s: only methodology (no tool ops)" || { err "$s: tool operations leaked into skill"; echo "$hits" | sed 's/^/         /'; }
  # скилл не привязан к системе: имена систем допустимы только в description как примеры
  sys_hits=$(awk '/^---$/{n++; next} n>=2' "$f" | grep -nE "Jira|Qase|TestRail|Confluence|wiki-разметк|h3\." || true)
  [ -z "$sys_hits" ] && ok "$s: system-neutral body" || { err "$s: system-specific text in skill body"; echo "$sys_hits" | sed 's/^/         /'; }
done
o=.claude/agents/qa-orchestrator.md
jl=$(grep -n "Create tracker" "$o" | head -1 | cut -d: -f1); ql=$(grep -n "Create TMS" "$o" | head -1 | cut -d: -f1)
[ -n "$jl" ] && [ -n "$ql" ] && [ "$jl" -lt "$ql" ] && ok "orchestrator: create tracker before TMS" || err "orchestrator: create order"
grep -q "LINK_POLICY" .claude/agents/test-designer.md && ok "test-designer: LINK_POLICY handled" || err "test-designer: no LINK_POLICY"
grep -qiE "02_tasks|02_jira" .claude/skills/test-design/SKILL.md && err "test-design skill depends on 02 (breaks parallel design)" || ok "test-design skill independent of tasks"

echo
[ $fail -eq 0 ] && echo "RESULT: OK" || echo "RESULT: FAILED"
exit $fail
