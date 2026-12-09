# Шаблон задачи Jira

Jira использует wiki-разметку: `h3.` — заголовок, `*` — список, `#` — нумерованный список.

**Summary:** `[<Компонент>] <глагол> <объект>` — например, `[Cart] Validate minimum order amount for promo code`

**Description:**
```
h3. Context
<зачем: бизнес-цель из требований, 1–2 предложения>

h3. Scope
<какая часть системы затронута: экран, эндпоинт, сервис>

h3. AS IS
<как работает сейчас; «функциональность отсутствует», если новая>

h3. TO BE
<как должно работать после выполнения — по требованиям>

h3. Acceptance Criteria
# *AC1 (REQ-1):* Given <состояние>, When <действие>, Then <наблюдаемый результат>
# *AC2 (REQ-2):* Given …, When …, Then …

h3. Out of scope
<что явно не входит>

h3. Requirements
* Confluence: <url> (v<n>)
* REQ: REQ-1, REQ-2

h3. Notes
<Minor-замечания из ревью, открытые вопросы, не блокирующие задачу>
```

## Пример AC
- ✅ `Given cart total 999.99 and promo code minimum order amount 1 000, When user applies the promo code, Then the code is rejected with message "Minimum order amount is 1 000" and cart total is unchanged`
- ❌ `Промокод должен корректно валидироваться`
