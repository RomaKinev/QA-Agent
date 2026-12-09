# Шаблон тест-кейса Qase

| Поле Qase | Значение |
|---|---|
| Title | `<Что проверяется> when <условие>` |
| Suite | `<Feature> — <source-id>` |
| Description | Цель кейса, техника тест-дизайна |
| Preconditions | состояние, данные, роль, настройки до шага 1 (или `None`) |
| Steps | шаг: action → expected result (каждый шаг отдельной строкой) |
| Type | `functional` / `negative` / `boundary` (в Qase: Type + tag) |
| Priority | High / Medium / Low |
| Severity | Critical / Major / Normal / Minor |
| Tags | `positive` / `negative` / `boundary`, `REQ-n` |
| Links / Custom field | Confluence url, `REQ-n`, Jira key |
| Automation status | `to be automated` / `manual` |

## Пример
**Title:** Promo code is rejected when cart total is below minimum
**Preconditions:**
- Пользователь авторизован, в корзине товары на 999.99
- Промокод SALE10 активен, минимальная сумма заказа 1 000

**Steps:**
| # | Action | Expected result |
|---|---|---|
| 1 | Открыть корзину | Отображается сумма заказа 999.99 |
| 2 | Ввести промокод SALE10 | Значение принято полем ввода |
| 3 | Нажать «Применить» | Отказ: «Minimum order amount is 1 000»; скидка не применена; сумма 999.99 |

**Type:** boundary · **Priority:** High · **Tags:** boundary, REQ-3 · **Technique:** BVA
