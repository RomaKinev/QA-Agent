---
name: task-design
description: >-
  Методика проектирования задач на разработку по Ready-требованиям из отчёта
  requirement-review: декомпозиция, описание (Context / Scope / AS IS / TO BE),
  критерии приемки Given/When/Then, трассировка на REQ-n и источник, нейтральный
  payload для любого трекера (Jira и др.). Use when: «спроектируй задачи по
  требованиям», этап 2a QA-флоу (агент task-designer). Только проектирование: поиск
  дубликатов, создание и проверка задач в трекере — ответственность агента, не скилла.
argument-hint: "<path to 01_requirements_review.md> [project] [epic] [issue_type] [template]"
allowed-tools: Read, Write, Edit, Glob, Grep
---

# task-design

## Purpose
Превратить проверенные требования в проект набора задач, по которому разработчик может работать без дополнительных вопросов, а QA — проверить результат по критериям приемки. Каждая задача трассируется к требованиям.

**Границы скилла:** результат — черновик задач в файлах, в нейтральном формате (markdown + JSON). Скилл не знает, какой трекер у команды: не обращается к нему, не ищет дубликаты, не создаёт и не проверяет задачи и не запрашивает подтверждение — это делают агент `task-designer` (через адаптер трекера) и оркестратор.

## Inputs
| Вход | Обязателен | По умолчанию |
|---|---|---|
| `01_requirements_review.md` с `Gate: PASS` или `PASS WITH NOTES` | да | — |
| Проект (ключ в трекере) | нет | `<source-id>` |
| Epic / родительская задача | нет | — |
| Тип задачи `issue_type` | нет | `Story` |
| Формат Summary `summary_format` | нет | `[{component}] {verb} {object}` |
| Деление по слоям `split_by_layer` | нет | `auto` |
| Лимит AC на задачу `max_ac_per_task` | нет | `5` |
| Шаблон задачи `template` | нет | [references/task-template.md](references/task-template.md) |
| Метки, компоненты, кастомные поля | нет | — (переносятся в payload как есть) |
| Язык | нет | язык `01` |

Гейт `FAIL` или отчёта нет → не начинай.

## Procedure
1. **Прочитай отчёт ревью.** Возьми только `REQ` со статусом `Ready`. `Blocked` перечисли как «не взято в работу: ISS-n».
2. **Декомпозируй.** Сгруппируй требования в задачи `T-n`:
   - одна задача = один независимо поставляемый и проверяемый результат;
   - слои (BE / FE / mobile …): `always` — всегда делить, `never` — не делить, `auto` — делить, если требования это явно предполагают;
   - не больше `max_ac_per_task` критериев приемки на задачу — иначе дели;
   - каждое `Ready`-требование попадает минимум в одну задачу.
3. **Опиши задачу** по шаблону команды (`template`) или по умолчанию [references/task-template.md](references/task-template.md):
   - Summary — по `summary_format`, до ~10 слов;
   - Description — разделы шаблона (по умолчанию Context, Scope, AS IS, TO BE, Out of scope);
   - Acceptance Criteria Given / When / Then, каждый со ссылкой на утверждение `REQ-n.k` из `01` (раздел «Проверяемые утверждения»); значения в `Then` — те же, что в утверждении, без пересказа другими числами и словами;
   - Requirements: ссылка на источник + список `REQ-n`.
   Описание пишется в **markdown**: в разметку конкретного трекера его переводит адаптер. Содержание — только из требований; Minor-заметки ревью — в Notes.
4. **Построй трассировку** `REQ → T-n` (по ней потом связываются тест-кейсы с задачами).
5. **Самопроверка** по Completion Criteria ниже.
6. **Запиши** `02_tasks.md` (колонка Key = `—`) и `payloads/tasks.json`.

## Rules
- Не придумывай поведение, которого нет в требованиях; пробел — это вопрос ревью, а не AC.
- Не проектируй задачи по `Blocked`-требованиям.
- Критерии приемки проверяемые: конкретные значения, сообщения, статусы; без «корректно», «быстро».
- Каждое утверждение `REQ-n.k` взятых в работу требований покрыто хотя бы одним AC.
- Текст задач — на языке прогона; `T-n`, `REQ-n`, ключи JSON — латиницей.
- Без конфиденциальных данных в описаниях.

## Output
`<ARTIFACT_DIR>/02_tasks.md`:
```markdown
# Tasks — <страница>
Source: <url | path> v<n> · Review: 01_requirements_review.md (Gate: …) · Tracker: <adapter> / <project> · Payload revision: <n>

## Tasks
| T | Key | Summary | Type | REQ | AC |
|---|---|---|---|---|---|
| T-1 | — | … | Story | REQ-1, REQ-2 | 3 |

## Task details
### T-1 — <summary>
<description по шаблону>

## Traceability
| REQ | Утверждения | Задачи (AC) |
|---|---|---|
| REQ-1 | REQ-1.1, REQ-1.2 | T-1 (AC1, AC2) |

## Не взято в работу
| REQ | Причина (ISS) |

## Quality Gate 2a — design
- [x] …
```
`<ARTIFACT_DIR>/payloads/tasks.json`:
```json
{"revision":1,"project":"<KEY>","source":{"id":"<source-id>","ref":"<url | path>","version":"<n>"},
 "tasks":[{"ref":"T-1","type":"Story","summary":"…","description_md":"<markdown без AC>",
   "acceptance_criteria":[{"id":"AC1","req":["REQ-1"],"stmt":["REQ-1.2"],"given":"…","when":"…","then":"…"}],
   "labels":["qa-agent","<source-id>"],"components":[],"epic":null,"custom_fields":{},
   "req":["REQ-1","REQ-2"]}]}
```

## Completion Criteria (Quality Gate 2a — design)
- [ ] каждая задача основана на `Ready`-требованиях и ссылается на них и на источник;
- [ ] каждое `Ready`-требование есть в Traceability хотя бы с одной задачей;
- [ ] у каждой задачи заполнены Summary, Description (все разделы шаблона), тип, проект;
- [ ] у каждой задачи ≥1 и ≤ `max_ac_per_task` проверяемых критериев приемки со ссылкой на `REQ-n.k`;
- [ ] каждое `REQ-n.k` взятых требований покрыто AC, значения в `Then` совпадают с утверждением;
- [ ] payload соответствует таблице задач (одинаковые `T-n`, Summary, `REQ`).
