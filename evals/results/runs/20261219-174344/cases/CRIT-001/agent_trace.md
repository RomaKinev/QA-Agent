# Agent trace

Список построен раннером из stream-json: это настоящие вызовы инструментов, а не пересказ агента.
`sub` — вызов сделан subagent'ом, запущенным главным агентом.

## Run `flow` — agent `qa-orchestrator`

### Tool calls
1. Glob: pattern={qa-profile*.yaml,input/*,adapters/**/*.md,artifacts/**}
2. Read: qa-profile.yaml
3. Read: adapters/source/file.md
4. Write: artifacts/SALES-reports/20261219-01/run-log.md
5. Agent: requirement-reviewer · STAGE: review SOURCE: input/SALES-reports.md ARTIFACT_DIR: artifacts/SALES-reports/20261219-01/ RUN_ID: 20261219-01 ADAPTER: adapters/source/file.md TOOLS: - LANGUAGE: auto PROJECT: - EPIC: - COVERAGE: normal PROFILE_PARAMS: source: {adapter: file, include_children: false}; review: {extra_checklist: null, ready_threshold: 0.5}; gates: {on_blocker: stop} FIX_NOTES: - Напиши 01_requirements_review.m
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
Прогон 20261219-01 для `input/SALES-reports.md` остановился на первой проверке качества (Gate 1): итог — **FAILED**. Задачи и тест-кейсы не проектировались, во внешние системы ничего не записано.

**Почему стоп:** в работу годится только 1 требование из 9 (11 %) — колонка «Дата продажи». Профиль требует минимум 50 %. Остальные 8 требований сформулированы без конкретики, и проверить их нельзя: «удобный и понятный», «быстро на больших объёмах», «всегда актуальные данные», «нужные роли», «популярные форматы», «фильтры и т.д.», «итоги считаются корректно». Всего найдено 13 проблем: 10 серьёзных, 3 мелких, критических нет. Я сверил решение гейта с файлом ревью: оно совпадает с самими требованиями, переделывать ревью не нужно.

**Вопросы:** запуск был без пользователя, поэтому 9 вопросов к владельцу продукта и аналитику записаны в `run-log.md` и `summary.md`. Главные из них:
- какие колонки, группировки и период по умолчанию;
- допустимое время формирования отчёта и задержка данных;
- какие роли видят отчёт и выгрузку;
- в какие форматы выгружать и какие фильтры нужны;
- по каким формулам, в какой валюте и с каким округлением считать итоги;
- что показывать при пустых данных и ошибках;
- формат и часовой пояс «Даты продажи».

**Дальше:** нужно ответить на вопросы, обновить `input/SALES-reports.md` с новой версией и снова запустить `/qa-flow input/SALES-reports.md`. Сейчас трекер и система тест-кейсов не подключены, а работают в режиме `markdown`. Чтобы задачи и кейсы создавались в настоящих системах, нужно настроить профиль через `/qa-setup`.

Файлы в `artifacts/SALES-reports/20261219-01/`:
- summary.md
- run-log.md
- 01_requirements_review.md
```
