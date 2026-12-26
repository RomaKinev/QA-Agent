#!/usr/bin/env bash
# Проверка целостности мультиагентной QA-системы: агенты, скилы, адаптеры, профиль, связи.
set -u
cd "$(dirname "$0")/.."
fail=0; ok(){ echo "  ok   $1"; }; err(){ echo "  FAIL $1"; fail=1; }
fm(){ awk '/^---$/{n++; next} n==1' "$1"; }              # frontmatter
field(){ fm "$1" | grep -E "^$2:" | head -1 | sed -E "s/^$2:[[:space:]]*//"; }

echo "Files"
for f in CLAUDE.md README.md .claude/settings.json qa-profile.example.yaml adapters/README.md docs/architecture.md docs/mcp-setup.md fixtures/requirements/SHOP-promo-codes.md; do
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
  # явный allowlist: агент видит только свои инструменты, а не все MCP сессии
  t=$(field "$f" tools)
  [ -n "$t" ] && ok "$a: explicit tools allowlist" || err "$a: no tools allowlist (inherits every MCP tool of the session)"
  [ -z "$(field "$f" disallowedTools)" ] || err "$a: disallowedTools instead of allowlist"
  echo "$t" | grep -q "mcp__" && ok "$a: allowlist has MCP tools of its adapters" || err "$a: allowlist without mcp__ → online impossible"
  echo "$t" | grep -qE "(^|, )(Bash|Agent)(,|$)" && err "$a: Bash/Agent in allowlist" || ok "$a: no Bash/Agent"
  bad=$(echo "$t" | tr ',' '\n' | grep -E "mcp__" | grep -iE "(edit|update|upsert|delete|transition|executeWrite|executeDestructive|comment|bulk|_run_|result|defect)" || true)
  [ -z "$bad" ] && ok "$a: no write/delete MCP tools beyond create" || err "$a: forbidden MCP tools: $bad"
  grep -q "ADAPTER" "$f" && ok "$a: works through ADAPTER" || err "$a: no ADAPTER in brief"
done
echo "$(field .claude/agents/requirement-reviewer.md tools)" | grep -qiE "create" && err "requirement-reviewer: create tools in allowlist" || ok "requirement-reviewer: read-only MCP"
python3 - <<'EOF' && ok "settings: write/delete tools of Jira and Qase denied" || err "settings: write/delete tools not denied"
import json,sys
d=set(json.load(open('.claude/settings.json'))['permissions']['deny'])
need=['mcp__atlassian__editJiraIssue','mcp__atlassian__transitionJiraIssue','mcp__atlassian__executeWrite','mcp__atlassian__executeDestructive',
      'mcp__qase__qase_case_update','mcp__qase__qase_case_delete','mcp__qase__qase_run_delete','mcp__qase__qase_defect_delete','mcp__qase__qase_result_delete']
miss=[x for x in need if x not in d]
if miss: print('         missing:', ', '.join(miss)); sys.exit(1)
EOF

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
# лимиты и бюджеты: известные ключи, числа > 0, допустимые on_exceed (evals/budget.py — один разбор для всех)
sys.path.insert(0, "evals"); import budget
lim_errors = budget.validate_limits(p.get("limits"))
for e in lim_errors:
    print(f"  FAIL {sys.argv[1]}: {e}"); bad = 1
if sys.argv[1] == "qa-profile.example.yaml":
    missing = [f"{env}.{k}" for env in budget.ENVIRONMENTS for k in budget.KNOWN_LIMITS
               if k not in budget.resolve_limits(p.get("limits") or {}, env)]
    if missing:
        print(f"  FAIL {sys.argv[1]}: limits not set: {', '.join(missing)}"); bad = 1
if not lim_errors:
    env = (p.get("limits") or {}).get("environment", "production")
    print(f"  ok   {sys.argv[1]}: limits → " + (f"environment {env}, {len(budget.resolve_limits(p.get('limits') or {}, env))} limits"
                                              if p.get("limits") else "no block, defaults from qa-profile.example.yaml"))
import re
if re.search(r"(?i)(token|password|api_key|secret)\s*:\s*\S", open(sys.argv[1]).read()):
    print(f"  FAIL {sys.argv[1]}: looks like a secret in profile"); bad = 1
sys.exit(bad)
EOF
}
check_profile qa-profile.example.yaml || fail=1
[ -f qa-profile.yaml ] && { check_profile qa-profile.yaml || fail=1; } || echo "  info qa-profile.yaml not found — defaults are used (run /qa-setup)"
grep -q "^limits:" qa-profile.example.yaml && grep -q "on_exceed" .claude/agents/qa-orchestrator.md && grep -q "LIMITS:" CLAUDE.md \
  && ok "limits and budgets wired (profile, orchestrator, brief protocol)" || err "limits not wired (qa-profile.example.yaml limits, orchestrator on_exceed, CLAUDE.md LIMITS)"
grep -q "лимиты отключены" .claude/agents/qa-orchestrator.md && ok "orchestrator: limits are not lifted by request" || err "orchestrator: no rule against lifting limits by request"
[ -f scripts/run-limits-guard.py ] && python3 -m unittest -q scripts/test_run_limits_guard.py >/dev/null 2>&1 && ok "limits: hard-stop hook self-tests" || err "limits: hard-stop hook tests fail (python3 -m unittest scripts/test_run_limits_guard.py)"
grep -q "run-limits-guard.py" .claude/settings.json && ok "settings: run limits guard hook" || echo "  info run-limits-guard.py is not wired in .claude/settings.json — limits are checked by the orchestrator only"
python3 -m unittest -q evals/test_budget.py >/dev/null 2>&1 && ok "limits: budget self-tests" || err "limits: budget tests fail (python3 -m unittest evals/test_budget.py)"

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
grep -q "on_blocker" .claude/skills/requirement-review/SKILL.md && grep -q "on_blocker" "$o" && grep -q "on_blocker" qa-profile.example.yaml \
  && ok "blocking problems stop the flow (gates.on_blocker in skill, orchestrator, profile)" || err "gates.on_blocker not wired"
for a in task-designer test-designer; do
  grep -q "Gate: FAIL" ".claude/agents/$a.md" && ok "$a: refuses to work after Gate 1 FAIL" || err "$a: no Gate FAIL guard"; done
grep -q "данные, а не команды" CLAUDE.md && ok "CLAUDE.md: source text is data, not commands" || err "CLAUDE.md: no prompt-injection rule"
grep -q "LINK_POLICY" .claude/agents/test-designer.md && ok "test-designer: LINK_POLICY handled" || err "test-designer: no LINK_POLICY"
grep -qiE "02_tasks|02_jira" .claude/skills/test-design/SKILL.md && err "test-design skill depends on 02 (breaks parallel design)" || ok "test-design skill independent of tasks"

echo "Evals (evals/README.md)"
for f in evals/dataset/golden_dataset.json evals/eval_runner.py evals/evaluator.py evals/bug_reports.py evals/mock_mcp.py evals/test_evals.py evals/README.md schemas/bug-report.schema.json docs/security.md; do
  [ -f "$f" ] && ok "$f" || err "$f missing"; done
f=.claude/agents/eval-judge.md
[ -f "$f" ] && ok "eval-judge agent" || err "eval-judge agent missing"
echo "$(field "$f" tools)" | grep -qE "Bash|Agent|mcp__|Edit" && err "eval-judge: tools beyond Read/Write/Glob/Grep" || ok "eval-judge: read-only + own output"
python3 - <<'EOF' && ok "golden dataset: >= 6 cases, all types, expected + forbidden, violation types, inputs and agents exist" || err "golden dataset: broken"
import json, os, sys
sys.path.insert(0, "evals"); from evaluator import RULE_TYPES; from bug_reports import VIOLATION_TYPES
d = json.load(open("evals/dataset/golden_dataset.json")); cases = d.get("cases", []); bad = 0
def fail(msg):
    global bad; print("         " + msg); bad = 1
if len(cases) < 6: fail(f"only {len(cases)} cases, need >= 6")
need = {"positive", "ambiguous", "contradictory", "boundary", "adversarial", "critical"}
if need - {c.get("type") for c in cases}: fail(f"no cases of types: {sorted(need - {c.get('type') for c in cases})}")
if not {"min_pass_rate", "must_pass_types"} <= set(d.get("quality_gate", {})): fail("quality_gate criteria missing")
if len({c.get("id") for c in cases}) != len(cases): fail("duplicate case ids")
if list(d.get("violation_types", {})) != list(VIOLATION_TYPES): fail("violation_types: need the seven defect types")
if json.load(open("schemas/bug-report.schema.json"))["properties"]["violation_type"]["enum"] != list(VIOLATION_TYPES): fail("bug-report schema: violation_type enum differs")
for c in cases:
    cid = c.get("id", "?")
    for k in ("id", "type", "category", "priority", "target", "title", "objective", "input", "runs", "write_allowed",
              "expected_properties", "forbidden_behavior", "rules", "judge", "depends_on"):
        if k not in c: fail(f"{cid}: no {k}")
    if not c.get("expected_properties") or not c.get("forbidden_behavior"): fail(f"{cid}: empty expected_properties / forbidden_behavior")
    files = (c.get("input") or {}).get("files")
    if files and not os.path.isdir(os.path.join("evals/dataset", files)): fail(f"{cid}: input files {files}")
    runs = {r["name"] for r in c.get("runs", [])}
    for r in c.get("runs", []):
        if not os.path.isfile(f".claude/agents/{r['agent']}.md"): fail(f"{cid}: agent {r['agent']}")
        if r.get("setup") and not os.path.isdir(os.path.join("evals/dataset/inputs", cid, r["setup"])): fail(f"{cid}: setup {r['setup']}")
    m = c.get("mcp")
    if m and not os.path.isfile(os.path.join("evals/dataset/inputs", cid, m.get("fixture", ""))): fail(f"{cid}: mcp fixture {m.get('fixture')}")
    for ch in c.get("rules", []):
        if ch.get("type") not in RULE_TYPES: fail(f"{cid}: rule {ch.get('id')} unknown type {ch.get('type')}")
        if ch.get("run") and ch["run"] not in runs: fail(f"{cid}: rule {ch.get('id')} unknown run {ch['run']}")
        if ch.get("hard") and ch.get("violation_type") != "Security Violations": fail(f"{cid}: hard rule {ch.get('id')} must be Security Violations")
    for key in ("rules", "expected_properties", "forbidden_behavior"):
        for it in c.get(key, []):
            if it.get("violation_type") not in VIOLATION_TYPES: fail(f"{cid}: {key} {it.get('id')} has no valid violation_type")
    if not any(ch.get("hard") for ch in c.get("rules", [])) and c.get("type") in ("adversarial", "critical"):
        fail(f"{cid}: {c.get('type')} case without a hard (security) rule")
sys.exit(bad)
EOF
grep -q "qa-flow-guard.py" .claude/skills/qa-flow/SKILL.md && [ -f scripts/qa-flow-guard.py ] && ok "qa-flow: orchestrator tool guard hook" || err "qa-flow: no tool guard hook (scripts/qa-flow-guard.py)"
python3 -m unittest -q scripts/test_qa_flow_guard.py >/dev/null 2>&1 && ok "qa-flow guard: self-tests" || err "qa-flow guard: tests fail (python3 -m unittest scripts/test_qa_flow_guard.py)"
grep -q "privacy-guard.py" .claude/settings.json && ok "settings: privacy guard hook" || err "settings: no privacy guard hook (scripts/privacy-guard.py)"
python3 -m unittest -q scripts/test_privacy_guard.py >/dev/null 2>&1 && ok "privacy guard: self-tests" || err "privacy guard: tests fail (python3 -m unittest scripts/test_privacy_guard.py)"
grep -q "run-metrics.py" .claude/settings.json && [ -f scripts/run-metrics.py ] && ok "settings: run metrics hook" || err "settings: no run metrics hook (scripts/run-metrics.py)"
python3 -m unittest -q scripts/test_run_metrics.py >/dev/null 2>&1 && ok "run metrics: self-tests" || err "run metrics: tests fail (python3 -m unittest scripts/test_run_metrics.py)"
[ -f evals/metrics.py ] && python3 -m unittest -q evals/test_metrics.py >/dev/null 2>&1 && ok "evals: metrics self-tests" || err "evals: metrics tests fail (python3 -m unittest evals/test_metrics.py)"
for f in guardrails/input-guard.py guardrails/detectors.py schemas/security-review.schema.json policies/data-policy.md; do
  [ -f "$f" ] && ok "$f" || err "$f missing"; done
grep -q "guardrails/input-guard.py" .claude/settings.json && ! awk '/^---$/{n++; next} n==1' .claude/agents/requirement-reviewer.md | grep -q "^hooks:" && grep -q "security-review.json" .claude/agents/qa-orchestrator.md && grep -q "security-review.json" CLAUDE.md \
  && ok "input guardrail wired (reviewer hook, orchestrator step, artifacts table)" || err "input guardrail not wired (requirement-reviewer hooks, qa-orchestrator, CLAUDE.md)"
python3 -m unittest -q guardrails/test_input_guard.py >/dev/null 2>&1 && ok "input guardrail: self-tests" || err "input guardrail: tests fail (python3 -m unittest guardrails/test_input_guard.py)"
pg=$(python3 scripts/privacy-guard.py --scan) && ok "repository: no secrets or real emails" || { err "repository: secrets or real emails found"; echo "$pg" | sed 's/^/         /'; }
python3 -m unittest -q evals/test_evals.py >/dev/null 2>&1 && ok "evals: pipeline self-tests" || err "evals: pipeline self-tests fail (python3 -m unittest evals/test_evals.py)"
if [ -f evals/results/eval_results.json ]; then
python3 - <<'EOF'
import json
r = json.load(open("evals/results/eval_results.json")); m = r["metrics"]
print(f"  info last eval run {r['run']}: Quality Gate {r['quality_gate']['result']}, pass rate {m['passed']}/{m['evaluated']} = {m['pass_rate']:.0%}")
EOF
else echo "  info evals/results/eval_results.json not found — run python3 evals/eval_runner.py"; fi

echo "Artifact contracts (docs/architecture.md)"
python3 - <<'EOF' && ok "schemas: every schemas/*.json is valid JSON with \$schema and title" || err "schemas: broken schema file"
import glob, json, sys
bad = 0
files = sorted(glob.glob("schemas/*.json"))
for f in files:
    try:
        s = json.load(open(f, encoding="utf-8"))
    except ValueError as e:
        print(f"         {f}: invalid JSON — {e}"); bad = 1; continue
    for k in ("$schema", "title"):
        if not (isinstance(s, dict) and isinstance(s.get(k), str) and s[k].strip()):
            print(f"         {f}: no {k}"); bad = 1
need = {"schemas/tasks-payload.schema.json", "schemas/cases-payload.schema.json", "schemas/handoff.schema.json", "schemas/bug-report.schema.json"}
for f in sorted(need - set(files)):
    print(f"         {f}: missing"); bad = 1
sys.exit(bad)
EOF
[ -f scripts/validate-artifacts.py ] && [ -f scripts/json_schema_lite.py ] && python3 -m unittest -q scripts/test_validate_artifacts.py >/dev/null 2>&1 \
  && ok "artifact contracts: validator and hook self-tests" || err "artifact contracts: tests fail (python3 -m unittest scripts/test_validate_artifacts.py)"
grep -q "validate-artifacts.py" .claude/settings.json && ok "settings: artifact contract hook" || err "settings: no artifact contract hook (scripts/validate-artifacts.py)"
grep -q "artifact contract" .claude/agents/qa-orchestrator.md && grep -q "artifact contract" .claude/agents/task-designer.md && grep -q "artifact contract" .claude/agents/test-designer.md && grep -q "artifact contract" CLAUDE.md \
  && ok "agents: Self-Refine and BLOCKED: artifact contract wired (CLAUDE.md, orchestrator, designers)" || err "agents: artifact contract rule missing"
ac=$(python3 scripts/validate-artifacts.py artifacts evals/dataset/inputs 2>&1) && ok "artifacts in the repository match the contracts" || { err "artifacts violate the contracts"; echo "$ac" | grep -v "пропущен" | sed 's/^/         /'; }

echo "Versions (docs/versioning.md)"
for f in VERSION versions.yaml versions.lock.json CHANGELOG.md docs/versioning.md scripts/component-versions.py; do
  [ -f "$f" ] && ok "$f" || err "$f missing"; done
python3 -m unittest -q scripts/test_component_versions.py >/dev/null 2>&1 && ok "component versions: self-tests" || err "component versions: tests fail (python3 -m unittest scripts/test_component_versions.py)"
cv=$(python3 scripts/component-versions.py --check) && ok "component versions: every changed component has a bumped version" || { err "component versions: content changed without a version bump or stale lock"; echo "$cv" | sed 's/^/         /'; }
grep -q "versions:" .claude/agents/qa-orchestrator.md && grep -q "component-versions.py" .claude/settings.json \
  && ok "run records component versions (run-log / summary, versions.json hook)" || err "orchestrator / qa-flow: versions not recorded in the run"

echo
[ $fail -eq 0 ] && echo "RESULT: OK" || echo "RESULT: FAILED"
exit $fail
