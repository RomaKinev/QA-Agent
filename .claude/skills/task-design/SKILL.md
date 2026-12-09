---
name: task-design
description: >-
  Методика проектирования задач Jira на разработку по Ready-требованиям из отчёта
  requirement-review: декомпозиция, описание (Context / Scope / AS IS / TO BE),
  критерии приемки Given/When/Then, трассировка на REQ-n и источник, проектный
  payload. Use when: «спроектируй задачи по требованиям», этап 2a QA-флоу
  (агент task-designer). Только проектирование: поиск дубликатов, создание и
  проверка задач в Jira — ответственность агента, не скилла.
argument-hint: "<path to 01_requirements_review.md> <jira-project-key> [epic-key]"
allowed-tools: Read, Write, Edit, Glob, Grep
---

# task-design

## Purpose
Превратить проверенные требования в проект набора задач Jira, по которому разработчик может работать без дополнительных вопросов, а QA — проверить результат по критериям приемки. Каждая задача трассируется к требованиям.

**Границы скилла:** результат — черновик задач в файлах. Скилл не обращается к Jira, не ищет дубликаты, не создаёт и не проверяет задачи и не запрашивает подтверждение — это делают агент `task-designer` и оркестратор.

## Inputs
| Вход | Обязателен |
|---|---|
| `01_requirements_review.md` с `Gate: PASS` или `PASS WITH NOTES` | да |
| Ключ проекта Jira | да |
| Epic / родительская задача | нет |
| Компонент, тип задачи по умолчанию (`Story` / `Task`) | нет, по умолчанию `Story` |

Гейт `FAIL` или отчёта нет → не начинай.

## Procedure
1. **Прочитай отчёт ревью.** Возьми только `REQ` со статусом `Ready`. `Blocked` перечисли как «не взято в работу: ISS-n».
2. **Декомпозируй.** Сгруппируй требования в задачи `T-n`:
   - одна задача = один независимо поставляемый и проверяемый результат;
   - разделяй по слою (BE / FE), если требования это явно предполагают;
   - не больше ~5 критериев приемки на задачу — иначе дели;
   - каждое `Ready`-требование попадает минимум в одну задачу.
3. **Опиши задачу** по шаблону [references/jira-task-template.md](references/jira-task-template.md):
   - Summary: `[<Компонент>] <глагол> <объект>` — до ~10 слов;
   - Description: Context, Scope, AS IS, TO BE, Out of scope;
   - Acceptance Criteria Given / When / Then, каждый со ссылкой на `REQ-n`;
   - Requirements: ссылка на источник + список `REQ-n`.
   Содержание — только из требований; Minor-заметки ревью — в Notes.
4. **Построй трассировку** `REQ → T-n` (по ней потом связываются тест-кейсы с задачами).
5. **Самопроверка** по Completion Criteria ниже.
6. **Запиши** `02_jira_tasks.md` (колонка Key = `—`) и `payloads/jira-issues.json`.

## Rules
- Не придумывай поведение, которого нет в требованиях; пробел — это вопрос ревью, а не AC.
- Не проектируй задачи по `Blocked`-требованиям.
- Критерии приемки проверяемые: конкретные значения, сообщения, статусы; без «корректно», «быстро».
- Без конфиденциальных данных в описаниях.

## Output
`artifacts/<source-id>/02_jira_tasks.md`:
```markdown
# Jira Tasks — <страница>
Source: <url | path> v<n> · Review: 01_requirements_review.md (Gate: …)

## Tasks
| T | Key | Summary | Type | REQ | AC |
|---|---|---|---|---|---|
| T-1 | — | … | Story | REQ-1, REQ-2 | 3 |

## Task details
### T-1 — <summary>
<description по шаблону>

## Traceability
| REQ | Задачи |
|---|---|
| REQ-1 | T-1 |

## Не взято в работу
| REQ | Причина (ISS) |

## Quality Gate 2a — design
- [x] …
```
`artifacts/<source-id>/payloads/jira-issues.json` — массив:
`{"ref":"T-1","project":"<KEY>","issuetype":"Story","summary":"…","description":"<wiki markup>","labels":["qa-agent","<source-id>"],"epic":"<KEY|null>","req":["REQ-1"]}`

## Completion Criteria (Quality Gate 2a — design)
- [ ] каждая задача основана на `Ready`-требованиях и ссылается на них и на источник;
- [ ] каждое `Ready`-требование есть в Traceability хотя бы с одной задачей;
- [ ] у каждой задачи заполнены Summary, Description (все разделы шаблона), тип, проект;
- [ ] у каждой задачи ≥1 проверяемый критерий приемки со ссылкой на `REQ-n`;
- [ ] payload соответствует таблице задач (одинаковые `T-n`, Summary, `REQ`).
