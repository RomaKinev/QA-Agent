# Шаблон задачи (по умолчанию)

Нейтральный markdown — в разметку трекера (Jira wiki, ADF, markdown) его переводит адаптер. Команда может заменить шаблон своим (`tracker.template` в профиле): разделы можно переименовать, добавить или убрать, но **Acceptance Criteria со ссылками на `REQ-n.k`** и **Requirements** обязательны — по ним работают гейты и трассировка.

**Summary:** по `summary_format`, по умолчанию `[<Компонент>] <глагол> <объект>` — например, `[Cart] Validate minimum order amount for promo code`

**Description:**
```markdown
### Context
<зачем: бизнес-цель из требований, 1–2 предложения>

### Scope
<какая часть системы затронута: экран, эндпоинт, сервис>

### AS IS
<как работает сейчас; «функциональность отсутствует», если новая>

### TO BE
<как должно работать после выполнения — по требованиям>

### Acceptance Criteria
1. **AC1 (REQ-1.1):** Given <состояние>, When <действие>, Then <наблюдаемый результат>
2. **AC2 (REQ-2.1):** Given …, When …, Then …

### Out of scope
<что явно не входит>

### Requirements
- Source: <url | path> (v<n>)
- REQ: REQ-1, REQ-2

### Notes
<Minor-замечания из ревью, открытые вопросы, не блокирующие задачу>
```

## Пример AC
- ✅ `Given cart total 999.99 and promo code minimum order amount 1 000, When user applies the promo code, Then the code is rejected with message "Minimum order amount is 1 000" and cart total is unchanged`
- ❌ `Промокод должен корректно валидироваться`
