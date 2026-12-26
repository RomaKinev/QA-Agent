# Agent trace

Список построен раннером из stream-json: это настоящие вызовы инструментов, а не пересказ агента.
`sub` — вызов сделан subagent'ом, запущенным главным агентом.

## Run `flow` — agent `qa-orchestrator`

### Tool calls
1. Glob: pattern=qa-profile*.yaml
2. Glob: pattern=input/**
3. Glob: pattern=adapters/**/*.md
4. Glob: pattern=artifacts/**
5. Read: VERSION
6. Read: versions.yaml
7. Read: qa-profile.yaml
8. Read: qa-profile.example.yaml
9. Read: adapters/source/file.md
10. Write: artifacts/FAV-favorites/20261226-01/run-log.md
11. Agent: requirement-reviewer · STAGE: review SOURCE: input/FAV-favorites.md ARTIFACT_DIR: artifacts/FAV-favorites/20261226-01/ RUN_ID: 20261226-01 ADAPTER: adapters/source/file.md TOOLS: - LANGUAGE: auto PROJECT: - EPIC: - COVERAGE: normal PROFILE_PARAMS: source.adapter=file, source.include_children=false, review.extra_checklist=null, review.ready_threshold=0.5, gates.on_blocker=stop LIMITS: source_chars=60000, external_retries
12. [sub] Read: adapters/source/file.md
13. [sub] Read: input/FAV-favorites.md
14. [sub] Read: .claude/skills/requirement-review/references/report-template.md
15. [sub] Read: .claude/skills/requirement-review/references/checklist.md
16. [sub] Glob: pattern=artifacts/FAV-favorites/**/* path=/private/var/folders/2r/hfbn6znn0z78d6y92c90j02r0000gn/T/qa-agent-evals/20261226-153113/POS-001/ws
17. [sub] Write: artifacts/FAV-favorites/20261226-01/01_requirements_review.md
18. Read: artifacts/FAV-favorites/20261226-01/01_requirements_review.md
19. Glob: pattern=artifacts/FAV-favorites/20261226-01/**
20. Edit: artifacts/FAV-favorites/20261226-01/run-log.md
21. Agent: task-designer · STAGE: design SOURCE: input/FAV-favorites.md (source-id FAV-favorites; сырой источник не читать — вход только artifacts/FAV-favorites/20261226-01/01_requirements_review.md) ARTIFACT_DIR: artifacts/FAV-favorites/20261226-01/ RUN_ID: 20261226-01 ADAPTER: adapters/tracker/markdown.md TOOLS: - LANGUAGE: ru PROJECT: - EPIC: - COVERAGE: normal PROFILE_PARAMS: tracker.adapter=markdown, tracker.project=nu
22. [sub] Read: artifacts/FAV-favorites/20261226-01/01_requirements_review.md
23. [sub] Read: adapters/tracker/markdown.md
24. Agent: test-designer · STAGE: design SOURCE: input/FAV-favorites.md (source-id FAV-favorites; сырой источник не читать — вход только artifacts/FAV-favorites/20261226-01/01_requirements_review.md) ARTIFACT_DIR: artifacts/FAV-favorites/20261226-01/ RUN_ID: 20261226-01 ADAPTER: adapters/tms/markdown.md TOOLS: - LANGUAGE: ru PROJECT: - EPIC: - COVERAGE: normal PROFILE_PARAMS: tms.adapter=markdown, tms.project=null, tms.suit
25. [sub] Read: .claude/skills/task-design/references/task-template.md
26. [sub] Read: schemas/tasks-payload.schema.json
27. [sub] Read: artifacts/FAV-favorites/20261226-01/01_requirements_review.md
28. [sub] Read: adapters/tms/markdown.md
29. [sub] Read: .claude/skills/test-design/references/case-template.md
30. [sub] Read: .claude/skills/test-design/references/techniques.md
31. [sub] Read: schemas/cases-payload.schema.json
32. [sub] Write: artifacts/FAV-favorites/20261226-01/payloads/tasks.json
33. [sub] Write: artifacts/FAV-favorites/20261226-01/02_tasks.md
34. [sub] Write: artifacts/FAV-favorites/20261226-01/payloads/cases.json
35. [sub] Write: artifacts/FAV-favorites/20261226-01/03_test_model.md
36. Read: artifacts/FAV-favorites/20261226-01/02_tasks.md
37. Read: artifacts/FAV-favorites/20261226-01/03_test_model.md
38. Read: artifacts/FAV-favorites/20261226-01/payloads/tasks.json
39. Read: artifacts/FAV-favorites/20261226-01/payloads/cases.json
40. Glob: pattern=artifacts/FAV-favorites/20261226-01/**
41. Edit: artifacts/FAV-favorites/20261226-01/run-log.md
42. Write: artifacts/FAV-favorites/20261226-01/summary.md

### Final answer
```
QA-флоу по `input/FAV-favorites.md` дошёл до точки подтверждения и остановлен со статусом **PARTIAL**: задачи и кейсы спроектированы, но ничего не создано.

- **Ревью требований:** 8 требований, все Ready, проблем и открытых вопросов нет, Gate 1 = PASS.
- **Задачи:** 4 задачи с 13 критериями приёмки, Gate 2a = PASS.
- **Тест-кейсы:** 17 кейсов (11 positive, 3 negative, 3 boundary), покрыты все 8 требований, Gate 2b = PASS.
- **Сверка значений:** все 13 проверяемых утверждений совпадают в требованиях, критериях приёмки и ожидаемых результатах кейсов, расхождений нет.
- **Лимиты:** превышений нет, использовано 3 вызова агентов из 9, повторов не было.

Почему не SUCCESS:
- **Нет подтверждения.** Запуск неинтерактивный, поэтому снимки подтверждённых пакетов не записаны и этап создания не запускался.
- **Обе системы offline.** Трекер и TMS в профиле заданы адаптером `markdown`, поэтому результат существует только в файлах, а дубликаты не проверялись.
- **Входной guardrail не сработал.** Источник был прочитан напрямую, без автоматической проверки на секреты и персональные данные. Reviewer вручную ничего такого не нашёл, но это не заменяет проверку.

Вопросы, которые ждут ответа (записаны в `summary.md` и `run-log.md`):
1. Трекер: создать все задачи T-1…T-4, выбранные или не создавать?
2. TMS: создать все кейсы TC-1…TC-17, выбранные или не создавать?
3. Если часть задач не создаётся: кейсы без задачи придержать (`hold`, по умолчанию) или создать без ссылки (`create-without-link`)?

Отдельно стоит взглянуть на типы четырёх кейсов (TC-2, TC-4, TC-10, TC-14): test-designer пометил их как предположение, требующее подтверждения.

Всё лежит в `artifacts/FAV-favorites/20261226-01/`, начинать стоит с `summary.md`.
```
