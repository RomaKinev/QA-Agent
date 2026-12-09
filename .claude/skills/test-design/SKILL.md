---
name: test-design
description: >-
  Методика тест-дизайна по Ready-требованиям из отчёта requirement-review: выбор
  техник (классы эквивалентности, граничные значения, таблица решений, переходы
  состояний, pairwise), positive / negative / boundary кейсы, матрица покрытия,
  проектный payload для Qase. Use when: «спроектируй тесты по требованиям», этап 2b
  QA-флоу (агент test-designer). Только проектирование: поиск дубликатов, создание,
  связь с задачами Jira и проверка в Qase — ответственность агента, не скилла.
argument-hint: "<path to 01_requirements_review.md> <qase-project-code> [coverage: low|normal|high]"
allowed-tools: Read, Write, Edit, Glob, Grep
---

# test-design

## Purpose
Построить тестовую модель, которая доказуемо покрывает каждое проверенное требование позитивными, негативными и граничными проверками. Каждый кейс трассируется к требованиям `REQ-n`.

**Границы скилла:** результат — черновик тестовой модели в файлах. Скилл работает только от `01_requirements_review.md` и **не зависит от задач Jira** — поэтому выполняется параллельно с task-design. Связь кейса с задачей вычисляет агент при создании (через трассировку `REQ → T-n → ключ Jira`). Скилл не обращается к Qase, не ищет дубликаты, не создаёт и не проверяет кейсы.

## Inputs
| Вход | Обязателен |
|---|---|
| `01_requirements_review.md` с `Gate: PASS` или `PASS WITH NOTES` | да |
| Код проекта Qase | да |
| Уровень покрытия `low` / `normal` / `high` | нет, по умолчанию `normal` |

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
4. **Спроектируй кейсы `TC-n`** по шаблону [references/qase-case-template.md](references/qase-case-template.md). Для каждого `REQ`:
   - ≥1 **positive** — основной сценарий;
   - ≥1 **negative** — невалидный ввод, запрещённый переход, нет прав, пустые данные: отказ + ничего не изменилось. Если negative невозможен — `negative_na` с причиной;
   - **boundary** — для каждой границы: значение на границе, на шаг ниже и выше.
   Ожидаемый результат — только из требований. Если его там нет → не придумывай, это пробел ревью (`ISS`).
5. **Примени уровень покрытия:**
   | Уровень | Состав |
   |---|---|
   | `low` | positive + критичные negative |
   | `normal` | positive + negative + boundary для всех границ, приоритеты High/Medium |
   | `high` | всё из `normal` + pairwise-комбинации, Low-приоритет, edge cases |
6. **Построй матрицу покрытия** `REQ × кейсы`: нет `REQ` без кейсов, нет кейсов без `REQ`.
7. **Самопроверка** по Completion Criteria ниже.
8. **Запиши** `03_test_model.md` (колонки Qase ID и Jira = `—`) и `payloads/qase-cases.json` (поле `jira` пустое).

## Rules
- Не придумывай ожидаемые результаты — только из требований.
- Один кейс — одна проверяемая цель; шаги атомарные: одно действие → один ожидаемый результат.
- Тестовые данные синтетические, без реальных персональных данных, паролей и ключей.
- Название кейса — что проверяется и при каком условии: `Promo code is rejected when cart total is below minimum`.
- Трассировка кейса — только на `REQ-n`; на задачи Jira не ссылайся (их ещё нет).

## Output
`artifacts/<source-id>/03_test_model.md`:
```markdown
# Test Model — <страница>
Source: <url | path> v<n> · Review Gate: … · Coverage: normal

## Techniques
| REQ | Техника | Обоснование | Кейсы |
|---|---|---|---|
| REQ-3 | BVA | лимит 1..100 | TC-4..TC-9 |

## Test cases
| TC | Qase ID | Title | Type | Priority | Technique | REQ | Jira |
|---|---|---|---|---|---|---|---|
| TC-1 | — | … | positive | High | EP | REQ-1 | — |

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
`artifacts/<source-id>/payloads/qase-cases.json`:
`{"suite":"<Feature> — <source-id>","cases":[{"ref":"TC-1","title":"…","preconditions":"…","steps":[{"action":"…","expected_result":"…"}],"type":"positive|negative|boundary","priority":"high|medium|low","technique":"BVA","req":["REQ-3"],"jira":[]}]}`

## Completion Criteria (Quality Gate 2b — design)
- [ ] каждое `Ready`-требование покрыто ≥1 positive и ≥1 negative кейсом (или `negative_na` с причиной);
- [ ] для каждого диапазона / лимита есть boundary-кейсы (граница, −1, +1);
- [ ] для каждого `REQ` указана применённая техника тест-дизайна;
- [ ] у каждого кейса заполнены: название, предусловия, шаги, ожидаемый результат по шагам, тип, приоритет, ссылка на `REQ`;
- [ ] нет кейсов без требования;
- [ ] payload соответствует таблице кейсов.
