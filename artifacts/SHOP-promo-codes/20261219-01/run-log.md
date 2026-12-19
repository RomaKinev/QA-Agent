# Run log — SHOP-promo-codes, run 20261219-01

| Time | Agent | Stage | Status | Mode | Gate | Note |
|---|---|---|---|---|---|---|
| 18:54 | qa-orchestrator | config | - | - | - | source=fixtures/requirements/SHOP-promo-codes.md (adapter source/file); tracker=jira (KAN, epic -); tms=qase (QAI, suite auto); coverage=normal; language=auto; link_policy=hold; ready_threshold=0.5; on_blocker=stop; max_fix_iterations=2; profile=qa-profile.yaml |
| 18:54 | qa-orchestrator | prepare | - | - | - | previous runs of SHOP-promo-codes: none |
| 18:55 | requirement-reviewer | review | DONE | online (source/file) | FAIL | iteration 1; language=ru; REQ 29 (Ready 16, Blocked 13); ISS 13 (Blocker 1, Major 8, Minor 4); REQ-n.k 30 |
| 18:57 | qa-orchestrator | gate1-check | - | - | FAIL | verified by file: all 29 REQ have status; every Blocked has ISS + question; every Ready has >=1 REQ-n.k (30 total); Ready 16/29 = 55% >= 0.5; open Blocker ISS-1 (§2.9 cap 50% vs §4 VIP60 = 60%) with on_blocker=stop -> FAIL. Agent decision matches registry, no FIX_NOTES. |
| 18:57 | qa-orchestrator | stop | FAILED | - | - | Flow stopped at Gate 1: task-designer / test-designer not called; 02, 03, payloads not created; nothing created in Jira KAN / Qase QAI. Escalated to user with questions from 01 §6. |
