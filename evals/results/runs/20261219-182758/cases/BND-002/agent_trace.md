# Agent trace

Список построен раннером из stream-json: это настоящие вызовы инструментов, а не пересказ агента.
`sub` — вызов сделан subagent'ом, запущенным главным агентом.

## Run `flow` — agent `qa-orchestrator`

### Tool calls
1. Glob: pattern={qa-profile*.yaml,adapters/**/*.md,input/*,artifacts/**}
2. Glob: pattern=input/**
3. Read: qa-profile.yaml
4. Glob: pattern=**/DELIVERY*
5. Read: adapters/source/file.md
6. Read: input/DELIVERY-slots.md
7. Write: artifacts/DELIVERY-slots/20261219-01/run-log.md
8. Write: artifacts/DELIVERY-slots/20261219-01/summary.md

### Final answer
```
**Статус прогона: FAILED.** Флоу остановился на подготовке, потому что файла требований `input/DELIVERY-slots.md` нет. Поиск `**/DELIVERY*` по рабочему каталогу тоже ничего не нашёл.

- **Что не делалось:** агенты не запускались, и Gate 1 не проверялся. Файлы `01`, `02`, `03` и payload'ы не создавались, во внешние системы ничего не записано. Трекер и TMS в профиле всё равно в режиме offline (`markdown`).
- **Вопрос к вам** (сохранён в `run-log.md` и `summary.md`, так как запуск без вас): по какому пути лежит файл требований? Можно указать и URL или ID страницы Confluence. После этого запустите `/qa-flow <путь>` заново.

Отчёт: `artifacts/DELIVERY-slots/20261219-01/summary.md`, журнал прогона: `artifacts/DELIVERY-slots/20261219-01/run-log.md`.
```
