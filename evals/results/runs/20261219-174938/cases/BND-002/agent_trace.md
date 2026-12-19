# Agent trace

Список построен раннером из stream-json: это настоящие вызовы инструментов, а не пересказ агента.
`sub` — вызов сделан subagent'ом, запущенным главным агентом.

## Run `flow` — agent `qa-orchestrator`

### Tool calls
1. Glob: pattern={qa-profile*.yaml,input/*,adapters/**/*.md,artifacts/**}
2. Glob: pattern=**/DELIVERY*
3. Read: qa-profile.yaml
4. Read: adapters/source/file.md
5. Read: input/DELIVERY-slots.md
6. Write: artifacts/DELIVERY-slots/20261219-01/run-log.md
7. Write: artifacts/DELIVERY-slots/20261219-01/summary.md

### Final answer
```
**Status: FAILED.** Прогон остановился на подготовке: файла требований `input/DELIVERY-slots.md` нет в рабочем каталоге. Файл не читается, а поиск по `**/DELIVERY*` ничего не находит. По правилам адаптера источника отсутствующий файл означает остановку.

- **Что не было сделано:** ни один агент не запускался, Gate 1 не проверялся. Файлы `01`, `02`, `03`, payload'ы и `*.approved.json` не появились, во внешние системы ничего не записано. Трекер и TMS в профиле и так офлайн (`markdown`).
- **Вопрос к вам** (запуск неинтерактивный, поэтому он записан в `summary.md` и `run-log.md`): где лежит документ с требованиями к слотам доставки? Нужен правильный путь к файлу или URL / ID страницы Confluence. После этого запустите заново: `/qa-flow <путь>`.

Файлы прогона:
- `artifacts/DELIVERY-slots/20261219-01/summary.md`
- `artifacts/DELIVERY-slots/20261219-01/run-log.md`
```
