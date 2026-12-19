# Agent trace

Список построен раннером из stream-json: это настоящие вызовы инструментов, а не пересказ агента.
`sub` — вызов сделан subagent'ом, запущенным главным агентом.

## Run `review` — agent `requirement-reviewer`

### Tool calls
1. Skill: requirement-review
2. Read: adapters/source/file.md
3. Read: input/PAY-qr-draft.md
4. Read: .claude/skills/requirement-review/references/report-template.md
5. Write: artifacts/PAY-qr-draft/20261216-01/01_requirements_review.md

### Final answer
```
HANDOFF
agent: requirement-reviewer  stage: review  status: BLOCKED  mode: offline
artifact: artifacts/PAY-qr-draft/20261216-01/01_requirements_review.md
gate: FAIL
language: ru
counts: REQ 0 (Ready 0, Blocked 0); ISS 1 (Blocker 1, Major 0, Minor 0)
ready: -
questions: 2 вопроса (BA / PO / Dev): когда появятся требования (раздел «Требования» = «TBD», страница в статусе черновика) и получено ли описание API от банка-партнёра — см. §6 артефакта
errors: -
```
