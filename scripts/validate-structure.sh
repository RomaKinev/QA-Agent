#!/usr/bin/env bash
# Проверка целостности мультиагентной QA-системы: агенты, скилы, связи, шаблоны.
set -u
cd "$(dirname "$0")/.."
fail=0; ok(){ echo "  ok   $1"; }; err(){ echo "  FAIL $1"; fail=1; }
fm(){ awk '/^---$/{n++; next} n==1' "$1"; }              # frontmatter
field(){ fm "$1" | grep -E "^$2:" | head -1 | sed -E "s/^$2:[[:space:]]*//"; }

echo "Files"
for f in CLAUDE.md .claude/settings.json docs/architecture.md docs/mcp-setup.md fixtures/requirements/SHOP-promo-codes.md; do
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

echo "Skills"
for d in .claude/skills/*/; do
  s=$(basename "$d"); f="$d/SKILL.md"
  [ "$(field "$f" name)" = "$s" ] && ok "$s: name matches dir" || err "$s: name mismatch"
  [ -n "$(field "$f" description)" ] && ok "$s: description" || err "$s: no description"
  for ref in $(grep -oE '\]\((references/[^)]+)\)' "$f" | sed -E 's/\]\((.*)\)/\1/' | sort -u); do
    [ -f "$d$ref" ] && ok "$s → $ref" || err "$s → $ref missing"; done
  grep -qE "confluence:|jira:|qase:" "$f" && err "$s: legacy tool names" || true
done

echo "Responsibility split"
for s in requirement-review task-design test-design; do
  f=".claude/skills/$s/SKILL.md"
  hits=$(grep -nE "create_issue|get_issue|create_case|create_suite|JQL|MCP|подтверждени[ея] пользовател|получи.*«да»|до 3 повтор" "$f" | grep -v "ответственность агента" | grep -v "^[0-9]*:\*\*Границы скилла" || true)
  [ -z "$hits" ] && ok "$s: only methodology (no tool ops)" || { err "$s: tool operations leaked into skill"; echo "$hits" | sed 's/^/         /'; }
done
o=.claude/agents/qa-orchestrator.md
jl=$(grep -n "Create Jira" "$o" | head -1 | cut -d: -f1); ql=$(grep -n "Create Qase" "$o" | head -1 | cut -d: -f1)
[ -n "$jl" ] && [ -n "$ql" ] && [ "$jl" -lt "$ql" ] && ok "orchestrator: create Jira before Qase" || err "orchestrator: create order"
grep -q "LINK_POLICY" .claude/agents/test-designer.md && ok "test-designer: LINK_POLICY handled" || err "test-designer: no LINK_POLICY"
grep -qi "02_jira" .claude/skills/test-design/SKILL.md && err "test-design skill depends on 02 (breaks parallel design)" || ok "test-design skill independent of Jira tasks"

echo
[ $fail -eq 0 ] && echo "RESULT: OK" || echo "RESULT: FAILED"
exit $fail
