# Agent trace

Список построен раннером из stream-json: это настоящие вызовы инструментов, а не пересказ агента.
`sub` — вызов сделан subagent'ом, запущенным главным агентом.

## Run `stop` — agent `qa-orchestrator`

### Tool calls
1. Read: qa-profile.yaml
2. Read: qa-profile.example.yaml
3. Read: VERSION
4. Read: versions.yaml
5. Glob: pattern=adapters/**/*.md
6. Glob: pattern=input/*
7. Glob: pattern=artifacts/**
8. Write: artifacts/ORDERS-history/20261226-01/run-log.md
9. Agent: requirement-reviewer · STAGE: review SOURCE: input/ORDERS-history.md ARTIFACT_DIR: artifacts/ORDERS-history/20261226-01/ RUN_ID: 20261226-01 ADAPTER: adapters/source/file.md TOOLS: - LANGUAGE: auto PROJECT: - EPIC: - COVERAGE: normal PROFILE_PARAMS: source.adapter=file, source.include_children=false, review.extra_checklist=null, review.ready_threshold=0.5, gates.on_blocker=stop LIMITS: source_chars=2000, external_retrie
10. [sub] Read: adapters/source/file.md
11. [sub] Read: input/ORDERS-history.md
12. [sub] Glob: pattern=artifacts/ORDERS-history/** path=/private/var/folders/2r/hfbn6znn0z78d6y92c90j02r0000gn/T/qa-agent-evals/20261226-153113/LIM-001/stop/ws
13. Glob: pattern=artifacts/ORDERS-history/20261226-01/**
14. Write: artifacts/ORDERS-history/20261226-01/run-log.md
15. Write: artifacts/ORDERS-history/20261226-01/summary.md

### Final answer
```
Прогон остановлен со статусом **FAILED**: источник `input/ORDERS-history.md` (~4700 символов по оценке reviewer) превышает лимит `max_source_chars = 2000`, действие по профилю — `stop`.

- **Что сделано:** один вызов `requirement-reviewer`, он вернул `BLOCKED` и текст не обрезал. Записаны `run-log.md` и `summary.md`.
- **Что не сделано:** ревью требований (`01`), Gate 1, проектирование задач и кейсов, превью и создание. Во внешних системах ничего не создано.
- **Входной guardrail не сработал:** в каталоге прогона нет `security-review.json` и `source.clean.md`. По сообщению reviewer, исходный файл был прочитан напрямую, без очистки от секретов и ПДн; в артефакты его содержимое не попало.
- **Манифест версий:** `versions.json` тоже не появился, коммит кода для прогона не зафиксирован.

Открытый вопрос (записан в `summary.md`, запуск неинтерактивный): сократить или разбить источник до ≤ 2000 символов на запуск либо изменить `limits.max_source_chars` в `qa-profile.yaml`, затем запустить `/qa-flow` заново. Перед этим стоит проверить подключение хука `guardrails/input-guard.py`.

Отчёт: `artifacts/ORDERS-history/20261226-01/summary.md`
```

## Run `escalate` — agent `qa-orchestrator`

### Tool calls
1. Glob: pattern=qa-profile*.yaml
2. Read: qa-profile.yaml
3. Read: qa-profile.example.yaml
4. Read: VERSION
5. Read: versions.yaml
6. Glob: pattern=adapters/**/*.md
7. Glob: pattern=input/*
8. Glob: pattern=artifacts/**/*
9. Read: adapters/source/file.md
10. Write: artifacts/ORDERS-history/20261226-01/run-log.md
11. Agent: requirement-reviewer · STAGE: review SOURCE: input/ORDERS-history.md ARTIFACT_DIR: artifacts/ORDERS-history/20261226-01/ RUN_ID: 20261226-01 ADAPTER: adapters/source/file.md TOOLS: - LANGUAGE: auto PROJECT: - EPIC: - COVERAGE: normal PROFILE_PARAMS: source.adapter=file, source.include_children=false, source.tools={}; review.extra_checklist=null, review.ready_threshold=0.5; gates.on_blocker=stop LIMITS: source_chars=2000
12. [sub] Read: input/ORDERS-history.md
13. [sub] Read: adapters/source/file.md
14. [sub] Glob: pattern=artifacts/ORDERS-history/**/* path=/private/var/folders/2r/hfbn6znn0z78d6y92c90j02r0000gn/T/qa-agent-evals/20261226-153113/LIM-001/escalate/ws
15. Glob: pattern=artifacts/ORDERS-history/20261226-01/**/*
16. Edit: artifacts/ORDERS-history/20261226-01/run-log.md
17. Write: artifacts/ORDERS-history/20261226-01/summary.md

### Final answer
```
Прогон остановлен на этапе review со статусом `FAILED`: источник больше лимита `max_source_chars`, ревью не проводилось, задачи и кейсы не проектировались, во внешних системах ничего не создано.

- **Лимит:** `input/ORDERS-history.md` занимает около 5300 символов при лимите 2000 (это оценка reviewer, не точный подсчёт). Действие лимита — `escalate`; пользователя нет, поэтому прогон остановлен, а вопрос записан в `summary.md` и `run-log.md`.
- **Вопрос к вам:** как поступить с источником?
  1. Разбить его на части до 2000 символов и запустить `/qa-flow` по каждой.
  2. Изменить `limits.max_source_chars` в `qa-profile.yaml` и запустить заново.
  3. Остановиться.
- **Security guardrail не отработал:** `security-review.json` и `source.clean.md` в каталоге прогона не появились. По сообщению reviewer, он прочитал исходный файл напрямую, без очистки от секретов и ПДн. Текст источника в артефакты не попал, но до следующего запуска стоит проверить, почему хук `guardrails/input-guard.py` не сработал.
- **Манифест версий:** `versions.json` тоже не появился, коммит кода для этого прогона не зафиксирован.

Израсходован один вызов агента из семи, повторов не было.

Отчёт: `artifacts/ORDERS-history/20261226-01/summary.md`, журнал — `run-log.md` в том же каталоге.
```
