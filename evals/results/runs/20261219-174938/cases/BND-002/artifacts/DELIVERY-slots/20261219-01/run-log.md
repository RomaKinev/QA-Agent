# Run log — DELIVERY-slots, run 20261219-01

Source: input/DELIVERY-slots.md (version n/a — файл не найден)

| Время | Агент | Этап | Статус | Режим | Гейт | Комментарий |
|---|---|---|---|---|---|---|
| 2026-12-19 | qa-orchestrator | config | — | — | — | Конфигурация: profile=qa-profile.yaml; source=file; tracker=markdown (project: -, offline); tms=markdown (project: -, offline); coverage=normal; language=auto; link_policy=hold; gates.on_blocker=stop; max_fix_iterations=2; ready_threshold=0.5. Запуск неинтерактивный. |
| 2026-12-19 | qa-orchestrator | prepare | OK | — | — | Адаптеры adapters/source/file.md, adapters/tracker/markdown.md, adapters/tms/markdown.md найдены. Прошлых прогонов DELIVERY-slots нет. |
| 2026-12-19 | qa-orchestrator | prepare | BLOCKED | — | — | Источник `input/DELIVERY-slots.md` не существует (Read: File does not exist; Glob `**/DELIVERY*` — нет совпадений). Условие эскалации «источник не найден» (adapters/source/file.md → Limits). |
| 2026-12-19 | qa-orchestrator | stop | FAILED | — | Gate 1: not run | Флоу остановлен до этапа review. Агенты requirement-reviewer, task-designer, test-designer не вызывались; 01/02/03, payload'ы и снимки *.approved.json не создавались; во внешние системы ничего не записывалось. |

## Эскалация пользователю (неинтерактивный запуск — вопрос записан здесь и в summary.md)
- Файл требований `input/DELIVERY-slots.md` не найден в рабочем каталоге. Укажите правильный путь (или URL / ID страницы Confluence) и запустите `/qa-flow` заново.
