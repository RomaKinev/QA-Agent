---
name: test-design
description: >-
  Методика тест-дизайна по Ready-требованиям из отчёта requirement-review: выбор
  техник (классы эквивалентности, граничные значения, таблица решений, переходы
  состояний, pairwise), positive / negative / boundary кейсы, матрица покрытия,
  нейтральный payload для любой TMS (Qase, TestRail и др.). Use when: «спроектируй
  тесты по требованиям», этап 2b QA-флоу (агент test-designer). Только проектирование:
  поиск дубликатов, создание, связь с задачами и проверка в TMS — ответственность
  агента, не скилла.
argument-hint: "<path to 01_requirements_review.md> [coverage: low|normal|high] [template]"
allowed-tools: Read, Write, Edit, Glob, Grep
---

# test-design

## Purpose
Построить тестовую модель, которая доказуемо покрывает каждое проверенное требование позитивными, негативными и граничными проверками. Каждый кейс трассируется к требованиям `REQ-n`.

**Границы скилла:** результат — черновик тестовой модели в файлах, в нейтральном формате. Скилл работает только от `01_requirements_review.md` и **не зависит от задач** — поэтому выполняется параллельно с task-design. Связь кейса с задачей вычисляет агент при создании (через трассировку `REQ → T-n → ключ задачи`). Скилл не знает, какая TMS у команды: не обращается к ней, не ищет дубликаты, не создаёт и не проверяет кейсы.

## Inputs
| Вход | Обязателен |
|---|---|
| `01_requirements_review.md` с `Gate: PASS` или `PASS WITH NOTES` | да |
| Уровень покрытия `low` / `normal` / `high` | нет, по умолчанию `normal` |
| Шаблон кейса `template` | нет, по умолчанию [references/case-template.md](references/case-template.md) |
| Язык | нет, язык `01` |

Гейт `FAIL` или отчёта нет → не начинай.

## Procedure
1. **Прочитай отчёт ревью.** Только `REQ` со статусом `Ready`; `Blocked` перечисли как «не покрыто: ISS-n».
2. **Определи тестовые условия.** Для каждого `REQ` — что проверяем: входы, условия, состояния, выходы.
3. **Выбери технику** по характеру требования ([references/techniques.md](references/techniques.md)):
   | Если в требовании… | Техника |
   |---|---|
   | диапазон, лимит, длина, дата | классы эквивалентности + граничные значения |
   | 2+ условия (и / или / если / кроме) | таблица решений |
   | сущность со статусами | переходы состояний |
   | 3+ независимых параметра | pairwise |
   | простой сценарий | use case / happy path + альтернативы |
4. **Спроектируй кейсы `TC-n`** по шаблону команды (`template`) или по умолчанию [references/case-template.md](references/case-template.md). Для каждого `REQ`:
   - ≥1 **positive** — основной сценарий;
   - ≥1 **negative** — невалидный ввод, запрещённый переход, нет прав, пустые данные: отказ + ничего не изменилось. Если negative невозможен — `negative_na` с причиной;
   - **boundary** — для каждой границы: значение на границе, на шаг ниже и выше.
   Ожидаемый результат — только из требований. Если его там нет → не придумывай, это пробел ревью (`ISS`).
5. **Примени уровень покрытия:**
   | Уровень | Состав |
   |---|---|
   | `low` | positive + критичные negative |
   | `normal` | positive + negative + boundary для всех границ, приоритеты high / medium |
   | `high` | всё из `normal` + pairwise-комбинации, Low-приоритет, edge cases |
6. **Построй матрицу покрытия** `REQ × кейсы`: нет `REQ` без кейсов, нет кейсов без `REQ`.
7. **Самопроверка** по Completion Criteria ниже.
8. **Запиши** `03_test_model.md` (колонки ID и Task = `—`) и `payloads/cases.json` (поле `links` пустое).

## Rules
- Не придумывай ожидаемые результаты — только из требований.
- Один кейс — одна проверяемая цель; шаги атомарные: одно действие → один ожидаемый результат.
- Тестовые данные синтетические, без реальных персональных данных, паролей и ключей.
- Название кейса — что проверяется и при каком условии: `Promo code is rejected when cart total is below minimum`.
- Текст кейсов — на языке прогона; `TC-n`, `REQ-n`, `type`, `priority` и ключи JSON — латиницей.
- Трассировка кейса — только на `REQ-n`; на задачи не ссылайся (их ещё нет).

## Output
`<ARTIFACT_DIR>/03_test_model.md`:
```markdown
# Test Model — <страница>
Source: <url | path> v<n> · Review Gate: … · Coverage: normal · TMS: <adapter> / <project>

## Techniques
| REQ | Техника | Обоснование | Кейсы |
|---|---|---|---|
| REQ-3 | BVA | лимит 1..100 | TC-4..TC-9 |

## Test cases
| TC | ID | Title | Type | Priority | Technique | REQ | Task |
|---|---|---|---|---|---|---|---|
| TC-1 | — | … | positive | high | EP | REQ-1 | — |

## Case details
### TC-1 — <title>
Preconditions, Steps (action → expected result)

## Coverage matrix
| REQ | positive | negative | boundary | Итого |
|---|---|---|---|---|

## Не покрыто
| REQ | Причина |

## Quality Gate 2b — design
- [x] …
```
`<ARTIFACT_DIR>/payloads/cases.json`:
```json
{"project":"<CODE>","container":"<Feature> — <source-id>","source":{"id":"<source-id>","ref":"<url | path>","version":"<n>"},
 "cases":[{"ref":"TC-1","title":"…","description":"…","preconditions":"…",
   "steps":[{"action":"…","expected":"…"}],"type":"positive|negative|boundary",
   "priority":"high|medium|low","technique":"BVA","req":["REQ-3"],"links":[]}]}
```

## Completion Criteria (Quality Gate 2b — design)
- [ ] каждое `Ready`-требование покрыто ≥1 positive и ≥1 negative кейсом (или `negative_na` с причиной);
- [ ] для каждого диапазона / лимита есть boundary-кейсы (граница, −1, +1);
- [ ] для каждого `REQ` указана применённая техника тест-дизайна;
- [ ] у каждого кейса заполнены: название, предусловия, шаги, ожидаемый результат по шагам, тип, приоритет, ссылка на `REQ`;
- [ ] нет кейсов без требования;
- [ ] payload соответствует таблице кейсов.
