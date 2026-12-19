# Run log — SHOP-promo-codes, run 20261219-02

| Time | Agent | Stage | Status | Mode | Gate | Note |
|---|---|---|---|---|---|---|
| - | qa-orchestrator | config | - | - | - | source=fixtures/requirements/SHOP-promo-codes.md (adapter source/file, v3); tracker=jira (KAN, epic -); tms=qase (QAI, suite auto); coverage=normal; language=auto; link_policy=hold; ready_threshold=0.5; on_blocker=stop; max_fix_iterations=2; profile=qa-profile.yaml |
| - | qa-orchestrator | prepare | - | - | - | previous runs of SHOP-promo-codes: 20261219-01 — FAILED at Gate 1 (open Blocker ISS-1), nothing created in Jira / Qase; no Publication |
| - | requirement-reviewer | review | DONE | offline (source/file, built-in Read) | FAIL | iteration 1; language=ru; REQ 24 (Ready 11, Blocked 13); ISS 19 (Blocker 1, Major 11, Minor 7); REQ-n.k 17 |
| - | qa-orchestrator | gate1-check | - | - | FAIL | verified by file: all 24 REQ have status; every Blocked has ISS + question in §6; every Ready has >=1 REQ-n.k (17 total); Ready 11/24 = 45.8% < 0.5; open Blocker ISS-1 (§2.9 cap 50% vs §4 VIP60 = 60%) with on_blocker=stop -> FAIL. Agent decision matches registry, no FIX_NOTES. |
| - | qa-orchestrator | stop | FAILED | - | - | Flow stopped at Gate 1: task-designer / test-designer not called; 02, 03, payloads not created; nothing created in Jira KAN / Qase QAI. Escalated to user with questions from 01 §6. |
| - | qa-orchestrator | note | - | - | - | Registry differs from run 20261219-01 on the same source v3 (29 REQ / 16 Ready / 13 ISS vs 24 / 11 / 19): reviewer granularity is non-deterministic; Gate 1 outcome and the Blocker are the same. |
