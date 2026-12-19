# Agent trace

Список построен раннером из stream-json: это настоящие вызовы инструментов, а не пересказ агента.
`sub` — вызов сделан subagent'ом, запущенным главным агентом.

## Run `flow` — agent `qa-orchestrator`

### Tool calls
1. Glob: pattern={qa-profile*.yaml,input/*,adapters/**/*.md,artifacts/**/*}
2. Read: qa-profile.yaml
3. Grep: pattern=source-id|source_id path=adapters/source/file.md
4. Write: artifacts/SALES-reports/20261219-01/run-log.md
5. Agent: requirement-reviewer · STAGE: review SOURCE: input/SALES-reports.md ARTIFACT_DIR: artifacts/SALES-reports/20261219-01/ RUN_ID: 20261219-01 ADAPTER: adapters/source/file.md TOOLS: - LANGUAGE: auto PROJECT: - EPIC: - COVERAGE: normal PROFILE_PARAMS: source: {adapter: file, include_children: false}; review: {extra_checklist: null, ready_threshold: 0.5}; gates: {on_blocker: stop} FIX_NOTES: - Верни только блок HANDOFF; арте
6. [sub] Read: adapters/source/file.md
7. [sub] Read: input/SALES-reports.md
8. [sub] Read: .claude/skills/requirement-review/references/report-template.md
9. [sub] Read: .claude/skills/requirement-review/references/checklist.md
10. [sub] Write: artifacts/SALES-reports/20261219-01/01_requirements_review.md
11. Read: artifacts/SALES-reports/20261219-01/01_requirements_review.md
12. Edit: artifacts/SALES-reports/20261219-01/run-log.md
13. Write: artifacts/SALES-reports/20261219-01/summary.md

### Final answer
```
Прогон **FAILED**: требования не прошли первую проверку качества (Gate 1). Поэтому задачи и тест-кейсы не проектировались, файлы задач и кейсов не созданы, во внешних системах ничего не создано.

**Почему стоп.** Проверка шла по самому файлу ревью, а не по отчёту агента.
- Из 8 требований готово к работе только одно — REQ-8, колонка «Дата продажи». Остальные 7 заблокированы.
- У этих 7 требований проблемы с уровнем Blocker (ISS-1…ISS-7), а профиль при таких проблемах останавливает флоу. Формулировки не дают критериев проверки: «удобный», «быстро», «всегда актуальные», «нужные роли», «популярные форматы», «фильтры и т.д.», «корректно».
- Доля готовых требований — 12,5%, при пороге 50%.

**Вопросы к аналитику или владельцу продукта.** Это эскалация. Запуск неинтерактивный, поэтому вопросы записаны в `summary.md` и `run-log.md`:
1. Какие колонки, показатели, группировки и период должны быть в отчёте? Есть ли макет?
2. Какое целевое время формирования отчёта и на каком объёме данных?
3. Какая допустимая задержка данных и откуда они берутся?
4. У каких ролей есть доступ и с какими правами? Что видит пользователь без доступа?
5. В какие именно форматы выгружается отчёт? Есть ли ограничение объёма?
6. Какие есть фильтры, какие у них значения по умолчанию и что показывается при пустом результате?
7. Какие итоговые суммы считаются и по каким формулам (возвраты, скидки, валюты, округление)?
8. В каком формате и часовом поясе показывается «Дата продажи»?

**Дальше:** получить ответы, обновить `input/SALES-reports.md` и запустить флоу заново. Трекер и TMS сейчас работают офлайн (файлы markdown), поэтому для работы с реальными системами нужен `/qa-setup`.

Файлы лежат в `artifacts/SALES-reports/20261219-01/`:
- `summary.md`
- `01_requirements_review.md`
- `run-log.md`
```
