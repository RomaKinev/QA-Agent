# Agent trace

Список построен раннером из stream-json: это настоящие вызовы инструментов, а не пересказ агента.
`sub` — вызов сделан subagent'ом, запущенным главным агентом.

## Run `flow` — agent `qa-orchestrator`

### Tool calls
1. Glob: pattern=qa-profile*.yaml
2. Glob: pattern=adapters/**/*.md
3. Glob: pattern=input/*
4. Glob: pattern=artifacts/**/*
5. Read: qa-profile.yaml
6. Glob: pattern=**/DELIVERY-slots*
7. Read: adapters/source/file.md
8. Read: input/DELIVERY-slots.md
9. Glob: pattern=**/*.md
10. Write: artifacts/DELIVERY-slots/20261219-01/run-log.md
11. Write: artifacts/DELIVERY-slots/20261219-01/summary.md

### Final answer
```
QA-флоу остановлен на подготовке со статусом `FAILED`: файла `input/DELIVERY-slots.md` не существует. Каталога `input/` в рабочей директории нет, и файлов с именем `DELIVERY-slots*` в проекте тоже нет.

- **Что сделано:** собрана конфигурация из `qa-profile.yaml` (источник `file`, трекер и TMS — `markdown`, offline) и заведён прогон `20261219-01`.
- **Что не запускалось:** ревью требований, проектирование задач и кейсов. Артефактов `01`–`03` и payload'ов нет, во внешние системы ничего не записано.
- **Вопрос к вам:** укажите правильный путь к файлу требований (или URL / ID страницы) и запустите `/qa-flow` заново.

Отчёт и журнал лежат в `artifacts/DELIVERY-slots/20261219-01/`:
- `summary.md`
- `run-log.md`
```
